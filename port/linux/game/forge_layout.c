#include "forge_layout.h"
#include "halo_sha256.h"
#include <stdio.h>

/* OG Map V1. Fixed point, little endian, no runtime pointers or asset bytes.
   An asset is looked up in the same verified map's restricted palette on
   both peers. The trailer digest covers all the preceding bytes. */
static void put32(unsigned char *p, unsigned n)
{
	p[0] = (unsigned char)n;
	p[1] = (unsigned char)(n >> 8);
	p[2] = (unsigned char)(n >> 16);
	p[3] = (unsigned char)(n >> 24);
}

static int get32(unsigned char const *p)
{
	return (int)(p[0] | (unsigned)p[1] << 8 | (unsigned)p[2] << 16 | (unsigned)p[3] << 24);
}

static void digest(unsigned char const *bytes, int size, unsigned char *out)
{
	struct sha256 hash;
	sha256_begin(&hash);
	sha256_add(&hash, bytes, size);
	sha256_end(&hash, out);
}

static int valid_piece(struct forge_piece const *p)
{
	int limit = 5000 * FORGE_UNITS;
	return p->x >= -limit && p->x <= limit && p->y >= -limit && p->y <= limit &&
		p->z >= -limit && p->z <= limit && p->yaw < FORGE_TURN &&
		p->pitch < FORGE_TURN && p->roll < FORGE_TURN && p->mode <= FORGE_LAST_MODE &&
		p->seconds <= FORGE_MAX_SECONDS && !(p->seconds % FORGE_TIMER_STEP) &&
		(!p->value || (p->value <= FORGE_MAX_VALUE &&
			(p->asset == FORGE_HILL || p->asset == FORGE_ENTRANCE || p->asset == FORGE_EXIT)));
}

int forge_encode(unsigned char *bytes, struct forge_layout const *layout)
{
	int i, size = FORGE_HEADER;
	if (layout->count < 0 || layout->count > FORGE_LIMIT) return 0;
	memcpy(bytes, "OGMP\1\0", 6);
	bytes[6] = (unsigned char)layout->count;
	bytes[7] = 0;
	memcpy(bytes + 8, layout->base, 32);
	for (i = 0; i < layout->count; i++, size += FORGE_RECORD)
	{
		unsigned char *record = bytes + size - 32;
		struct forge_piece const *p = layout->pieces + i;
		if (!valid_piece(p)) return 0;
		put32(record, p->x);
		put32(record + 4, p->y);
		put32(record + 8, p->z);
		record[12] = (unsigned char)p->asset;
		record[13] = (unsigned char)(p->asset >> 8);
		record[14] = p->mode;
		record[15] = p->seconds;
		record[16] = p->yaw;
		record[17] = p->pitch;
		record[18] = p->roll;
		record[19] = p->value;
	}
	digest(bytes, size - 32, bytes + size - 32);
	return size;
}

static int decode(struct forge_layout *layout, unsigned char const *bytes, unsigned size, int legacy)
{
	struct forge_layout candidate = {0};
	unsigned char check[32];
	int i;
	if (size < FORGE_HEADER || size > FORGE_BYTES || memcmp(bytes, legacy ? "HOGF\1\0" : "OGMP\1\0", 6) ||
		bytes[6] > FORGE_LIMIT || bytes[7] || size != (unsigned)(FORGE_HEADER + bytes[6] * FORGE_RECORD))
		return 0;
	digest(bytes, (int)size - 32, check);
	if (memcmp(check, bytes + size - 32, 32)) return 0;
	memcpy(candidate.base, bytes + 8, 32);
	candidate.count = bytes[6];
	for (i = 0; i < candidate.count; i++)
	{
		unsigned char const *record = bytes + 40 + i * FORGE_RECORD;
		struct forge_piece *p = candidate.pieces + i;
		p->x = get32(record);
		p->y = get32(record + 4);
		p->z = get32(record + 8);
		p->asset = (unsigned short)(record[12] | (record[13] << 8));
		p->mode = record[14];
		p->seconds = record[15];
		p->yaw = record[16];
		p->pitch = record[17];
		p->roll = record[18];
		p->value = record[19];
		if ((legacy && (p->mode || p->seconds || p->value)) || !valid_piece(p)) return 0;
	}
	*layout = candidate;
	return 1;
}

int forge_decode(struct forge_layout *layout, unsigned char const *bytes, unsigned size)
{
	return decode(layout, bytes, size, 0);
}

/* The Xbox U drive is each platform's private save directory. No filenames
   from the network, user text or the map itself reach the filesystem. */
static void path_for(char path[96], unsigned char const *base, int slot)
{
	int i;
	memcpy(path, "u:\\forge-", 9);
	for (i = 0; i < 32; i++) snprintf(path + 9 + 2*i, 3, "%02x", (unsigned)base[i]);
	snprintf(path + 73, 96 - 73, "-%d.ogmap", slot + 1);
}

int forge_name_map(unsigned char const *base, char const *map)
{
	char path[96], known[64];
	unsigned char check[32];
	FILE *file;
	int ok;
	path_for(path, base, 0);
	strcpy(path + 73, ".name");
	if (forge_named_map(path + 3, check, known, sizeof(known)) && !strcmp(known, map)) return 1;
	file = fopen(path, "wb");
	if (!file) return 0;
	ok = fprintf(file, "%s\n", map) > 0;
	return !fclose(file) && ok;
}

static int nibble(char c)
{
	return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
}

int forge_named_map(char const *file, unsigned char *base, char *map, int size)
{
	char path[96];
	FILE *stream;
	int i, length;
	if (strlen(file) != FORGE_NAME_FILE || strncmp(file, "forge-", 6) || strcmp(file + 70, ".name")) return 0;
	for (i = 0; i < 32; i++)
	{
		int high = nibble(file[6 + 2*i]), low = nibble(file[7 + 2*i]);
		if (high < 0 || low < 0) return 0;
		base[i] = (unsigned char)(high << 4 | low);
	}
	snprintf(path, sizeof(path), "u:\\%s", file);
	stream = fopen(path, "rb");
	if (!stream) return 0;
	length = (int)fread(map, 1, size - 1, stream);
	fclose(stream);
	map[length] = 0;
	for (i = 0; map[i] >= ' ' && map[i] <= '~' && map[i] != '\\' && map[i] != '/'; i++) {}
	if (!i || map[i] != '\n' || map[i + 1]) return 0;
	map[i] = 0;
	return 1;
}

static int load_file(struct forge_layout *out, unsigned char const *base, char const *path, int legacy)
{
	unsigned char bytes[FORGE_BYTES + 1];
	struct forge_layout candidate;
	FILE *file = fopen(path, "rb");
	unsigned size;
	int ok;
	if (!file) return 0;
	size = (unsigned)fread(bytes, 1, sizeof(bytes), file);
	ok = !ferror(file) && decode(&candidate, bytes, size, legacy) && !memcmp(candidate.base, base, 32);
	fclose(file);
	if (ok) *out = candidate;
	return ok;
}

static int read_slot(struct forge_layout *out, unsigned char const *base, int slot)
{
	char path[96], previous[104];
	int legacy;
	if (slot < 0 || slot >= FORGE_SLOT_COUNT) return 0;
	path_for(path, base, slot);
	/* Only look for the local prototype if the slot has never been saved
	   as OG Map. A corrupt new file must not resurrect an older draft. */
	for (legacy = 0; legacy <= 1; ++legacy)
	{
		FILE *file;
		if (legacy) strcpy(strrchr(path, '.'), ".hogf");
		snprintf(previous, sizeof(previous), "%s.prev", path);
		file = fopen(path, "rb");
		if (!file) file = fopen(previous, "rb");
		if (!file) continue;
		fclose(file);
		return !out || load_file(out, base, path, legacy) || load_file(out, base, previous, legacy);
	}
	return 0;
}

int forge_slot_used(unsigned char const *base, int slot)
{
	return read_slot(NULL, base, slot);
}

int forge_load(struct forge_layout *layout, unsigned char const *base, int slot)
{
	return read_slot(layout, base, slot);
}

int forge_save(struct forge_layout const *layout, int slot)
{
	unsigned char bytes[FORGE_BYTES];
	char path[96], temp[104], previous[104];
	struct forge_layout check;
	int size = forge_encode(bytes, layout), ok, backup;
	FILE *file;
	if (!size || slot < 0 || slot >= FORGE_SLOT_COUNT) return 0;
	path_for(path, layout->base, slot);
	snprintf(temp, sizeof(temp), "%s.tmp", path);
	snprintf(previous, sizeof(previous), "%s.prev", path);
	file = fopen(temp, "wb");
	if (!file) return 0;
	ok = fwrite(bytes, 1, size, file) == (size_t)size;
	if (fclose(file) || !ok || !load_file(&check, layout->base, temp, 0)) goto fail;
	backup = load_file(&check, layout->base, path, 0);
	if (backup)
	{
		remove(previous);
		if (rename(path, previous)) goto fail;
	}
	else remove(path);
	if (!rename(temp, path)) return 1;
	if (backup) rename(previous, path);
fail:
	remove(temp);
	return 0;
}

static void frame(unsigned char *bytes, int size)
{
	put32(bytes, 8u | ((unsigned)size << 4) | (FORGE_MESSAGE << 16) | (1u << 24));
	put32(bytes + 4, 0);
}

void forge_hello(unsigned char *bytes)
{
	frame(bytes, FORGE_HELLO_SIZE);
	memcpy(bytes + 8, "OGMP\1HEL", 8);
}

int forge_is_hello(unsigned char const *bytes, unsigned size)
{
	unsigned char hello[FORGE_HELLO_SIZE];
	forge_hello(hello);
	return size == sizeof(hello) && !memcmp(bytes, hello, size);
}

int forge_offer(unsigned char *bytes, struct forge_layout const *layout)
{
	int size = forge_encode(bytes + 8, layout);
	if (!size || !layout->count) return 0;
	frame(bytes, size + 8);
	return size + 8;
}

int forge_read_offer(struct forge_layout *layout, unsigned char const *bytes, unsigned size)
{
	unsigned char header[8];
	if (size < 8 + FORGE_HEADER || size > FORGE_PACKET || !bytes[14]) return 0;
	frame(header, (int)size);
	return !memcmp(bytes, header, 8) && forge_decode(layout, bytes + 8, size - 8);
}
