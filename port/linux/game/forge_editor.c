/* One host controls a draft. The game never receives editor input and the
   camera is deliberately independent of the player's body and simulation. */
#include "cseries.h"
#include "camera/observer.h"
#include "game/game_engine.h"
#include "input/input.h"
#include "input/input_abstraction.h"
#include "interface/ui_widget.h"
#include "networking/network_game_globals.h"
#include "physics/collisions.h"
#include "forge_editor.h"
#include "forge_goals.h"
#include "../src/game_directory.h"

extern int halo_linux_mouse_look(short gamepad_index, real *yaw, real *pitch);
extern int halo_linux_keyboard_jump(short gamepad_index);
extern void player_control_look(short local_player_index, real yaw, real pitch, real time_delta_sec,
	real_euler_angles2d *delta);
void platform_log(char const *format, ...);

enum
{
	ACCEPT = FLAG(_gamepad_analog_button_a),
	BACK = FLAG(_gamepad_analog_button_b),
	PICK = FLAG(_gamepad_analog_button_x),
	COPY = FLAG(_gamepad_analog_button_y),
	LEFT_BUMPER = FLAG(_gamepad_analog_button_black),
	RIGHT_BUMPER = FLAG(_gamepad_analog_button_white),
	ROTATE = FLAG(_gamepad_analog_button_left_trigger),
	PLACE = FLAG(_gamepad_analog_button_right_trigger),
	UP = FLAG(_gamepad_binary_button_dpad_up),
	DOWN = FLAG(_gamepad_binary_button_dpad_down),
	LEFT = FLAG(_gamepad_binary_button_dpad_left),
	RIGHT = FLAG(_gamepad_binary_button_dpad_right),
	CROUCH = FLAG(_gamepad_binary_button_left_thumb),
	ZOOM = FLAG(_gamepad_binary_button_right_thumb),
	HISTORY = 16
};

static struct forge_editor edit;
static struct forge_layout history[HISTORY + 1];
static int cursor, last;

struct forge_editor const *forge_editor_state(void) { return &edit; }
int forge_editing(void) { return edit.active; }

void forge_dispose(void)
{
	forge_world_close();
	memset(&edit, 0, sizeof(edit));
	cursor = last = 0;
}

static void notice(char const *text)
{
	snprintf(edit.notice, sizeof(edit.notice), "%s", text);
	edit.notice_seconds = 2.f;
	platform_log("Forge: %s (%d placements)", text, forge_current()->count);
}

static int apply(struct forge_layout const *draft)
{
	edit.target = NONE;
	if (!forge_replace(draft))
	{
		notice("Check position or object budget");
		return FALSE;
	}
	if (cursor == HISTORY)
	{
		memmove(history, history + 1, HISTORY * sizeof(*history));
		cursor--;
	}
	history[++cursor] = *draft;
	last = cursor;
	return TRUE;
}

static void step(int delta)
{
	edit.target = NONE;
	if (cursor + delta < 0 || cursor + delta > last)
		notice(delta < 0 ? "Nothing to undo" : "Nothing to redo");
	else if (forge_replace(&history[cursor + delta]))
	{
		cursor += delta;
		notice(delta < 0 ? "Undone" : "Redone");
	}
	else notice("Cannot restore layout");
}

int forge_category_asset(int category, int row)
{
	int i;
	for (i = 0; i < forge_asset_count(); i++)
		if (forge_asset_at(i)->category == category && row-- == 0) return i;
	return NONE;
}

int forge_category_count(int category)
{
	int count = 0, i;
	for (i = 0; i < forge_asset_count(); i++)
		if (forge_asset_at(i)->category == category) count++;
	return count;
}

static void palette(int delta)
{
	edit.page = PALETTE;
	if (!delta)
	{
		int i;
		edit.category = forge_asset_at(edit.asset)->category;
		edit.row = 0;
		for (i = 0; i < edit.asset; i++)
			if (forge_asset_at(i)->category == edit.category) edit.row++;
		return;
	}
	do edit.category = (edit.category + delta + FORGE_CATEGORIES) % FORGE_CATEGORIES;
	while (!forge_category_count(edit.category));
	edit.row = 0;
}

/* Show the selected prop next to the palette with the map's own lighting.
   Never include this temporary instance in the draft, history or transfer. */
static void preview_selection(void)
{
	struct forge_asset const *asset = forge_asset_at(forge_category_asset(edit.category, edit.row));
	struct forge_piece piece = {0};
	real_point3d pos;
	real distance;
	if (!asset || asset->category != FORGE_SCENERY || forge_preview_object() != NONE) return;
	distance = MAX(1.2f, 3.4f * asset->radius);
	point_from_line3d(&edit.view.eye, &edit.view.forward, distance, &pos);
	point_from_line3d(&pos, &edit.view.left, 0.31f * distance, &pos);
	if (!forge_point_valid(&pos)) return;
	piece.asset = asset->id;
	piece.x = (int)(pos.x * FORGE_UNITS);
	piece.y = (int)(pos.y * FORGE_UNITS);
	piece.z = (int)(pos.z * FORGE_UNITS);
	pos = forge_position(&piece);
	if (forge_point_valid(&pos)) forge_preview(&piece, NONE);
}

void forge_enter(void)
{
	if (!forge_can_edit() || !forge_world_open()) return;
	if (!edit.initialized)
	{
		edit.grid = 1;
		history[0] = *forge_current();
		forge_name_saves();
		palette(0);
	}
	else
	{
		edit.page = TOOLS;
		edit.row = PLAY;
	}
	forge_begin_building();
	forge_clear_preview();
	edit.source = edit.target = NONE;
	edit.held = ~0u;
	edit.confirm = NONE;
	edit.wait_for_rise_release = TRUE;
	edit.holding = FALSE;
	edit.private_game = network_game_is_splitscreen_local();
	edit.active = TRUE;
	platform_log("Forge: editor opened with %d assets", forge_asset_count());
}

static void release(void)
{
	forge_clear_preview();
	edit.source = edit.target = NONE;
	edit.holding = FALSE;
	edit.rotating = FALSE;
}

static void play(void)
{
	release();
	edit.active = FALSE;
	forge_begin_play();
}

/* The first link with the other end placed and this one free, or a new one. */
static int free_link(unsigned asset)
{
	unsigned ends[2] = {0, 0};
	int i;
	for (i = 0; i < forge_current()->count; i++)
	{
		struct forge_piece const *p = &forge_current()->pieces[i];
		if (p->asset == FORGE_ENTRANCE || p->asset == FORGE_EXIT) ends[p->asset != asset] |= 1u << p->value;
	}
	for (i = 0; i <= FORGE_MAX_VALUE; i++) if (ends[1] & ~ends[0] & (1u << i)) return i;
	for (i = 0; i <= FORGE_MAX_VALUE; i++) if (!((ends[0] | ends[1]) & (1u << i))) return i;
	return 0;
}

static void hold(int target, int copy)
{
	struct forge_asset const *asset;
	if ((target == NONE || copy) && forge_current()->count >= FORGE_LIMIT)
	{
		notice("Object budget full");
		return;
	}
	if (target == NONE)
	{
		asset = forge_asset_at(edit.asset);
		memset(&edit.piece, 0, sizeof(edit.piece));
		edit.piece.asset = asset->id;
		if (asset->category == FORGE_GOAL)
		{
			edit.piece.mode = forge_goal_mode(asset->id);
			if (asset->id == FORGE_ENTRANCE || asset->id == FORGE_EXIT) edit.piece.value = free_link(asset->id);
		}
		else if (asset->category != FORGE_SCENERY) edit.piece.mode = edit.filter;
		edit.order = forge_goal_count(forge_current(), asset->id);
		if (asset->id == FORGE_POWER_BLAST || asset->id == FORGE_POWER_RANGE) edit.piece.seconds = 120;
		edit.reach = MAX(2.f, 2.3f * asset->radius);
	}
	else
	{
		real_point3d pos;
		edit.piece = forge_current()->pieces[target];
		pos = forge_position(&edit.piece);
		edit.reach = distance3d(&edit.view.eye, &pos);
		edit.asset = (int)(forge_lookup(edit.piece.asset) - forge_asset_at(0));
		/* A copy follows the one it was made from. */
		edit.order = forge_goal_order(forge_current(), target) + !!copy;
	}
	edit.page = FLY;
	edit.holding = TRUE;
	edit.source = copy ? NONE : target;
	edit.target = NONE;
	edit.valid = FALSE;
}

static void slots(int page)
{
	int i;
	struct forge_layout saved;
	for (i = 0; i < FORGE_SLOT_COUNT; i++)
		edit.slots[i] = forge_load(&saved, forge_current()->base, i) ? saved.count :
			forge_slot_used(forge_current()->base, i) ? DAMAGED_SLOT : NONE;
	edit.page = page;
	edit.row = edit.slot;
}

static void perform(int action)
{
	struct forge_layout draft;
	edit.page = FLY;
	switch (action)
	{
	case PLAY: play(); break;
	case GAME_TYPES:
		edit.page = MODES;
		edit.row = edit.filter;
		break;
	case SHARE:
		if (!forge_current()->count) { notice("Place an object first"); break; }
		edit.sharing = TRUE;
		slots(SAVE);
		break;
	case GRID: edit.grid = (edit.grid + 1) % 3; break;
	case UNDO: step(-1); break;
	case REDO: step(1); break;
	case SAVE_AS: edit.sharing = FALSE; slots(SAVE); break;
	case OPEN: slots(LOAD); break;
	case CLEAR:
		if (edit.confirm == CLEAR)
		{
			draft = *forge_current();
			draft.count = 0;
			if (apply(&draft)) notice("Layout cleared");
		}
		else edit.page = CONFIRM;
		break;
	case ACTION_COUNT + SAVE:
		if (!forge_save_slot(forge_current(), edit.slot)) notice("Save failed");
		else if (edit.sharing)
		{
			unsigned char bytes[FORGE_BYTES];
			int size = forge_encode(bytes, forge_current());
			if (size && game_directory_share_forge(bytes, size)) play();
			else notice("Saved locally. Public host required");
		}
		else notice("Layout saved");
		break;
	case ACTION_COUNT + LOAD:
		if (!forge_load(&draft, forge_current()->base, edit.slot)) notice("Cannot load this slot");
		else if (apply(&draft)) notice("Layout loaded");
		break;
	}
	edit.confirm = edit.page == CONFIRM ? action : NONE;
}

/* Private sessions never advertise a public download. Keep a single row
   mapping for the renderer, keyboard and gamepad. */
int forge_tool_action(int row)
{
	return edit.private_game && row >= SHARE ? row + 1 : row;
}

int forge_menu_rows(void)
{
	switch (edit.page)
	{
	case PALETTE: return forge_category_count(edit.category);
	case TOOLS: return ACTION_COUNT - edit.private_game;
	case CONFIRM: return 1;
	case PROPERTIES:
	{
		int rows = 0;
		while (forge_property_at(edit.piece.asset, rows) != NONE) rows++;
		return rows;
	}
	case MODES: return FORGE_LAST_MODE + 1;
	default: return FORGE_SLOT_COUNT;
	}
}

int forge_property_at(unsigned asset, int row)
{
	static signed char const rows[][3] = {
		{GAME_TYPE, RESPAWN, NONE}, {GAME_TYPE, NONE, NONE}, {SIZE, ORDER, NONE}, {ORDER, NONE, NONE},
		{LINK, GAME_TYPE, NONE}, {NONE, NONE, NONE}
	};
	struct forge_asset const *entry = forge_lookup(asset);
	int kind = forge_is_pickup(entry) ? 0 : entry->category == FORGE_SPAWN ? 1 : asset == FORGE_HILL ? 2 :
		asset == FORGE_GATE ? 3 : asset == FORGE_ENTRANCE || asset == FORGE_EXIT ? 4 : 5;
	return VALID_INDEX(row, 3) ? rows[kind][row] : NONE;
}

static int around(int value, int count)
{
	return (value + count) % count;
}

static void properties(unsigned pressed)
{
	int direction = !!(pressed & RIGHT) - !!(pressed & LEFT), seconds, places;
	struct forge_piece *p = &edit.piece;
	if (pressed & (BACK | ACCEPT | PLACE))
	{
		if (pressed & BACK)
		{
			edit.piece = edit.before_properties;
			edit.order = edit.order_before;
		}
		else if (edit.filter && p->mode && edit.filter != p->mode)
			edit.filter = p->mode;
		edit.page = FLY;
		return;
	}
	if (!direction) return;
	switch (forge_property_at(p->asset, edit.row))
	{
	case GAME_TYPE: p->mode = around(p->mode + direction, FORGE_LAST_MODE + 1); break;
	case LINK: p->value = around(p->value + direction, FORGE_MAX_VALUE + 1); break;
	case SIZE:
		p->value = around((p->value ? p->value : FORGE_DEFAULT_SIZE) - 1 + direction, FORGE_MAX_VALUE) + 1;
		if (p->value == FORGE_DEFAULT_SIZE) p->value = 0;
		break;
	case ORDER:
		places = forge_goal_count(forge_current(), p->asset) + (edit.source == NONE);
		edit.order = around(edit.order + direction, places);
		break;
	case RESPAWN:
		seconds = (p->seconds ? p->seconds : FORGE_DEFAULT_SECONDS) + direction * FORGE_TIMER_STEP;
		if (seconds < FORGE_TIMER_STEP) seconds = FORGE_MAX_SECONDS;
		if (seconds > FORGE_MAX_SECONDS) seconds = FORGE_TIMER_STEP;
		p->seconds = seconds == FORGE_DEFAULT_SECONDS ? 0 : seconds;
		break;
	}
}

static void menu(unsigned pressed)
{
	int rows = forge_menu_rows();
	int delta = !!(pressed & DOWN) - !!(pressed & UP);
	if (edit.page == PROPERTIES)
	{
		edit.row = (edit.row + delta + rows) % rows;
		properties(pressed);
		return;
	}
	if (edit.page == PALETTE && (pressed & (LEFT | RIGHT | UP | DOWN | LEFT_BUMPER | RIGHT_BUMPER |
		ACCEPT | PLACE | BACK))) forge_clear_preview();
	if (pressed & BACK)
	{
		if (edit.page == SAVE || edit.page == LOAD || edit.page == MODES)
		{
			edit.row = edit.page == MODES ? GAME_TYPES : edit.page == LOAD ? OPEN : edit.sharing ? SHARE : SAVE_AS;
			if (edit.private_game && edit.row > SHARE) edit.row--;
			edit.page = TOOLS;
		}
		else edit.page = FLY;
		edit.confirm = NONE;
		return;
	}
	if (edit.page == CONFIRM)
	{
		if (pressed & (ACCEPT | PLACE)) perform(edit.confirm);
		return;
	}
	edit.row = (edit.row + delta + rows) % rows;
	if (edit.page == PALETTE)
	{
		if (pressed & (LEFT | LEFT_BUMPER)) palette(-1);
		if (pressed & (RIGHT | RIGHT_BUMPER)) palette(1);
		if (pressed & (ACCEPT | PLACE))
		{
			edit.asset = forge_category_asset(edit.category, edit.row);
			hold(NONE, FALSE);
		}
	}
	else if (pressed & (ACCEPT | PLACE))
	{
		if (edit.page == MODES) { edit.filter = edit.row; edit.page = FLY; edit.target = NONE; }
		else if (edit.page == TOOLS) perform(forge_tool_action(edit.row));
		else
		{
			int action = ACTION_COUNT + edit.page;
			edit.slot = edit.row;
			if (edit.page == LOAD && edit.slots[edit.slot] == NONE) notice("Empty slot");
			else if (edit.page == LOAD && edit.slots[edit.slot] == DAMAGED_SLOT) notice("Cannot load damaged save");
			else if (edit.page == SAVE ? edit.slots[edit.slot] != NONE : forge_current()->count > 0)
			{
				edit.confirm = action;
				edit.page = CONFIRM;
			}
			else perform(action);
		}
	}
}

static int ray(real_point3d const *origin, real_vector3d const *direction, real length, struct collision_result *hit)
{
	real_vector3d vector;
	scale_vector3d(direction, length, &vector);
	return collision_test_vector(FLAG(_collision_test_front_facing_surfaces_bit) |
		FLAG(_collision_test_structure_bit) | FLAG(_collision_test_objects_bit) |
		FLAG(_collision_test_objects_scenery_bit), origin, &vector, forge_preview_object(), hit);
}

/* Markers have no collision. Pick the closest visible marker along the ray,
   never an existing map object, and stop the ray at solid scenery. */
static int aim(void)
{
	struct collision_result hit;
	int i, target = NONE;
	real range = 32.f;
	long object = NONE;
	if (ray(&edit.view.eye, &edit.view.forward, range, &hit))
	{
		object = hit.object_index;
		range *= hit.t;
	}
	for (i = 0; i < forge_current()->count; i++)
	{
		struct forge_piece const *p = &forge_current()->pieces[i];
		real_point3d pos = forge_position(p);
		real_vector3d v;
		real depth, tolerance;
		if (edit.filter && p->mode && edit.filter != p->mode) continue;
		if (object != NONE && object == forge_object(i))
		{
			if (target == NONE) target = i;
			continue;
		}
		vector_from_points3d(&edit.view.eye, &pos, &v);
		depth = dot_product3d(&v, &edit.view.forward);
		tolerance = 0.14f + depth * 0.02f;
		if (depth > 0.f && depth < range && dot_product3d(&v, &v) - depth * depth < tolerance * tolerance)
		{
			target = i;
			range = depth;
		}
	}
	return target;
}

static int coordinate(real value)
{
	int unit = edit.grid == 2 ? FORGE_UNITS / 2 : edit.grid ? FORGE_UNITS / 8 : 1;
	return (int)floor(value * FORGE_UNITS / unit + 0.5f) * unit;
}

static int solid(real_point3d const *point, real_vector3d const *way, real_vector3d *normal, real *t)
{
	struct collision_result hit;
	if (!collision_test_vector(FLAG(_collision_test_front_facing_surfaces_bit) |
		FLAG(_collision_test_structure_bit), point, way, NONE, &hit)) return FALSE;
	*normal = hit.plane.n;
	*t = hit.t;
	return TRUE;
}

static void place(int ground)
{
	struct collision_result hit;
	real_point3d pos;
	real_vector3d down = {0.f, 0.f, -1.f}, way, normal;
	real reach = edit.reach, t;
	/* What is held rests against a wall or the ground, never behind it. */
	scale_vector3d(&edit.view.forward, reach, &way);
	if (solid(&edit.view.eye, &way, &normal, &t)) reach = MAX(0.f, reach * t - 0.02f);
	point_from_line3d(&edit.view.eye, &edit.view.forward, reach, &pos);
	edit.piece.x = coordinate(pos.x);
	edit.piece.y = coordinate(pos.y);
	edit.piece.z = coordinate(pos.z);
	pos = forge_position(&edit.piece);
	if (ground && forge_point_valid(&pos) && ray(&pos, &down, 64.f, &hit))
	{
		edit.piece.z = (int)ceil(hit.point.z * FORGE_UNITS) + 2;
		pos = forge_position(&edit.piece);
	}
	edit.valid = forge_point_valid(&pos) && forge_preview(&edit.piece, edit.source);
	if (!edit.valid) forge_clear_preview();
}

static int stands(struct forge_piece const *p)
{
	int category = forge_lookup(p->asset)->category;
	return category == FORGE_SPAWN || category == FORGE_GOAL;
}

/* Turn the held piece in steps, as seen from the camera. */
static void rotate(int turn, int raise, int lean)
{
	edit.piece.yaw = (edit.piece.yaw + turn + FORGE_TURN) % FORGE_TURN;
	if (!stands(&edit.piece))
		forge_tip(edit.view.look.yaw, raise, lean, FORGE_TURN, &edit.piece.pitch, &edit.piece.roll);
}

static int whole_steps(real *amount)
{
	real step = 2.f * _pi / FORGE_TURN;
	int steps = (int)(*amount / step);
	*amount -= steps * step;
	return steps;
}

/* The sticks or the mouse turn the held piece while the trigger is down, one
   way at a time, and move it nearer or further. */
static void manipulate(real yaw, real pitch, real lean, real ahead, real dt)
{
	real most;
	lean *= 2.f * dt;
	most = MAX(fabs(yaw), MAX(fabs(pitch), fabs(lean)));
	if (fabs(yaw) == most) edit.turned += yaw;
	else if (fabs(pitch) == most) edit.raised += pitch;
	else edit.leaned += lean;
	rotate(whole_steps(&edit.turned), whole_steps(&edit.raised), whole_steps(&edit.leaned));
	edit.reach = MAX(0.5f, MIN(32.f, edit.reach * (1.f + 1.5f * ahead * dt)));
}

static void take_out(struct forge_layout *draft, int piece)
{
	int i;
	for (i = piece; i + 1 < draft->count; i++) draft->pieces[i] = draft->pieces[i + 1];
	draft->count--;
}

/* The held piece goes back where it was, or at the end. A team has one flag;
   checkpoints and hills go in their order, which is the layout's. */
static int put(struct forge_layout *draft)
{
	unsigned asset = edit.piece.asset;
	int i, at = edit.source;
	if (at != NONE) take_out(draft, at);
	if (asset == FORGE_RED_FLAG || asset == FORGE_BLUE_FLAG)
		for (i = draft->count - 1; i >= 0; i--) if (draft->pieces[i].asset == asset) take_out(draft, i);
	if (forge_property_at(asset, 0) == ORDER || forge_property_at(asset, 1) == ORDER)
	{
		int order = edit.order;
		at = NONE;
		for (i = 0; i < draft->count && at == NONE; i++)
			if (draft->pieces[i].asset == asset && !order--) at = i;
	}
	if (at == NONE || at > draft->count) at = draft->count;
	for (i = draft->count++; i > at; i--) draft->pieces[i] = draft->pieces[i - 1];
	draft->pieces[at] = edit.piece;
	return at;
}

static void holding(unsigned pressed, unsigned held)
{
	struct forge_layout draft;
	int placed;
	if (pressed & BACK) { release(); return; }
	if (pressed & PICK)
	{
		if (edit.source != NONE)
		{
			draft = *forge_current();
			take_out(&draft, edit.source);
			if (apply(&draft)) notice("Deleted");
		}
		release();
		return;
	}
	if (edit.rotating)
		rotate(!!(pressed & LEFT) - !!(pressed & RIGHT), !!(pressed & UP) - !!(pressed & DOWN),
			!!(pressed & RIGHT_BUMPER) - !!(pressed & LEFT_BUMPER));
	else
	{
		real distance = edit.reach + 0.5f * (!!(pressed & RIGHT) - !!(pressed & LEFT));
		edit.reach = MAX(0.5f, MIN(32.f, distance));
		if (pressed & DOWN)
		{
			if (forge_property_at(edit.piece.asset, 0) == NONE)
				edit.grid = (edit.grid + 1) % 3;
			else
			{
				edit.before_properties = edit.piece;
				edit.order_before = edit.order;
				edit.page = PROPERTIES;
				edit.row = 0;
				return;
			}
		}
	}
	/* Players start and objectives sit on the floor below. */
	place(stands(&edit.piece) || (!edit.rotating && (held & UP)));
	if (!(pressed & (PLACE | COPY))) return;
	if (!edit.valid) { notice("Move inside the map"); return; }
	draft = *forge_current();
	placed = put(&draft);
	if (apply(&draft))
	{
		int again = pressed & COPY;
		platform_log("Forge: placed %s (%d placements)", forge_lookup(edit.piece.asset)->label, draft.count);
		release();
		if (again) hold(placed, TRUE);
	}
}

/* The player's own stick layout, inverted look and sensitivity. */
static void read_sticks(short local, struct gamepad_state const *pad, real dt, real *ahead, real *left,
	real_euler_angles2d *turn)
{
	struct game_input_preferences preferences;
	point2d const *sticks = pad->sticks;
	real x[2], y[2];
	int layout; /* Default, Southpaw, Legacy, Legacy Southpaw */
	input_abstraction_get_local_player_preferences(local, &preferences);
	layout = preferences.joystick_controls;
	forge_stick(sticks[_gamepad_stick_left].x, sticks[_gamepad_stick_left].y, &x[0], &y[0]);
	forge_stick(sticks[_gamepad_stick_right].x, sticks[_gamepad_stick_right].y, &x[1], &y[1]);
	*ahead = y[layout == 1 || layout == 3];
	*left = -x[layout == 1 || layout == 2];
	player_control_look(local, -x[layout == 0 || layout == 3],
		(preferences.invert_look ? -1.f : 1.f) * y[layout == 0 || layout == 2], dt, turn);
}

static void fly(short local, struct gamepad_state const *pad, unsigned pressed, unsigned held, real dt,
	real yaw, real pitch)
{
	static struct forge_space const space = {forge_point_valid, solid};
	int keyboard = halo_linux_keyboard_jump(local), rise;
	real_euler_angles2d turn;
	real ahead, left;
	read_sticks(local, pad, dt, &ahead, &left, &turn);
	/* As in Halo's own Forge: bumpers rise and descend, a trigger goes faster,
	   or with something in hand turns it. A keyboard jumps and crouches. */
	if (!(held & ACCEPT)) edit.wait_for_rise_release = FALSE;
	rise = !!(held & RIGHT_BUMPER) - !!(held & (LEFT_BUMPER | CROUCH)) +
		(keyboard && (held & ACCEPT) && !edit.wait_for_rise_release);
	if (!(held & ROTATE)) edit.rotating = edit.boosting = FALSE;
	else if (pressed & ROTATE)
	{
		edit.rotating = edit.holding;
		edit.boosting = !edit.holding;
		edit.turned = edit.raised = edit.leaned = 0.f;
	}
	if (edit.rotating)
	{
		/* slower than a look around, to stop on the wanted step */
		manipulate(yaw + 0.5f * turn.yaw, pitch + 0.8f * turn.pitch, -left, ahead, dt);
		ahead = left = 0.f;
		rise = 0;
	}
	else forge_look(&edit.view, yaw + turn.yaw, pitch + turn.pitch);
	forge_fly(&edit.view, ahead, left, (real)MAX(-1, MIN(1, rise)),
		edit.boosting || (held & ZOOM) ? 18.f : 4.5f, dt, &space);
	if (!edit.holding) edit.target = aim();
	if ((pressed & ACCEPT) && !keyboard && (edit.holding || edit.target != NONE)) pressed |= PLACE;
	if (edit.holding) { holding(pressed, held); return; }
	if (pressed & PICK) palette(0);
	else if (pressed & (DOWN | BACK)) { edit.page = TOOLS; edit.row = PLAY; }
	else if (pressed & UP) play();
	else if (pressed & LEFT) step(-1);
	else if (pressed & RIGHT) step(1);
	else if (pressed & COPY) hold(edit.target, TRUE);
	else if ((pressed & PLACE) && edit.target != NONE) hold(edit.target, FALSE);
	else if (pressed & PLACE) palette(0);
}

int forge_camera(short local, float dt, struct observer_command *command)
{
	unsigned i, held = 0, pressed;
	real yaw = 0, pitch = 0;
	if (!edit.active) return FALSE;
	if (game_engine_showing_postgame()) { play(); return FALSE; }
	if (!edit.initialized)
	{
		struct observer_result const *view = observer_get_camera(local);
		real_point3d raised = view->position;
		raised.z += 0.85f;
		edit.view.eye = forge_point_valid(&raised) ? raised : view->position;
		euler_angles2d_from_vector3d(&edit.view.look, &view->forward);
		forge_look(&edit.view, 0.f, 0.f);
		edit.initialized = TRUE;
	}
	halo_linux_mouse_look(local, &yaw, &pitch);
	dt = MIN(0.08f, MAX(0.f, dt));
	if (!ui_widgets_inhibit_player_input(local) && input_has_gamepad(local))
	{
		struct gamepad_state const *pad = input_get_gamepad_state(local);
		for (i = 0; i < NUMBER_OF_GAMEPAD_BUTTONS; i++)
			if (pad->buttons[i]) held |= FLAG(i);
		if (edit.page != FLY)
		{
			point2d stick = pad->sticks[_gamepad_stick_left];
			if (stick.y > 18000) held |= UP;
			else if (stick.y < -18000) held |= DOWN;
			else if (stick.x > 18000) held |= RIGHT;
			else if (stick.x < -18000) held |= LEFT;
		}
		pressed = held & ~edit.held;
		if (edit.page != FLY || edit.holding)
		{
			unsigned arrows = held & (UP | DOWN | LEFT | RIGHT);
			if (!arrows || (pressed & arrows)) edit.repeat = 0.36f;
			else if ((edit.repeat -= dt) <= 0.f)
			{
				pressed |= arrows;
				edit.repeat = 0.11f;
			}
		}
		edit.held = held;
		edit.notice_seconds -= dt;
		if (edit.page == FLY) fly(local, pad, pressed, held, dt, yaw, pitch);
		else
		{
			memset(&edit.view.velocity, 0, sizeof(edit.view.velocity));
			menu(pressed);
			/* Accepting an object with A must not also move it upward. */
			if (edit.page == FLY) edit.wait_for_rise_release = TRUE;
		}
		if (edit.page == PALETTE) preview_selection();
	}
	else edit.held = ~0u;
	if (!edit.active) return FALSE;
	memset(command, 0, sizeof(*command));
	command->flags = FLAG(_observer_command_valid_bit) | FLAG(_observer_command_force_time_bit) |
		FLAG(_observer_command_ignore_obstructions_bit);
	command->focus_position = edit.view.eye;
	command->forward = edit.view.forward;
	command->up = edit.view.up;
	command->field_of_view = DEGREES_TO_RADIANS(70.f);
	return TRUE;
}
