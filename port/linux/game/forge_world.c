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
#include "forge_goals.h"
#include "halo_custom_maps.h"
#include "../src/game_directory.h"

void platform_log(char const *format, ...);
void platform_show_message(char const *title, char const *message);

enum { MAX_ASSETS = 256, ALL_MODES = 12 };
static struct forge_asset assets[MAX_ASSETS];
static int asset_count;
static struct forge_layout world;
static long instances[FORGE_LIMIT];
static long pickup_due[FORGE_LIMIT];
static long preview = NONE;
static int preview_source = NONE;
static struct tag_block original_starts, original_flags;
static struct player_starting_location starts[MAXIMUM_SCENARIO_PLAYERS_PER_BLOCK];
/* The map's markers, those the match is played on, and those in the form the
   rules read. The rules keep pointers to the last. */
static struct forge_marker map_markers[FORGE_MARKERS], live_markers[FORGE_MARKERS];
static struct scenario_netgame_flag goals[FORGE_MARKERS];
static char opened_map[HALO_CUSTOM_MAP_NAME_SIZE];
static int map_marker_count, live_marker_count, goals_known, map_is_community;
static int playing;
/* A layout on its way into the next map: the host's pick, or the one the
   host sent. It decides the markers before the rules start. */
static struct forge_layout chosen, received;
static int chosen_ready;
static struct { char map[HALO_CUSTOM_MAP_NAME_SIZE]; unsigned char base[32]; int slot, skip; } choice = {"", {0}, NONE, 0};

typedef char forge_marker_types_assert[(int)MARKER_FLAG == _netgame_flag_ctf_flag &&
	(int)MARKER_BALL == _netgame_flag_oddball_ball_spawn && (int)MARKER_GATE == _netgame_flag_race_track &&
	(int)MARKER_ENTRANCE == _netgame_flag_teleporter_source && (int)MARKER_EXIT == _netgame_flag_teleporter_target &&
	(int)MARKER_HILL == _netgame_flag_hill && (int)PLAY_CTF == game_engine_ctf &&
	(int)PLAY_ODDBALL == game_engine_oddball && (int)PLAY_KING == game_engine_king &&
	(int)PLAY_RACE == game_engine_race ? 1 : -1];

int forge_is_pickup(struct forge_asset const *asset)
{
	return asset->category == FORGE_PICKUP || asset->category == FORGE_ROLE;
}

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
	static char const *const objectives[] = {
		"Red Flag", "Blue Flag", "Ball Start", "Hill", "Checkpoint", "Teleporter In", "Teleporter Out"
	};
	/* V1 role IDs are stable across maps. Resolve a role only from the
	   approved definitions above. Never substitute a different power tier. */
	static struct { unsigned short id; int first, second; char const *label; } const roles[] = {
		{FORGE_POWER_BLAST, 4, NONE, "Power - Explosive"},
		{FORGE_POWER_RANGE, 3, NONE, "Power - Precision"},
		{FORGE_CLOSE, 2, NONE, "Specialist - Close"},
		{FORGE_AUTO, 1, 7, "Standard - Automatic"}
	};
	long available[NUMBEROF(weapons)];
	struct tag_iterator it;
	long index;
	int i;
	asset_count = 0;
	tag_iterator_new(&it, 'scen');
	while (asset_count < (int)(MAX_ASSETS - NUMBEROF(weapons) - NUMBEROF(equipment) - NUMBEROF(roles) -
		NUMBEROF(objectives) - 2)
		&& (index = tag_iterator_next(&it)) != NONE)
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
		available[i] = NONE;
		if (index != NONE && object_definition_get(index)->object.type == _object_type_weapon)
		{
			available[i] = index;
			add_asset(FORGE_PICKUP, index, DATUM_INDEX_TO_ABSOLUTE_INDEX(index), weapons[i], 0.3f);
		}
	}
	for (i = 0; i < (int)NUMBEROF(equipment); i++)
	{
		char path[96];
		snprintf(path, sizeof(path), "powerups\\%s", equipment[i]);
		index = tag_loaded('eqip', path);
		if (index != NONE && object_definition_get(index)->object.type == _object_type_equipment)
			add_asset(FORGE_PICKUP, index, DATUM_INDEX_TO_ABSOLUTE_INDEX(index), equipment[i], 0.3f);
	}
	add_asset(FORGE_SPAWN, NONE, FORGE_RED_START, "Red Spawn", 0.25f);
	add_asset(FORGE_SPAWN, NONE, FORGE_BLUE_START, "Blue Spawn", 0.25f);
	for (i = 0; i < (int)NUMBEROF(objectives); i++)
		add_asset(FORGE_GOAL, NONE, (unsigned short)(FORGE_RED_FLAG + i), objectives[i], 0.25f);
	for (i = 0; i < (int)NUMBEROF(roles); i++)
	{
		index = available[roles[i].first];
		if (index == NONE && roles[i].second != NONE) index = available[roles[i].second];
		if (index != NONE) add_asset(FORGE_ROLE, index, roles[i].id, roles[i].label, 0.3f);
	}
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

/* The map's own markers, once, before anything of ours stands in for them. */
static void goals_open(void)
{
	struct tag_block const *block = &global_scenario_get()->netgame_flags;
	struct scenario_netgame_flag const *flags = block->address;
	int i;
	if (goals_known) return;
	goals_known = TRUE;
	original_flags = *block;
	original_starts = global_scenario_get()->players;
	/* No map comes near the limit. One that did would keep its markers and
	   take no layout with objectives. */
	map_marker_count = block->count > FORGE_MARKERS ? NONE : block->count;
	for (i = 0; i < map_marker_count; i++)
	{
		map_markers[i].x = flags[i].position.x;
		map_markers[i].y = flags[i].position.y;
		map_markers[i].z = flags[i].position.z;
		map_markers[i].facing = flags[i].facing;
		map_markers[i].type = flags[i].type;
		map_markers[i].id = flags[i].team_index;
	}
	live_marker_count = MAX(0, map_marker_count);
	memcpy(live_markers, map_markers, sizeof(live_markers));
}

/* What a match of this kind is played on with this layout. A converted map
   gets what it lacks from its starts; the Xbox's own are left as they are. */
static int markers_for(struct forge_marker *out, struct forge_layout const *layout, int mode, int *made)
{
	static struct forge_start points[MAXIMUM_SCENARIO_PLAYERS_PER_BLOCK];
	struct player_starting_location const *base = original_starts.address;
	int i, pass, authored, count, start_count = 0;
	if (map_marker_count == NONE) return NONE;
	authored = count = forge_goals_merge(out, map_markers, map_marker_count, layout, mode);
	if (count < 0 || !map_is_community) return count;
	/* Every start, if the map marks none for this game type. */
	for (pass = 0; pass < 2 && !start_count; pass++)
		for (i = 0; i < original_starts.count && start_count < (int)NUMBEROF(points); i++)
			if (pass || match_game_type(mode, 4, base[i].game_types))
			{
				points[start_count].x = base[i].position.x;
				points[start_count].y = base[i].position.y;
				points[start_count].z = base[i].position.z;
				points[start_count++].team = base[i].team_index;
			}
	count = forge_goals_complete(out, count, points, start_count, mode);
	if (made) *made = count != authored;
	return count;
}

struct forge_marker const *forge_markers(int mode, int *count)
{
	static struct forge_marker markers[FORGE_MARKERS];
	*count = MAX(0, markers_for(markers, &world, mode, NULL));
	return markers;
}

/* TRUE if the match is now played on other markers than before. */
static int publish_goals(struct forge_layout const *layout)
{
	static struct forge_marker next[FORGE_MARKERS];
	struct tag_block *block = &global_scenario_get()->netgame_flags;
	int i, count = markers_for(next, layout, game_engine_get_variant()->game_engine_index, NULL);
	if (count < 0 || (count == live_marker_count && !memcmp(next, live_markers, count * sizeof(*next)))) return FALSE;
	memset(goals, 0, sizeof(goals));
	for (i = 0; i < count; i++)
	{
		goals[i].position.x = next[i].x;
		goals[i].position.y = next[i].y;
		goals[i].position.z = next[i].z;
		goals[i].facing = next[i].facing;
		goals[i].type = next[i].type;
		goals[i].team_index = next[i].id;
	}
	memcpy(live_markers, next, sizeof(live_markers));
	live_marker_count = count;
	block->address = goals;
	block->count = count;
	return TRUE;
}

static void publish_starts(struct forge_layout const *layout)
{
	struct tag_block *block = &global_scenario_get()->players;
	int i, count = original_starts.count;
	for (i = 0; layout && i < layout->count; i++)
	{
		struct forge_piece const *p = &layout->pieces[i];
		struct player_starting_location *start = &starts[count];
		if (p->asset != FORGE_RED_START && p->asset != FORGE_BLUE_START) continue;
		memset(start, 0, sizeof(*start));
		start->position = forge_position(p);
		start->facing = p->yaw * DEGREES_TO_RADIANS(360.f / FORGE_TURN);
		start->team_index = p->asset == FORGE_BLUE_START;
		start->structure_bsp_reference_index = global_structure_bsp_index_get();
		start->game_types[0] = p->mode ? p->mode : ALL_MODES;
		count++;
	}
	if (count == original_starts.count) return;
	if (original_starts.count)
		memcpy(starts, original_starts.address, original_starts.count * sizeof(*starts));
	block->address = starts;
	block->count = count;
}

/* Check the draft, including its extra starts, without replacing the live
   scenario or promising that every variant will play well. */
char const *forge_mode_check(int mode)
{
	struct player_starting_location const *base = original_starts.address;
	static struct forge_marker found[FORGE_MARKERS];
	int i, count = 0, red = 0, blue = 0, points = 0, made = FALSE, markers;
	unsigned seen = 0;
	int type = mode == game_engine_ctf ? MARKER_FLAG : mode == game_engine_oddball ? MARKER_BALL :
		mode == game_engine_king ? MARKER_HILL : mode == game_engine_race ? MARKER_GATE : NONE;
	for (i = 0; i < original_starts.count; i++)
		if (match_game_type(mode, 4, base[i].game_types))
		{
			red += base[i].team_index == 0;
			blue += base[i].team_index == 1;
			count++;
		}
	for (i = 0; i < world.count; i++)
	{
		struct forge_piece const *p = &world.pieces[i];
		if (p->mode && p->mode != mode) continue;
		if (p->asset == FORGE_RED_START) { red++; count++; }
		if (p->asset == FORGE_BLUE_START) { blue++; count++; }
	}
	if (!count) return "No starts";
	if (mode == game_engine_ctf && (!red || !blue)) return red ? "No blue starts" : "No red starts";
	markers = markers_for(found, &world, mode, &made);
	if (markers < 0) return "Too many markers";
	for (i = 0; type != NONE && i < markers; i++)
	{
		int id = found[i].id;
		if (found[i].type != type) continue;
		points++;
		if (type == MARKER_FLAG || type == MARKER_GATE)
		{
			if (!VALID_INDEX(id, (type == MARKER_FLAG ? 2 : FORGE_MAXIMUM_GATES))) return "Invalid goal ID";
			if (seen & (1u << id)) return "Duplicate ID";
			seen |= 1u << id;
		}
	}
	if (type == MARKER_FLAG && seen != 3) return "Missing base";
	if (type == MARKER_GATE && points < 2) return "Missing gates";
	if (type == MARKER_BALL && !points) return "No ball starts";
	if (type == MARKER_HILL && !points) return "No hill";
	if (made) return "Automatic goals";
	return count < 4 ? "Few starts" : NULL;
}

/* The save, and the map's name for the list of maps to host. */
int forge_save_slot(struct forge_layout const *layout, int slot)
{
	return forge_save(layout, slot) && (!opened_map[0] || forge_name_map(layout->base, opened_map));
}

/* Saves from before the map list offered them have no name yet. */
void forge_name_saves(void)
{
	int slot;
	for (slot = 0; opened_map[0] && slot < FORGE_SLOT_COUNT; slot++)
		if (forge_slot_used(world.base, slot))
		{
			forge_name_map(world.base, opened_map);
			return;
		}
}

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
	return forge_save_slot(&world, empty) ? empty + 1 : 0;
}

struct forge_layout const *forge_host_layout(void)
{
	if (!global_network_game_server_get()) return NULL;
	return chosen_ready ? &chosen : playing && world.count ? &world : NULL;
}

int forge_world_open(void)
{
	unsigned char const *base = cache_files_open_digest();
	if (!base || global_scenario_get()->type != _scenario_type_multiplayer ||
		global_scenario_get()->structure_bsp_references.count != 1) return FALSE;
	if (asset_count) return !memcmp(world.base, base, 32);
	memcpy(world.base, base, 32);
	goals_open();
	memset(instances, 0xff, sizeof(instances));
	catalog();
	return TRUE;
}

void forge_world_close(void)
{
	if (playing) game_directory_share_forge(NULL, 0);
	if (goals_known && global_scenario_get()->players.address == starts)
		global_scenario_get()->players = original_starts;
	if (goals_known && global_scenario_get()->netgame_flags.address == goals)
		global_scenario_get()->netgame_flags = original_flags;
	memset(&world, 0, sizeof(world));
	asset_count = playing = goals_known = chosen_ready = 0;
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
	/* A pinned pickup keeps its authored definition. Weapon roles follow
	   the host's weapon set using the same remap as scenario equipment. */
	SET_FLAG(data.flags, _new_object_skip_variant_remap_bit, asset->category != FORGE_ROLE);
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

/* Whether this map has everything the layout names, and room for it. */
static int refuse(int piece, char const *why)
{
	platform_log("Forge: layout refused, object %d %s", piece + 1, why);
	return FALSE;
}

static int layout_fits(struct forge_layout const *next)
{
	static struct forge_marker markers[FORGE_MARKERS];
	int i, extra = 0, pickups = 0, objectives = 0;
	if (next->count < 0 || next->count > FORGE_LIMIT || memcmp(next->base, world.base, 32)) return FALSE;
	for (i = 0; i < next->count; i++)
	{
		struct forge_piece const *piece = &next->pieces[i];
		struct forge_asset const *asset = forge_lookup(piece->asset);
		real_point3d pos = forge_position(piece);
		if (!asset) return refuse(i, "is not in this map");
		if (!forge_point_valid(&pos)) return refuse(i, "is outside the map");
		if ((piece->seconds && !forge_is_pickup(asset)) || (piece->mode && asset->category == FORGE_SCENERY) ||
			(forge_goal_mode(piece->asset) && piece->mode != forge_goal_mode(piece->asset)))
			return refuse(i, "has settings of another kind");
		if (asset->category == FORGE_SPAWN) extra++;
		if (asset->category == FORGE_GOAL) objectives++;
		if (forge_is_pickup(asset)) pickups++;
	}
	if (objectives)
	{
		if (!forge_goals_fit(next)) return FALSE;
		for (i = game_engine_ctf; i <= FORGE_LAST_MODE; i++)
			if (markers_for(markers, next, i, NULL) < 0) return FALSE;
	}
	return pickups <= 32 && original_starts.count + extra <= MAXIMUM_SCENARIO_PLAYERS_PER_BLOCK;
}

/* Reserve missing objects before releasing old ones. A broken save, unknown
   tag or exhausted pool must leave the draft intact. */
int forge_replace(struct forge_layout const *next)
{
	long staged[FORGE_LIMIT];
	int i, j;
	boolean keep[FORGE_LIMIT] = {0}, added[FORGE_LIMIT] = {0};
	if (!layout_fits(next)) return FALSE;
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
		if (forge_is_pickup(forge_lookup(world.pieces[i].asset)))
		{
			long index = forge_object(i);
			if (index != NONE && object_get(index)->object.parent_object_index == NONE)
				object_delete(index);
			instances[i] = NONE;
		}
}

void forge_begin_play(void)
{
	playing = TRUE;
	memset(pickup_due, 0, sizeof(pickup_due));
	publish_starts(&world);
	/* The rules hold on to the markers they started with. A layout that was
	   ready before the map loaded has not changed them since. */
	if (publish_goals(&world))
	{
		platform_log("Forge: the match starts over on the layout's objectives");
		game_engine_restart_objectives();
	}
	platform_log("Forge: playing %d placements", world.count);
}

/* Before the rules look at the map: they place flags and lay out the hill or
   the track as they start, on every machine. */
void forge_prepare_map(char const *map)
{
	struct forge_layout const *layout = NULL;
	if (!game_engine_running() || global_scenario_get()->type != _scenario_type_multiplayer) return;
	map_is_community = native_map_is_community(map);
	snprintf(opened_map, sizeof(opened_map), "%s", native_map_basename(map));
	goals_open();
	if (global_network_game_server_get())
	{
		if (!choice.skip && forge_choice(map, NULL))
		{
			chosen_ready = forge_world_open() && forge_load(&chosen, world.base, choice.slot) && layout_fits(&chosen);
			if (chosen_ready) layout = &chosen;
			else platform_show_message("Forge layout unavailable",
				"It does not fit this version of the map. The match uses the map as it is.");
		}
	}
	else if (received.count && forge_world_open() && layout_fits(&received)) layout = &received;
	publish_starts(layout);
	if (publish_goals(layout))
		platform_log("Forge: %d markers for this match, the map has %d", live_marker_count, map_marker_count);
}

/* The map list's pick. Another map, or the same one without a layout, ends it. */
void forge_choose(char const *map, unsigned char const *base, int slot)
{
	choice.slot = slot;
	choice.skip = FALSE;
	snprintf(choice.map, sizeof(choice.map), "%s", native_map_basename(map));
	if (slot != NONE) memcpy(choice.base, base, sizeof(choice.base));
}

int forge_choice(char const *map, struct forge_layout *layout)
{
	if (choice.slot == NONE || _stricmp(native_map_basename(map), choice.map)) return 0;
	if (layout && !forge_load(layout, choice.base, choice.slot)) return 0;
	return choice.slot + 1;
}

void forge_skip_choice(int skip) { choice.skip = skip; }

void forge_receive(struct forge_layout const *layout)
{
	if (layout) received = *layout;
	else received.count = 0;
}

int forge_received(void) { return received.count != 0; }

/* The host replicates pickups normally. Never reclaim a carried item. */
void forge_update(void)
{
	int i;
	long now;
	if (chosen_ready && global_network_game_server_get())
	{
		chosen_ready = FALSE;
		if (forge_replace(&chosen)) forge_begin_play();
	}
	if (!playing || !global_network_game_server_get() || !world.count) return;
	now = game_time_get();
	for (i = 0; i < world.count; i++)
	{
		long index;
		struct forge_piece const *p = &world.pieces[i];
		if ((p->mode && p->mode != game_engine_get_variant()->game_engine_index) ||
			!forge_is_pickup(forge_lookup(p->asset))) continue;
		index = forge_object(i);
		if (index != NONE && object_get(index)->object.parent_object_index == NONE) continue;
		if (instances[i] != NONE)
		{
			instances[i] = NONE;
			pickup_due[i] = now + (p->seconds ? p->seconds : FORGE_DEFAULT_SECONDS) * TICKS_PER_SECOND;
		}
		if (now >= pickup_due[i])
		{
			instances[i] = spawn(&world.pieces[i]);
			pickup_due[i] = now + TICKS_PER_SECOND;
		}
	}
}

int forge_install_guest(void)
{
	if (global_network_game_server_get() || !forge_world_open() || !forge_replace(&received)) return FALSE;
	forge_begin_play();
	received.count = 0;
	return TRUE;
}
