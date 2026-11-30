"""A window that gamescope never confirms as fullscreen still counts as fullscreen.

The functions come from production `sdl_platform.c`, desktop branch. SDL is a
stub with two window managers: one that confirms a fullscreen request by
setting SDL's flag, and gamescope (the Steam Deck's Game Mode), which makes
the window the size of the display and never sets it.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.test_performance_variants import block

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "port/linux/src/sdl_platform.c"
# what window creation records, lifted as the statement it is
CREATED = "platform_fullscreen_requested = platform_fullscreen_setting();"

PREFIX = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
typedef unsigned int SDL_DisplayID;
typedef unsigned long long SDL_WindowFlags;
typedef struct SDL_Window SDL_Window;
typedef struct { int w, h; float pixel_density; } SDL_DisplayMode;
#define SDL_WINDOW_FULLSCREEN 1ull

enum { CONFIRMS, GAMESCOPE, IGNORES };
static struct {
    int manager, refuses, no_mode, setting, requests;
    SDL_WindowFlags flags;
    int width, height, windowed_width, windowed_height;
    SDL_DisplayMode mode;
} sdl;
static SDL_Window *platform_window;
static BOOL platform_fullscreen_requested;

static int pixels(int points) { return (int)(points * sdl.mode.pixel_density + 0.5f); }
static void apply(bool fullscreen) {
    sdl.flags = sdl.manager == CONFIRMS && fullscreen ? SDL_WINDOW_FULLSCREEN : 0;
    if (sdl.manager == GAMESCOPE || (sdl.manager == CONFIRMS && fullscreen)) {
        sdl.width = pixels(sdl.mode.w); sdl.height = pixels(sdl.mode.h);
    } else {
        sdl.width = sdl.windowed_width; sdl.height = sdl.windowed_height;
    }
}
static bool SDL_SetWindowFullscreen(SDL_Window *window, bool fullscreen) {
    assert(window == platform_window);
    sdl.requests++;
    if (sdl.refuses) return false;
    apply(fullscreen);
    return true;
}
static SDL_WindowFlags SDL_GetWindowFlags(SDL_Window *window) { assert(window); return sdl.flags; }
static SDL_DisplayID SDL_GetDisplayForWindow(SDL_Window *window) { assert(window); return 7; }
static SDL_DisplayID SDL_GetPrimaryDisplay(void) { return 7; }
static const SDL_DisplayMode *SDL_GetDesktopDisplayMode(SDL_DisplayID display) {
    assert(display == 7);
    return sdl.no_mode ? NULL : &sdl.mode;
}
static bool SDL_GetWindowSizeInPixels(SDL_Window *window, int *width, int *height) {
    assert(window); *width = sdl.width; *height = sdl.height; return true;
}
static BOOL platform_sdl_initialize(void) { return TRUE; }
static BOOL config_boolean(const char *name) { return !strcmp(name, "display.fullscreen") && sdl.setting; }
'''

HARNESS = r'''
/* a window as the game opens it, under one window manager */
static void open_window(int manager, int setting, int display_width, int display_height, float density) {
    memset(&sdl, 0, sizeof(sdl));
    sdl.manager = manager; sdl.setting = setting;
    sdl.mode.w = display_width; sdl.mode.h = display_height; sdl.mode.pixel_density = density;
    sdl.windowed_width = 1280; sdl.windowed_height = 960;
    platform_window = (SDL_Window *)&sdl;
    apply(setting);
    /* CREATED */
}
static void expect_fullscreen(long display_width, long display_height) {
    long width = 0, height = 0;

    assert(halo_video_fullscreen_get() == 1);
    assert(platform_screen_mode(&width, &height) && width == display_width && height == display_height);
}
static void expect_window(void) {
    long width = 0, height = 0;

    assert(halo_video_fullscreen_get() == 0);
    assert(!platform_screen_mode(&width, &height));
}
int main(void) {
    /* A window manager that confirms: as before. */
    open_window(CONFIRMS, 1, 2560, 1440, 1.0f); expect_fullscreen(2560, 1440);
    assert(halo_video_fullscreen_set(0)); expect_window();
    assert(halo_video_fullscreen_set(1)); expect_fullscreen(2560, 1440);
    open_window(CONFIRMS, 0, 2560, 1440, 1.0f); expect_window();
    /* A window nobody asked to be fullscreen stays one, however large. */
    sdl.width = 2560; sdl.height = 1440; expect_window();
    sdl.width = 4000; sdl.height = 3000; expect_window();

    /* gamescope: the display's size, and no flag. */
    open_window(GAMESCOPE, 1, 1280, 800, 1.0f);
    assert(!(sdl.flags & SDL_WINDOW_FULLSCREEN));
    expect_fullscreen(1280, 800);
    /* (a display counted in points) */
    open_window(GAMESCOPE, 1, 640, 400, 2.0f); expect_fullscreen(1280, 800);
    /* The Fullscreen setting and F11 still switch, though gamescope keeps the window's size. */
    open_window(GAMESCOPE, 1, 1280, 800, 1.0f);
    assert(halo_video_fullscreen_set(0)); expect_window();
    assert(halo_video_fullscreen_set(1)); expect_fullscreen(1280, 800);
    /* Started as a window there, it is one until asked otherwise. */
    open_window(GAMESCOPE, 0, 1280, 800, 1.0f); expect_window();
    assert(halo_video_fullscreen_set(1)); expect_fullscreen(1280, 800);

    /* Asked for and neither confirmed nor filling the display: a window. */
    open_window(IGNORES, 1, 2560, 1440, 1.0f); expect_window();
    sdl.width = 2560; sdl.height = 1439; expect_window();
    sdl.width = 2559; sdl.height = 1440; expect_window();
    sdl.width = 2560; sdl.height = 1440; expect_fullscreen(2560, 1440);

    /* A request SDL refuses is reported and not counted. */
    open_window(GAMESCOPE, 0, 1280, 800, 1.0f);
    sdl.refuses = 1;
    assert(!halo_video_fullscreen_set(1) && sdl.requests == 1); expect_window();
    sdl.refuses = 0;
    assert(halo_video_fullscreen_set(1)); expect_fullscreen(1280, 800);
    sdl.refuses = 1;
    assert(!halo_video_fullscreen_set(0)); expect_fullscreen(1280, 800);

    /* No display to compare with: only SDL's flag counts. */
    open_window(GAMESCOPE, 1, 1280, 800, 1.0f); sdl.no_mode = 1; assert(halo_video_fullscreen_get() == 0);
    open_window(CONFIRMS, 1, 1280, 800, 1.0f); sdl.no_mode = 1; assert(halo_video_fullscreen_get() == 1);

    /* No window. */
    platform_window = NULL;
    assert(!halo_video_fullscreen_get() && !halo_video_fullscreen_set(1));
    return 0;
}
'''


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class GamescopeFullscreenTests(unittest.TestCase):
    def test_a_requested_window_that_covers_its_display_is_fullscreen(self):
        source = SOURCE.read_text()
        self.assertEqual(source.count(CREATED), 1)
        production = "\n".join(block(source, signature) for signature in (
            "static BOOL platform_window_set_fullscreen(",
            "static BOOL platform_window_fullscreen(",
            "int halo_video_fullscreen_get(",
            "int halo_video_fullscreen_set(",
            "static BOOL platform_fullscreen_setting(",
            "BOOL platform_screen_mode(",
        ))
        compiler = shutil.which("clang") or shutil.which("cc")
        with tempfile.TemporaryDirectory(prefix="halo-gamescope-") as folder:
            harness = Path(folder) / "harness.c"
            harness.write_text(PREFIX + production + HARNESS.replace("/* CREATED */", CREATED))
            executable = Path(folder) / "fullscreen"
            compiled = subprocess.run([compiler, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                                       "-Wno-unused-function", "-fsanitize=address,undefined",
                                       "-fno-sanitize-recover=undefined", str(harness), "-o", str(executable)],
                                      capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
