/* A Forge layout describes one exact, locally installed multiplayer cache. */
#ifndef HALO_OG_FORGE_LAYOUT_H
#define HALO_OG_FORGE_LAYOUT_H

enum
{
	FORGE_LIMIT = 128,
	FORGE_UNITS = 256,
	FORGE_TURN = 24,
	FORGE_LAST_MODE = 5, /* CTF through Race. Zero applies to every game. */
	FORGE_DEFAULT_SECONDS = 30,
	FORGE_TIMER_STEP = 15,
	FORGE_MAX_SECONDS = 180,
	FORGE_MAX_VALUE = 15,
	FORGE_DEFAULT_SIZE = 4, /* half units: a hill two units out from its centre */
	FORGE_HEADER = 72,
	FORGE_RECORD = 20,
	FORGE_BYTES = FORGE_HEADER + FORGE_LIMIT * FORGE_RECORD,
	FORGE_PACKET = 8 + FORGE_BYTES,
	FORGE_MESSAGE = 0xe2,
	FORGE_HELLO_SIZE = 16,
	FORGE_SLOT_COUNT = 6,
	FORGE_NAME_FILE = 6 + 64 + 5 /* its length, without the drive */
};

/* An asset is its tag's index in the map, or one of these: what a place is
   for, whatever the map calls it. V1 IDs never change meaning. */
enum
{
	FORGE_RED_FLAG = 0xffe0, FORGE_BLUE_FLAG, FORGE_BALL, FORGE_HILL, FORGE_GATE, FORGE_ENTRANCE, FORGE_EXIT,
	FORGE_POWER_BLAST = 0xfff0, FORGE_POWER_RANGE, FORGE_CLOSE, FORGE_AUTO,
	FORGE_RED_START = 0xfffe, FORGE_BLUE_START
};

struct forge_piece
{
	int x, y, z;
	unsigned short asset;
	unsigned char yaw, pitch, roll;
	unsigned char mode, seconds; /* Zero seconds selects the default interval. */
	unsigned char value; /* A hill's size, zero for the default; a teleporter's link. */
};

struct forge_layout
{
	unsigned char base[32];
	int count;
	struct forge_piece pieces[FORGE_LIMIT];
};

int forge_encode(unsigned char *bytes, struct forge_layout const *layout);
int forge_decode(struct forge_layout *layout, unsigned char const *bytes, unsigned size);
int forge_save(struct forge_layout const *layout, int slot);
int forge_load(struct forge_layout *layout, unsigned char const *base, int slot);
int forge_slot_used(unsigned char const *base, int slot);
/* A save is filed under its map's digest. This is the name that goes with it,
   so the map list can offer the layout without reading the map. */
int forge_name_map(unsigned char const *base, char const *map);
/* From "forge-<digest>.name": the digest, and the name in the file. */
int forge_named_map(char const *file, unsigned char *base, char *map, int size);
void forge_hello(unsigned char *bytes);
int forge_is_hello(unsigned char const *bytes, unsigned size);
int forge_offer(unsigned char *bytes, struct forge_layout const *layout);
int forge_read_offer(struct forge_layout *layout, unsigned char const *bytes, unsigned size);

#endif
