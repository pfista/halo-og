/* Desktop OpenGL program binaries. Included by d3d8_gl.c. */
#include "posix.h"
#include <fcntl.h>
#ifdef _WIN32
#include <share.h>
#include <io.h>
#include <sys/stat.h>
#else
#include <sys/file.h>
#include <unistd.h>
#endif

/* each compiled shader's GLSL hash, by its name (shader_hash_set) */
static unsigned long long *shader_hashes;
static GLuint shader_hashes_size;

static unsigned long long source_hash(const char *source)
{
	unsigned long long hash = 14695981039346656037ULL;

	while (*source)
		hash = (hash ^ (unsigned char)*source++) * 1099511628211ULL;
	return hash;
}

static void shader_hash_set(GLuint shader, const char *source)
{
	if (!source || !shader || shader >= (1u << 20))
		return;
	if (shader >= shader_hashes_size)
	{
		GLuint size = shader_hashes_size ? shader_hashes_size : 256;
		unsigned long long *grown;

		while (size <= shader)
			size *= 2;
		grown = realloc(shader_hashes, size * sizeof(*grown));
		if (!grown)
			return;
		memset(grown + shader_hashes_size, 0, (size - shader_hashes_size) * sizeof(*grown));
		shader_hashes = grown;
		shader_hashes_size = size;
	}
	shader_hashes[shader] = source_hash(source);
}

static unsigned long long shader_hash(GLuint shader)
{
	return shader < shader_hashes_size ? shader_hashes[shader] : 0;
}

/* the cache file: entries one after another, each a header (magic, the two
shaders' GLSL hashes, the binary's format and length, and its data's hash)
then the binary. Entries are appended as programs are linked; at the start
the file is read through once for its index (the place of each entry), and
a program found in it is read from the open file. Reading stops at the first
entry that is not whole (a write a crash cut short): the next entry is
written over it. */
#define PROGRAM_CACHE_MAGIC 0x31435048 /* "HPC1" */
#define PROGRAM_CACHE_BUCKETS 1024
/* a file grown past this starts again empty (each binary is 10-60 KB) */
#define PROGRAM_CACHE_MAXIMUM_SIZE (64UL * 1024 * 1024)

struct program_cache_header
{
	unsigned long magic;
	unsigned long long vertex_hash;
	unsigned long long fragment_hash;
	unsigned long format;
	unsigned long length;
	unsigned long long data_hash;
};

struct program_cache_entry
{
	struct program_cache_entry *next;
	unsigned long long vertex_hash;
	unsigned long long fragment_hash;
	unsigned long format;
	unsigned long length;
	unsigned long long data_hash;
	/* where its binary starts in the file */
	unsigned long offset;
};

static struct
{
	BOOL enabled;
	BOOL dirty;
	FILE *file;
	/* the end of the file's last whole entry: the next is written there */
	unsigned long end;
	struct program_cache_entry *buckets[PROGRAM_CACHE_BUCKETS];
	/* this run's: programs loaded from the cache, linked, written to it,
	and binaries the driver refused */
	unsigned long loaded, linked, written, refused;
} program_cache;

static unsigned long long data_hash(const void *data, unsigned long size)
{
	const unsigned char *bytes = data;
	unsigned long long hash = 14695981039346656037ULL;

	while (size--)
		hash = (hash ^ *bytes++) * 1099511628211ULL;
	return hash;
}

static struct program_cache_entry **program_cache_bucket(unsigned long long vertex_hash,
	unsigned long long fragment_hash)
{
	unsigned long long key = vertex_hash * 0x9e3779b97f4a7c15ULL ^ fragment_hash;

	return &program_cache.buckets[(unsigned long)(key >> 32 ^ key) % PROGRAM_CACHE_BUCKETS];
}

static struct program_cache_entry *program_cache_find(unsigned long long vertex_hash,
	unsigned long long fragment_hash)
{
	struct program_cache_entry *entry;

	for (entry = *program_cache_bucket(vertex_hash, fragment_hash); entry; entry = entry->next)
	{
		if (entry->vertex_hash == vertex_hash && entry->fragment_hash == fragment_hash)
			return entry;
	}
	return NULL;
}

/* the file read through once for its entries' places (their data is read
when it is wanted): a later entry for the same program takes the place of
an earlier */
static void program_cache_index(void)
{
	struct program_cache_header header;
	unsigned long offset = 0, size;

	fseek(program_cache.file, 0, SEEK_END);
	size = (unsigned long)ftell(program_cache.file);
	if (size > PROGRAM_CACHE_MAXIMUM_SIZE)
	{
#ifdef _WIN32
		if (_chsize(_fileno(program_cache.file), 0) != 0)
#else
		if (ftruncate(fileno(program_cache.file), 0) != 0)
#endif
			program_cache.end = PROGRAM_CACHE_MAXIMUM_SIZE;
		return;
	}
	while (offset + sizeof(header) <= size && fseek(program_cache.file, (long)offset, SEEK_SET) == 0 &&
		fread(&header, sizeof(header), 1, program_cache.file) == 1 && header.magic == PROGRAM_CACHE_MAGIC &&
		header.length && header.length <= size - offset - sizeof(header))
	{
		struct program_cache_entry *entry = program_cache_find(header.vertex_hash, header.fragment_hash);

		if (!entry)
		{
			struct program_cache_entry **bucket = program_cache_bucket(header.vertex_hash, header.fragment_hash);

			entry = calloc(1, sizeof(*entry));
			if (!entry)
				break;
			entry->vertex_hash = header.vertex_hash;
			entry->fragment_hash = header.fragment_hash;
			entry->next = *bucket;
			*bucket = entry;
		}
		entry->format = header.format;
		entry->length = header.length;
		entry->data_hash = header.data_hash;
		entry->offset = offset + sizeof(header);
		offset += sizeof(header) + header.length;
	}
	program_cache.end = offset;
}

static void program_cache_initialize(void)
{
	GLint formats = 0;
	char path[512];
	unsigned long long driver;
	const char *strings[3];
	int index;

	program_cache.enabled = FALSE;
	if (!config_boolean("display.shader_cache"))
		return;
	glGetIntegerv(GL_NUM_PROGRAM_BINARY_FORMATS, &formats);
	if (formats <= 0)
	{
		platform_log("shader cache: off (the driver keeps no program binaries)");
		return;
	}
	strings[0] = (const char *)glGetString(GL_VENDOR);
	strings[1] = (const char *)glGetString(GL_RENDERER);
	strings[2] = (const char *)glGetString(GL_VERSION);
	driver = 14695981039346656037ULL;
	for (index = 0; index < 3; index++)
		driver = (driver ^ source_hash(strings[index] ? strings[index] : "")) * 1099511628211ULL;
	if ((unsigned)snprintf(path, sizeof(path), "%s/shader_cache", platform_save_root()) >= sizeof(path))
		return;
	posix_make_directory(path);
	if ((unsigned)snprintf(path, sizeof(path), "%s/shader_cache/%016llx.bin", platform_save_root(), driver) >= sizeof(path))
		return;
	/* A second game sharing the save root can link normally while the first writes. */
#ifdef _WIN32
	int fd = _sopen(path, _O_CREAT | _O_RDWR | _O_BINARY, _SH_DENYRW, _S_IREAD | _S_IWRITE);
	if (fd >= 0 && !(program_cache.file = _fdopen(fd, "r+b")))
		_close(fd);
#else
	int fd = open(path, O_CREAT | O_RDWR, 0600);
	if (fd >= 0 && (flock(fd, LOCK_EX | LOCK_NB) != 0 || !(program_cache.file = fdopen(fd, "r+b"))))
		close(fd);
#endif
	if (!program_cache.file)
	{
		platform_log("shader cache: off (%s cannot be opened)", path);
		return;
	}
	program_cache_index();
	program_cache.enabled = TRUE;
	platform_log("shader cache: %s, %lu KB", path, program_cache.end / 1024);
}

/* the cached binary of the program of these shaders, loaded into a new
program; 0 if there is none or the driver refuses it (then forgotten: the
program is linked again, and its new binary written after) */
static GLuint program_cache_load(unsigned long long vertex_hash, unsigned long long fragment_hash)
{
	struct program_cache_entry *entry;
	void *binary;
	GLuint program = 0;
	GLint status = 0;

	if (!program_cache.enabled || !vertex_hash || !fragment_hash)
		return 0;
	entry = program_cache_find(vertex_hash, fragment_hash);
	if (!entry || !entry->length || !(binary = malloc(entry->length)))
		return 0;
	if (fseek(program_cache.file, (long)entry->offset, SEEK_SET) == 0 &&
		fread(binary, entry->length, 1, program_cache.file) == 1 &&
		data_hash(binary, entry->length) == entry->data_hash)
	{
		program = glCreateProgram();
		glProgramBinary(program, (GLenum)entry->format, binary, (GLsizei)entry->length);
		glGetProgramiv(program, GL_LINK_STATUS, &status);
		if (!status)
		{
			glDeleteProgram(program);
			program = 0;
		}
	}
	free(binary);
	if (!program)
	{
		program_cache.refused++;
		entry->length = 0;
		return 0;
	}
	program_cache.loaded++;
	return program;
}

/* a linked program's binary, written after the file's last whole entry */
static void program_cache_store(GLuint program, unsigned long long vertex_hash, unsigned long long fragment_hash)
{
	struct program_cache_header header;
	struct program_cache_entry *entry;
	GLint length = 0;
	GLenum format = 0;
	void *binary;

	if (!program_cache.enabled || !vertex_hash || !fragment_hash)
		return;
	glGetProgramiv(program, GL_PROGRAM_BINARY_LENGTH, &length);
	if (length <= 0 || program_cache.end + sizeof(header) + (unsigned long)length > PROGRAM_CACHE_MAXIMUM_SIZE ||
		!(binary = malloc((size_t)length)))
	{
		return;
	}
	glGetProgramBinary(program, length, &length, &format, binary);
	if (length <= 0)
	{
		free(binary);
		return;
	}
	memset(&header, 0, sizeof(header));
	header.magic = PROGRAM_CACHE_MAGIC;
	header.vertex_hash = vertex_hash;
	header.fragment_hash = fragment_hash;
	header.format = format;
	header.length = (unsigned long)length;
	header.data_hash = data_hash(binary, header.length);
	if (length > 0 && fseek(program_cache.file, (long)program_cache.end, SEEK_SET) == 0 &&
		fwrite(&header, sizeof(header), 1, program_cache.file) == 1 &&
		fwrite(binary, header.length, 1, program_cache.file) == 1)
	{
		entry = program_cache_find(vertex_hash, fragment_hash);
		if (!entry)
		{
			struct program_cache_entry **bucket = program_cache_bucket(vertex_hash, fragment_hash);

			entry = calloc(1, sizeof(*entry));
			if (entry)
			{
				entry->vertex_hash = vertex_hash;
				entry->fragment_hash = fragment_hash;
				entry->next = *bucket;
				*bucket = entry;
			}
		}
		if (entry)
		{
			entry->format = header.format;
			entry->length = header.length;
			entry->data_hash = header.data_hash;
			entry->offset = program_cache.end + sizeof(header);
		}
		program_cache.end += sizeof(header) + header.length;
		program_cache.written++;
		program_cache.dirty = TRUE;
	}
	free(binary);
}

/* flush once per frame after presentation instead of stalling mid-frame on each linked shader */
static void program_cache_flush(void)
{
	if (!program_cache.enabled || !program_cache.dirty || !program_cache.file)
		return;
	if (fflush(program_cache.file) == 0)
		program_cache.dirty = FALSE;
}
