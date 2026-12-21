#ifndef HALO_OG_FORGE_WORLD_H
#define HALO_OG_FORGE_WORLD_H

#include "forge.h"
#include "forge_layout.h"

enum { FORGE_SCENERY, FORGE_PICKUP, FORGE_SPAWN, FORGE_ROLE, FORGE_CATEGORIES };
enum { FORGE_POWER_BLAST = 0xfff0, FORGE_POWER_RANGE, FORGE_CLOSE, FORGE_AUTO,
	FORGE_RED_START = 0xfffe, FORGE_BLUE_START };
struct forge_asset
{
	unsigned short id;
	short category;
	long definition;
	char label[38];
	real radius;
};

struct forge_asset const *forge_asset_at(int index);
struct forge_asset const *forge_lookup(unsigned id);
int forge_asset_count(void);
int forge_is_pickup(struct forge_asset const *asset);
char const *forge_mode_check(int mode);
int forge_objective_type(int mode);
struct forge_layout const *forge_current(void);
int forge_world_open(void);
void forge_world_close(void);
int forge_replace(struct forge_layout const *layout);
void forge_begin_building(void);
void forge_begin_play(void);
int forge_point_valid(real_point3d const *point);
real_point3d forge_position(struct forge_piece const *piece);
int forge_preview(struct forge_piece const *piece, int hidden);
void forge_clear_preview(void);
long forge_preview_object(void);
long forge_object(int index);

#endif
