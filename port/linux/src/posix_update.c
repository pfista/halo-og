/*
POSIX_UPDATE.C

The Linux self-updater's system side (update.h): a download over HTTPS with
Mbed TLS (port/third_party/mbedtls), and the files of the running game
replaced and the game started again.

The download is a plain HTTP/1.1 GET over TLS 1.2 or 1.3, following
redirects (GitHub sends release downloads to its file host). The server's
certificate must chain to one of the system's certificate authorities (the
bundle the distribution keeps for OpenSSL, curl and the rest, or the file
SSL_CERT_FILE names) and name the host; nothing is sent before that is
checked.

Built with the host's ABI, as the other posix_*.c.
*/

#include "update.h"
#include "game_directory.h"
#include "directory_retry_after.h"

#include "mbedtls/error.h"
#include "mbedtls/net_sockets.h"
#include "mbedtls/psa_util.h"
#include "mbedtls/ssl.h"
#include "mbedtls/x509_crt.h"
#include "psa/crypto.h"

#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

#define UPDATE_USER_AGENT "halo-ce-universal-updater"
#define MAXIMUM_REDIRECTS 8
#define CONNECT_TIMEOUT_MILLISECONDS 10000
#define TIMEOUT_MILLISECONDS 20000
#define MAXIMUM_HEADER_SIZE 16384

/* where distributions keep their certificate authorities */
static const char *const certificate_bundles[] =
{
	"/etc/ssl/certs/ca-certificates.crt", /* Debian, Ubuntu, Arch, Gentoo */
	"/etc/pki/tls/certs/ca-bundle.crt", /* Fedora, RHEL */
	"/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
	"/etc/ssl/ca-bundle.pem", /* openSUSE */
	"/etc/ssl/cert.pem", /* Alpine, Arch, Void */
};

static pthread_once_t certificates_once = PTHREAD_ONCE_INIT;
static mbedtls_x509_crt certificates;
static int certificates_loaded;
static int crypto_ready;
/* The bundled Mbed TLS configuration has no threading backend, so shared PSA
RNG and key-slot calls must not overlap. Hold this lock only around in-memory
Mbed TLS calls and release it across all blocking socket I/O in the BIO
callbacks so slow downloads never stall Game Directory, Fiesta or Updater. */
static pthread_mutex_t tls_crypto_lock = PTHREAD_MUTEX_INITIALIZER;

static void load_certificates(void)
{
	const char *environment = getenv("SSL_CERT_FILE");
	size_t index;

	crypto_ready = psa_crypto_init() == PSA_SUCCESS;
	mbedtls_x509_crt_init(&certificates);
	if (environment && *environment && mbedtls_x509_crt_parse_file(&certificates, environment) >= 0 &&
		certificates.version)
	{
		certificates_loaded = 1;
		return;
	}
	for (index = 0; index < sizeof(certificate_bundles) / sizeof(*certificate_bundles); index++)
	{
		/* (a bundle's certificates that do not parse are left out: the
		result counts them) */
		if (access(certificate_bundles[index], R_OK) == 0 &&
			mbedtls_x509_crt_parse_file(&certificates, certificate_bundles[index]) >= 0 && certificates.version)
		{
			certificates_loaded = 1;
			return;
		}
	}
}

static void set_error(char *error, int error_size, const char *what, int code)
{
	char reason[160];

	if (!error || error_size <= 0)
		return;
	if (code)
	{
		mbedtls_strerror(code, reason, sizeof(reason));
		snprintf(error, (size_t)error_size, "%s (%s)", what, reason);
	}
	else
	{
		snprintf(error, (size_t)error_size, "%s", what);
	}
}

/* https://host[:port][/path] */
static int parse_url(const char *url, char *host, size_t host_size, char *port, size_t port_size, char *path,
	size_t path_size)
{
	const char *start, *end, *colon, *path_start;
	size_t host_length, port_length, path_length;

	if (strncasecmp(url, "https://", 8) != 0)
		return 0;
	start = url + 8;
	end = start + strcspn(start, "/?#");
	colon = memchr(start, ':', (size_t)(end - start));
	host_length = (size_t)((colon ? colon : end) - start);
	if (!host_length || host_length >= host_size)
		return 0;
	memcpy(host, start, host_length);
	host[host_length] = 0;
	if (colon)
	{
		port_length = (size_t)(end - colon - 1);
		if (!port_length || port_length >= port_size)
			return 0;
		memcpy(port, colon + 1, port_length);
		port[port_length] = 0;
	}
	else
	{
		if (port_size < 4)
			return 0;
		memcpy(port, "443", 4);
	}
	path_start = *end == '/' ? end : "/";
	path_length = strlen(path_start);
	if (path_length >= path_size)
		return 0;
	memcpy(path, path_start, path_length + 1);
	return 1;
}

static long long monotonic_milliseconds(void)
{
	struct timespec now;

	if (clock_gettime(CLOCK_MONOTONIC, &now) != 0)
		return 0;
	return (long long)now.tv_sec * 1000LL + now.tv_nsec / 1000000LL;
}

static int connection_tcp_connect(mbedtls_net_context *ctx, const char *host, const char *port, int timeout_ms)
{
	struct addrinfo hints, *addr_list = NULL, *cur;
	int ret = MBEDTLS_ERR_NET_UNKNOWN_HOST;

	signal(SIGPIPE, SIG_IGN);
	memset(&hints, 0, sizeof(hints));
	hints.ai_family = AF_UNSPEC;
	hints.ai_socktype = SOCK_STREAM;
	hints.ai_protocol = IPPROTO_TCP;
	if (getaddrinfo(host, port, &hints, &addr_list) != 0)
		return MBEDTLS_ERR_NET_UNKNOWN_HOST;

	for (cur = addr_list; cur != NULL; cur = cur->ai_next)
	{
		int fd = socket(cur->ai_family, cur->ai_socktype, cur->ai_protocol);
		int flags, rc;

		if (fd < 0)
		{
			ret = MBEDTLS_ERR_NET_SOCKET_FAILED;
			continue;
		}
		flags = fcntl(fd, F_GETFL, 0);
		if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0)
		{
			close(fd);
			ret = MBEDTLS_ERR_NET_SOCKET_FAILED;
			continue;
		}
		rc = connect(fd, cur->ai_addr, cur->ai_addrlen);
		if (rc < 0 && errno == EINPROGRESS)
		{
			long long deadline = monotonic_milliseconds() + timeout_ms;
			for (;;)
			{
				struct pollfd pfd;
				long long now = monotonic_milliseconds();
				int remaining = deadline > now ? (int)(deadline - now) : 0;
				int ready;

				pfd.fd = fd;
				pfd.events = POLLOUT;
				pfd.revents = 0;
				ready = poll(&pfd, 1, remaining);
				if (ready < 0 && errno == EINTR)
					continue;
				if (ready <= 0)
				{
					ret = ready == 0 ? MBEDTLS_ERR_SSL_TIMEOUT : MBEDTLS_ERR_NET_CONNECT_FAILED;
					rc = -1;
					break;
				}
				{
					int so_error = 0;
					socklen_t so_len = sizeof(so_error);
					if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &so_error, &so_len) < 0 || so_error != 0)
					{
						ret = MBEDTLS_ERR_NET_CONNECT_FAILED;
						rc = -1;
					}
					else
					{
						rc = 0;
					}
					break;
				}
			}
		}
		else if (rc < 0)
		{
			ret = MBEDTLS_ERR_NET_CONNECT_FAILED;
		}
		if (rc != 0)
		{
			close(fd);
			continue;
		}
		if (fcntl(fd, F_SETFL, flags & ~O_NONBLOCK) < 0)
		{
			close(fd);
			ret = MBEDTLS_ERR_NET_SOCKET_FAILED;
			continue;
		}
		{
			struct timeval tv;
			tv.tv_sec = TIMEOUT_MILLISECONDS / 1000;
			tv.tv_usec = (TIMEOUT_MILLISECONDS % 1000) * 1000;
			setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
		}
		ctx->fd = fd;
		ret = 0;
		break;
	}
	freeaddrinfo(addr_list);
	return ret;
}

static int connection_bio_send(void *ctx, const unsigned char *buf, size_t len)
{
	int result;

	pthread_mutex_unlock(&tls_crypto_lock);
	result = mbedtls_net_send(ctx, buf, len);
	pthread_mutex_lock(&tls_crypto_lock);
	return result;
}

static int connection_bio_recv_timeout(void *ctx, unsigned char *buf, size_t len, uint32_t timeout)
{
	int result;
	int fd = ((mbedtls_net_context *)ctx)->fd;

	pthread_mutex_unlock(&tls_crypto_lock);
	if (fd < 0)
	{
		result = MBEDTLS_ERR_NET_INVALID_CONTEXT;
	}
	else
	{
		struct pollfd pfd;
		int ready;

		pfd.fd = fd;
		pfd.events = POLLIN;
		pfd.revents = 0;
		ready = poll(&pfd, 1, timeout ? (int)timeout : -1);
		if (ready == 0)
			result = MBEDTLS_ERR_SSL_TIMEOUT;
		else if (ready < 0)
			result = errno == EINTR ? MBEDTLS_ERR_SSL_WANT_READ : MBEDTLS_ERR_NET_RECV_FAILED;
		else
			result = mbedtls_net_recv(ctx, buf, len);
	}
	pthread_mutex_lock(&tls_crypto_lock);
	return result;
}

struct connection
{
	mbedtls_net_context net;
	mbedtls_ssl_context ssl;
	mbedtls_ssl_config config;
	unsigned char buffer[16384];
	size_t start, end;
	int closed;
};

static void connection_free(struct connection *connection)
{
	pthread_mutex_lock(&tls_crypto_lock);
	mbedtls_ssl_close_notify(&connection->ssl);
	mbedtls_ssl_free(&connection->ssl);
	mbedtls_ssl_config_free(&connection->config);
	pthread_mutex_unlock(&tls_crypto_lock);
	mbedtls_net_free(&connection->net);
}

static int connection_open(struct connection *connection, const char *host, const char *port, char *error,
	int error_size)
{
	int result;
	int ok = 0;

	mbedtls_net_init(&connection->net);
	mbedtls_ssl_init(&connection->ssl);
	mbedtls_ssl_config_init(&connection->config);
	connection->start = connection->end = 0;
	connection->closed = 0;
	if ((result = connection_tcp_connect(&connection->net, host, port, CONNECT_TIMEOUT_MILLISECONDS)) != 0)
	{
		set_error(error, error_size, "could not connect", result);
		return 0;
	}
	pthread_mutex_lock(&tls_crypto_lock);
	if ((result = mbedtls_ssl_config_defaults(&connection->config, MBEDTLS_SSL_IS_CLIENT,
		MBEDTLS_SSL_TRANSPORT_STREAM, MBEDTLS_SSL_PRESET_DEFAULT)) != 0)
	{
		set_error(error, error_size, "could not set up TLS", result);
		goto unlock;
	}
	/* (the certificate and the host name checked, always) */
	mbedtls_ssl_conf_authmode(&connection->config, MBEDTLS_SSL_VERIFY_REQUIRED);
	mbedtls_ssl_conf_ca_chain(&connection->config, &certificates, NULL);
	mbedtls_ssl_conf_rng(&connection->config, mbedtls_psa_get_random, MBEDTLS_PSA_RANDOM_STATE);
	mbedtls_ssl_conf_read_timeout(&connection->config, TIMEOUT_MILLISECONDS);
	if ((result = mbedtls_ssl_setup(&connection->ssl, &connection->config)) != 0 ||
		(result = mbedtls_ssl_set_hostname(&connection->ssl, host)) != 0)
	{
		set_error(error, error_size, "could not set up TLS", result);
		goto unlock;
	}
	mbedtls_ssl_set_bio(&connection->ssl, &connection->net, connection_bio_send, NULL, connection_bio_recv_timeout);
	while ((result = mbedtls_ssl_handshake(&connection->ssl)) != 0)
	{
		if (result != MBEDTLS_ERR_SSL_WANT_READ && result != MBEDTLS_ERR_SSL_WANT_WRITE)
		{
			unsigned int flags = mbedtls_ssl_get_verify_result(&connection->ssl);

			if (flags && flags != (unsigned int)-1)
			{
				char reason[256];

				mbedtls_x509_crt_verify_info(reason, sizeof(reason), "", flags);
				reason[strcspn(reason, "\n")] = 0;
				snprintf(error, (size_t)error_size, "the server's certificate was refused (%s)", reason);
			}
			else
			{
				set_error(error, error_size, "the TLS handshake failed", result);
			}
			goto unlock;
		}
	}
	ok = 1;
unlock:
	pthread_mutex_unlock(&tls_crypto_lock);
	return ok;
}

static int connection_write(struct connection *connection, const char *data, size_t size)
{
	while (size)
	{
		int result;

		pthread_mutex_lock(&tls_crypto_lock);
		result = mbedtls_ssl_write(&connection->ssl, (const unsigned char *)data, size);
		pthread_mutex_unlock(&tls_crypto_lock);

		if (result == MBEDTLS_ERR_SSL_WANT_READ || result == MBEDTLS_ERR_SSL_WANT_WRITE)
			continue;
		if (result <= 0)
			return 0;
		data += result;
		size -= (size_t)result;
	}
	return 1;
}

/* more received into the buffer; 0 at the end of the stream, -1 on error */
static int connection_fill(struct connection *connection)
{
	int result;

	if (connection->closed)
		return 0;
	if (connection->start == connection->end)
		connection->start = connection->end = 0;
	if (connection->end == sizeof(connection->buffer))
	{
		memmove(connection->buffer, connection->buffer + connection->start, connection->end - connection->start);
		connection->end -= connection->start;
		connection->start = 0;
		if (connection->end == sizeof(connection->buffer))
			return -1;
	}
	for (;;)
	{
		pthread_mutex_lock(&tls_crypto_lock);
		result = mbedtls_ssl_read(&connection->ssl, connection->buffer + connection->end,
			sizeof(connection->buffer) - connection->end);
		pthread_mutex_unlock(&tls_crypto_lock);
		if (result > 0)
		{
			connection->end += (size_t)result;
			return 1;
		}
		if (result == MBEDTLS_ERR_SSL_WANT_READ || result == MBEDTLS_ERR_SSL_WANT_WRITE ||
			result == MBEDTLS_ERR_SSL_RECEIVED_NEW_SESSION_TICKET)
		{
			continue;
		}
		if (result == 0 || result == MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY)
		{
			connection->closed = 1;
			return 0;
		}
		return -1;
	}
}

/* a line (without its CRLF) into line; 0 if there is none */
static int connection_read_line(struct connection *connection, char *line, size_t size)
{
	for (;;)
	{
		unsigned char *start = connection->buffer + connection->start;
		unsigned char *newline = memchr(start, '\n', connection->end - connection->start);

		if (newline)
		{
			size_t length = (size_t)(newline - start);

			if (length && start[length - 1] == '\r')
				length--;
			if (length >= size)
				return 0;
			memcpy(line, start, length);
			line[length] = 0;
			connection->start += (size_t)(newline - start) + 1;
			return 1;
		}
		if (connection_fill(connection) <= 0)
			return 0;
	}
}

/* up to size bytes of the body into buffer; 0 at the end, -1 on error */
static int connection_read(struct connection *connection, unsigned char *buffer, size_t size)
{
	size_t available;

	if (connection->start == connection->end)
	{
		int result = connection_fill(connection);

		if (result <= 0)
			return result;
	}
	available = connection->end - connection->start;
	if (available > size)
		available = size;
	memcpy(buffer, connection->buffer + connection->start, available);
	connection->start += available;
	return (int)available;
}

struct download
{
	FILE *file;
	unsigned char *memory;
	update_progress_proc progress;
	void *context;
	unsigned long long received, total, maximum;
	int limit_exceeded;
	int location_truncated;
	int response_status, retry_after_seconds;
};

static int body_write(struct download *download, const unsigned char *data, size_t size)
{
	if (download->maximum && (download->received > download->maximum ||
		(unsigned long long)size > download->maximum - download->received))
	{
		download->limit_exceeded = 1;
		return 0;
	}
	if (download->memory)
		memcpy(download->memory + (size_t)download->received, data, size);
	else if (fwrite(data, 1, size, download->file) != size)
		return 0;
	download->received += size;
	if (download->progress)
		download->progress(download->context, download->received, download->total);
	return 1;
}

/* the response's body, as long as its headers say, chunked or to the end */
static int read_body(struct connection *connection, struct download *download, int chunked,
	unsigned long long length, int have_length)
{
	unsigned char buffer[16384];

	if (chunked)
	{
		for (;;)
		{
			char line[128];
			char *after;
			unsigned long long remaining;

			if (!connection_read_line(connection, line, sizeof(line)))
				return 0;
			/* (a size in hexadecimal, perhaps with extensions after a ";": a
			line without one is no chunk, and not the last) */
			remaining = strtoull(line, &after, 16);
			if (after == line || (*after && *after != ';' && *after != ' ' && *after != '\t' &&
				*after != '\r' && *after != '\n'))
			{
				return 0;
			}
			if (!remaining)
				return 1;
			while (remaining)
			{
				int count = connection_read(connection, buffer,
					remaining < sizeof(buffer) ? (size_t)remaining : sizeof(buffer));

				if (count <= 0 || !body_write(download, buffer, (size_t)count))
					return 0;
				remaining -= (unsigned long long)count;
			}
			/* (the chunk's CRLF) */
			if (!connection_read_line(connection, line, sizeof(line)))
				return 0;
		}
	}
	for (;;)
	{
		size_t wanted = sizeof(buffer);
		int count;

		if (have_length)
		{
			if (download->received >= length)
				return 1;
			if (length - download->received < wanted)
				wanted = (size_t)(length - download->received);
		}
		count = connection_read(connection, buffer, wanted);
		if (count < 0)
			return 0;
		if (count == 0)
			return !have_length;
		if (!body_write(download, buffer, (size_t)count))
			return 0;
	}
}

/* one HTTP request: the body into download on 200, the Location on a redirect;
the status, or 0 on failure */
static int https_request(const char *url, struct download *download, char *location, size_t location_size, char *error,
	int error_size, const char *method, const char *body, const char *lease)
{
	struct connection *connection;
	char host[256], port[16], path[2048];
	char request[4096], authorization[128] = "", body_headers[128] = "";
	char line[MAXIMUM_HEADER_SIZE];
	unsigned long long length = 0;
	int have_length = 0, chunked = 0, status = 0, request_length;

	download->location_truncated = 0;
	if (!parse_url(url, host, sizeof(host), port, sizeof(port), path, sizeof(path)))
	{
		snprintf(error, (size_t)error_size, "not an https:// address: %s", url);
		return 0;
	}
	connection = calloc(1, sizeof(*connection));
	if (!connection)
	{
		snprintf(error, (size_t)error_size, "could not allocate the TLS connection");
		return 0;
	}
	if (!connection_open(connection, host, port, error, error_size)) goto done;
	if (lease && *lease)
		snprintf(authorization, sizeof(authorization), "Authorization: Bearer %s\r\n", lease);
	if (body)
		snprintf(body_headers, sizeof(body_headers),
			"Content-Type: application/json\r\nContent-Length: %zu\r\n", strlen(body));
	request_length = snprintf(request, sizeof(request),
		"%s %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: " UPDATE_USER_AGENT "\r\n"
		"Accept: */*\r\n%s%sConnection: close\r\n\r\n",
		method, path, host, authorization, body_headers);
	if (request_length < 0 || (size_t)request_length >= sizeof(request))
	{
		snprintf(error, (size_t)error_size, "the request address is too long");
		goto done;
	}
	if (!connection_write(connection, request, (size_t)request_length) ||
		(body && !connection_write(connection, body, strlen(body))) ||
		!connection_read_line(connection, line, sizeof(line)) ||
		sscanf(line, "HTTP/%*d.%*d %d", &status) != 1)
	{
		snprintf(error, (size_t)error_size, "no answer from %s", host);
		status = 0;
		goto done;
	}
	location[0] = 0;
	if (download->memory) download->response_status = status;
	/* the headers */
	for (;;)
	{
		char *value;

		if (!connection_read_line(connection, line, sizeof(line)))
		{
			snprintf(error, (size_t)error_size, "a broken answer from %s", host);
			status = 0;
			goto done;
		}
		if (!line[0])
			break;
		value = strchr(line, ':');
		if (!value)
			continue;
		*value++ = 0;
		value += strspn(value, " \t");
		if (!strcasecmp(line, "Content-Length"))
		{
			length = strtoull(value, NULL, 10);
			have_length = 1;
		}
		else if (!strcasecmp(line, "Transfer-Encoding") && strcasestr(value, "chunked"))
		{
			chunked = 1;
		}
		else if (!strcasecmp(line, "Location"))
		{
			size_t value_length = strlen(value);
			if (value_length >= location_size)
			{
				location[0] = 0;
				download->location_truncated = 1;
			}
			else
			{
				memcpy(location, value, value_length + 1);
				download->location_truncated = 0;
			}
		}
		else if (download->memory && !strcasecmp(line, "Retry-After"))
		{
			download->retry_after_seconds = halo_directory_retry_after_seconds(value);
		}
	}
	if (status == 200 || download->memory)
	{
		download->total = have_length && !chunked ? length : 0;
		if (download->maximum && have_length && !chunked && length > download->maximum)
		{
			snprintf(error, (size_t)error_size, "the download exceeds its byte limit");
			status = 0;
		}
		else if (!read_body(connection, download, chunked, length, have_length && !chunked))
		{
			if (download->limit_exceeded)
				snprintf(error, (size_t)error_size, "the download exceeds its byte limit");
			else
				snprintf(error, (size_t)error_size, "the download from %s broke off", host);
			status = 0;
		}
	}
done:
	connection_free(connection);
	free(connection);
	return status;
}

int update_download_with_policy(const char *url, const char *path, unsigned long long maximum_bytes, int follow_redirects,
	update_progress_proc progress, void *context, char *error, int error_size)
{
	char current[2048];
	char location[2048];
	struct download download;
	size_t url_length;
	int redirect;

	pthread_once(&certificates_once, load_certificates);
	if (!crypto_ready)
	{
		snprintf(error, (size_t)error_size, "could not start the cryptography");
		return 0;
	}
	if (!certificates_loaded)
	{
		snprintf(error, (size_t)error_size, "the system's certificate authorities were not found "
			"(install ca-certificates, or set SSL_CERT_FILE)");
		return 0;
	}
	url_length = strlen(url);
	if (url_length >= sizeof(current))
	{
		snprintf(error, (size_t)error_size, "the download address is too long");
		return 0;
	}
	memset(&download, 0, sizeof(download));
	download.progress = progress;
	download.context = context;
	download.maximum = maximum_bytes;
	download.file = fopen(path, "wb");
	if (!download.file)
	{
		snprintf(error, (size_t)error_size, "could not write %s (%s)", path, strerror(errno));
		return 0;
	}
	memcpy(current, url, url_length + 1);
	for (redirect = 0; redirect <= MAXIMUM_REDIRECTS; redirect++)
	{
		int status = https_request(current, &download, location, sizeof(location), error, error_size, "GET", NULL, NULL);

		if (status == 200)
		{
			if (fclose(download.file) != 0)
			{
				snprintf(error, (size_t)error_size, "could not write %s", path);
				unlink(path);
				return 0;
			}
			return 1;
		}
		if (follow_redirects && status >= 300 && status < 400)
		{
			if (download.location_truncated)
			{
				snprintf(error, (size_t)error_size, "the redirect address is too long");
				break;
			}
			if (location[0])
			{
				/* (an address on the same host, or another's) */
				if (location[0] == '/')
				{
					char host[256], port[16], path_part[2048];
					char next_url[sizeof(current)];
					int next_length;

					if (!parse_url(current, host, sizeof(host), port, sizeof(port), path_part, sizeof(path_part)))
					{
						snprintf(error, (size_t)error_size, "the redirect address is invalid");
						break;
					}
					next_length = snprintf(next_url, sizeof(next_url), "https://%s:%s%s", host, port, location);
					if (next_length < 0 || (size_t)next_length >= sizeof(next_url))
					{
						snprintf(error, (size_t)error_size, "the redirect address is too long");
						break;
					}
					memcpy(current, next_url, (size_t)next_length + 1);
				}
				else
				{
					size_t location_length = strlen(location);
					if (location_length >= sizeof(current))
					{
						snprintf(error, (size_t)error_size, "the redirect address is too long");
						break;
					}
					memcpy(current, location, location_length + 1);
				}
				continue;
			}
		}
		if (status)
			snprintf(error, (size_t)error_size, "the server answered %d", status);
		break;
	}
	if (redirect > MAXIMUM_REDIRECTS)
		snprintf(error, (size_t)error_size, "too many redirects");
	fclose(download.file);
	unlink(path);
	return 0;
}

int update_download_limited(const char *url, const char *path, unsigned long long maximum_bytes,
	update_progress_proc progress, void *context, char *error, int error_size)
{
	return update_download_with_policy(url, path, maximum_bytes, !maximum_bytes, progress, context, error, error_size);
}

int update_download(const char *url, const char *path, update_progress_proc progress, void *context, char *error,
	int error_size)
{
	return update_download_limited(url, path, 0, progress, context, error, error_size);
}

int halo_directory_http(const char *method, const char *url, const char *lease,
	const char *body, char *response, int capacity, int *status, int *retry_after_seconds)
{
	struct download download = {0};
	char location[2048], error[256];
	int size = -1;
	if (status) *status = 0;
	if (retry_after_seconds) *retry_after_seconds = 0;
	if (!status || !method || !url || !response || capacity < 2 || capacity > HALO_DIRECTORY_BODY_LIMIT ||
		(lease && *lease && (strlen(lease) != 64 || strspn(lease, "0123456789abcdef") != 64)) ||
		(body && strlen(body) > 4096) || strpbrk(url, "\r\n")) return -1;
	download.memory = (unsigned char *)response;
	download.maximum = (unsigned)capacity - 1;
	pthread_once(&certificates_once, load_certificates);
	if (!crypto_ready || !certificates_loaded)
		return -1;
	int completed = https_request(url, &download, location, sizeof(location), error, sizeof(error), method, body, lease);
	*status = download.response_status;
	if (retry_after_seconds) *retry_after_seconds = download.retry_after_seconds;
	if (completed && !download.limit_exceeded) {
		size = (int)download.received;
		response[size] = 0;
	}
	return size;
}

/* ---------- files and processes */

int update_executable_path(char *path, int size)
{
	ssize_t length = readlink("/proc/self/exe", path, (size_t)size - 1);

	if (length <= 0)
		return 0;
	path[length] = 0;
	return 1;
}

static int file_is_executable_image(const char *path)
{
	unsigned char magic[4];
	FILE *file = fopen(path, "rb");
	size_t count;

	if (!file)
		return 0;
	count = fread(magic, 1, sizeof(magic), file);
	fclose(file);
	if (count >= 4 && magic[0] == 0x7f && magic[1] == 'E' && magic[2] == 'L' && magic[3] == 'F')
		return 1;
	if (count >= 2 && magic[0] == '#' && magic[1] == '!')
		return 1;
	return 0;
}

int update_replace_file(const char *path, const char *new_path, const char *old_path)
{
	struct stat information, new_information;
	int existed = stat(path, &information) == 0;
	int have_new_mode = stat(new_path, &new_information) == 0;
	mode_t mode;

	unlink(old_path);
	if (existed && rename(path, old_path) != 0)
		return 0;
	if (rename(new_path, path) != 0)
	{
		if (existed)
			rename(old_path, path);
		return 0;
	}
	/* (the new file as the old was: an executable stays executable, and
	newly added Linux binaries/scripts also receive 0755) */
	if (existed)
	{
		mode = information.st_mode & 07777;
		if (!(mode & 0100) &&
			((have_new_mode && (new_information.st_mode & 0111)) || file_is_executable_image(path)))
		{
			mode = 0755;
		}
	}
	else if ((have_new_mode && (new_information.st_mode & 0111)) || file_is_executable_image(path))
	{
		mode = 0755;
	}
	else
	{
		mode = 0644;
	}
	chmod(path, mode);
	return 1;
}

void update_delete_file(const char *path)
{
	if (unlink(path) != 0)
		rmdir(path);
}

int update_make_directory(const char *path)
{
	return mkdir(path, 0755) == 0 || errno == EEXIST;
}

int update_make_private_temporary_directory(char *path, int size)
{
	const char *temporary = getenv("TMPDIR");
	int length;
	if (!temporary || !*temporary) temporary = "/tmp";
	length = snprintf(path, (size_t)size, "%s/halo-og-update-XXXXXX", temporary);
	return length > 0 && length < size && mkdtemp(path) != NULL;
}

int update_launch(const char *path)
{
	pid_t child = fork();

	if (child == 0)
	{
		/* none of this process's files (its sockets hold the game's ports) */
		struct rlimit limit;
		int descriptor, maximum = 4096;

		if (getrlimit(RLIMIT_NOFILE, &limit) == 0 && limit.rlim_cur != RLIM_INFINITY && limit.rlim_cur < 65536)
			maximum = (int)limit.rlim_cur;
		for (descriptor = 3; descriptor < maximum; descriptor++)
			close(descriptor);
		execl(path, path, (char *)NULL);
		_exit(127);
	}
	return child > 0;
}
