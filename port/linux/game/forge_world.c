/* Forge owns only its own objects. Never accept a path, tag definition or
   executable content from a peer. */
#include "cseries.h"
#include "cache/cache_files.h"
#include "game/game.h"
#include "game/game_engine.h"
#include "game/players.h"
#include "networking/network_game_globals.h"
#include "networking/network_server_manager_internal.h"
#include "objects/objects.h"
#include "objects/object_types.h"
#include "objects/object_definitions.h"
#include "saved games/playlist_profile.h"
#include "scenario/scenario.h"
#include "scenario/scenario_definitions.h"
#include "forge_world.h"
#include "../src/game_directory.h"

void platform_log(char const *format, ...);

enum { RED_START = 0xfffe, BLUE_START = 0xffff, MAX_ASSETS = 256, ALL_MODES = 12 };
static struct forge_asset assets[MAX_ASSETS];
static int asset_count;
static struct forge_layout world;
static long instances[FORGE_LIMIT];
static long pickup_due[FORGE_LIMIT];
static long preview = NONE;
static int preview_source = NONE;
static struct tag_block original_starts;
static struct player_starting_location starts[MAXIMUM_SCENARIO_PLAYERS_PER_BLOCK];
static int playing;

int forge_can_edit(void)
{
	struct network_game_server *server = global_network_game_server_get();
	int i;
	if (!server || !game_in_progress() || !game_engine_running() || game_engine_showing_postgame() ||
		playlist_profile_variant_is_locked(game_engine_get_variant()) || local_player_count() != 1 ||
		!cache_files_open_digest() || global_scenario_get()->structure_bsp_references.count != 1)
		return FALSE;
	/* Include machines still loading. A layout is immutable from admission
	   through the last remote departure, even during a join in progress. */
	for (i = 0; i < HALO_PORT_MAXIMUM_NETWORK_MACHINES; i++)
	{
		struct network_game_server_client_machine *machine =
			network_game_server_get_client_machine_at_index(server, i);
		if (network_game_server_client_machine_is_joined_to_game(server, machine) &&
			!network_game_server_client_machine_is_local(server, machine)) return FALSE;
	}
	return TRUE;
}

static void add_asset(int category, long definition, unsigned short id, char const *name, real radius)
{
	struct forge_asset *asset = &assets[asset_count++];
	int i;
	asset->id = id;
	asset->definition = definition;
	asset->category = (short)category;
	asset->radius = radius;
	for (i = 0; i < (int)sizeof(asset->label) - 1 && name[i]; i++)
	{
		char c = name[i];
		if (c == '_') c = ' ';
		if (c >= 'a' && c <= 'z' && (!i || asset->label[i-1] == ' ')) c -= 'a' - 'A';
		asset->label[i] = c >= ' ' && c <= '~' && c != '|' ? c : ' ';
	}
	asset->label[i] = 0;
}

static void catalog(void)
{
	static char const *const weapons[] = {
		"pistol", "assault rifle", "shotgun", "sniper rifle", "rocket launcher",
		"needler", "plasma pistol", "plasma rifle"
	};
	static char const *const equipment[] = {"health pack", "active camouflage", "over shield"};
	struct tag_iterator it;
	long index;
	int i;
	asset_count = 0;
	tag_iterator_new(&it, 'scen');
	while (asset_count < MAX_ASSETS - 16 && (index = tag_iterator_next(&it)) != NONE)
	{
		struct _object_definition const *d = &object_definition_get(index)->object;
		char const *name = tag_get_name(index), *leaf = name;
		if (d->type != _object_type_scenery || d->model.index == NONE ||
			d->physics.index != NONE || d->animation_graph.index != NONE ||
			d->creation_effect.index != NONE || d->attachments.count || d->widgets.count ||
			d->functions.count || !(d->bounding_radius > 0 && d->bounding_radius <= 10)) continue;
		for (; *name; name++) if (*name == '\\' || *name == '/') leaf = name + 1;
		add_asset(FORGE_SCENERY, index, DATUM_INDEX_TO_ABSOLUTE_INDEX(index), leaf, d->bounding_radius);
	}
	for (i = 0; i < (int)NUMBEROF(weapons); i++)
	{
		char path[96];
		snprintf(path, sizeof(path), "weapons\\%s\\%s", weapons[i], weapons[i]);
		index = tag_loaded('weap', path);
		if (index != NONE && object_definition_get(index)->object.type == _object_type_weapon)
			add_asset(FORGE_PICKUP, index, DATUM_INDEX_TO_ABSOLUTE_INDEX(index), weapons[i], 0.3f);
	}
	for (i = 0; i < (int)NUMBEROF(equipment); i++)
	{
		char path[96];
		snprintf(path, sizeof(path), "powerups\\%s", equipment[i]);
		index = tag_loaded('eqip', path);
		if (index != NONE && object_definition_get(index)->object.type == _object_type_equipment)
			add_asset(FORGE_PICKUP, index, DATUM_INDEX_TO_ABSOLUTE_INDEX(index), equipment[i], 0.3f);
	}
	add_asset(FORGE_SPAWN, NONE, RED_START, "Red Spawn", 0.25f);
	add_asset(FORGE_SPAWN, NONE, BLUE_START, "Blue Spawn", 0.25f);
}

int forge_asset_count(void) { return asset_count; }
struct forge_asset const *forge_asset_at(int i) { return i >= 0 && i < asset_count ? assets + i : NULL; }
struct forge_asset const *forge_lookup(unsigned id)
{
	int i;
	for (i = 0; i < asset_count; i++) if (assets[i].id == id) return assets + i;
	return NULL;
}

struct forge_layout const *forge_current(void) { return &world; }

int forge_can_copy(void)
{
	return playing && world.count && !global_network_game_server_get() && local_player_count() == 1;
}

/* A guest can re-host a copy. Never replace an occupied slot or save the
   same layout twice, even after leaving and rejoining the game. */
int forge_copy_guest(void)
{
	int slot, empty = NONE;
	struct forge_layout saved;
	unsigned char bytes[FORGE_BYTES], other[FORGE_BYTES];
	int size;
	if (!forge_can_copy()) return 0;
	size = forge_encode(bytes, &world);
	if (!size) return 0;
	for (slot = 0; slot < FORGE_SLOT_COUNT; slot++)
	{
		if (forge_load(&saved, world.base, slot))
		{
			if (forge_encode(other, &saved) == size && !memcmp(bytes, other, size)) return slot + 1;
		}
		else if (empty == NONE && !forge_slot_used(world.base, slot)) empty = slot;
	}
	if (empty == NONE) return -1;
	return forge_save(&world, empty) ? empty + 1 : 0;
}

struct forge_layout const *forge_host_layout(void)
{
	return playing && world.count && global_network_game_server_get() ? &world : NULL;
}

int forge_world_open(void)
{
	unsigned char const *base = cache_files_open_digest();
	if (!base || global_scenario_get()->type != _scenario_type_multiplayer ||
		global_scenario_get()->structure_bsp_references.count != 1) return FALSE;
	if (asset_count) return !memcmp(world.base, base, 32);
	memcpy(world.base, base, 32);
	original_starts = global_scenario_get()->players;
	memset(instances, 0xff, sizeof(instances));
	catalog();
	return TRUE;
}

void forge_world_close(void)
{
	if (playing) game_directory_share_forge(NULL, 0);
	if (asset_count && global_scenario_get()->players.address == starts)
		global_scenario_get()->players = original_starts;
	memset(&world, 0, sizeof(world));
	asset_count = playing = 0;
	preview = preview_source = NONE;
}

int forge_point_valid(real_point3d const *point)
{
	struct location loc;
	if (!(point->x >= -5000 && point->x <= 5000 && point->y >= -5000 &&
		point->y <= 5000 && point->z >= -5000 && point->z <= 5000)) return FALSE;
	scenario_location_from_point(&loc, point);
	return loc.cluster_index != NONE;
}

real_point3d forge_position(struct forge_piece const *p)
{
	real_point3d pos;
	pos.x = (real)p->x / FORGE_UNITS;
	pos.y = (real)p->y / FORGE_UNITS;
	pos.z = (real)p->z / FORGE_UNITS;
	return pos;
}

static void orientation(struct forge_piece const *p, real_matrix4x3 *matrix)
{
	real step = DEGREES_TO_RADIANS(360.f / FORGE_TURN);
	matrix4x3_rotation_from_angles(matrix, p->yaw * step, p->pitch * step, p->roll * step);
}

static void move_piece(long index, struct forge_piece const *p)
{
	real_matrix4x3 matrix;
	real_point3d pos = forge_position(p);
	orientation(p, &matrix);
	object_set_position(index, &pos, &matrix.forward, &matrix.up);
}

static long spawn(struct forge_piece const *p)
{
	struct forge_asset const *asset = forge_lookup(p->asset);
	struct object_placement_data data;
	real_matrix4x3 matrix;
	unsigned long seed = get_random_seed();
	long index;
	orientation(p, &matrix);
	object_placement_data_new(&data, asset->definition, NONE);
	data.position = forge_position(p);
	data.forward = matrix.forward;
	data.up = matrix.up;
	SET_FLAG(data.flags, _new_object_skip_variant_remap_bit, TRUE);
	/* Match static model permutations even when joining late. */
	if (asset->category == FORGE_SCENERY) set_random_seed(1u + p->asset);
	index = object_new(&data);
	if (asset->category == FORGE_SCENERY)
	{
		set_random_seed(seed);
		if (index != NONE)
			SET_FLAG(object_get(index)->object.damage_flags, _object_cannot_take_damage_bit, TRUE);
	}
	else if (index != NONE) object_set_garbage(index, FALSE);
	return index;
}

long forge_object(int i)
{
	long index = instances[i];
	return index != NONE && object_try_and_get(index) ? index : NONE;
}

long forge_preview_object(void) { return preview; }

void forge_clear_preview(void)
{
	if (preview != NONE && object_try_and_get(preview))
	{
		if (preview_source == NONE) object_delete(preview);
		else move_piece(preview, &world.pieces[preview_source]);
	}
	preview = preview_source = NONE;
}

int forge_preview(struct forge_piece const *piece, int source)
{
	if (forge_lookup(piece->asset)->category != FORGE_SCENERY) return TRUE;
	if (preview == NONE)
	{
		preview_source = source;
		preview = source == NONE ? spawn(piece) : forge_object(source);
	}
	if (preview == NONE) return FALSE;
	move_piece(preview, piece);
	return TRUE;
}

/* Reserve missing objects before releasing old ones. A broken save, unknown
   tag or exhausted pool must leave the draft intact. */
int forge_replace(struct forge_layout const *next)
{
	long staged[FORGE_LIMIT];
	int i, j, extra = 0, pickups = 0;
	boolean keep[FORGE_LIMIT] = {0}, added[FORGE_LIMIT] = {0};
	if (next->count < 0 || next->count > FORGE_LIMIT || memcmp(next->base, world.base, 32)) return FALSE;
	for (i = 0; i < next->count; i++)
	{
		struct forge_piece const *piece = &next->pieces[i];
		struct forge_asset const *asset = forge_lookup(piece->asset);
		real_point3d pos = forge_position(piece);
		if (!asset || !forge_point_valid(&pos)) return FALSE;
		if (asset->category == FORGE_SPAWN) extra++;
		if (asset->category == FORGE_PICKUP) pickups++;
	}
	if (pickups > 32 || original_starts.count + extra > MAXIMUM_SCENARIO_PLAYERS_PER_BLOCK)
		return FALSE;
	memset(staged, 0xff, sizeof(staged));
	for (i = 0; i < next->count; i++)
	{
		struct forge_piece const *p = &next->pieces[i];
		if (forge_lookup(p->asset)->category != FORGE_SCENERY) continue;
		for (j = 0; j < world.count; j++)
			if (!keep[j] && world.pieces[j].asset == p->asset && forge_object(j) != NONE)
			{
				keep[j] = TRUE;
				staged[i] = instances[j];
				break;
			}
		if (staged[i] == NONE)
		{
			staged[i] = spawn(p);
			if (staged[i] == NONE)
			{
				while (i-- > 0) if (added[i]) object_delete(staged[i]);
				return FALSE;
			}
			added[i] = TRUE;
		}
	}
	forge_clear_preview();
	for (i = 0; i < world.count; i++)
		if (!keep[i] && forge_object(i) != NONE) object_delete(instances[i]);
	world = *next;
	memcpy(instances, staged, sizeof(staged));
	for (i = 0; i < world.count; i++)
		if (instances[i] != NONE) move_piece(instances[i], &world.pieces[i]);
	return TRUE;
}

void forge_begin_building(void)
{
	int i;
	if (playing) game_directory_share_forge(NULL, 0);
	playing = FALSE;
	global_scenario_get()->players = original_starts;
	for (i = 0; i < world.count; i++)
		if (forge_lookup(world.pieces[i].asset)->category == FORGE_PICKUP)
		{
			long index = forge_object(i);
			if (index != NONE && object_get(index)->object.parent_object_index == NONE)
				object_delete(index);
			instances[i] = NONE;
		}
}

void forge_begin_play(void)
{
	struct tag_block *block = &global_scenario_get()->players;
	int i, count = original_starts.count;
	playing = TRUE;
	for (i = 0; i < world.count; i++)
	{
		struct forge_piece const *p = &world.pieces[i];
		struct forge_asset const *asset = forge_lookup(p->asset);
		if (asset->category == FORGE_SPAWN)
		{
			struct player_starting_location *start = &starts[count++];
			memset(start, 0, sizeof(*start));
			start->position = forge_position(p);
			start->facing = p->yaw * DEGREES_TO_RADIANS(360.f / FORGE_TURN);
			start->team_index = p->asset == BLUE_START;
			start->structure_bsp_reference_index = global_structure_bsp_index_get();
			start->game_types[0] = ALL_MODES;
		}
		pickup_due[i] = 0;
	}
	if (count > original_starts.count)
	{
		if (original_starts.count)
			memcpy(starts, original_starts.address, original_starts.count * sizeof(*starts));
		block->address = starts;
		block->count = count;
	}
	platform_log("Forge: playing %d placements", world.count);
}

/* The host replicates pickups normally. Never reclaim a carried item. */
void forge_update(void)
{
	int i;
	long now;
	if (!playing || !global_network_game_server_get() || !world.count) return;
	now = game_time_get();
	for (i = 0; i < world.count; i++)
	{
		long index;
		if (forge_lookup(world.pieces[i].asset)->category != FORGE_PICKUP) continue;
		index = forge_object(i);
		if (index != NONE && object_get(index)->object.parent_object_index == NONE) continue;
		if (instances[i] != NONE)
		{
			instances[i] = NONE;
			pickup_due[i] = now + 30 * TICKS_PER_SECOND;
		}
		if (now >= pickup_due[i])
		{
			instances[i] = spawn(&world.pieces[i]);
			pickup_due[i] = now + TICKS_PER_SECOND;
		}
	}
}

int forge_install_guest(struct forge_layout const *layout)
{
	if (global_network_game_server_get() || !forge_world_open() || !forge_replace(layout)) return FALSE;
	forge_begin_play();
	return TRUE;
}
