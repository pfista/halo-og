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

/* Only Forge placements are selectable. The camera can inspect the
   base's objective markers without moving them or changing a running game. */
static void objectives(int mode)
{
	struct tag_block const *flags = &global_scenario_get()->netgame_flags;
	struct scenario_netgame_flag const *markers = flags->address;
	int i, type = forge_objective_type(mode);
	if (type == NONE) return;
	for (i = 0; i < flags->count; i++)
	{
		struct scenario_netgame_flag const *f = markers + i;
		real_argb_color const *color = type == _netgame_flag_ctf_flag ? (f->team_index ? &blue : &red) : &white;
		real_point3d top = f->position;
		if (f->type != type) continue;
		top.z += 1.25f;
		rasterizer_debug_line(&f->position, &top, color);
		draw_marker(top, f->facing, color);
	}
}

static void panel(struct forge_editor const *e, int right, int mid)
{
	static char const *const categories[] = {"SCENERY", "PICKUPS", "SPAWNS", "WEAPON ROLES"};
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
		snprintf(text, sizeof(text), "%s", forge_lookup(e->piece.asset)->label);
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
			if (!i) snprintf(text, sizeof(text), "Game      < %s >", modes[e->piece.mode]);
			else snprintf(text, sizeof(text), "Respawn      < %d s >",
				e->piece.seconds ? e->piece.seconds : FORGE_DEFAULT_SECONDS);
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
			marker(p, forge_is_pickup(forge_lookup(p->asset)) ? &gold : p->asset == FORGE_RED_START ? &red : &blue);
		}
		if (focus)
		{
			marker(focus, e->holding && !e->valid ? &red : &gold);
			box(18, 51, 278, 28, 0xcd061c34);
			if (e->holding) snprintf(text, sizeof(text), "%s    %d deg", forge_lookup(focus->asset)->label, focus->yaw * 15);
			else snprintf(text, sizeof(text), "%s", forge_lookup(focus->asset)->label);
			label(29, 54, 262, e->holding && !e->valid ? &red : &gold, text);
		}
		box(x - 7, y - 1, 4, 2, 0xffa6e9ff);
		box(x + 3, y - 1, 4, 2, 0xffa6e9ff);
		box(x - 1, y - 7, 2, 4, 0xffa6e9ff);
		box(x - 1, y + 3, 2, 4, 0xffa6e9ff);
		if (e->rotating)
		{
			line1 = "Left / Right   Turn        Up / Down   Tilt        LB / RB   Roll";
			line2 = "Release LT / Right mouse to fly";
		}
		else if (e->holding)
		{
			line1 = "RT/Click  Place    Y/Tab  Stamp    LT/R-click  Rotate";
			line2 = forge_lookup(e->piece.asset)->category != FORGE_SCENERY ?
				"Down  Properties     Up  Ground     X  Delete     B  Cancel" :
				e->source == NONE ? "Left/Right  Reach    Up  Ground    Down  Grid    B  Cancel" :
				"X/E  Delete    B/Backspace  Cancel    Hold Up  Ground";
		}
		else
		{
			line1 = focus ? "RT / Click   Move       Y / Tab   Duplicate       X / E   Objects" :
				"X/E  Objects    A/Space  Rise    LS/Crouch  Descend";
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
