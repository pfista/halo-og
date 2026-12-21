#include "forge_layout.h"
#include "halo_sha256.h"
#include <stdio.h>

/* HOGF v1. Fixed point, little endian, no runtime pointers or asset bytes.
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
		p->pitch < FORGE_TURN && p->roll < FORGE_TURN;
}

int forge_encode(unsigned char *bytes, struct forge_layout const *layout)
{
	int i, size = FORGE_HEADER;
	if (layout->count < 0 || layout->count > FORGE_LIMIT) return 0;
	memcpy(bytes, "HOGF\1\0", 6);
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
		put32(record + 12, p->asset);
		record[16] = p->yaw;
		record[17] = p->pitch;
		record[18] = p->roll;
		record[19] = 0;
	}
	digest(bytes, size - 32, bytes + size - 32);
	return size;
}

int forge_decode(struct forge_layout *layout, unsigned char const *bytes, unsigned size)
{
	struct forge_layout candidate = {0};
	unsigned char check[32];
	int i;
	if (size < FORGE_HEADER || size > FORGE_BYTES || memcmp(bytes, "HOGF\1\0", 6) ||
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
		p->asset = (unsigned short)get32(record + 12);
		p->yaw = record[16];
		p->pitch = record[17];
		p->roll = record[18];
		if (record[14] || record[15] || record[19] || !valid_piece(p)) return 0;
	}
	*layout = candidate;
	return 1;
}

/* The Xbox U drive is each platform's private save directory. No filenames
   from the network, user text or the map itself reach the filesystem. */
static void path_for(char path[96], unsigned char const *base, int slot)
{
	int i;
	memcpy(path, "u:\\forge-", 9);
	for (i = 0; i < 32; i++) snprintf(path + 9 + 2*i, 3, "%02x", (unsigned)base[i]);
	snprintf(path + 73, 96 - 73, "-%d.hogf", slot + 1);
}

static int load_file(struct forge_layout *out, unsigned char const *base, char const *path)
{
	unsigned char bytes[FORGE_BYTES + 1];
	struct forge_layout candidate;
	FILE *file = fopen(path, "rb");
	unsigned size;
	int ok;
	if (!file) return 0;
	size = (unsigned)fread(bytes, 1, sizeof(bytes), file);
	ok = !ferror(file) && forge_decode(&candidate, bytes, size) && !memcmp(candidate.base, base, 32);
	fclose(file);
	if (ok) *out = candidate;
	return ok;
}

int forge_slot_used(unsigned char const *base, int slot)
{
	char path[96];
	FILE *file;
	if (slot < 0 || slot >= FORGE_SLOT_COUNT) return 0;
	path_for(path, base, slot);
	file = fopen(path, "rb");
	if (!file)
	{
		strcat(path, ".prev");
		file = fopen(path, "rb");
	}
	if (!file) return 0;
	fclose(file);
	return 1;
}

int forge_load(struct forge_layout *layout, unsigned char const *base, int slot)
{
	char path[96];
	if (slot < 0 || slot >= FORGE_SLOT_COUNT) return 0;
	path_for(path, base, slot);
	if (load_file(layout, base, path)) return 1;
	strcat(path, ".prev");
	return load_file(layout, base, path);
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
	if (fclose(file) || !ok || !load_file(&check, layout->base, temp)) goto fail;
	backup = load_file(&check, layout->base, path);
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
	memcpy(bytes + 8, "HOGF\1HEL", 8);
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
