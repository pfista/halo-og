"""Menu widget teardown detaches a closing child and forgets deleted mouse targets.

Extracts the real widget deletion and mouse target lookup routines from
source/interface/ui_widget.c and exercises child-first screen replacement and
post-deletion mouse lookup with negative controls.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import enum_with, function, mutated, read, structure

ROOT = Path(__file__).resolve().parent.parent


def _extract_ui_widget_parts(fault=None):
    source = read("source/interface/ui_widget.c")
    enums = "\n".join(
        enum_with(source, member)
        for member in (
            "_ui_widget_type_column_list,",
            "_event_handler_open_widget_bit,",
            "_ui_mouse_target_item,",
        )
    )
    widget_struct = structure(source, "widget_instance")
    target_struct = structure(source, "ui_mouse_target")
    funcs = [
        "ui_mouse_forget_widget",
        "ui_mouse_target_at",
        "ui_widget_delete",
        "ui_widget_delete_children_recursive",
    ]
    code = []
    for name in funcs:
        body = function(source, name)
        if fault == "no-child-detach" and name == "ui_widget_delete_children_recursive":
            body = mutated(
                body,
                """if (child->delete_recursion_lock)
\t\t{
\t\t\twidget->child = next;
\t\t\tif (widget->focused_child == child)
\t\t\t\twidget->focused_child = NULL;
\t\t\tchild->parent = NULL;
\t\t\tchild->next = NULL;
\t\t}
\t\telse
\t\t\tui_widget_delete(child);""",
                "ui_widget_delete(child);",
            )
        elif fault == "no-mouse-forget" and name == "ui_widget_delete":
            body = mutated(body, "ui_mouse_forget_widget(widget);", "((void)0);")
        code.append(body)
    return enums, widget_struct, target_struct, "\n\n".join(code)


HARNESS_C = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned char byte;
typedef unsigned short word;
typedef float real;
typedef int boolean;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define FLAG(b) (1u << (b))
#define TEST_FLAG(f, b) (((f) & FLAG(b)) != 0)
#define MAXIMUM_NUMBER_OF_LOCAL_PLAYERS 4
#define WIDGET_DELETED_PLAYER_CONTROL_INHIBIT_FLAGS 0
#define _error_silent 0
#define _widget_event_deleted 4

typedef struct { short y0, x0, y1, x1; } rectangle2d;
struct tag_reference { long group_tag; char *name; long name_length; long index; };
struct tag_block { long count; void *address; void *definition; };
struct ui_widget_event_handler_reference {
    unsigned long flags;
    short event_type;
    short function;
    struct tag_reference widget_tag;
};
struct ui_widget_definition {
    char const *name;
    struct tag_block event_handlers;
};
struct stack_memory_pool { int unused; };
struct widget_animation_data { int unused; };

#include "enums.inc"
#include "widget_instance.inc"
#include "mouse_target.inc"

#define CHECK(cond, msg) do { if (!(cond)) { fprintf(stderr, "FAIL: %s\n", msg); exit(1); } } while (0)
#define match_assert(file, line, cond) CHECK(cond, #cond)
#define match_vassert(file, line, cond, msg) CHECK(cond, msg)

static struct {
    boolean initialized;
    long pause_game_time_count;
    boolean sound_paused;
    struct widget_instance *active_widgets[MAXIMUM_NUMBER_OF_LOCAL_PLAYERS];
} widget_globals;

static boolean we_are_at_the_main_menu = TRUE;
static struct stack_memory_pool pool_storage;
static struct stack_memory_pool *widget_memory_pool = &pool_storage;
static struct ui_mouse_target ui_mouse_targets[16];
static long ui_mouse_target_count = 0;

static void *pool_live[32];
static long pool_used = 0;
static struct widget_instance *closing_child = NULL;

static struct widget_instance *alloc_widget(long def_index, struct widget_instance *parent)
{
    struct widget_instance *w = (struct widget_instance *)calloc(1, sizeof(*w));
    CHECK(w != NULL && pool_used < 32, "alloc_widget");
    w->definition_tag_index = def_index;
    w->local_player_index = NONE;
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
    pool_live[pool_used++] = w;
    return w;
}

static boolean pool_holds(void *p)
{
    long i;
    for (i = 0; i < pool_used; i++)
        if (pool_live[i] == p) return TRUE;
    return FALSE;
}

static void dispose_pointer(struct stack_memory_pool *pool, void *p)
{
    long i;
    (void)pool;
    if (closing_child) {
        CHECK(closing_child->parent != p && closing_child->previous != p && closing_child->next != p,
            "closing child still points into freed parent/sibling");
        if (p == closing_child)
            closing_child = NULL;
    }
    for (i = 0; i < pool_used && pool_live[i] != p; i++) {}
    CHECK(i < pool_used, "double free or unknown pointer");
    pool_live[i] = pool_live[--pool_used];
}

static void error(int level, const char *fmt, ...) { (void)level; (void)fmt; }
static void player_control_inhibit_buttons(short p, unsigned long f, boolean s) { (void)p; (void)f; (void)s; }
static boolean game_time_get_paused(void) { return FALSE; }
static void game_time_set_paused(boolean p) { (void)p; }
static void main_menu_ensure_player_queues_exist(void) {}
static void game_time_dispose_from_old_map(void) {}
static void game_time_initialize_for_new_map(void) {}
static void game_time_start(void) {}
static void sound_pause(boolean p) { (void)p; }

static struct ui_widget_event_handler_reference child_handlers[1];
static struct ui_widget_definition defs[3];
static long deleted_runs[3];

static struct ui_widget_definition *ui_widget_definition_get(long idx) { return &defs[idx]; }

void ui_widget_delete(struct widget_instance *widget);
static void ui_widget_delete_children_recursive(struct widget_instance *widget);
static void ui_mouse_forget_widget(struct widget_instance *widget);

static boolean ui_widget_event_handler_function_invoke(
    struct widget_instance *widget, void *ev, short fn, boolean *deleted)
{
    (void)ev; (void)fn; (void)deleted;
    deleted_runs[widget->definition_tag_index]++;
    return TRUE;
}

static struct widget_instance *ui_widget_launch_widget(struct widget_instance *widget, long new_tag)
{
    struct widget_instance *root = widget;
    struct widget_instance *replacement;
    while (root->parent) root = root->parent;
    ui_widget_delete(root);
    replacement = alloc_widget(new_tag, NULL);
    widget_globals.active_widgets[0] = replacement;
    return replacement;
}

#include "under_test.inc"

int main(int argc, char **argv)
{
    CHECK(argc == 2, "expected case name");
    widget_globals.initialized = TRUE;

    defs[0].name = "plain";
    defs[1].name = "menu_item";
    child_handlers[0].flags = FLAG(_event_handler_run_function_bit) | FLAG(_event_handler_open_widget_bit);
    child_handlers[0].event_type = _widget_event_deleted;
    child_handlers[0].function = 1;
    child_handlers[0].widget_tag.index = 2;
    defs[1].event_handlers.count = 1;
    defs[1].event_handlers.address = child_handlers;
    defs[2].name = "replacement";

    if (!strcmp(argv[1], "child-replaces-parent")) {
        struct widget_instance *menu = alloc_widget(0, NULL);
        struct widget_instance *item;
        widget_globals.active_widgets[0] = menu;
        alloc_widget(0, menu);
        item = alloc_widget(1, menu);
        alloc_widget(0, menu);
        menu->focused_child = item;
        closing_child = item;

        ui_widget_delete(item);

        CHECK(widget_globals.active_widgets[0] != NULL &&
              widget_globals.active_widgets[0]->definition_tag_index == 2 &&
              pool_holds(widget_globals.active_widgets[0]),
              "replacement screen is not active");
        CHECK(!closing_child && pool_used == 1 && deleted_runs[1] == 1,
              "child or old tree did not finish closing cleanly");
        return 0;
    }

    if (!strcmp(argv[1], "hover-after-row-deletion")) {
        rectangle2d menu_bounds = { 0, 0, 60, 100 };
        rectangle2d row_bounds = { 0, 0, 20, 100 };
        struct widget_instance *menu = alloc_widget(0, NULL);
        struct widget_instance *row = alloc_widget(0, menu);
        widget_globals.active_widgets[0] = menu;

        ui_mouse_targets[0].widget = menu;
        ui_mouse_targets[0].bounds = menu_bounds;
        ui_mouse_targets[0].kind = _ui_mouse_target_item;
        ui_mouse_targets[1].widget = row;
        ui_mouse_targets[1].bounds = row_bounds;
        ui_mouse_targets[1].kind = _ui_mouse_target_item;
        ui_mouse_target_count = 2;

        CHECK(ui_mouse_target_at(5, 5) != NULL && ui_mouse_target_at(5, 5)->widget == row,
              "drawn row did not match before delete");
        ui_widget_delete(row);
        CHECK(!pool_holds(row), "row still held in pool");
        CHECK(ui_mouse_target_at(5, 5) == NULL,
              "deleted row target remained active or leaked through to widget behind it");
        CHECK(ui_mouse_targets[1].widget == NULL && ui_mouse_targets[1].kind == _ui_mouse_target_deleted,
              "deleted row reference survived");
        CHECK(ui_mouse_target_at(5, 40) != NULL && ui_mouse_target_at(5, 40)->widget == menu,
              "deleting row broke unaffected menu area");
        return 0;
    }

    fprintf(stderr, "unknown case: %s\n", argv[1]);
    return 2;
}
"""


class WidgetDeleteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc = shutil.which("clang") or shutil.which("cc")
        if not cls.cc:
            raise unittest.SkipTest("C compiler not available")

    def _run_case(self, case, fault=None):
        enums, widget_struct, target_struct, code = _extract_ui_widget_parts(fault=fault)
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "enums.inc").write_text(enums, encoding="utf-8")
            (td / "widget_instance.inc").write_text(widget_struct, encoding="utf-8")
            (td / "mouse_target.inc").write_text(target_struct, encoding="utf-8")
            (td / "under_test.inc").write_text(code, encoding="utf-8")
            src = td / "harness.c"
            exe = td / "harness"
            src.write_text(HARNESS_C, encoding="utf-8")
            comp = subprocess.run(
                [self.cc, "-std=c99", "-Wall", "-Wextra", "-fsanitize=address,undefined",
                 "-I", str(td), str(src), "-o", str(exe)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comp.returncode, 0, comp.stderr)
            return subprocess.run([str(exe), case], capture_output=True, text=True)

    def test_child_replaces_parent(self):
        res = self._run_case("child-replaces-parent")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_child_replaces_parent_negative_control(self):
        res = self._run_case("child-replaces-parent", fault="no-child-detach")
        self.assertNotEqual(res.returncode, 0, "negative control should fail without child detach")

    def test_hover_after_row_deletion(self):
        res = self._run_case("hover-after-row-deletion")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_hover_after_row_deletion_negative_control(self):
        res = self._run_case("hover-after-row-deletion", fault="no-mouse-forget")
        self.assertNotEqual(res.returncode, 0, "negative control should fail without ui_mouse_forget_widget")


if __name__ == "__main__":
    unittest.main()
