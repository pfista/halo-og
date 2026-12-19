/*
WIN32_UPDATE.C

The Windows self-updater's system side (port/linux/src/update.h, in place of
posix_update.c): a download over HTTPS with WinHTTP, which checks the
server's certificate against Windows's own certificate store and follows
redirects, and the files of the running game replaced and the game started
again. A running executable and its loaded DLLs can be renamed, not
overwritten: the old files move aside first.

Paths are UTF-8, as SDL gives them.
*/

#include <windows.h>
#include <winhttp.h>
#include <aclapi.h>
#include <bcrypt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "update.h"

#define UPDATE_USER_AGENT L"halo-ce-universal-updater"
#define TIMEOUT_MILLISECONDS 20000

/* (WinHTTP's TLS 1.3 and automatic-proxy flags, missing from older SDKs) */
#ifndef WINHTTP_FLAG_SECURE_PROTOCOL_TLS1_3
#define WINHTTP_FLAG_SECURE_PROTOCOL_TLS1_3 0x00002000
#endif
#ifndef WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY
#define WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY 4
#endif

static int wide_from_utf8(const char *text, wchar_t *wide, int size)
{
	return MultiByteToWideChar(CP_UTF8, 0, text, -1, wide, size) > 0;
}

static void set_error(char *error, int error_size, const char *what)
{
	DWORD code = GetLastError();

	if (error && error_size > 0)
		snprintf(error, (size_t)error_size, "%s (error %lu)", what, (unsigned long)code);
}

int update_download_with_policy(const char *url, const char *path, unsigned long long maximum_bytes, int follow_redirects,
	update_progress_proc progress, void *context, char *error, int error_size)
{
	wchar_t wide_url[2048], wide_path[MAX_PATH * 2], host[256], url_path[2048];
	URL_COMPONENTS components;
	HINTERNET session = NULL, connection = NULL, request = NULL;
	HANDLE file = INVALID_HANDLE_VALUE;
	DWORD status = 0, status_size = sizeof(status);
	DWORD length = 0, length_size = sizeof(length);
	DWORD protocols;
	unsigned long long received = 0, expected_length = 0;
	int have_length = 0;
	int succeeded = 0;

	if (!wide_from_utf8(url, wide_url, 2048) || !wide_from_utf8(path, wide_path, MAX_PATH * 2))
	{
		snprintf(error, (size_t)error_size, "a bad address or path");
		return 0;
	}
	memset(&components, 0, sizeof(components));
	components.dwStructSize = sizeof(components);
	components.lpszHostName = host;
	components.dwHostNameLength = 256;
	components.lpszUrlPath = url_path;
	components.dwUrlPathLength = 2048;
	if (!WinHttpCrackUrl(wide_url, 0, 0, &components) || components.nScheme != INTERNET_SCHEME_HTTPS)
	{
		snprintf(error, (size_t)error_size, "not an https:// address: %s", url);
		return 0;
	}
	session = WinHttpOpen(UPDATE_USER_AGENT, WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, WINHTTP_NO_PROXY_NAME,
		WINHTTP_NO_PROXY_BYPASS, 0);
	if (!session)
	{
		session = WinHttpOpen(UPDATE_USER_AGENT, WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, WINHTTP_NO_PROXY_NAME,
			WINHTTP_NO_PROXY_BYPASS, 0);
	}
	if (!session)
	{
		set_error(error, error_size, "could not start WinHTTP");
		goto done;
	}
	/* (TLS 1.2 and 1.3; Windows versions without 1.3 take 1.2) */
	protocols = WINHTTP_FLAG_SECURE_PROTOCOL_TLS1_2 | WINHTTP_FLAG_SECURE_PROTOCOL_TLS1_3;
	if (!WinHttpSetOption(session, WINHTTP_OPTION_SECURE_PROTOCOLS, &protocols, sizeof(protocols)))
	{
		protocols = WINHTTP_FLAG_SECURE_PROTOCOL_TLS1_2;
		WinHttpSetOption(session, WINHTTP_OPTION_SECURE_PROTOCOLS, &protocols, sizeof(protocols));
	}
	WinHttpSetTimeouts(session, TIMEOUT_MILLISECONDS, TIMEOUT_MILLISECONDS, TIMEOUT_MILLISECONDS,
		TIMEOUT_MILLISECONDS);
	connection = WinHttpConnect(session, host, components.nPort, 0);
	if (connection)
	{
		request = WinHttpOpenRequest(connection, L"GET", url_path, NULL, WINHTTP_NO_REFERER,
			WINHTTP_DEFAULT_ACCEPT_TYPES, WINHTTP_FLAG_SECURE);
	}
	if (request && !follow_redirects)
	{
		DWORD redirect_policy = WINHTTP_OPTION_REDIRECT_POLICY_NEVER;
		if (!WinHttpSetOption(request, WINHTTP_OPTION_REDIRECT_POLICY, &redirect_policy, sizeof(redirect_policy)))
		{
			set_error(error, error_size, "could not disable content redirects");
			goto done;
		}
	}
	if (!request || !WinHttpSendRequest(request, WINHTTP_NO_ADDITIONAL_HEADERS, 0, WINHTTP_NO_REQUEST_DATA, 0, 0, 0) ||
		!WinHttpReceiveResponse(request, NULL))
	{
		set_error(error, error_size, "could not reach the server");
		goto done;
	}
	if (!WinHttpQueryHeaders(request, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
		WINHTTP_HEADER_NAME_BY_INDEX, &status, &status_size, WINHTTP_NO_HEADER_INDEX) || status != 200)
	{
		snprintf(error, (size_t)error_size, "the server answered %lu", (unsigned long)status);
		goto done;
	}
	if (maximum_bytes)
	{
		wchar_t header[64];
		DWORD header_size = sizeof(header);
		if (WinHttpQueryHeaders(request, WINHTTP_QUERY_CONTENT_LENGTH,
			WINHTTP_HEADER_NAME_BY_INDEX, header, &header_size, WINHTTP_NO_HEADER_INDEX))
		{
			const wchar_t *digit = header;
			if (!*digit)
			{
				snprintf(error, (size_t)error_size, "invalid content length");
				goto done;
			}
			while (*digit)
			{
				unsigned number;
				if (*digit < L'0' || *digit > L'9')
				{
					snprintf(error, (size_t)error_size, "invalid content length");
					goto done;
				}
				number = (unsigned)(*digit++ - L'0');
				if (expected_length > (~0ULL - number) / 10)
				{
					snprintf(error, (size_t)error_size, "content length overflow");
					goto done;
				}
				expected_length = expected_length * 10 + number;
			}
			have_length = 1;
		}
		else if (GetLastError() != ERROR_WINHTTP_HEADER_NOT_FOUND)
		{
			set_error(error, error_size, "invalid content length header");
			goto done;
		}
	}
	else
	{
		if (!WinHttpQueryHeaders(request, WINHTTP_QUERY_CONTENT_LENGTH | WINHTTP_QUERY_FLAG_NUMBER,
			WINHTTP_HEADER_NAME_BY_INDEX, &length, &length_size, WINHTTP_NO_HEADER_INDEX))
			length = 0;
		expected_length = length;
		have_length = length != 0;
	}
	if (maximum_bytes && have_length && expected_length > maximum_bytes)
	{
		snprintf(error, (size_t)error_size, "the download exceeds its byte limit");
		goto done;
	}
	file = CreateFileW(wide_path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
	if (file == INVALID_HANDLE_VALUE)
	{
		set_error(error, error_size, "could not write the download");
		goto done;
	}
	for (;;)
	{
		char buffer[16384];
		DWORD count = 0, written = 0;

		if (!WinHttpReadData(request, buffer, sizeof(buffer), &count))
		{
			set_error(error, error_size, "the download broke off");
			goto done;
		}
		if (!count)
			break;
		if (maximum_bytes && (received > maximum_bytes || count > maximum_bytes - received))
		{
			snprintf(error, (size_t)error_size, "the download exceeds its byte limit");
			goto done;
		}
		if (!WriteFile(file, buffer, count, &written, NULL) || written != count)
		{
			set_error(error, error_size, "could not write the download");
			goto done;
		}
		received += count;
		if (progress)
			progress(context, received, expected_length);
	}
	if (have_length && received != expected_length)
	{
		snprintf(error, (size_t)error_size, "the download broke off");
		goto done;
	}
	succeeded = 1;

done:
	if (file != INVALID_HANDLE_VALUE)
	{
		CloseHandle(file);
		if (!succeeded)
			DeleteFileW(wide_path);
	}
	if (request)
		WinHttpCloseHandle(request);
	if (connection)
		WinHttpCloseHandle(connection);
	if (session)
		WinHttpCloseHandle(session);
	return succeeded;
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

/* ---------- files and processes */

static DWORD relaunch_parent_pid;

static void capture_relaunch_parent_pid(void)
{
	static int captured;
	wchar_t value[32];
	DWORD length;

	if (captured)
		return;
	captured = 1;
	length = GetEnvironmentVariableW(L"HALO_OG_UPDATE_PARENT_PID", value, 32);
	if (length > 0 && length < 32)
	{
		wchar_t *end = NULL;
		unsigned long pid = wcstoul(value, &end, 10);

		if (end && *end == 0 && pid > 0 && pid != GetCurrentProcessId())
			relaunch_parent_pid = (DWORD)pid;
		SetEnvironmentVariableW(L"HALO_OG_UPDATE_PARENT_PID", NULL);
	}
}

static void wait_for_relaunch_parent(void)
{
	HANDLE parent;
	DWORD pid = relaunch_parent_pid;

	if (!pid)
		return;
	relaunch_parent_pid = 0;
	parent = OpenProcess(SYNCHRONIZE, FALSE, pid);
	if (parent)
	{
		WaitForSingleObject(parent, 3000);
		CloseHandle(parent);
	}
}

int update_executable_path(char *path, int size)
{
	wchar_t wide[MAX_PATH * 2];
	DWORD length;

	capture_relaunch_parent_pid();
	length = GetModuleFileNameW(NULL, wide, MAX_PATH * 2);
	return length > 0 && length < MAX_PATH * 2 &&
		WideCharToMultiByte(CP_UTF8, 0, wide, -1, path, size, NULL, NULL) > 0;
}

int update_replace_file(const char *path, const char *new_path, const char *old_path)
{
	wchar_t wide_path[MAX_PATH * 2], wide_new[MAX_PATH * 2], wide_old[MAX_PATH * 2];
	int existed;

	if (!wide_from_utf8(path, wide_path, MAX_PATH * 2) || !wide_from_utf8(new_path, wide_new, MAX_PATH * 2) ||
		!wide_from_utf8(old_path, wide_old, MAX_PATH * 2))
	{
		return 0;
	}
	DeleteFileW(wide_old);
	existed = GetFileAttributesW(wide_path) != INVALID_FILE_ATTRIBUTES;
	if (existed && !MoveFileExW(wide_path, wide_old, MOVEFILE_REPLACE_EXISTING))
		return 0;
	if (!MoveFileExW(wide_new, wide_path, MOVEFILE_REPLACE_EXISTING))
	{
		if (existed)
			MoveFileExW(wide_old, wide_path, MOVEFILE_REPLACE_EXISTING);
		return 0;
	}
	return 1;
}

void update_delete_file(const char *path)
{
	wchar_t wide[MAX_PATH * 2];

	if (!wide_from_utf8(path, wide, MAX_PATH * 2))
		return;
	if (!DeleteFileW(wide))
	{
		DWORD err = GetLastError();
		if ((err == ERROR_ACCESS_DENIED || err == ERROR_SHARING_VIOLATION) && relaunch_parent_pid)
		{
			wait_for_relaunch_parent();
			if (DeleteFileW(wide))
				return;
		}
		RemoveDirectoryW(wide);
	}
}

int update_make_directory(const char *path)
{
	wchar_t wide[MAX_PATH * 2];

	return wide_from_utf8(path, wide, MAX_PATH * 2) &&
		(CreateDirectoryW(wide, NULL) || GetLastError() == ERROR_ALREADY_EXISTS);
}

int update_make_private_temporary_directory(char *path, int size)
{
	wchar_t temporary[MAX_PATH * 2], directory[MAX_PATH * 2];
	HANDLE token = NULL;
	DWORD bytes = 0, length;
	TOKEN_USER *user = NULL;
	PACL acl = NULL;
	EXPLICIT_ACCESSW access;
	SECURITY_DESCRIPTOR descriptor;
	SECURITY_ATTRIBUTES attributes = { sizeof(attributes), &descriptor, FALSE };
	unsigned char random[16];
	wchar_t suffix[33];
	int result = 0;
	length = GetTempPathW(MAX_PATH * 2, temporary);
	if (!length || length >= MAX_PATH * 2 || !OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) goto done;
	GetTokenInformation(token, TokenUser, NULL, 0, &bytes);
	if (!bytes || !(user = malloc(bytes)) || !GetTokenInformation(token, TokenUser, user, bytes, &bytes)) goto done;
	memset(&access, 0, sizeof(access));
	access.grfAccessPermissions = FILE_ALL_ACCESS;
	access.grfAccessMode = SET_ACCESS;
	access.grfInheritance = SUB_CONTAINERS_AND_OBJECTS_INHERIT;
	access.Trustee.TrusteeForm = TRUSTEE_IS_SID;
	access.Trustee.TrusteeType = TRUSTEE_IS_USER;
	access.Trustee.ptstrName = (wchar_t *)user->User.Sid;
	if (SetEntriesInAclW(1, &access, NULL, &acl) != ERROR_SUCCESS ||
		!InitializeSecurityDescriptor(&descriptor, SECURITY_DESCRIPTOR_REVISION) ||
		!SetSecurityDescriptorDacl(&descriptor, TRUE, acl, FALSE) ||
		!SetSecurityDescriptorControl(&descriptor, SE_DACL_PROTECTED, SE_DACL_PROTECTED)) goto done;
	for (unsigned attempt = 0; attempt < 8; attempt++) {
		if (BCryptGenRandom(NULL, random, sizeof(random), BCRYPT_USE_SYSTEM_PREFERRED_RNG) < 0) goto done;
		for (unsigned i = 0; i < 16; i++) {
			suffix[i * 2] = L"0123456789abcdef"[random[i] >> 4];
			suffix[i * 2 + 1] = L"0123456789abcdef"[random[i] & 15];
		}
		suffix[32] = 0;
		if (_snwprintf(directory, MAX_PATH * 2, L"%lshalo-og-update-%ls", temporary, suffix) < 0) goto done;
		if (!WideCharToMultiByte(CP_UTF8, 0, directory, -1, path, size, NULL, NULL)) goto done;
		if (CreateDirectoryW(directory, &attributes)) { result = 1; break; }
		if (GetLastError() != ERROR_ALREADY_EXISTS) goto done;
	}
done:
	if (acl) LocalFree(acl);
	free(user);
	if (token) CloseHandle(token);
	return result;
}

int update_launch(const char *path)
{
	wchar_t wide[MAX_PATH * 2], command[MAX_PATH * 2 + 3], directory[MAX_PATH * 2], pid_text[32];
	wchar_t *slash;
	STARTUPINFOW startup;
	PROCESS_INFORMATION process;
	BOOL started;

	if (!wide_from_utf8(path, wide, MAX_PATH * 2))
		return 0;
	_snwprintf(command, MAX_PATH * 2 + 3, L"\"%ls\"", wide);
	wcscpy(directory, wide);
	slash = wcsrchr(directory, L'\\');
	if (slash)
		*slash = 0;
	memset(&startup, 0, sizeof(startup));
	startup.cb = sizeof(startup);
	_snwprintf(pid_text, 32, L"%lu", (unsigned long)GetCurrentProcessId());
	SetEnvironmentVariableW(L"HALO_OG_UPDATE_PARENT_PID", pid_text);
	/* (none of this process's handles: its sockets hold the game's ports) */
	started = CreateProcessW(wide, command, NULL, NULL, FALSE, 0, NULL, slash ? directory : NULL, &startup, &process);
	SetEnvironmentVariableW(L"HALO_OG_UPDATE_PARENT_PID", NULL);
	if (!started)
		return 0;
	CloseHandle(process.hThread);
	CloseHandle(process.hProcess);
	return 1;
}
