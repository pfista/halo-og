/* Integers are little-endian. The footer is the last 48 bytes:

     0  SHA-256 of the information
    32  the map's size in bytes
    36  the information's size in bytes
    40  "OGMP"
    44  the file's schema, one byte
    45  the oldest schema whose readers can play it, one byte
    46  zero, two bytes

   The information is a run of parts, each a four-character name, a 16-bit
   version of that part, 16 zero bits, a 32-bit size and that many bytes.
   Those two layouts stay as they are in every schema: anything new is a new
   part, a new version of one or a new line of TEXT.
   tools/ogmap.py writes and migrates the files, and documents the parts. */
#include "cseries.h"
#include "halo_sha256.h"
#include "halo_ogmap.h"
#include <xtl.h>

static unsigned long get32(unsigned char const *p)
{
	return (unsigned long)p[0] | (unsigned long)p[1] << 8 | (unsigned long)p[2] << 16 | (unsigned long)p[3] << 24;
}

int ogmap_name(char const *path)
{
	size_t length = strlen(path);
	return length > 6 && !_stricmp(path + length - 6, ".ogmap");
}

static int read_at(HANDLE file, unsigned long offset, void *bytes, unsigned long size)
{
	unsigned long read = 0;
	return SetFilePointer(file, (long)offset, NULL, FILE_BEGIN) != INVALID_SET_FILE_POINTER &&
		ReadFile(file, bytes, size, &read, NULL) && read == size;
}

enum { damaged, newer, readable };

static int read_footer(HANDLE file, unsigned char footer[OGMAP_FOOTER], unsigned long *map_size, unsigned long *info_size)
{
	unsigned long high = 0, size = GetFileSize(file, &high);
	if (size == INVALID_FILE_SIZE || high || size < OGMAP_FOOTER || size > 0x7fffffffUL ||
		!read_at(file, size - OGMAP_FOOTER, footer, OGMAP_FOOTER) || memcmp(footer + 40, "OGMP", 4) ||
		footer[44] < 2 || footer[45] < 2 || footer[45] > footer[44])
		return damaged;
	if (footer[45] > OGMAP_SCHEMA) return newer;
	*map_size = get32(footer + 32);
	*info_size = get32(footer + 36);
	return *info_size <= OGMAP_INFO_LIMIT && *info_size <= size - OGMAP_FOOTER &&
		*map_size == size - OGMAP_FOOTER - *info_size ? readable : damaged;
}

/* "name=value" lines. Text the menu font cannot draw drops the whole value. */
static void read_text(struct ogmap *out, char const *text, unsigned long size)
{
	char const *end = text + size;
	while (text < end)
	{
		char const *stop = memchr(text, '\n', end - text), *equals;
		char *value = NULL;
		unsigned long i, length;
		if (!stop) stop = end;
		equals = memchr(text, '=', stop - text);
		if (equals)
		{
			if (equals - text == 5 && !memcmp(text, "title", 5)) value = out->title;
			else if (equals - text == 4 && !memcmp(text, "pack", 4)) value = out->pack;
			length = (unsigned long)(stop - equals - 1);
			if (equals - text == 8 && !memcmp(text, "sections", 8) && length == 1 && equals[1] >= '1' && equals[1] <= '9')
				out->sections = equals[1] - '0';
			for (i = 0; i < length && equals[1 + i] >= ' ' && equals[1 + i] <= '~'; i++) {}
			if (value && length < OGMAP_TEXT && i == length)
			{
				memcpy(value, equals + 1, length);
				value[length] = 0;
			}
		}
		text = stop + 1;
	}
}

int ogmap_read(void *file, struct ogmap *out)
{
	unsigned char footer[OGMAP_FOOTER], check[32], *info = NULL;
	unsigned long info_size, at;
	struct sha256 hash;
	int valid = 0, state;
	memset(out, 0, sizeof(*out));
	state = read_footer(file, footer, &out->map_size, &info_size);
	if (state != readable) goto finished;
	info = malloc(info_size + 1);
	if (!info || (info_size && !read_at(file, out->map_size, info, info_size))) goto finished;
	sha256_begin(&hash);
	sha256_add(&hash, info, (int)info_size);
	sha256_end(&hash, check);
	if (memcmp(check, footer, sizeof(check))) goto finished;
	for (at = 0; at < info_size;)
	{
		unsigned char const *part = info + at;
		struct ogmap_part found;
		if (info_size - at < 12 || get32(part + 8) > info_size - at - 12) goto finished;
		found.offset = out->map_size + at + 12;
		found.size = get32(part + 8);
		at += 12 + found.size;
		/* Version 1 of each is the only one so far. */
		if (part[4] != 1 || part[5]) continue;
		if (!memcmp(part, "TEXT", 4)) read_text(out, (char const *)part + 12, found.size);
		else if (!memcmp(part, "PICT", 4)) out->picture = found;
		else if (!memcmp(part, "PLAY", 4) && out->layout_count < OGMAP_LAYOUT_LIMIT)
			out->layouts[out->layout_count++] = found;
	}
	valid = 1;
finished:
	free(info);
	SetFilePointer(file, 0, NULL, FILE_BEGIN);
	if (!valid) memset(out, 0, sizeof(*out));
	out->newer = state == newer;
	return valid;
}

unsigned long ogmap_map_size(void *file, char const *path)
{
	unsigned char footer[OGMAP_FOOTER];
	unsigned long high = 0, size, info_size;
	if (ogmap_name(path))
	{
		if (read_footer(file, footer, &size, &info_size) != readable) size = 0;
		SetFilePointer(file, 0, NULL, FILE_BEGIN);
		return size;
	}
	size = GetFileSize(file, &high);
	return size == INVALID_FILE_SIZE || high ? 0 : size;
}
