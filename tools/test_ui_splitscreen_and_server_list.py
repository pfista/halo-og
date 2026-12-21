"""Regression tests for split-screen pause clipping and System Link list scrolling.

Compiles the real production routines from source/interface/ui_widget.c,
source/interface/ui_widget_game_data_input_functions.c,
source/rasterizer/rasterizer_text.c, and source/main/main.c under ASan+UBSan
with negative controls.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import enum_with, function, mutated, read, structure

ROOT = Path(__file__).resolve().parent.parent


def _extract_func(source, name):
    match = re.search(
        r"^(?:static\s+)?(?:__inline\s+)?[\w\s*]+?\b" + re.escape(name) + r"\(\s*[^;{]*\)\s*\{",
        source,
        re.M,
    )
    if not match:
        raise LookupError(f"function not found: {name}")
    end = source.index("{", match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[match.start():end]


def _extract_splitscreen_parts(fault=None):
    ui_source = read("source/interface/ui_widget.c")
    text_source = read("source/rasterizer/rasterizer_text.c")
    main_source = read("source/main/main.c")
    frame_inc = read("source/interface/native_pause_frame.inc")
    rasterizer_h = read("source/rasterizer/rasterizer.h")

    ui_enums = "\n".join(
        enum_with(ui_source, member)
        for member in (
            "_ui_widget_type_column_list,",
            "_widget_always_render_with_nifty_fx_bit =",
            "_list_items_generated_in_code,",
            "_text_box_flashing_text_bit =",
        )
    )
    frame_enums = "\n".join(
        enum_with(frame_inc, member)
        for member in (
            "_widget_native_pause_row_bit =",
            "_native_pause_wide,",
            "NATIVE_PAUSE_MAXIMUM_ROWS =",
        )
    )
    ui_structs = "\n".join(
        [
            structure(rasterizer_h, "dynamic_screen_vertex"),
            structure(rasterizer_h, "rasterizer_dynamic_screen_geometry_parameters"),
            structure(ui_source, "ui_widget_event_handler_reference"),
            structure(ui_source, "ui_widget_child_reference"),
            structure(ui_source, "ui_widget_conditional_reference"),
            structure(ui_source, "ui_widget_game_data_input_reference"),
            structure(ui_source, "ui_widget_search_and_replace_reference"),
            structure(ui_source, "ui_widget_definition"),
            structure(ui_source, "widget_animation_data"),
            structure(ui_source, "widget_instance"),
            structure(frame_inc, "native_pause_style"),
        ]
    )

    frame_funcs = [
        "native_pause_frame_slice",
        "native_pause_box_slice",
        "native_pause_value_inset",
    ]
    ui_funcs = [
        "compute_offset_coordinate",
        "draw_bitmap_region_in_rect",
        "draw_bitmap_in_rect",
        "native_pause_frame_render",
        "native_pause_row_render_text",
        "native_pause_box_render",
        "widget_instance_get_cumulative_alpha_modifier",
        "widget_instance_text_box_is_focused",
        "widget_instance_render_text_box",
        "widget_instance_render_spinner_list",
        "widget_instance_render_column_list",
        "widget_instance_render_recursive",
        "render_ui_widgets",
        "render_ui_widgets_fullscreen",
    ]
    main_funcs = [
        "compute_subframe_counts",
        "compute_window_bounds",
    ]
    text_funcs = [
        "rasterizer_draw_string",
        "rasterizer_draw_unicode_string",
    ]

    code = []
    for name in main_funcs:
        code.append(function(main_source, name))
    for name in frame_funcs:
        code.append(function(frame_inc, name))
    for name in text_funcs:
        body = _extract_func(text_source, name)
        if fault == "clamp-x0-zero":
            body = mutated(body, "FLOOR(clip->x0, min_x)", "FLOOR(clip->x0, 0)")
        code.append(body)
    for name in ui_funcs:
        body = function(ui_source, name)
        if fault == "unshifted-pane-clip" and name == "render_ui_widgets_fullscreen":
            body = mutated(
                body,
                """\t\t\t\tbounds.x0 = (short)(viewport.x0 - window_bounds->x0 - ui_offset);
\t\t\t\tbounds.x1 = (short)(viewport.x1 - window_bounds->x0 - ui_offset);
\t\t\t\tbounds.y0 = (short)(viewport.y0 - window_bounds->y0);
\t\t\t\tbounds.y1 = (short)(viewport.y1 - window_bounds->y0);""",
                """\t\t\t\tbounds.x0 = (short)(-split_menu_left_margin);
\t\t\t\tbounds.x1 = (short)(pane_width - split_menu_left_margin);
\t\t\t\tbounds.y0 = 0;
\t\t\t\tbounds.y1 = (short)(viewport.y1 - viewport.y0);""",
            )
        code.append(body)

    return ui_enums + "\n" + frame_enums, ui_structs, "\n\n".join(code)


SPLITSCREEN_HARNESS_C = r"""
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define HALO_PORT_MAXIMUM_NETWORK_PLAYERS 16

typedef unsigned char byte;
typedef unsigned short word;
typedef unsigned long pixel32;
typedef float real;
typedef int boolean;

#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define FLAG(b) (1u << (b))
#define TEST_FLAG(f, b) (((f) & FLAG(b)) != 0)
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define FLOOR(n, f) ((n) < (f) ? (f) : (n))
#define PIN(v, lo, hi) ((v) < (lo) ? (lo) : ((v) > (hi) ? (hi) : (v)))
#define SIGN(v) ((v) < 0 ? -1 : ((v) > 0 ? 1 : 0))
#define NUMBEROF(a) (sizeof(a) / sizeof((a)[0]))
#define csmemset memset
#define csmemcpy memcpy
#define ustrlen(s) ((unsigned long)wcslen(s))
#define SECONDS_PER_MILLISECOND 0.001f
#define MAXIMUM_NUMBER_OF_LOCAL_PLAYERS 4
#define NUMBER_OF_POINTS_PER_RECTANGLE 4
#define NUMBER_OF_VERTICES_PER_QUADRILATERAL 4
#define NUMBER_OF_TEXT_JUSTIFICATIONS 3
#define HALO_CUSTOM_MAP_TEXT (-2)
#define _text_justification_left 0
#define _text_justification_right 1
#define _text_justification_center 2
#define _error_silent 0
#define _interface_bitmap_iface_map3 0
#define _rasterizer_target_render_primary 0
#define _shader_framebuffer_blend_function_alpha_blend 0
#define _device_settings_chooser_preview 32100
#define _device_settings_option_help 32101
#define FONT_GROUP_TAG 0x666f6e74L
#define __inline inline

typedef struct { short y0, x0, y1, x1; } rectangle2d;
typedef struct { short x, y; } point2d;
typedef struct { real x, y; } real_point2d;
typedef struct { real i, j; } real_vector2d;
typedef struct { real red, green, blue; } real_rgb_color;
typedef union {
    struct { real alpha, red, green, blue; };
    struct { real alpha_unused; real_rgb_color rgb; };
} real_argb_color;

struct tag_reference { long group_tag; char *name; long name_length; long index; };
struct tag_block { long count; void *address; void *definition; };
struct tag_data { long size; long flags; long file_offset; void *address; long definition; };

struct bitmap_data {
    short width;
    short height;
    void *hardware_format;
};
struct bitmap_group_sequence { long unused; };
struct bitmap_group {
    struct tag_block sequences;
    struct tag_block bitmaps;
};
struct font_header;
struct font_character;
struct parse_string_state;
typedef void (*draw_character_proc)(
    struct parse_string_state *, struct font_header *, struct font_character *,
    unsigned long, short, short, short, short, short, short);

#include "enums.inc"
#include "structs.inc"

#define CHECK(cond, msg) do { if (!(cond)) { fprintf(stderr, "FAIL: %s\n", msg); exit(1); } } while (0)
#define match_assert(file, line, cond) CHECK(cond, #cond)
#define match_vassert(file, line, cond, msg) CHECK(cond, msg)

static struct native_pause_style const native_pause_styles[NUMBER_OF_NATIVE_PAUSE_STYLES] = {
    {FALSE, 284, 27, 3, 10, 3, 10, 6, 13, 8},
    {FALSE, 250, 27, 3, 10, 3, 10, 6, 13, 8},
    {TRUE, 250, 21, 2, 10, 0, 5, 2, 6, 5},
};

static long native_pause_frame_bitmaps[3] = { 1, 2, 3 };
static short split_menu_left_margin, split_menu_right_margin, split_menu_design_width;
static short local_player_index_for_draw_string_and_hack_in_icons;
static boolean ui_mouse_noting_targets;
static real_argb_color ui_plasma_effect_color;
static short magic_number;
static struct bitmap_data *hires_text_atlas;

static struct {
    struct widget_instance *active_widgets[MAXIMUM_NUMBER_OF_LOCAL_PLAYERS];
    long current_system_milliseconds;
    real fade_to_black;
    boolean debug_show_path;
} widget_globals;

static struct {
    struct {
        rectangle2d screen_bounds;
        rectangle2d frame_bounds;
    } reserved04;
} rasterizer_globals;
static boolean we_are_at_the_main_menu = FALSE;

static struct {
    struct {
        rectangle2d window_bounds;
        rectangle2d viewport_bounds;
    } camera;
} render;

static struct { boolean draw_dynamic_screen_geometry; } rasterizer_debug_options = { TRUE };
static struct { long rasterizer_target; } global_window_parameters = { _rasterizer_target_render_primary };
static struct { int unused; } pool_storage;
static void *widget_memory_pool = &pool_storage;

static long mock_screen_width = 640;
static long mock_ui_offset = 0;
static short mock_local_players = 1;

static long halo_screen_width(void) { return mock_screen_width; }
static long halo_screen_ui_offset_units(void) { return mock_ui_offset; }
static short local_player_count(void) { return mock_local_players; }
static short local_player_get_next(short current) {
    short next = (short)(current + 1);
    return next < mock_local_players ? next : NONE;
}

static void set_rectangle2d(rectangle2d *r, short x0, short y0, short x1, short y1) {
    r->x0 = x0; r->y0 = y0; r->x1 = x1; r->y1 = y1;
}
static void offset_rectangle2d(rectangle2d *r, short dx, short dy) {
    r->x0 += dx; r->x1 += dx; r->y0 += dy; r->y1 += dy;
}
static long fast_ftol(real v) { return (long)v; }
static unsigned long system_milliseconds(void) { return 0; }
static boolean bink_playback_ui_rendering_inhibited(void) { return FALSE; }
static boolean virtual_keyboard_active(void) { return FALSE; }
static void virtual_keyboard_render(void) {}
static void render_home_menu_version(void) {}
static void error(int level, const char *fmt, ...) { (void)level; (void)fmt; }
static void performance_pause_update(struct widget_instance *w) { (void)w; }
static void teammate_view_menu_update(struct widget_instance *w) { (void)w; }
static void performance_editor_input(struct widget_instance *w, word f) { (void)w; (void)f; }
static void game_settings_input(struct widget_instance *w, word f) { (void)w; (void)f; }
static void ui_widget_game_data_function_invoke(struct widget_instance *w, word f) { (void)w; (void)f; }
static void ui_mouse_note_target(struct widget_instance *w, struct ui_widget_definition const *d, point2d o) {
    (void)w; (void)d; (void)o;
}
static void fiesta_item_options_update_name(struct widget_instance const *w) { (void)w; }
static void ui_layout_check_rows(struct widget_instance const *w, struct ui_widget_definition const *d) {
    (void)w; (void)d;
}
static void ui_layout_check_text(struct widget_instance const *w, rectangle2d const *b, rectangle2d const *c, wchar_t const *t) {
    (void)w; (void)b; (void)c; (void)t;
}
static boolean performance_pause_is_spinner(struct widget_instance *w) { (void)w; return FALSE; }
static void *pool_resize_pointer(void *p, void *ptr, word sz, const char *f, unsigned long l) {
    (void)p; (void)f; (void)l; return realloc(ptr, (size_t)sz * sizeof(wchar_t));
}
static void *pool_new_pointer(void *p, word sz, const char *f, unsigned long l) {
    (void)p; (void)f; (void)l; return calloc(1, (size_t)sz * sizeof(wchar_t));
}
static void dispose_pointer(void *p, void *ptr) { (void)p; free(ptr); }
static wchar_t *unicode_string_list_get_string(long tag, short idx) { (void)tag; (void)idx; return L""; }
static wchar_t *ui_widget_search_and_replace_invoke(struct widget_instance *w, short f) { (void)w; (void)f; return L""; }
static wchar_t *ascii_to_wide(char const *src, wchar_t *dst, unsigned long sz) { (void)src; (void)sz; dst[0] = 0; return dst; }
static void search_and_replace(wchar_t *s, wchar_t *r, wchar_t **t) { (void)s; (void)r; (void)t; }
static boolean string_has_icons_to_draw(wchar_t *s) { (void)s; return FALSE; }
static void draw_string_and_hack_in_icons(rectangle2d *b, rectangle2d *c, point2d *cur, short h, wchar_t const *s, boolean ig) {
    (void)b; (void)c; (void)cur; (void)h; (void)s; (void)ig;
}
static real_argb_color get_ui_argb_white(void) { return (real_argb_color){1, 1, 1, 1}; }
static real_rgb_color get_ui_rgb_white(void) { return (real_rgb_color){1, 1, 1}; }
static pixel32 modulate_pixel32_by_real_alpha(pixel32 c, real a) { (void)a; return c; }
static void draw_string_set_draw_mode(long f, short s, short j, unsigned long fl, real_argb_color *c) {
    (void)f; (void)s; (void)j; (void)fl; (void)c;
}
static void draw_string_set_format(short s, short j, unsigned long fl) { (void)s; (void)j; (void)fl; }
static long tag_loaded(long g, char const *n) { (void)g; (void)n; return 0; }
static char const *tag_get_name(long t) { (void)t; return "tag"; }
static long interface_get_tag_index(long i) { (void)i; return 0; }
static void draw_quad(rectangle2d *bounds, pixel32 color) { (void)bounds; (void)color; }

static struct bitmap_data mock_bitmaps[16];
static struct bitmap_group mock_bitmap_group;
static struct bitmap_group_sequence mock_sequence;
static struct bitmap_data mock_font_atlas = { 128, 128, NULL };

static struct bitmap_data *bitmap_group_get_bitmap_from_sequence(long tag, short seq, short frame) {
    (void)seq; (void)frame;
    if (tag < 0 || tag >= 16) return NULL;
    return &mock_bitmaps[tag];
}
static struct bitmap_group *bitmap_group_get(long tag) {
    (void)tag;
    mock_bitmap_group.sequences.count = 1;
    mock_bitmap_group.sequences.address = &mock_sequence;
    mock_bitmap_group.bitmaps.count = 1;
    mock_bitmap_group.bitmaps.address = &mock_bitmaps[0];
    return &mock_bitmap_group;
}
#define TAG_BLOCK_GET_ELEMENT(block, idx, type) ((type *)(block)->address + (idx))

static struct bitmap_data *hardware_character_cache_get_bitmap(void) { return &mock_font_atlas; }
static boolean hires_text_prepare(rectangle2d const *b, rectangle2d const *c, point2d const *cur, short h, const void *s, boolean u) {
    (void)b; (void)c; (void)cur; (void)h; (void)s; (void)u;
    return FALSE;
}
static void rasterizer_draw_character(struct parse_string_state *st, struct font_header *f, struct font_character *ch,
    unsigned long col, short x0, short y0, short x, short y, short dx, short dy) {
    (void)st; (void)f; (void)ch; (void)col; (void)x0; (void)y0; (void)x; (void)y; (void)dx; (void)dy;
}
static void rasterizer_draw_character_with_dropshadow(struct parse_string_state *st, struct font_header *f, struct font_character *ch,
    unsigned long col, short x0, short y0, short x, short y, short dx, short dy) {
    (void)st; (void)f; (void)ch; (void)col; (void)x0; (void)y0; (void)x; (void)y; (void)dx; (void)dy;
}
static void rasterizer_draw_hires_character(struct parse_string_state *st, struct font_header *f, struct font_character *ch,
    unsigned long col, short x0, short y0, short x, short y, short dx, short dy) {
    (void)st; (void)f; (void)ch; (void)col; (void)x0; (void)y0; (void)x; (void)y; (void)dx; (void)dy;
}
static void rasterizer_draw_hires_character_with_dropshadow(struct parse_string_state *st, struct font_header *f, struct font_character *ch,
    unsigned long col, short x0, short y0, short x, short y, short dx, short dy) {
    (void)st; (void)f; (void)ch; (void)col; (void)x0; (void)y0; (void)x; (void)y; (void)dx; (void)dy;
}
static void rasterizer_text_begin(struct rasterizer_dynamic_screen_geometry_parameters *p) { (void)p; }
static void rasterizer_text_end(void) {}
static void text_hires_batch_end(void) {}

struct quad_record {
    struct bitmap_data *bitmap;
    real x0, y0, x1, y1;
};
struct text_record {
    boolean unicode;
    rectangle2d bounds;
    rectangle2d clip;
    char ascii[64];
    wchar_t wide[64];
};

static struct quad_record recorded_quads[256];
static long recorded_quad_count;
static struct text_record recorded_texts[64];
static long recorded_text_count;

static void reset_records(void) {
    recorded_quad_count = 0;
    recorded_text_count = 0;
}

static void rasterizer_psuedo_dynamic_screen_quad_draw(
    struct rasterizer_dynamic_screen_geometry_parameters *p,
    struct dynamic_screen_vertex *v)
{
    CHECK(recorded_quad_count < 256, "quad record overflow");
    recorded_quads[recorded_quad_count].bitmap = p->doing_plasma_effect ? p->map[2] : p->map[0];
    recorded_quads[recorded_quad_count].x0 = v[0].position.x;
    recorded_quads[recorded_quad_count].y0 = v[0].position.y;
    recorded_quads[recorded_quad_count].x1 = v[2].position.x;
    recorded_quads[recorded_quad_count].y1 = v[2].position.y;
    recorded_quad_count++;
}

static void draw_string(draw_character_proc proc, rectangle2d const *bounds, point2d *cursor,
    rectangle2d const *clip, short height_adjust, char const *string)
{
    (void)proc; (void)cursor; (void)height_adjust;
    CHECK(recorded_text_count < 64, "text record overflow");
    recorded_texts[recorded_text_count].unicode = FALSE;
    recorded_texts[recorded_text_count].bounds = *bounds;
    recorded_texts[recorded_text_count].clip = *clip;
    strncpy(recorded_texts[recorded_text_count].ascii, string, 63);
    recorded_texts[recorded_text_count].ascii[63] = 0;
    recorded_text_count++;
}

static void draw_unicode_string(draw_character_proc proc, rectangle2d const *bounds, point2d *cursor,
    rectangle2d const *clip, short height_adjust, wchar_t const *string)
{
    (void)proc; (void)cursor; (void)height_adjust;
    CHECK(recorded_text_count < 64, "text record overflow");
    recorded_texts[recorded_text_count].unicode = TRUE;
    recorded_texts[recorded_text_count].bounds = *bounds;
    recorded_texts[recorded_text_count].clip = *clip;
    wcsncpy(recorded_texts[recorded_text_count].wide, string, 63);
    recorded_texts[recorded_text_count].wide[63] = 0;
    recorded_text_count++;
}

static struct ui_widget_definition defs[16];
static struct ui_widget_definition *ui_widget_definition_get(long idx) {
    CHECK(idx >= 0 && idx < 16, "def index in bounds");
    return &defs[idx];
}

static void widget_instance_render_text_box(struct widget_instance *, struct ui_widget_definition *, rectangle2d *, point2d, boolean);
static void widget_instance_render_spinner_list(struct widget_instance *, struct ui_widget_definition *, rectangle2d *, point2d, boolean);
static void widget_instance_render_column_list(struct widget_instance *, struct ui_widget_definition *, rectangle2d *, point2d, boolean);
static void widget_instance_render_recursive(struct widget_instance *, rectangle2d *, point2d, boolean, boolean);

enum { _coop_lobby_update = 32045 };
static struct { struct ui_widget_definition emblem; rectangle2d emblem_source; } online_coop;
static void ui_online_coop_lobby_update(struct widget_instance *w) { (void)w; CHECK(0, "unexpected lobby"); }
#include "under_test.inc"

static void init_def(long idx, short type, short x0, short y0, short x1, short y1) {
    memset(&defs[idx], 0, sizeof(defs[idx]));
    defs[idx].type = type;
    defs[idx].bounds.x0 = x0;
    defs[idx].bounds.y0 = y0;
    defs[idx].bounds.x1 = x1;
    defs[idx].bounds.y1 = y1;
    defs[idx].background_bitmap.index = NONE;
    defs[idx].text_label_string_list.index = NONE;
    defs[idx].text_font.index = 0;
    defs[idx].text_color = (real_argb_color){1, 1, 1, 1};
    defs[idx].list_header_bitmap.index = NONE;
    defs[idx].list_footer_bitmap.index = NONE;
    defs[idx].extended_description_widget.index = NONE;
}

static void init_widget(struct widget_instance *w, long def_idx, short player, short hx, short vy, struct widget_instance *parent) {
    memset(w, 0, sizeof(*w));
    w->definition_tag_index = def_idx;
    w->type = defs[def_idx].type;
    w->local_player_index = player;
    w->horizontal_offset = hx;
    w->vertical_offset = vy;
    w->visible = TRUE;
    w->alpha_modifier = 1.0f;
    w->parent = parent;
    if (parent) {
        if (!parent->child) {
            parent->child = w;
        } else {
            struct widget_instance *tail = parent->child;
            while (tail->next) tail = tail->next;
            tail->next = w;
            w->previous = tail;
        }
    }
}

static void setup_screen(long width, short players) {
    mock_screen_width = width;
    mock_ui_offset = (width - 640) / 2;
    mock_local_players = players;
    rasterizer_globals.reserved04.screen_bounds = (rectangle2d){ 0, 0, 480, (short)width };
    rasterizer_globals.reserved04.frame_bounds = (rectangle2d){ 0, 0, 480, (short)width };
    render.camera.window_bounds = (rectangle2d){ 0, 0, 480, (short)width };
    render.camera.viewport_bounds = (rectangle2d){ 0, 0, 480, (short)width };
}

static void check_quad_unclipped(struct quad_record const *q, real x0, real y0, real x1, real y1, const char *label) {
    if (fabsf(q->x0 - x0) > 0.01f || fabsf(q->y0 - y0) > 0.01f ||
        fabsf(q->x1 - x1) > 0.01f || fabsf(q->y1 - y1) > 0.01f) {
        fprintf(stderr, "FAIL %s: got [%.1f,%.1f]-[%.1f,%.1f], expected [%.1f,%.1f]-[%.1f,%.1f]\n",
            label, q->x0, q->y0, q->x1, q->y1, x0, y0, x1, y1);
        exit(1);
    }
}

static void verify_pause_tree_in_pane(long screen_w, short players, short player_idx,
    short expected_pane_x0, short expected_pane_y0, short expected_pane_x1, short expected_pane_y1,
    short expected_origin_x, short expected_origin_y)
{
    short design_w = (players == 1) ? 640 : (players == 2 ? 640 : 320);
    short design_h = (players == 1) ? 480 : 240;
    short frame_x = (players == 4) ? 23 : 166;
    short frame_y = (players == 1) ? 100 : 10;
    short frame_w = (players == 4) ? 274 : 308;
    short frame_h = 200;
    short row_x = (short)(frame_x + 12);
    short row_w = (short)(frame_w - 24);
    struct widget_instance root, frame, text_row, spinner_row;
    rectangle2d window_bounds = { 0, 0, 480, (short)screen_w };

    setup_screen(screen_w, players);
    memset(widget_globals.active_widgets, 0, sizeof(widget_globals.active_widgets));
    widget_globals.fade_to_black = -1.0f;

    /* Root dim */
    init_def(0, _ui_widget_type_container, 0, 0, design_w, design_h);
    defs[0].background_bitmap.index = 4;
    /* Native pause frame */
    init_def(1, _ui_widget_type_container, 0, 0, frame_w, frame_h);
    defs[1].flags = FLAG(_widget_native_pause_frame_bit);
    /* Native pause setting text row ("Name\tValue") */
    init_def(2, _ui_widget_type_text_box, 0, 0, row_w, 27);
    defs[2].flags = FLAG(_widget_native_pause_row_bit);
    defs[2].background_bitmap.index = 5;
    defs[2].horizontal_offset = 10;
    defs[2].vertical_offset = 3;
    /* Spinner row with left arrow at negative x0 (-6..0) and right arrow past x1 */
    init_def(3, _ui_widget_type_spinner_list, 0, 0, 112, 21);
    defs[3].list_header_bitmap.index = 6;
    defs[3].list_header_bounds = (rectangle2d){ 2, -6, 18, 0 };
    defs[3].list_footer_bitmap.index = 7;
    defs[3].list_footer_bounds = (rectangle2d){ 2, 112, 18, 118 };

    init_widget(&root, 0, player_idx, 0, 0, NULL);
    init_widget(&frame, 1, player_idx, frame_x, frame_y, &root);
    init_widget(&text_row, 2, player_idx, row_x, (short)(frame_y + 30), &root);
    text_row.parameters.text_box.text = L"Master Volume\t80%";
    init_widget(&spinner_row, 3, player_idx, (short)(row_x + 20), (short)(frame_y + 70), &root);
    spinner_row.parameters.list.item_text = L"Xbox";
    root.focused_child = &text_row;

    widget_globals.active_widgets[player_idx] = &root;

    reset_records();
    if (players == 1)
        render_ui_widgets(0, &window_bounds);
    else
        render_ui_widgets_fullscreen(&window_bounds);

    /* Expect:
     *   1 dim quad (bitmap 4)
     * + 9 native pause frame slices (bitmaps 1, 2, 3)
     * + 9 native pause selection box slices (bitmap 5)
     * + 1 left arrow quad (bitmap 6) + 1 right arrow quad (bitmap 7)
     * = 21 quads total! */
    if (recorded_quad_count != 21) {
        fprintf(stderr, "FAIL %ldpx %dP player %d: got %ld quads (expected 21)\n",
            screen_w, players, player_idx, recorded_quad_count);
        exit(1);
    }

    /* Quad 0: pane/screen dim covers the exact pane or widened full screen */
    check_quad_unclipped(&recorded_quads[0],
        expected_pane_x0, expected_pane_y0, expected_pane_x1, expected_pane_y1, "pane dim");

    /* Quads 1..9: all 9 native pause frame slices unclipped */
    real min_fx = 1e9f, min_fy = 1e9f, max_fx = -1e9f, max_fy = -1e9f;
    for (long i = 1; i <= 9; i++) {
        CHECK(recorded_quads[i].x1 > recorded_quads[i].x0 && recorded_quads[i].y1 > recorded_quads[i].y0,
            "frame slice non-empty");
        if (recorded_quads[i].x0 < min_fx) min_fx = recorded_quads[i].x0;
        if (recorded_quads[i].y0 < min_fy) min_fy = recorded_quads[i].y0;
        if (recorded_quads[i].x1 > max_fx) max_fx = recorded_quads[i].x1;
        if (recorded_quads[i].y1 > max_fy) max_fy = recorded_quads[i].y1;
    }
    CHECK(fabsf(min_fx - (expected_origin_x + frame_x)) < 0.01f &&
          fabsf(min_fy - (expected_origin_y + frame_y)) < 0.01f &&
          fabsf(max_fx - (expected_origin_x + frame_x + frame_w)) < 0.01f &&
          fabsf(max_fy - (expected_origin_y + frame_y + frame_h)) < 0.01f,
          "frame covers full unclipped destination");

    /* Quads 19..20: spinner left arrow (negative x0 = -6) and right arrow (112..118) unclipped */
    real spin_x = (real)(expected_origin_x + row_x + 20);
    real spin_y = (real)(expected_origin_y + frame_y + 70);
    check_quad_unclipped(&recorded_quads[19], spin_x - 6.0f, spin_y + 2.0f, spin_x, spin_y + 18.0f, "spinner left arrow");
    check_quad_unclipped(&recorded_quads[20], spin_x + 112.0f, spin_y + 2.0f, spin_x + 118.0f, spin_y + 18.0f, "spinner right arrow");

    /* Expect 3 text draws: "Master Volume", "80%", and spinner "Xbox" */
    CHECK(recorded_text_count == 3, "expected 3 text draws");
    for (long i = 0; i < recorded_text_count; i++) {
        rectangle2d const *b = &recorded_texts[i].bounds;
        rectangle2d const *c = &recorded_texts[i].clip;
        /* Effective text draw intersection [MAX(b.x0,c.x0), MIN(b.x1,c.x1)] must equal full text bounds! */
        if (c->x0 > b->x0 || c->x1 < b->x1 || c->y0 > b->y0 || c->y1 < b->y1) {
            fprintf(stderr, "FAIL %ldpx %dP player %d text[%ld]: bounds=[%d,%d]-[%d,%d] clipped by clip=[%d,%d]-[%d,%d]\n",
                screen_w, players, player_idx, i,
                b->x0, b->y0, b->x1, b->y1, c->x0, c->y0, c->x1, c->y1);
            exit(1);
        }
    }
    CHECK(!wcscmp(recorded_texts[0].wide, L"Master Volume"), "row name text");
    CHECK(!wcscmp(recorded_texts[1].wide, L"80%"), "row value text");
    CHECK(!wcscmp(recorded_texts[2].wide, L"Xbox"), "spinner value text");

    /* Specifically verify negative x0 in 4P widescreen left panes is NOT clamped to 0! */
    if (screen_w > 640 && players == 4 && (player_idx == 0 || player_idx == 2)) {
        CHECK(recorded_texts[0].bounds.x0 < 0, "expected negative bounds.x0 in 4P widescreen left pane");
        CHECK(recorded_texts[0].clip.x0 == expected_pane_x0 && recorded_texts[0].clip.x0 < 0,
            "widescreen left pane text clip.x0 must stay negative (not clamped to 0)");
    }
}

int main(int argc, char **argv)
{
    CHECK(argc == 2, "expected case");
    mock_bitmaps[0] = (struct bitmap_data){ 16, 16, NULL };
    mock_bitmaps[1] = (struct bitmap_data){ 16, 256, NULL }; /* frame left */
    mock_bitmaps[2] = (struct bitmap_data){ 16, 256, NULL }; /* frame center */
    mock_bitmaps[3] = (struct bitmap_data){ 16, 256, NULL }; /* frame right */
    mock_bitmaps[4] = (struct bitmap_data){ 8, 8, NULL };    /* flat dim (width <= 16) */
    mock_bitmaps[5] = (struct bitmap_data){ 256, 32, NULL }; /* selection box */
    mock_bitmaps[6] = (struct bitmap_data){ 8, 16, NULL };   /* left arrow */
    mock_bitmaps[7] = (struct bitmap_data){ 8, 16, NULL };   /* right arrow */

    if (!strcmp(argv[1], "1p-4x3-and-16x9")) {
        verify_pause_tree_in_pane(640, 1, 0, 0, 0, 640, 480, 0, 0);
        verify_pause_tree_in_pane(854, 1, 0, -107, 0, 747, 480, 0, 0);
        return 0;
    }
    if (!strcmp(argv[1], "2p-4x3-and-16x9")) {
        /* 4:3 top and bottom */
        verify_pause_tree_in_pane(640, 2, 0, 0, 0, 640, 240, 0, 0);
        verify_pause_tree_in_pane(640, 2, 1, 0, 240, 640, 480, 0, 240);
        /* 16:9 top and bottom */
        verify_pause_tree_in_pane(854, 2, 0, -107, 0, 747, 240, 0, 0);
        verify_pause_tree_in_pane(854, 2, 1, -107, 240, 747, 480, 0, 240);
        return 0;
    }
    if (!strcmp(argv[1], "4p-4x3-and-16x9")) {
        /* 4:3 all 4 quadrants */
        verify_pause_tree_in_pane(640, 4, 0, 0, 0, 320, 240, 0, 0);
        verify_pause_tree_in_pane(640, 4, 1, 320, 0, 640, 240, 320, 0);
        verify_pause_tree_in_pane(640, 4, 2, 0, 240, 320, 480, 0, 240);
        verify_pause_tree_in_pane(640, 4, 3, 320, 240, 640, 480, 320, 240);
        /* 16:9 (854x480, ui_offset=107, pane_w=427, left_margin=53) all 4 quadrants */
        verify_pause_tree_in_pane(854, 4, 0, -107, 0, 320, 240, -54, 0);
        verify_pause_tree_in_pane(854, 4, 1, 320, 0, 747, 240, 373, 0);
        verify_pause_tree_in_pane(854, 4, 2, -107, 240, 320, 480, -54, 240);
        verify_pause_tree_in_pane(854, 4, 3, 320, 240, 747, 480, 373, 240);
        return 0;
    }
    if (!strcmp(argv[1], "pane-clipping-and-text-bounds")) {
        /* Verify pane boundary clips overhanging child widgets, and rasterizer_draw_string /
           rasterizer_draw_unicode_string clamp cleanly to [-ui_offset, W - ui_offset]. */
        rectangle2d b = { 10, -40, 30, 100 };
        rectangle2d c_wide = { 0, -200, 240, 900 };
        rectangle2d c_4x3 = { 0, -20, 240, 700 };

        /* 16:9 with ui_offset = 107: clamp [-200, 900] -> [-107, 747] */
        setup_screen(854, 4);
        reset_records();
        rasterizer_draw_string(&b, &c_wide, NULL, 0, "ASCII");
        rasterizer_draw_unicode_string(&b, &c_wide, NULL, 0, L"WIDE");
        CHECK(recorded_text_count == 2, "two text calls");
        CHECK(recorded_texts[0].clip.x0 == -107 && recorded_texts[0].clip.x1 == 747,
            "ASCII widescreen clip clamped to physical edges");
        CHECK(recorded_texts[1].clip.x0 == -107 && recorded_texts[1].clip.x1 == 747,
            "Unicode widescreen clip clamped to physical edges");

        /* NULL clip on 16:9 with ui_offset = 107 also spans [-107, 747] */
        reset_records();
        rasterizer_draw_string(&b, NULL, NULL, 0, "ASCII");
        rasterizer_draw_unicode_string(&b, NULL, NULL, 0, L"WIDE");
        CHECK(recorded_texts[0].clip.x0 == -107 && recorded_texts[0].clip.x1 == 747,
            "ASCII NULL clip spans physical widescreen edges");
        CHECK(recorded_texts[1].clip.x0 == -107 && recorded_texts[1].clip.x1 == 747,
            "Unicode NULL clip spans physical widescreen edges");

        /* Non-UI text (ui_offset = 0) at 16:9 still clamps x0 to 0 and x1 to 854 */
        mock_ui_offset = 0;
        reset_records();
        rasterizer_draw_string(&b, &c_wide, NULL, 0, "HUD");
        CHECK(recorded_texts[0].clip.x0 == 0 && recorded_texts[0].clip.x1 == 854,
            "non-UI 16:9 text clamps to [0, 854]");

        /* Standard 4:3 (ui_offset = 0) still clamps [-20, 700] -> [0, 640] */
        setup_screen(640, 1);
        reset_records();
        rasterizer_draw_unicode_string(&b, &c_4x3, NULL, 0, L"XBOX");
        CHECK(recorded_texts[0].clip.x0 == 0 && recorded_texts[0].clip.x1 == 640,
            "4:3 text clamps to [0, 640]");

        /* Child widget extending past top pane bottom (y=220..260) is clipped at y=240 */
        setup_screen(640, 2);
        memset(widget_globals.active_widgets, 0, sizeof(widget_globals.active_widgets));
        widget_globals.fade_to_black = -1.0f;
        init_def(0, _ui_widget_type_container, 0, 0, 640, 240);
        init_def(1, _ui_widget_type_container, 0, 0, 100, 40);
        defs[1].background_bitmap.index = 5;
        struct widget_instance root, overflow_child;
        init_widget(&root, 0, 0, 0, 0, NULL);
        init_widget(&overflow_child, 1, 0, 50, 220, &root);
        widget_globals.active_widgets[0] = &root;
        rectangle2d wb = { 0, 0, 480, 640 };
        reset_records();
        render_ui_widgets_fullscreen(&wb);
        CHECK(recorded_quad_count == 1, "overflow child drawn");
        check_quad_unclipped(&recorded_quads[0], 50.0f, 220.0f, 150.0f, 240.0f, "top pane clips overflow at y=240");

        /* Single centered non-split menu (e.g. 400x300 dialog with 1 local player in
           render_ui_widgets_fullscreen) stays unclipped across full canvas */
        setup_screen(854, 1);
        memset(widget_globals.active_widgets, 0, sizeof(widget_globals.active_widgets));
        init_def(0, _ui_widget_type_container, 0, 0, 400, 300);
        init_def(1, _ui_widget_type_text_box, 0, 0, 360, 27);
        struct widget_instance centered_root, centered_text;
        init_widget(&centered_root, 0, 0, 0, 0, NULL);
        init_widget(&centered_text, 1, 0, 20, 260, &centered_root);
        centered_text.parameters.text_box.text = L"Centered Menu Row";
        widget_globals.active_widgets[0] = &centered_root;
        rectangle2d wb_wide = { 0, 0, 480, 854 };
        reset_records();
        render_ui_widgets_fullscreen(&wb_wide);
        CHECK(recorded_text_count == 1, "centered text drawn");
        /* offset = (120, 90), text bounds = [140, 500] x [350, 377], clip = [-107, 747] x [0, 480] */
        CHECK(recorded_texts[0].bounds.x0 == 140 && recorded_texts[0].bounds.x1 == 500 &&
              recorded_texts[0].bounds.y0 == 350 && recorded_texts[0].bounds.y1 == 377,
              "centered menu text positioned");
        CHECK(recorded_texts[0].clip.x0 <= 140 && recorded_texts[0].clip.x1 >= 500 &&
              recorded_texts[0].clip.y0 <= 350 && recorded_texts[0].clip.y1 >= 377,
              "centered menu text unclipped");
        return 0;
    }

    fprintf(stderr, "unknown case: %s\n", argv[1]);
    return 2;
}
"""


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler not available")
class SplitScreenPauseClippingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc = shutil.which("clang") or shutil.which("cc")

    def _run_case(self, case, fault=None):
        enums, structs, code = _extract_splitscreen_parts(fault=fault)
        with tempfile.TemporaryDirectory(prefix="halo-splitscreen-clip-") as tmp:
            td = Path(tmp)
            (td / "enums.inc").write_text(enums, encoding="utf-8")
            (td / "structs.inc").write_text(structs, encoding="utf-8")
            (td / "under_test.inc").write_text(code, encoding="utf-8")
            src = td / "harness.c"
            exe = td / "harness"
            src.write_text(SPLITSCREEN_HARNESS_C, encoding="utf-8")
            comp = subprocess.run(
                [
                    self.cc,
                    "-std=c11",
                    "-O1",
                    "-g",
                    "-Wall",
                    "-Wextra",
                    "-Wno-unused-parameter",
                    "-Wno-unused-function",
                    "-Wno-unused-variable",
                    "-Wno-unused-but-set-variable",
                    "-fsanitize=address,undefined",
                    "-I",
                    str(td),
                    str(src),
                    "-lm",
                    "-o",
                    str(exe),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comp.returncode, 0, comp.stderr)
            return subprocess.run([str(exe), case], capture_output=True, text=True)

    def test_1p_4x3_and_16x9(self):
        res = self._run_case("1p-4x3-and-16x9")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_2p_top_and_bottom_4x3_and_16x9(self):
        res = self._run_case("2p-4x3-and-16x9")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_4p_all_quadrants_4x3_and_16x9(self):
        res = self._run_case("4p-4x3-and-16x9")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_pane_boundary_and_text_clip_clamping(self):
        res = self._run_case("pane-clipping-and-text-bounds")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_unshifted_pane_clip_negative_control(self):
        res = self._run_case("2p-4x3-and-16x9", fault="unshifted-pane-clip")
        self.assertNotEqual(res.returncode, 0, "negative control should fail with unshifted pane clip")

    def test_widescreen_left_pane_x0_clamp_negative_control(self):
        res = self._run_case("4p-4x3-and-16x9", fault="clamp-x0-zero")
        self.assertNotEqual(res.returncode, 0, "negative control should fail when clip->x0 is clamped to 0")


def _extract_server_list_parts(fault=None):
    ui_source = read("source/interface/ui_widget.c")
    data_source = read("source/interface/ui_widget_game_data_input_functions.c")
    event_source = read("source/interface/ui_widget_event_handler_functions.c")

    ui_enums = "\n".join(
        enum_with(ui_source, member)
        for member in (
            "_ui_widget_type_column_list,",
            "_widget_pass_unhandled_events_to_children_bit =",
            "_list_items_generated_in_code,",
            "_ui_audio_feedback_cursor,",
        )
    )
    ui_structs = "\n".join(
        [
            structure(ui_source, "ui_widget_event_handler_reference"),
            structure(ui_source, "ui_widget_child_reference"),
            structure(ui_source, "ui_widget_conditional_reference"),
            structure(ui_source, "ui_widget_game_data_input_reference"),
            structure(ui_source, "ui_widget_search_and_replace_reference"),
            structure(ui_source, "ui_widget_definition"),
            structure(ui_source, "widget_animation_data"),
            structure(ui_source, "widget_instance"),
        ]
    )
    ui_funcs = []
    for name in (
        "widget_instance_get_nth_child",
        "widget_instance_get_topmost_parent",
        "widget_instance_find_by_tag_index_recursive",
        "widget_instance_give_focus_directly",
        "widget_instance_give_focus_by_tag",
        "widget_event_function_list_widget_goto_next_item",
        "widget_event_function_list_widget_goto_previous_item",
        "ui_mouse_child_index",
        "ui_mouse_widget_is_item",
        "ui_mouse_widget_has_focus",
        "ui_mouse_give_focus",
        "widget_instance_render_column_list",
    ):
        body = function(ui_source, name)
        if fault == "no-scroll-nav" and name in (
            "widget_event_function_list_widget_goto_next_item",
            "widget_event_function_list_widget_goto_previous_item",
        ):
            body = mutated(
                body,
                "child = widget_instance_get_nth_child(widget, (int)child_index);",
                "child = widget_instance_get_nth_child(widget, (int)item_index);",
            )
        ui_funcs.append(body)

    data_enums = "\n".join(
        enum_with(data_source, member)
        for member in (
            "_ui_widget_type_column_list,",
            "MAXIMUM_NETWORK_ADVERTISED_GAMES = 9,",
            "_network_game_platform_xbox,",
            "_multiplayer_game_text_string_capture_the_flag = 3,",
            "_multiplayer_game_bitmap_ctf = 0,",
        )
    )
    u_start = data_source.index("union ui_widget_parameters\n{")
    u_end = data_source.index("};", u_start) + 2
    data_structs = "\n".join(
        [
            structure(data_source, "ui_widget_text_box_parameters"),
            structure(data_source, "ui_widget_list_parameters"),
            data_source[u_start:u_end],
            structure(data_source, "ui_widget_animation_data"),
            structure(data_source, "widget_instance"),
            structure(data_source, "network_advertised_game"),
        ]
    )

    dir_fn = function(data_source, "server_list_directory_games")
    update_fn = function(data_source, "server_list_menu_update")
    if fault == "no-scroll-rows":
        update_fn = mutated(
            update_fn,
            "item_index = widget->parameters.list.scroll_offset;",
            "item_index = 0;",
        )

    event_widget_struct = structure(event_source, "widget_instance")

    return (
        ui_enums,
        ui_structs,
        "\n\n".join(ui_funcs),
        data_enums,
        data_structs,
        function(data_source, "campaign_server_visible") + "\n\n" + dir_fn + "\n\n" + update_fn,
        event_widget_struct,
    )


SERVER_LIST_COMMON_H = r"""
#ifndef SERVER_LIST_COMMON_H
#define SERVER_LIST_COMMON_H

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define HALO_PORT_MAXIMUM_NETWORK_PLAYERS 16
#define HALO_PORT_MAXIMUM_NETWORK_MACHINES 16
#define HALO_DIRECTORY_MAX_GAMES 64

typedef unsigned char byte;
typedef unsigned short word;
typedef unsigned long pixel32;
typedef float real;
typedef int boolean;

#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define FLAG(b) (1u << (b))
#define TEST_FLAG(f, b) (((f) & FLAG(b)) != 0)
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define CEILING(n, c) ((n) > (c) ? (c) : (n))
#define NUMBEROF(a) (sizeof(a) / sizeof((a)[0]))
#define csmemset memset
#define csmemcpy memcpy
#define __inline inline
#define _error_silent 0
#define UNICODE_STRING_LIST_TAG 0x75737472L

#define CHECK(cond, msg) do { if (!(cond)) { fprintf(stderr, "FAIL: %s\n", msg); exit(1); } } while (0)
#define match_assert(file, line, cond) CHECK(cond, #cond)
#define match_vassert(file, line, cond, msg) CHECK(cond, msg)

typedef struct { short y0, x0, y1, x1; } rectangle2d;
typedef struct { short x, y; } point2d;
typedef struct { real alpha, red, green, blue; } real_argb_color;

struct tag_reference { long group_tag; char *name; long name_length; long index; };
struct tag_block { long count; void *address; void *definition; };
struct tag_data { long size; long flags; long file_offset; void *address; long definition; };

struct widget_instance;
struct event_record { int unused; };
struct network_game_client { int unused; };

enum {
    game_engine_ctf = 1,
    game_engine_slayer = 2,
    game_engine_oddball = 3,
    game_engine_king = 4,
    game_engine_race = 5,
};

struct mock_game_spec {
    wchar_t name[16];
    char map[0x80];
    short engine_type;
    word player_count;
    short score_limit;
    boolean open;
    boolean has_teams;
};

void mock_set_games(int lan_count, const struct mock_game_spec *lan_specs,
    int dir_count, const struct mock_game_spec *dir_specs);
extern boolean campaign_browser;
void run_server_list_menu_update(struct widget_instance *widget);
void verify_data_tu_layout(size_t off_selected, size_t off_list_items, size_t off_count,
    size_t off_scroll, size_t off_ext_desc, size_t off_item_text, size_t total_size);
void verify_event_tu_layout(size_t off_selected, size_t off_list_items, size_t off_count);
void *server_list_item_ptr(struct widget_instance *widget, short index);
void assert_server_matches(void *server_ptr, const wchar_t *expected_name,
    word expected_players, short expected_score);
void *ui_widget_realloc(void *pointer, word size, char const *file, unsigned long line);
struct widget_instance *widget_instance_get_nth_child(struct widget_instance *widget, int n);

#endif
"""


SERVER_LIST_DATA_TU_C = r"""
#include "common.h"
#include <stdarg.h>

#include "data_enums.inc"
#include "data_structs.inc"

struct ui_widget_definition {
    short type;
    short child_count;
};

static struct ui_widget_definition data_defs[32];
static struct network_game_client mock_client;
static struct network_advertised_game lan_games[MAXIMUM_NETWORK_ADVERTISED_GAMES];
static struct network_advertised_game dir_games[HALO_DIRECTORY_MAX_GAMES];
static long mock_dir_count;
static boolean mock_dir_browsing;

void data_tu_register_def(long tag, short type, short child_count) {
    CHECK(tag >= 0 && tag < 32, "tag bounds");
    data_defs[tag].type = type;
    data_defs[tag].child_count = child_count;
}

static struct ui_widget_definition *ui_widget_definition_get(long idx) {
    CHECK(idx >= 0 && idx < 32, "def idx");
    return &data_defs[idx];
}

void mock_set_games(int lan_count, const struct mock_game_spec *lan_specs,
    int dir_count, const struct mock_game_spec *dir_specs)
{
    memset(lan_games, 0, sizeof(lan_games));
    memset(dir_games, 0, sizeof(dir_games));
    CHECK(lan_count <= MAXIMUM_NETWORK_ADVERTISED_GAMES, "lan_count cap");
    CHECK(dir_count <= HALO_DIRECTORY_MAX_GAMES, "dir_count cap");
    for (int i = 0; i < lan_count; i++) {
        wcsncpy(lan_games[i].game_name, lan_specs[i].name, 15);
        strncpy(lan_games[i].map_name, lan_specs[i].map, sizeof(lan_games[i].map_name) - 1);
        lan_games[i].engine_type = lan_specs[i].engine_type;
        lan_games[i].player_count = lan_specs[i].player_count;
        lan_games[i].score_limit = lan_specs[i].score_limit;
        lan_games[i].platform = _network_game_platform_xbox;
        lan_games[i].open = lan_specs[i].open;
        lan_games[i].valid = TRUE;
        lan_games[i].has_teams = lan_specs[i].has_teams;
    }
    for (int i = 0; i < dir_count; i++) {
        wcsncpy(dir_games[i].game_name, dir_specs[i].name, 15);
        strncpy(dir_games[i].map_name, dir_specs[i].map, sizeof(dir_games[i].map_name) - 1);
        dir_games[i].engine_type = dir_specs[i].engine_type;
        dir_games[i].player_count = dir_specs[i].player_count;
        dir_games[i].score_limit = dir_specs[i].score_limit;
        dir_games[i].platform = _network_game_platform_xbox;
        dir_games[i].open = dir_specs[i].open;
        dir_games[i].valid = TRUE;
        dir_games[i].has_teams = dir_specs[i].has_teams;
    }
    mock_dir_count = dir_count;
}

static struct network_game_client *global_network_game_client_get(void) { return &mock_client; }
static struct network_advertised_game *network_game_client_get_available_games(struct network_game_client *c) {
    (void)c; return lan_games;
}
static boolean network_game_client_advertised_game_is_valid(struct network_advertised_game *g) {
    return g && g->valid;
}
static void game_directory_browse(boolean enabled) { mock_dir_browsing = enabled; }
static struct network_advertised_game *network_game_client_get_directory_games(struct network_game_client *c, long *count) {
    (void)c; *count = mock_dir_count; return dir_games;
}
static boolean network_game_client_directory_should_post_join(struct network_game_client *c) {
    (void)c; return FALSE;
}
static void event_manager_post_directory_join(short player) { (void)player; }
static unsigned long system_milliseconds(void) { return 2000; }
static long tag_loaded(long group, char const *name) { (void)group; (void)name; return 0; }
static wchar_t const *unicode_string_list_get_string(long tag, short idx) {
    (void)tag; (void)idx; return L"(Closed)";
}
static boolean native_map_is_custom(char const *map_name) { (void)map_name; return FALSE; }
static char const *native_map_basename(char const *map_name) { return map_name; }
static void custom_map_text(struct widget_instance *w, char const *name) { (void)w; (void)name; }
static void ustrncpy(wchar_t *dst, wchar_t const *src, unsigned long max_chars) {
    wcsncpy(dst, src, max_chars);
}
static int usnprintf(wchar_t *out, unsigned long count, wchar_t const *fmt, ...) {
    va_list args;
    int r;
    va_start(args, fmt);
    r = vswprintf(out, count, fmt, args);
    va_end(args);
    return r;
}

#define VALID_INDEX(i, n) ((i) >= 0 && (i) < (n))
boolean campaign_browser;
static boolean ui_online_coop_browsing(void) { return campaign_browser; }
static short network_coop_level(const char *name) { return !strcmp(name, "a30") ? 1 : NONE; }
static void campaign_details(struct widget_instance *w, short level, short difficulty, short players) {
    (void)w; (void)level; (void)difficulty; (void)players;
    CHECK(campaign_browser && level == 1 && difficulty == 2 && players == 1, "campaign details");
}
#include "data_under_test.inc"

void run_server_list_menu_update(struct widget_instance *widget) {
    server_list_menu_update(widget);
}

void verify_data_tu_layout(size_t off_selected, size_t off_list_items, size_t off_count,
    size_t off_scroll, size_t off_ext_desc, size_t off_item_text, size_t total_size)
{
    CHECK(offsetof(struct widget_instance, parameters.list.selected_list_item_index) == off_selected,
        "selected_index offset mismatch between ui_widget.c and ui_widget_game_data_input_functions.c");
    CHECK(offsetof(struct widget_instance, parameters.list.list_items) == off_list_items,
        "list_items offset mismatch");
    CHECK(offsetof(struct widget_instance, parameters.list.number_of_items) == off_count,
        "number_of_items offset mismatch");
    CHECK(offsetof(struct widget_instance, parameters.list.scroll_offset) == off_scroll,
        "scroll_offset offset mismatch");
    CHECK(offsetof(struct widget_instance, parameters.list.extended_description) == off_ext_desc,
        "extended_description offset mismatch");
    CHECK(offsetof(struct widget_instance, parameters.list.item_text) == off_item_text,
        "item_text offset mismatch");
    CHECK(sizeof(struct widget_instance) == total_size,
        "sizeof(struct widget_instance) mismatch");
}

void assert_server_matches(void *server_ptr, const wchar_t *expected_name,
    word expected_players, short expected_score)
{
    struct network_advertised_game *g = (struct network_advertised_game *)server_ptr;
    CHECK(g != NULL, "selected server pointer is NULL");
    CHECK(wcscmp(g->game_name, expected_name) == 0, "selected server game_name mismatch");
    CHECK(g->player_count == expected_players, "selected server player_count mismatch");
    CHECK(g->score_limit == expected_score, "selected server score_limit mismatch");
}
"""


SERVER_LIST_EVENT_TU_C = r"""
#include "common.h"

#include "event_widget_struct.inc"

void verify_event_tu_layout(size_t off_selected, size_t off_list_items, size_t off_count) {
    /* On 64-bit host, event_handler_functions.c's unknown padding fields represent the 32-bit
       Xbox layout; verify the critical list fields remain aligned relative to selected_index. */
    CHECK(offsetof(struct widget_instance, data3C.selected_index) <=
          offsetof(struct widget_instance, generated_list), "event TU selected_index precedes generated_list");
    CHECK(offsetof(struct widget_instance, generated_list) <
          offsetof(struct widget_instance, generated_count), "event TU generated_list precedes generated_count");
    if (sizeof(void *) == 4) {
        CHECK(offsetof(struct widget_instance, data3C.selected_index) == off_selected, "32-bit event selected_index");
        CHECK(offsetof(struct widget_instance, generated_list) == off_list_items, "32-bit event generated_list");
        CHECK(offsetof(struct widget_instance, generated_count) == off_count, "32-bit event generated_count");
    }
}
"""


SERVER_LIST_UI_TU_C = r"""
#include "common.h"

#include "ui_enums.inc"
#include "ui_structs.inc"

void data_tu_register_def(long tag, short type, short child_count);

static struct ui_widget_definition ui_defs[32];
static struct ui_widget_definition *ui_widget_definition_get(long idx) {
    CHECK(idx >= 0 && idx < 32, "ui def idx");
    return &ui_defs[idx];
}

static long error_count = 0;
static void error(int level, const char *fmt, ...) { (void)level; (void)fmt; error_count++; }
static void ui_play_audio_feedback_sound(short feedback) { (void)feedback; }
static boolean widget_instance_can_receive_events(struct widget_instance *w) { return !w->disabled; }
static boolean widget_instance_can_handle_events(struct widget_instance *w) { return !w->disabled; }
static void fiesta_item_options_update_name(struct widget_instance const *w) { (void)w; }
static real widget_instance_get_cumulative_alpha_modifier(struct widget_instance *w) {
    return w ? w->alpha_modifier : 1.0f;
}

static struct widget_instance *rendered_children[16];
static boolean rendered_plasma[16];
static long rendered_count;

static void widget_instance_render_recursive(
    struct widget_instance *widget, rectangle2d *clip_rect, point2d offset, boolean focus, boolean use_nifty_plasma_fx)
{
    (void)clip_rect; (void)offset; (void)focus;
    if (widget->parent && widget->parent->type == _ui_widget_type_column_list) {
        CHECK(rendered_count < 16, "rendered_count overflow");
        rendered_children[rendered_count] = widget;
        rendered_plasma[rendered_count] = use_nifty_plasma_fx;
        rendered_count++;
    }
}

void *ui_widget_realloc(void *pointer, word size, char const *file, unsigned long line) {
    (void)file; (void)line;
    /* Production passes UTF-16 byte count; host wchar_t is 4 bytes on macOS/Linux. */
    return realloc(pointer, (size_t)(size / 2 + 1) * sizeof(wchar_t));
}

#include "ui_under_test.inc"

void *server_list_item_ptr(struct widget_instance *widget, short index) {
    CHECK(widget->parameters.list.list_items != NULL, "list_items NULL");
    CHECK(index >= 0 && index < (short)widget->parameters.list.number_of_items, "index out of range");
    return ((void **)widget->parameters.list.list_items)[index];
}

static void register_def(long tag, short type, short child_count, unsigned long list_flags) {
    memset(&ui_defs[tag], 0, sizeof(ui_defs[tag]));
    ui_defs[tag].type = type;
    ui_defs[tag].child_widgets.count = child_count;
    ui_defs[tag].list_flags = list_flags;
    data_tu_register_def(tag, type, child_count);
}

static struct widget_instance *alloc_node(long tag, struct widget_instance *parent) {
    struct widget_instance *w = (struct widget_instance *)calloc(1, sizeof(*w));
    CHECK(w != NULL, "alloc_node");
    w->definition_tag_index = tag;
    w->type = ui_defs[tag].type;
    w->visible = TRUE;
    w->alpha_modifier = 1.0f;
    w->local_player_index = 0;
    w->parent = parent;
    if (parent) {
        if (!parent->child) {
            parent->child = w;
        } else {
            struct widget_instance *tail = parent->child;
            while (tail->next) tail = tail->next;
            tail->next = w;
            w->previous = tail;
        }
    }
    return w;
}

static void free_tree(struct widget_instance *w) {
    if (!w) return;
    struct widget_instance *c = w->child;
    while (c) {
        struct widget_instance *next = c->next;
        free_tree(c);
        c = next;
    }
    if (w->type == _ui_widget_type_text_box)
        free(w->parameters.text_box.text);
    if (w->type == _ui_widget_type_column_list && w->parameters.list.extended_description)
        free_tree(w->parameters.list.extended_description);
    free(w);
}

struct server_list_rig {
    struct widget_instance *screen;
    struct widget_instance *list;
    struct widget_instance *rows[9];
    struct widget_instance *players_text;
    struct widget_instance *score_text;
    struct widget_instance *message_text;
};

static struct server_list_rig build_rig(void) {
    struct server_list_rig rig;
    memset(&rig, 0, sizeof(rig));

    /* Tag IDs:
     * 0: root screen, 1: server column list (9 rows), 2..10: row 0..8 text boxes,
     * 11: extended description (5 children), 12: bitmap/container, 13: textbox */
    register_def(0, _ui_widget_type_container, 1, 0);
    register_def(1, _ui_widget_type_column_list, 9, FLAG(_list_items_generated_in_code));
    for (int i = 0; i < 9; i++)
        register_def(2 + i, _ui_widget_type_text_box, 0, 0);
    register_def(11, _ui_widget_type_container, 5, 0);
    register_def(12, _ui_widget_type_container, 0, 0);
    register_def(13, _ui_widget_type_text_box, 0, 0);

    rig.screen = alloc_node(0, NULL);
    rig.list = alloc_node(1, rig.screen);
    rig.screen->focused_child = rig.list;
    for (int i = 0; i < 9; i++)
        rig.rows[i] = alloc_node(2 + i, rig.list);
    rig.list->focused_child = rig.rows[0];

    struct widget_instance *ext = alloc_node(11, NULL);
    rig.list->parameters.list.extended_description = ext;
    alloc_node(12, ext); /* game_type_bitmap */
    alloc_node(12, ext); /* map_bitmap */
    struct widget_instance *desc = alloc_node(12, ext); /* description_container */
    rig.message_text = alloc_node(13, ext); /* message_text */
    alloc_node(13, ext); /* 5th child */

    alloc_node(13, desc); /* open_closed_text */
    alloc_node(13, desc); /* map_name_text */
    alloc_node(13, desc); /* ruleset_text */
    alloc_node(13, desc); /* teams_text */
    rig.players_text = alloc_node(13, desc); /* number_of_players_text */
    rig.score_text = alloc_node(13, desc); /* score_limit_text */
    alloc_node(13, desc); /* score_limit_type_text */
    return rig;
}

static void make_specs(struct mock_game_spec *specs, int count, int start_id) {
    for (int i = 0; i < count; i++) {
        int id = start_id + i;
        memset(&specs[i], 0, sizeof(specs[i]));
        swprintf(specs[i].name, 16, L"Game_%02d", id);
        strcpy(specs[i].map, "levels\\test\\bloodgulch\\bloodgulch");
        specs[i].engine_type = game_engine_slayer;
        specs[i].player_count = (word)(1 + (id % 16));
        specs[i].score_limit = (short)(10 + id);
        specs[i].open = TRUE;
        specs[i].has_teams = (id % 2) == 0;
    }
}

static void check_visible_state(struct server_list_rig *rig, int total_count,
    int expected_selected, int expected_scroll)
{
    int visible = total_count < 9 ? total_count : 9;
    struct ui_widget_definition *def = ui_widget_definition_get(rig->list->definition_tag_index);
    point2d zero = { 0, 0 };

    run_server_list_menu_update(rig->list);
    CHECK(rig->list->parameters.list.number_of_items == (word)total_count, "number_of_items mismatch");
    CHECK(rig->list->parameters.list.selected_index == (short)expected_selected, "selected_index mismatch");
    CHECK(rig->list->parameters.list.scroll_offset == (short)expected_scroll, "scroll_offset mismatch");

    rendered_count = 0;
    widget_instance_render_column_list(rig->list, def, NULL, zero, TRUE);
    CHECK(rendered_count == visible, "rendered row count mismatch");

    if (total_count == 0) {
        for (int r = 0; r < 9; r++)
            CHECK(!ui_mouse_widget_is_item(rig->rows[r]), "empty list row must not be clickable");
        return;
    }

    int expected_row = expected_selected - expected_scroll;
    CHECK(expected_row >= 0 && expected_row < visible, "expected_row out of visible bounds");
    CHECK(rig->list->focused_child == rig->rows[expected_row], "focused_child mismatch");

    for (int r = 0; r < visible; r++) {
        wchar_t expected_name[16];
        swprintf(expected_name, 16, L"Game_%02d", expected_scroll + r);
        CHECK(rig->rows[r]->parameters.text_box.text != NULL, "row text NULL");
        CHECK(wcscmp(rig->rows[r]->parameters.text_box.text, expected_name) == 0,
            "visible row label does not match displayed_servers[scroll_offset + r]");
        CHECK(rendered_children[r] == rig->rows[r], "rendered child order");
        CHECK(rendered_plasma[r] == (r == expected_row), "plasma focus highlight on wrong row");
        CHECK(ui_mouse_widget_is_item(rig->rows[r]), "visible row must be mouse-selectable");
    }
    for (int r = visible; r < 9; r++)
        CHECK(!ui_mouse_widget_is_item(rig->rows[r]), "unused row must not be mouse-selectable");

    /* Exact join target and extended description metadata match selected server */
    wchar_t sel_name[16], expected_players[8], expected_score[8];
    word pcount = (word)(1 + (expected_selected % 16));
    short slimit = (short)(10 + expected_selected);
    swprintf(sel_name, 16, L"Game_%02d", expected_selected);
    swprintf(expected_players, 8, L"%u", (unsigned)pcount);
    swprintf(expected_score, 8, L"%d", (int)slimit);
    assert_server_matches(server_list_item_ptr(rig->list, (short)expected_selected),
        sel_name, pcount, slimit);
    CHECK(rig->players_text->parameters.text_box.text &&
          wcscmp(rig->players_text->parameters.text_box.text, expected_players) == 0,
          "extended description player_count mismatch");
    CHECK(rig->score_text->parameters.text_box.text &&
          wcscmp(rig->score_text->parameters.text_box.text, expected_score) == 0,
          "extended description score_limit mismatch");
}

static boolean press_down(struct widget_instance *list) {
    struct event_record ev = { 0 };
    boolean deleted = FALSE;
    return widget_event_function_list_widget_goto_next_item(list, &ev, &deleted);
}

static boolean press_up(struct widget_instance *list) {
    struct event_record ev = { 0 };
    boolean deleted = FALSE;
    return widget_event_function_list_widget_goto_previous_item(list, &ev, &deleted);
}

static void load_count(int total) {
    struct mock_game_spec lan[9], dir[64];
    int lan_n = total < 9 ? total : 9;
    int dir_n = total > 9 ? total - 9 : 0;
    make_specs(lan, lan_n, 0);
    make_specs(dir, dir_n, lan_n);
    mock_set_games(lan_n, lan, dir_n, dir);
}

int main(int argc, char **argv)
{
    CHECK(argc == 2, "expected case");

    /* Verify exact ABI compatibility across all three TUs */
    verify_data_tu_layout(
        offsetof(struct widget_instance, parameters.list.selected_index),
        offsetof(struct widget_instance, parameters.list.list_items),
        offsetof(struct widget_instance, parameters.list.number_of_items),
        offsetof(struct widget_instance, parameters.list.scroll_offset),
        offsetof(struct widget_instance, parameters.list.extended_description),
        offsetof(struct widget_instance, parameters.list.item_text),
        sizeof(struct widget_instance));
    verify_event_tu_layout(
        offsetof(struct widget_instance, parameters.list.selected_index),
        offsetof(struct widget_instance, parameters.list.list_items),
        offsetof(struct widget_instance, parameters.list.number_of_items));

    struct server_list_rig rig = build_rig();

    if (!strcmp(argv[1], "campaign")) {
        struct mock_game_spec games[5];
        make_specs(games, 5, 0);
        for (int i = 1; i < 5; ++i) {
            games[i].engine_type = 0;
            games[i].has_teams = FALSE;
            strcpy(games[i].map, "a30");
            games[i].score_limit = 2;
            games[i].player_count = 1;
        }
        games[2].open = FALSE;
        games[3].player_count = 2;
        mock_set_games(3, games, 2, games + 3);
        check_visible_state(&rig, 1, 0, 0);
        campaign_browser = TRUE;
        run_server_list_menu_update(rig.list);
        CHECK(rig.list->parameters.list.number_of_items == 2, "only open campaign pairs");
        assert_server_matches(server_list_item_ptr(rig.list, 0), L"Game_01", 1, 2);
        assert_server_matches(server_list_item_ptr(rig.list, 1), L"Game_04", 1, 2);
        campaign_browser = FALSE;
        check_visible_state(&rig, 1, 0, 0);
        return 0;
    }

    if (!strcmp(argv[1], "zero-one-nine")) {
        /* 0 servers */
        load_count(0);
        check_visible_state(&rig, 0, -1, 0);
        CHECK(!press_down(rig.list), "Down on 0 servers returns FALSE");
        CHECK(!press_up(rig.list), "Up on 0 servers returns FALSE");
        check_visible_state(&rig, 0, -1, 0);

        /* 1 server */
        load_count(1);
        check_visible_state(&rig, 1, 0, 0);
        CHECK(press_down(rig.list), "Down on 1 server");
        check_visible_state(&rig, 1, 0, 0);
        CHECK(press_up(rig.list), "Up on 1 server");
        check_visible_state(&rig, 1, 0, 0);

        /* 9 servers: stock Xbox behavior (scroll_offset stays 0) */
        load_count(9);
        check_visible_state(&rig, 9, 0, 0);
        for (int i = 1; i < 9; i++) {
            CHECK(press_down(rig.list), "Down within 9");
            check_visible_state(&rig, 9, i, 0);
        }
        CHECK(press_down(rig.list), "Down wraps 8->0");
        check_visible_state(&rig, 9, 0, 0);
        CHECK(press_up(rig.list), "Up wraps 0->8");
        check_visible_state(&rig, 9, 8, 0);
        CHECK(error_count == 0, "no UI errors");
    }
    else if (!strcmp(argv[1], "ten-twentyfive-seventythree")) {
        const int counts[] = { 10, 25, 73 };
        for (int c = 0; c < 3; c++) {
            int n = counts[c];
            load_count(n);
            rig.list->parameters.list.selected_index = 0;
            rig.list->parameters.list.scroll_offset = 0;
            rig.list->focused_child = rig.rows[0];
            check_visible_state(&rig, n, 0, 0);

            /* Walk Down through every single server 0 -> n-1 -> 0 */
            int expected_scroll = 0;
            for (int i = 1; i < n; i++) {
                CHECK(press_down(rig.list), "Down step past 9");
                if (i >= expected_scroll + 9)
                    expected_scroll = i - 8;
                check_visible_state(&rig, n, i, expected_scroll);
            }
            /* Wrap Down: n-1 -> 0 */
            CHECK(press_down(rig.list), "Down wrap n-1 -> 0");
            check_visible_state(&rig, n, 0, 0);

            /* Wrap Up: 0 -> n-1 */
            CHECK(press_up(rig.list), "Up wrap 0 -> n-1");
            expected_scroll = n - 9;
            check_visible_state(&rig, n, n - 1, expected_scroll);

            /* Walk Up all the way back to 0: verify scroll window stays stable until row 0 */
            for (int i = n - 2; i >= 0; i--) {
                CHECK(press_up(rig.list), "Up step");
                if (i < expected_scroll)
                    expected_scroll = i;
                check_visible_state(&rig, n, i, expected_scroll);
            }
        }
        CHECK(error_count == 0, "no UI errors across 10/25/73 servers");
    }
    else if (!strcmp(argv[1], "shrink-and-mouse")) {
        /* Start with 25 servers, scroll to index 22 (scroll_offset = 16, row 6) */
        load_count(25);
        check_visible_state(&rig, 25, 0, 0);
        CHECK(press_up(rig.list), "wrap to 24");
        CHECK(press_up(rig.list), "to 23");
        CHECK(press_up(rig.list), "to 22");
        check_visible_state(&rig, 25, 22, 16);

        /* Mouse hover/click on visible row 2 selects displayed_servers[16 + 2 = 18] without scrolling! */
        ui_mouse_give_focus(rig.rows[2]);
        check_visible_state(&rig, 25, 18, 16);

        /* Shrink 25 -> 18 while selected=18, scroll_offset=16 -> selected clamps to 17, scroll_offset to 9, row 8 */
        load_count(18);
        check_visible_state(&rig, 18, 17, 9);

        /* Scroll up so selected=10, scroll_offset=9 (row 1); grow to 25 and push scroll_offset=10 (row 0) */
        load_count(25);
        rig.list->parameters.list.selected_index = 10;
        rig.list->parameters.list.scroll_offset = 10;
        check_visible_state(&rig, 25, 10, 10);

        /* Shrink 25 -> 15: selected stays 10, scroll_offset clamps 10 -> 6, focused_child moves to row 4! */
        load_count(15);
        check_visible_state(&rig, 15, 10, 6);

        /* Shrink 15 -> 5: selected clamps to 4, scroll_offset resets to 0, focused_child moves to row 4 */
        load_count(5);
        check_visible_state(&rig, 5, 4, 0);

        /* Shrink 5 -> 0: empty list */
        load_count(0);
        check_visible_state(&rig, 0, -1, 0);

        /* Regrow 0 -> 12: recovers cleanly at selected=0, scroll_offset=0 */
        load_count(12);
        check_visible_state(&rig, 12, 0, 0);
        CHECK(error_count == 0, "no UI errors during shrink/mouse");
    }
    else {
        fprintf(stderr, "unknown case: %s\n", argv[1]);
        free_tree(rig.screen);
        return 2;
    }

    free_tree(rig.screen);
    return 0;
}
"""


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler not available")
class SystemLinkServerListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc = shutil.which("clang") or shutil.which("cc")

    def _run_case(self, case, fault=None):
        (
            ui_enums,
            ui_structs,
            ui_code,
            data_enums,
            data_structs,
            data_code,
            event_struct,
        ) = _extract_server_list_parts(fault=fault)
        with tempfile.TemporaryDirectory(prefix="halo-server-list-") as tmp:
            td = Path(tmp)
            (td / "common.h").write_text(SERVER_LIST_COMMON_H, encoding="utf-8")
            (td / "ui_enums.inc").write_text(ui_enums, encoding="utf-8")
            (td / "ui_structs.inc").write_text(ui_structs, encoding="utf-8")
            (td / "ui_under_test.inc").write_text(ui_code, encoding="utf-8")
            (td / "data_enums.inc").write_text(data_enums, encoding="utf-8")
            (td / "data_structs.inc").write_text(data_structs, encoding="utf-8")
            (td / "data_under_test.inc").write_text(data_code, encoding="utf-8")
            (td / "event_widget_struct.inc").write_text(event_struct, encoding="utf-8")

            ui_tu = td / "ui_tu.c"
            data_tu = td / "data_tu.c"
            event_tu = td / "event_tu.c"
            exe = td / "server_list_test"
            ui_tu.write_text(SERVER_LIST_UI_TU_C, encoding="utf-8")
            data_tu.write_text(SERVER_LIST_DATA_TU_C, encoding="utf-8")
            event_tu.write_text(SERVER_LIST_EVENT_TU_C, encoding="utf-8")

            comp = subprocess.run(
                [
                    self.cc,
                    "-std=c11",
                    "-O1",
                    "-g",
                    "-Wall",
                    "-Wextra",
                    "-Wno-unused-parameter",
                    "-Wno-unused-function",
                    "-Wno-unused-variable",
                    "-fsanitize=address,undefined",
                    "-I",
                    str(td),
                    str(ui_tu),
                    str(data_tu),
                    str(event_tu),
                    "-o",
                    str(exe),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comp.returncode, 0, comp.stderr)
            return subprocess.run([str(exe), case], capture_output=True, text=True)

    def test_online_coop_filters_lan_and_directory_games(self):
        res = self._run_case("campaign")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_zero_one_and_nine_servers_stock_behavior(self):
        res = self._run_case("zero-one-nine")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_scroll_ten_twentyfive_and_seventythree_servers(self):
        res = self._run_case("ten-twentyfive-seventythree")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_shrink_while_scrolled_and_mouse_selection(self):
        res = self._run_case("shrink-and-mouse")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_scroll_navigation_negative_control(self):
        res = self._run_case("ten-twentyfive-seventythree", fault="no-scroll-nav")
        self.assertNotEqual(res.returncode, 0, "negative control should fail without scroll-window navigation")

    def test_scroll_row_population_negative_control(self):
        res = self._run_case("ten-twentyfive-seventythree", fault="no-scroll-rows")
        self.assertNotEqual(res.returncode, 0, "negative control should fail without scroll_offset row mapping")


if __name__ == "__main__":
    unittest.main()
