"""End-to-end tests for keyboard crouch-walking through the real Xbox stick pipeline.

Verifies keyboard_gamepad (xinput_sdl.c) -> fix_dead_zone (input_xbox.c) ->
input_abstraction_update square-projection -> player_control.c grounded crouch gate
on all 8 directions (4 cardinals, 4 diagonals), plus negative controls.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import constant, enum_with, function, inline, mutated, read


def compile_and_run(source):
    with tempfile.TemporaryDirectory(prefix="halo-keyboard-crouch-") as directory:
        c_path = Path(directory) / "fixture.c"
        exe = Path(directory) / "fixture"
        c_path.write_text(source, encoding="utf-8")
        built = subprocess.run(
            [
                "clang",
                "-O1",
                "-g",
                "-ffp-contract=off",
                "-fsanitize=address,undefined",
                "-fno-omit-frame-pointer",
                "-Wall",
                "-Wextra",
                "-Wno-unused-function",
                "-Wno-unused-parameter",
                "-Werror",
                str(c_path),
                "-o",
                str(exe),
                "-lm",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if built.returncode != 0:
            raise AssertionError(f"compile failed:\n{built.stdout}\n{built.stderr}")
        env = dict(os.environ)
        env.setdefault("ASAN_OPTIONS", "detect_leaks=0:abort_on_error=1")
        env.setdefault("UBSAN_OPTIONS", "halt_on_error=1:print_stacktrace=1")
        return subprocess.run([str(exe)], env=env, capture_output=True, text=True, timeout=30)


@unittest.skipUnless(shutil.which("clang"), "clang required")
class KeyboardCrouchTests(unittest.TestCase):
    def _fixture(self, xinput_text):
        kb_fn = function(xinput_text, "keyboard_gamepad")
        input_xbox = read("source/input/input_xbox.c")
        fix_dz = function(input_xbox, "fix_dead_zone")
        dead_range = constant(input_xbox, "GAMEPAD_STICK_DEAD_RANGE")

        abstraction = read("source/input/input_abstraction.c")
        norm_start = abstraction.index("left_angle = arctangent(")
        norm_end = abstraction.index("}", norm_start)
        norm_block = abstraction[norm_start:norm_end]

        player = read("source/game/player_control.c")
        gate_start = player.index("if (biped &&")
        brace = player.index("{", gate_start) + 1
        depth = 1
        while depth:
            depth += (player[brace] == "{") - (player[brace] == "}")
            brace += 1
        crouch_gate = player[gate_start:brace]

        mag2d = inline(read("source/math/real_math.h"), "magnitude_squared2d")
        biped_enum = enum_with(read("source/units/bipeds.h"), "_biped_airborne_bit")
        unit_enum = enum_with(read("source/units/units.h"), "_unit_control_crouch_modifier_bit")

        return f"""
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef unsigned char boolean;
typedef unsigned char byte;
typedef unsigned char BYTE;
typedef unsigned short WORD;
typedef int16_t SHORT;
typedef float real;
typedef struct {{ real i, j; }} real_vector2d;
typedef struct {{ real x, y; }} real_point2d;

#define TRUE 1
#define FALSE 0
#define SHORT_MAX 32767
#define SHORT_MIN (-32768)
#define GAMEPAD_STICK_DEAD_RANGE {dead_range}
#define SDL_SCANCODE_COUNT 512
#define SDL_SCANCODE_ESCAPE 41
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define PIN(v, lo, hi) ((v) < (lo) ? (lo) : ((v) > (hi) ? (hi) : (v)))
#define FLAG(b) (1u << (b))
#define TEST_FLAG(flags, bit) (((flags) & FLAG(bit)) != 0)
#define SET_FLAG(flags, bit, val) do {{ if (val) (flags) |= FLAG(bit); else (flags) &= ~FLAG(bit); }} while (0)
#define arctangent(y, x) atan2((double)(y), (double)(x))
#define sine(x) sin((double)(x))
#define cosine(x) cos((double)(x))

{biped_enum}
{unit_enum}

enum {{
    _binding_move_forward,
    _binding_move_back,
    _binding_move_left,
    _binding_move_right,
    _binding_dpad_up,
    _binding_dpad_down,
    _binding_dpad_left,
    _binding_dpad_right,
    _binding_start,
    _binding_select,
    _binding_crouch,
    _binding_zoom,
    _binding_a,
    _binding_b,
    _binding_x,
    _binding_y,
    _binding_white,
    _binding_black,
    _binding_left_trigger,
    _binding_right_trigger,
    _binding_console,
    _binding_release_mouse,
    _binding_count,
}};

enum {{ _button_crouch = 0 }};

#define XINPUT_GAMEPAD_DPAD_UP 0x0001
#define XINPUT_GAMEPAD_DPAD_DOWN 0x0002
#define XINPUT_GAMEPAD_DPAD_LEFT 0x0004
#define XINPUT_GAMEPAD_DPAD_RIGHT 0x0008
#define XINPUT_GAMEPAD_START 0x0010
#define XINPUT_GAMEPAD_BACK 0x0020
#define XINPUT_GAMEPAD_LEFT_THUMB 0x0040
#define XINPUT_GAMEPAD_RIGHT_THUMB 0x0080
#define XINPUT_GAMEPAD_A 0
#define XINPUT_GAMEPAD_B 1
#define XINPUT_GAMEPAD_X 2
#define XINPUT_GAMEPAD_Y 3
#define XINPUT_GAMEPAD_BLACK 4
#define XINPUT_GAMEPAD_WHITE 5
#define XINPUT_GAMEPAD_LEFT_TRIGGER 6
#define XINPUT_GAMEPAD_RIGHT_TRIGGER 7

typedef int SDL_Scancode;
typedef struct {{
    WORD wButtons;
    BYTE bAnalogButtons[8];
    SHORT sThumbLX, sThumbLY, sThumbRX, sThumbRY;
}} XINPUT_GAMEPAD;

struct platform_input_state {{
    unsigned char keys[SDL_SCANCODE_COUNT];
    unsigned char mouse_buttons[8];
    boolean mouse_released;
    boolean ui_pointer;
    boolean pause_pressed;
    boolean menu_back_pressed;
}};

static uint64_t wheel_press_until_ms = 0;
static uint64_t SDL_GetTicks(void) {{ return 1000; }}
static BYTE analog(int down) {{ return down ? 0xff : 0; }}
static int input_binding_matches_key(int binding, SDL_Scancode scancode) {{
    (void)binding; (void)scancode;
    return 0;
}}
static int input_binding_down(int binding, const unsigned char *k, const unsigned char *m, int wheel) {{
    (void)m; (void)wheel;
    return k && k[binding + 1] != 0;
}}

{kb_fn}
{fix_dz}
{mag2d}

struct gamepad_state {{
    struct {{ short x, y; }} sticks[2];
}};
enum {{ _gamepad_stick_left = 0 }};

struct biped_datum {{
    struct {{ unsigned long flags; }} biped;
}};
struct test_player_input {{
    real_vector2d throttle;
    unsigned long unit_control_flags;
}};

static boolean controls_enable_crouch = FALSE;
static real const gamepad_axis_normalization_scale = 1.f / SHORT_MAX;

static void evaluate_direction(int x, int y, boolean crouch, real_vector2d *out_throttle, boolean *out_crouched) {{
    struct platform_input_state pi;
    XINPUT_GAMEPAD pad;
    struct gamepad_state gs;
    struct gamepad_state const *gamepad = &gs;
    real left_angle;
    real_point2d left_stick = {{0.f, 0.f}};
    real scale;
    struct biped_datum biped_storage = {{ .biped = {{ 0 }} }};
    struct biped_datum *biped = &biped_storage;
    struct test_player_input input_storage = {{ {{0.f, 0.f}}, 0 }};
    struct test_player_input *input = &input_storage;
    byte effective_buttons[1] = {{ crouch ? 1 : 0 }};

    memset(&pi, 0, sizeof(pi));
    memset(&pad, 0, sizeof(pad));
    memset(&gs, 0, sizeof(gs));
    if (x > 0) pi.keys[_binding_move_right + 1] = 1;
    if (x < 0) pi.keys[_binding_move_left + 1] = 1;
    if (y > 0) pi.keys[_binding_move_forward + 1] = 1;
    if (y < 0) pi.keys[_binding_move_back + 1] = 1;
    if (crouch) pi.keys[_binding_crouch + 1] = 1;

    keyboard_gamepad(&pi, &pad);
    if (crouch) assert((pad.wButtons & XINPUT_GAMEPAD_LEFT_THUMB) != 0);

    gs.sticks[_gamepad_stick_left].x = fix_dead_zone(pad.sThumbLX, GAMEPAD_STICK_DEAD_RANGE);
    gs.sticks[_gamepad_stick_left].y = fix_dead_zone(pad.sThumbLY, GAMEPAD_STICK_DEAD_RANGE);

    {norm_block}

    input->throttle.i = left_stick.y;
    input->throttle.j = -left_stick.x;

    {crouch_gate}

    *out_throttle = input->throttle;
    *out_crouched = TEST_FLAG(input->unit_control_flags, _unit_control_crouch_modifier_bit);
}}

int main(void) {{
    const int dirs[8][2] = {{
        {{ 0, 1 }}, {{ 0, -1 }}, {{ 1, 0 }}, {{ -1, 0 }},
        {{ 1, 1 }}, {{ 1, -1 }}, {{ -1, 1 }}, {{ -1, -1 }},
    }};

    for (int i = 0; i < 8; i++) {{
        real_vector2d throttle;
        boolean crouched = FALSE;
        evaluate_direction(dirs[i][0], dirs[i][1], TRUE, &throttle, &crouched);
        float mag = sqrtf(magnitude_squared2d(&throttle));
        if (!crouched || mag < 0.96f || mag >= 0.98f) {{
            fprintf(stderr, "crouch dir (%d,%d) failed: crouched=%d mag=%.6f\\n",
                    dirs[i][0], dirs[i][1], crouched, mag);
            return 1;
        }}
    }}

    /* Standing cardinals still reach full 1.0 throttle and un-crouch. */
    for (int i = 0; i < 4; i++) {{
        real_vector2d throttle;
        boolean crouched = FALSE;
        evaluate_direction(dirs[i][0], dirs[i][1], FALSE, &throttle, &crouched);
        float mag = sqrtf(magnitude_squared2d(&throttle));
        assert(!crouched && fabsf(mag - 1.0f) < 1e-4f);
    }}
    return 0;
}}
"""

    def test_cardinals_diagonals_and_negative_controls(self):
        xinput = read("port/linux/src/xinput_sdl.c")
        ok = compile_and_run(self._fixture(xinput))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        # Negative control 1: original unscaled full deflection fails crouch walking.
        unscaled = mutated(xinput, "if (HELD(crouch))\n\t\t{", "if (0 && HELD(crouch))\n\t\t{")
        self.assertNotEqual(compile_and_run(self._fixture(unscaled)).returncode, 0)

        # Negative control 2: naive 0.97 scaling on diagonals without accounting for
        # input_abstraction's sqrt(2) projection fails diagonals.
        naive_diag = mutated(
            xinput,
            "float axis = (x && y) ? (0.97f * 0.5f) : 0.97f;",
            "float axis = (x && y) ? (0.97f * 0.70710678f) : 0.97f;",
        )
        self.assertNotEqual(compile_and_run(self._fixture(naive_diag)).returncode, 0)


if __name__ == "__main__":
    unittest.main()
