/* The best views of a map, chosen the way a person would frame one: from
   where the game is played, looking over open ground with something standing
   in it, some sky if the map has any, and nothing in the lens. */
#include "cseries/cseries.h"
#include "math/real_math.h"
#include "camera/observer.h"
#include "game/game.h"
#include "physics/collisions.h"
#include "scenario/scenario.h"
#include "scenario/scenario_definitions.h"
#include "structures/structure_bsp_definitions.h"
#include "tag_files/tag_groups.h"
#include "map_view.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void platform_log(char const *format, ...);

enum
{
	PLACES = 96, VIEWS = 12, YAWS = 12, HEIGHTS = 3,
	COLUMNS = 9, ROWS = 7
};

struct map_view
{
	real_point3d eye;
	real yaw, pitch, score;
};

static struct
{
	struct map_view views[VIEWS];
	int count, showing;
	real_point3d places[PLACES];
	int place_count;
	char map[32];
} state;

static real const reach = 90.f;

static boolean cast(real_point3d const *eye, real_vector3d const *direction, real length, struct collision_result *hit)
{
	real_vector3d vector;
	scale_vector3d(direction, length, &vector);
	return collision_test_vector(FLAG(_collision_test_front_facing_surfaces_bit) |
		FLAG(_collision_test_ignore_invisible_surfaces_bit) | FLAG(_collision_test_structure_bit) |
		FLAG(_collision_test_media_bit) | FLAG(_collision_test_objects_bit) |
		FLAG(_collision_test_objects_scenery_bit) | FLAG(_collision_test_objects_vehicles_bit) |
		FLAG(_collision_test_objects_machines_bit), eye, &vector, NONE, hit);
}

static real apart(real_point3d const *a, real_point3d const *b)
{
	real_vector3d gap;
	vector_from_points3d(a, b, &gap);
	return magnitude3d(&gap);
}

static void add_place(real_point3d const *place)
{
	int i;
	if (state.place_count == PLACES) return;
	for (i = 0; i < state.place_count; i++)
		if (apart(place, &state.places[i]) < 2.f) return;
	state.places[state.place_count++] = *place;
}

/* The sky's surfaces have a material with no shader to draw, or the sky's. */
static boolean is_sky(struct collision_result const *hit)
{
	struct structure_bsp *bsp = global_structure_bsp_get();
	struct structure_collision_material const *material;
	char const *name;
	if (hit->object_index != NONE || hit->material_index < 0 || hit->material_index >= bsp->collision_materials.count)
		return FALSE;
	material = (struct structure_collision_material const *)bsp->collision_materials.address + hit->material_index;
	if (material->shader.index == NONE) return TRUE;
	name = tag_get_name(material->shader.index);
	name = strrchr(name, '\\') ? strrchr(name, '\\') + 1 : name;
	return !strncmp(name, "sky", 3) || strstr(name, "+sky") != NULL;
}

static real rate(struct map_view const *view)
{
	real_vector3d forward, up, right;
	real sum = 0.f, squares = 0.f, near_part = 0.f, score;
	int row, column, i, sky = 0, low_sky = 0, solid = 0, faces = 0, in_sight = 0;
	long seen[COLUMNS*ROWS];
	real_euler_angles2d look;

	look.yaw = view->yaw;
	look.pitch = view->pitch;
	vector3d_from_euler_angles2d(&forward, &look);
	observer_up_from_forward(&forward, &up);
	cross_product3d(&forward, &up, &right);
	normalize3d(&right);
	for (row = 0; row < ROWS; row++)
	{
		for (column = 0; column < COLUMNS; column++)
		{
			real across = 0.62f * (2.f * column / (COLUMNS - 1) - 1.f);
			real down = 0.50f * (2.f * row / (ROWS - 1) - 1.f);
			struct collision_result hit;
			real_vector3d direction;
			real depth;
			direction.i = forward.i + right.i * across - up.i * down;
			direction.j = forward.j + right.j * across - up.j * down;
			direction.k = forward.k + right.k * across - up.k * down;
			normalize3d(&direction);
			if (!cast(&view->eye, &direction, reach, &hit) || is_sky(&hit))
			{
				sky++;
				if (row > ROWS / 2) low_sky++;
				continue;
			}
			depth = hit.t * reach;
			/* Ground just below the frame is fine; a wall in the face is not. */
			if (depth < (row > ROWS / 2 ? 1.2f : 3.f)) near_part += 1.f;
			depth = (real)log(MAX(depth, 0.5f));
			sum += depth;
			squares += depth * depth;
			for (i = 0; i < faces && seen[i] != hit.surface_index; i++) {}
			if (i == faces) seen[faces++] = hit.surface_index;
			solid++;
		}
	}
	if (solid < COLUMNS * ROWS / 3) return -100.f;
	sum /= solid;
	squares = squares / solid - sum * sum;
	near_part /= COLUMNS * ROWS;
	/* How much of where the game is played is in the picture. */
	for (i = 0; i < state.place_count; i++)
	{
		real_vector3d gap;
		real ahead, distance;
		struct collision_result hit;
		vector_from_points3d(&view->eye, &state.places[i], &gap);
		gap.k += 0.5f;
		ahead = dot_product3d(&gap, &forward);
		if (ahead < 5.f || ahead > 70.f || (real)fabs(dot_product3d(&gap, &right)) > ahead * 0.55f ||
			(real)fabs(dot_product3d(&gap, &up)) > ahead * 0.42f) continue;
		distance = magnitude3d(&gap);
		scale_vector3d(&gap, 1.f / distance, &gap);
		if (!cast(&view->eye, &gap, distance - 0.3f, &hit)) in_sight++;
	}
	score = sum * 0.8f + 1.6f * (real)sqrt(MAX(squares, 0.f)) + 2.2f * faces / (COLUMNS * ROWS) +
		1.8f * (real)sqrt((real)in_sight / MAX(1, state.place_count)) - 7.f * near_part -
		6.f * low_sky / (COLUMNS * ROWS);
	/* A band of sky frames an outdoor map; half a picture of it is empty. */
	{
		real part = (real)sky / (COLUMNS * ROWS);
		score += part < 0.25f ? 3.f * part : 0.75f - 4.f * (part - 0.25f);
	}
	return score;
}

/* Keep the best, each from somewhere else or looking another way. */
static void keep(struct map_view const *view)
{
	int i, place = state.count;
	for (i = 0; i < state.count; i++)
	{
		real turn = (real)fabs(view->yaw - state.views[i].yaw);
		if (turn > _pi) turn = 2.f * _pi - turn;
		if (apart(&view->eye, &state.views[i].eye) < 6.f && turn < 1.1f)
		{
			if (state.views[i].score >= view->score) return;
			memmove(&state.views[i], &state.views[i + 1], (state.count - i - 1) * sizeof(state.views[0]));
			state.count--;
			break;
		}
	}
	for (place = 0; place < state.count && state.views[place].score >= view->score; place++) {}
	if (place == VIEWS) return;
	if (state.count < VIEWS) state.count++;
	memmove(&state.views[place + 1], &state.views[place], (state.count - place - 1) * sizeof(state.views[0]));
	state.views[place] = *view;
}

static void find_views(void)
{
	static real const heights[HEIGHTS] = {1.0f, 3.2f, 7.5f};
	static real const pitches[HEIGHTS] = {0.02f, -0.12f, -0.26f};
	struct scenario *scenario = global_scenario_get();
	struct player_starting_location const *starts = scenario->players.address;
	struct scenario_netgame_flag const *flags = scenario->netgame_flags.address;
	int i, height, turn;

	state.count = state.place_count = state.showing = 0;
	for (i = 0; i < scenario->players.count; i++) add_place(&starts[i].position);
	for (i = 0; i < scenario->netgame_flags.count; i++) add_place(&flags[i].position);
	for (i = 0; i < state.place_count; i++)
	{
		for (height = 0; height < HEIGHTS; height++)
		{
			real_vector3d const upward = {0.f, 0.f, 1.f};
			struct collision_result hit;
			struct map_view view;
			real_point3d foot = state.places[i];
			real room = heights[height] + 1.5f;
			foot.z += 0.3f;
			if (cast(&foot, &upward, room, &hit)) room *= hit.t;
			/* Too low a ceiling makes this the same view as the one below it. */
			if (room * 0.8f < heights[height] * 0.7f && height) break;
			view.eye = foot;
			view.eye.z += MIN(heights[height], room * 0.8f);
			view.pitch = pitches[height];
			for (turn = 0; turn < YAWS; turn++)
			{
				view.yaw = turn * (2.f * _pi / YAWS);
				view.score = rate(&view);
				if (view.score > -50.f) keep(&view);
			}
		}
	}
	platform_log("map view: %d views from %d places", state.count, state.place_count);
}

int map_view_command(char const *argument, char *reply, int size)
{
	if (!game_in_progress() || !global_scenario_get() || !global_structure_bsp_get())
	{
		snprintf(reply, size, "view: no map\r\n");
		return FALSE;
	}
	if (!*argument) find_views();
	else state.showing = PIN(atoi(argument), 0, state.count);
	if (state.showing)
	{
		struct map_view const *view = &state.views[state.showing - 1];
		snprintf(reply, size, "view: %d of %d from %.2f %.2f %.2f yaw %.3f pitch %.3f score %.2f\r\n", state.showing,
			state.count, view->eye.x, view->eye.y, view->eye.z, view->yaw, view->pitch, view->score);
	}
	else snprintf(reply, size, "view: %d found\r\n", state.count);
	return TRUE;
}

int map_view_showing(void) { return state.showing && game_in_progress(); }

int map_view_camera(struct observer_command *command)
{
	struct map_view const *view = &state.views[state.showing - 1];
	real_euler_angles2d look;
	if (!map_view_showing()) return FALSE;
	look.yaw = view->yaw;
	look.pitch = view->pitch;
	memset(command, 0, sizeof(*command));
	command->flags = FLAG(_observer_command_valid_bit) | FLAG(_observer_command_force_time_bit) |
		FLAG(_observer_command_ignore_obstructions_bit);
	command->focus_position = view->eye;
	vector3d_from_euler_angles2d(&command->forward, &look);
	observer_up_from_forward(&command->forward, &command->up);
	command->field_of_view = DEGREES_TO_RADIANS(70.f);
	return TRUE;
}
