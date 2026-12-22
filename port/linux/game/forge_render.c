/* The native HUD font and the current viewport follow the player's display
   settings. Nothing here relies on a desktop window or a separate UI toolkit. */
#include "cseries.h"
#include "cutscene/cinematics.h"
#include "interface/hud_messaging.h"
#include "interface/ui_widget.h"
#include "math/real_math.h"
#include "rasterizer/rasterizer.h"
#include "rasterizer/rasterizer_text.h"
#include "render/render.h"
#include "scenario/scenario.h"
#include "scenario/scenario_definitions.h"
#include "text/draw_string.h"
#include "forge_editor.h"
#include "forge_goals.h"

static real_argb_color const white = {1.f, 0.95f, 1.f, 1.f};
static real_argb_color const blue = {1.f, 0.51f, 0.83f, 1.f};
static real_argb_color const gold = {1.f, 1.f, 0.85f, 0.4f};
static real_argb_color const red = {1.f, 1.f, 0.38f, 0.28f};
static char const *const grids[] = {"Free", "Fine", "Coarse"};
static char const *const modes[] = {"All types", "CTF", "Slayer", "Oddball", "King", "Race"};

static void box(int x, int y, int w, int h, pixel32 color)
{
	rectangle2d bounds;
	bounds.x0 = x; bounds.y0 = y;
	bounds.x1 = x + w; bounds.y1 = y + h;
	draw_quad(&bounds, color);
}

static void label(int x, int y, int w, real_argb_color const *color, char const *text)
{
	rectangle2d bounds, extent, cursor;
	long font = hud_get_font_index();
	real scale;
	if (font == NONE) return;
	bounds.x0 = x; bounds.y0 = y;
	bounds.x1 = x + 2048; bounds.y1 = y + 32;
	draw_string_set_draw_mode(font, NONE, 0, 0, color);
	draw_string_compute_bounds(&bounds, text, &extent, &cursor);
	scale = MIN(1.f, (real)w / MAX(1, cursor.x0 - x));
	rasterizer_draw_string_scaled(&bounds, NULL, text, MAX(scale, 0.5f), x, y);
}

static void draw_marker(real_point3d center, real angle, real_argb_color const *color)
{
	real_point3d a, b;
	a = b = center;
	a.z -= 0.12f; b.z += 0.28f;
	rasterizer_debug_line(&a, &b, color);
	a = b = center;
	a.y -= 0.13f; b.y += 0.13f;
	rasterizer_debug_line(&a, &b, color);
	a = b = center;
	a.x -= 0.13f; b.x += 0.13f;
	rasterizer_debug_line(&a, &b, color);
	b = center;
	b.x += 0.4f * cosine(angle); b.y += 0.4f * sine(angle);
	rasterizer_debug_line(&center, &b, color);
}

static void marker(struct forge_piece const *piece, real_argb_color const *color)
{
	draw_marker(forge_position(piece), piece->yaw * DEGREES_TO_RADIANS(360.f / FORGE_TURN), color);
}

static void line(real_point3d const *a, real_point3d const *b, real rise, real_argb_color const *color)
{
	real_point3d from = *a, to = *b;
	from.z += rise;
	to.z += rise;
	rasterizer_debug_line(&from, &to, color);
}

static real_point3d marker_point(struct forge_marker const *m)
{
	real_point3d point;
	point.x = m->x;
	point.y = m->y;
	point.z = m->z;
	return point;
}

/* Everything the match would be played on, the map's own and the layout's.
   Only the layout's can be picked up. A track runs from gate to gate, a hill
   and a teleporter show how they join up. */
static void objectives(int mode)
{
	int count, i, k;
	struct forge_marker const *markers = forge_markers(mode, &count);
	int type = mode == PLAY_CTF ? MARKER_FLAG : mode == PLAY_ODDBALL ? MARKER_BALL :
		mode == PLAY_KING ? MARKER_HILL : mode == PLAY_RACE ? MARKER_GATE : NONE;
	for (i = 0; i < count; i++)
	{
		struct forge_marker const *m = markers + i, *next = NULL, *first = NULL;
		real_argb_color const *color = m->type == MARKER_FLAG ? (m->id ? &blue : &red) :
			m->type == MARKER_ENTRANCE || m->type == MARKER_EXIT ? &blue : &white;
		real_point3d base = marker_point(m), top = base;
		if (m->type != type && m->type != MARKER_ENTRANCE && m->type != MARKER_EXIT) continue;
		top.z += 1.25f;
		if (m->type == MARKER_HILL)
		{
			/* The rules stretch the hill around its points; those of one
			   hill are listed together. */
			top.z = base.z + 0.8f;
			rasterizer_debug_line(&base, &top, color);
			for (k = 0; k < count; k++)
				if (markers[k].type == type && markers[k].id == m->id)
				{
					if (!first) first = markers + k;
					if (k > i && !next) next = markers + k;
				}
			if (!next) next = first;
		}
		else
		{
			rasterizer_debug_line(&base, &top, color);
			if (m->type != MARKER_EXIT) draw_marker(top, m->facing, color);
			for (k = 0; k < count && !next; k++)
				if (m->type == MARKER_ENTRANCE && markers[k].type == MARKER_EXIT && markers[k].id == m->id)
					next = markers + k;
				else if (m->type == MARKER_GATE && markers[k].type == type && markers[k].id == m->id + 1)
					next = markers + k;
			for (k = 0; k < count && !next && m->type == MARKER_GATE; k++)
				if (markers[k].type == type && (!first || markers[k].id < first->id)) first = markers + k;
			if (!next) next = first;
		}
		if (next && next != m)
		{
			real_point3d end = marker_point(next);
			line(&base, &end, m->type == MARKER_HILL ? 0.8f : 0.6f, color);
		}
	}
}

/* A layout's own hill, at the size it will have. */
static void ring(struct forge_piece const *p, real_argb_color const *color)
{
	real_point3d centre = forge_position(p), a, b;
	real radius = forge_hill_radius(p->value);
	int i;
	for (i = 0; i < FORGE_HILL_CORNERS; i++)
	{
		real from = i * DEGREES_TO_RADIANS(360.f / FORGE_HILL_CORNERS);
		real to = (i + 1) * DEGREES_TO_RADIANS(360.f / FORGE_HILL_CORNERS);
		a = b = centre;
		a.x += radius * cosine(from); a.y += radius * sine(from);
		b.x += radius * cosine(to); b.y += radius * sine(to);
		line(&a, &b, 0.02f, color);
		line(&a, &b, 0.8f, color);
		b = a;
		b.z += 0.8f;
		rasterizer_debug_line(&a, &b, color);
	}
}

/* "Checkpoint 3" or "Teleporter In B": what tells one from another. */
static void describe(char *text, int size, struct forge_piece const *p, int order)
{
	char const *name = forge_lookup(p->asset)->label;
	if (p->asset == FORGE_ENTRANCE || p->asset == FORGE_EXIT) snprintf(text, size, "%s %c", name, 'A' + p->value);
	else if (forge_property_at(p->asset, 0) == ORDER || forge_property_at(p->asset, 1) == ORDER)
		snprintf(text, size, "%s %d", name, order + 1);
	else snprintf(text, size, "%s", name);
}

static void panel(struct forge_editor const *e, int right, int mid)
{
	static char const *const categories[] = {"SCENERY", "PICKUPS", "SPAWNS", "OBJECTIVES", "WEAPON ROLES"};
	static char const *const actions[] = {
		"Play layout", "Game types", "Save & share", "Grid", "Undo", "Redo", "Save layout", "Load layout", "Clear layout"
	};
	char text[96];
	int count = forge_menu_rows();
	int first = MAX(0, MIN(e->row - 3, count - 8));
	int rows = MIN(count, 8);
	int w = 284, h = 72 + 27 * rows, x = right - w - 18, y = mid - h / 2;
	int i, active = e->page == CONFIRM ? 0 : e->row - first;
	rectangle2d frame, selection;
	frame.x0 = x; frame.y0 = y; frame.x1 = x + w; frame.y1 = y + h;
	selection.x0 = x + 12; selection.x1 = x + w - 12;
	selection.y0 = y + 34 + active * 27; selection.y1 = selection.y0 + 27;
	ui_draw_pause_panel(&frame, &selection);
	if (e->page == PALETTE)
		snprintf(text, sizeof(text), "<  %s  >     %d / %d", categories[e->category], e->row + 1, count);
	else if (e->page == PROPERTIES)
		describe(text, sizeof(text), &e->piece, e->order);
	else if (e->page == MODES) snprintf(text, sizeof(text), "GAME TYPES");
	else snprintf(text, sizeof(text), "%s", e->page == TOOLS ? "FORGE TOOLS" :
		e->page == SAVE ? (e->sharing ? "SAVE & SHARE" : "SAVE LAYOUT") : e->page == LOAD ? "LOAD LAYOUT" : "CONFIRM");
	label(x + 21, y + 7, w - 36, &white, text);
	label(x + 21, y + h - 26, w - 36, &blue,
		e->page == PROPERTIES ? "A   Apply       B   Cancel" : "A   Select       B   Back");
	for (i = first; i < first + rows; i++)
	{
		int selected = i == e->row || e->page == CONFIRM;
		int top = y + 34 + (i - first) * 27;
		char const *problem = NULL;
		if (e->page == PROPERTIES)
		{
			int half = e->piece.value ? e->piece.value : FORGE_DEFAULT_SIZE;
			switch (forge_property_at(e->piece.asset, i))
			{
			case GAME_TYPE: snprintf(text, sizeof(text), "Game      < %s >", modes[e->piece.mode]); break;
			case RESPAWN:
				snprintf(text, sizeof(text), "Respawn      < %d s >",
					e->piece.seconds ? e->piece.seconds : FORGE_DEFAULT_SECONDS);
				break;
			case SIZE: snprintf(text, sizeof(text), "Size      < %d.%d >", half / 2, half % 2 * 5); break;
			case LINK: snprintf(text, sizeof(text), "Link      < %c >", 'A' + e->piece.value); break;
			case ORDER: snprintf(text, sizeof(text), "Number      < %d >", e->order + 1); break;
			}
		}
		else if (e->page == MODES)
		{
			if (i) problem = forge_mode_check(i);
			snprintf(text, sizeof(text), "%s      %s", modes[i], !i ? "" : problem ? problem : "Test in game");
		}
		else if (e->page == PALETTE)
			snprintf(text, sizeof(text), "%s", forge_asset_at(forge_category_asset(e->category, i))->label);
		else if (e->page == TOOLS)
		{
			int action = forge_tool_action(i);
			if (action == GRID) snprintf(text, sizeof(text), "Grid      < %s >", grids[e->grid]);
			else snprintf(text, sizeof(text), "%s", actions[action]);
		}
		else if (e->page == CONFIRM)
			snprintf(text, sizeof(text), "%s", e->confirm == CLEAR ? "Clear this layout?" :
				e->confirm == ACTION_COUNT + SAVE ? "Overwrite this slot?" : "Replace current layout?");
		else if (e->slots[i] == NONE) snprintf(text, sizeof(text), "Slot %d      Empty", i + 1);
		else if (e->slots[i] == DAMAGED_SLOT) snprintf(text, sizeof(text), "Slot %d      Damaged", i + 1);
		else snprintf(text, sizeof(text), "Slot %d      %d objects", i + 1, e->slots[i]);
		label(x + 22, top + 2, w - 42, selected ? &white : problem ? &gold : &blue, text);
	}
}

void forge_draw(void)
{
	struct forge_editor const *e = forge_editor_state();
	rectangle2d view = render.camera.viewport_bounds;
	int w = view.x1 - view.x0, h = view.y1 - view.y0;
	int i, x = w / 2, y = h / 2;
	char text[112];
	char const *line1, *line2;
	if (ui_widgets_active()) return;
	box(18, 18, 266, 31, 0xcd061c34);
	box(18, 18, 3, 31, 0xff72ccff);
	snprintf(text, sizeof(text), "FORGE   %d / %d   %s", forge_current()->count, FORGE_LIMIT,
		e->filter ? modes[e->filter] : grids[e->grid]);
	label(29, 22, 250, &white, text);
	if (e->page != FLY)
	{
		panel(e, w, y);
		line1 = e->page == PALETTE ? "Left / Right   Category        Up / Down   Object" :
			e->page == CONFIRM ? "This changes your current layout or save." : "Up / Down   Select";
		if ((e->page == TOOLS && forge_tool_action(e->row) == SHARE) || (e->page == SAVE && e->sharing))
			line1 = "Start play and share a public copy for this match.";
		if (e->page == MODES) line1 = "Filter placements and show the map's objectives.";
		if (e->page == PROPERTIES) line1 = "Left / Right   Change       Up / Down   Select";
		if (e->page == PALETTE && e->category == FORGE_GOAL) line1 = "The first of a kind replaces the map's own.";
		if (e->page == PALETTE && e->category == FORGE_ROLE) line1 = "Weapon roles follow the host's weapon settings.";
		line2 = e->page == PALETTE ? "Enter  Choose      Backspace  Fly      Down in flight  Tools" :
			e->page == PROPERTIES ? "Enter  Apply       Backspace  Cancel" :
			e->page == MODES ? "This changes the editor view only." :
			"Enter  Select       Backspace  Back";
	}
	else
	{
		struct forge_piece const *focus = e->holding ? &e->piece :
			!VALID_INDEX(e->target, forge_current()->count) ? NULL : &forge_current()->pieces[e->target];
		if (e->filter) objectives(e->filter);
		for (i = 0; i < forge_current()->count; i++)
		{
			struct forge_piece const *p = &forge_current()->pieces[i];
			if (e->filter && p->mode && e->filter != p->mode) continue;
			if (i == e->source || i == e->target || forge_lookup(p->asset)->category == FORGE_SCENERY) continue;
			marker(p, p->asset == FORGE_RED_START || p->asset == FORGE_RED_FLAG ? &red :
				p->asset == FORGE_BLUE_START || p->asset == FORGE_BLUE_FLAG ? &blue : &gold);
			if (p->asset == FORGE_HILL) ring(p, &gold);
		}
		if (focus)
		{
			char name[48];
			marker(focus, e->holding && !e->valid ? &red : &gold);
			if (focus->asset == FORGE_HILL) ring(focus, e->holding && !e->valid ? &red : &gold);
			box(18, 51, 278, 28, 0xcd061c34);
			describe(name, sizeof(name), focus, e->holding ? e->order : forge_goal_order(forge_current(), e->target));
			if (e->holding) snprintf(text, sizeof(text), "%s    %d deg", name, focus->yaw * 15);
			else snprintf(text, sizeof(text), "%s", name);
			label(29, 54, 262, e->holding && !e->valid ? &red : &gold, text);
		}
		box(x - 7, y - 1, 4, 2, 0xffa6e9ff);
		box(x + 3, y - 1, 4, 2, 0xffa6e9ff);
		box(x - 1, y - 7, 2, 4, 0xffa6e9ff);
		box(x - 1, y + 3, 2, 4, 0xffa6e9ff);
		if (e->rotating)
		{
			int category = forge_lookup(e->piece.asset)->category;
			line1 = category == FORGE_SPAWN || category == FORGE_GOAL ? "Look  Turn        Forward / Back  Reach" :
				"Look  Turn & tilt    Strafe  Roll    Forward / Back  Reach";
			line2 = "Release LT / Right mouse to fly";
		}
		else if (e->holding)
		{
			line1 = "A/Click  Place    Y/Tab  Stamp    Hold LT/R-click  Turn";
			line2 = forge_property_at(e->piece.asset, 0) != NONE ?
				"Down  Properties     Up  Ground     X  Delete     B  Cancel" :
				e->source == NONE ? "Left/Right  Reach    Up  Ground    Down  Grid    B  Cancel" :
				"X/E  Delete    B/Backspace  Cancel    Hold Up  Ground";
		}
		else
		{
			line1 = focus ? "A / Click   Grab       Y / Tab   Duplicate       X / E   Objects" :
				"X/E  Objects   RB/Space  Up   LB/Crouch  Down   LT/R-click  Fast";
			line2 = "Down  Tools & save    Up  Play    Left/Right  Undo/Redo";
		}
	}
	if (e->notice_seconds > 0)
	{
		box(18, h - 103, 340, 26, 0xcd061c34);
		label(28, h - 101, 325, &gold, e->notice);
	}
	box(18, h - 74, w - 36, 56, 0xd5071d37);
	box(18, h - 74, w - 36, 1, 0xff549fcd);
	label(30, h - 69, w - 60, &white, line1);
	label(30, h - 46, w - 60, &blue, line2);
}
