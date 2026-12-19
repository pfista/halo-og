"""Regression tests for scoped DW2 Battle Rifle and Excavator HUD fixes."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import function, mutated, read


def compile_and_run(source):
    with tempfile.TemporaryDirectory(prefix="halo-dw2-hud-") as directory:
        c_path = Path(directory) / "fixture.c"
        exe = Path(directory) / "fixture"
        c_path.write_text(source, encoding="utf-8")
        built = subprocess.run(
            [
                "clang",
                "-O1",
                "-g",
                "-fsanitize=address,undefined",
                "-fno-omit-frame-pointer",
                "-Wall",
                "-Wextra",
                "-Werror",
                str(c_path),
                "-o",
                str(exe),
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
class Dw2WeaponHudTests(unittest.TestCase):
    def _fixture(self, weapon_text, draw_text):
        header = read("source/interface/community_weapon_hud.h")
        fn_reticle = function(weapon_text, "community_dw2_reticle_placement")
        fn_ammo = function(weapon_text, "community_dw2_ammo_placement")
        fn_norm = function(draw_text, "community_dw2_normalize_ammo_meter_bitmap")
        return f"""
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

typedef unsigned char boolean;
typedef unsigned char byte;
typedef float real;
enum {{ FALSE = 0, TRUE = 1, NONE = -1 }};
enum {{ _crosshair_state_aim = 0, _crosshair_state_zoom = 1 }};

#define csstrcasecmp strcasecmp
#define csstrncmp strncmp

typedef struct {{ short x, y; }} point2d;
typedef struct {{ real i, j; }} real_vector2d;

struct hud_placement_definition {{
    point2d offset;
    real_vector2d scale;
    short multiplayer_scaling_flags;
    short pad;
    long unused0[5];
}};

struct bitmap_data {{
    short width, height, format, mipmap_count;
    long pixels_size;
    void *base_address;
}};

static const char *mock_tags[16];
static const char *tag_get_name(long index) {{
    if (index < 0 || index >= 16) return NULL;
    return mock_tags[index];
}}

{header}
{fn_reticle}
{fn_ammo}
{fn_norm}

int main(void) {{
    mock_tags[0] = "community\\\\weapon_pack\\\\weapons\\\\battle rifle\\\\battle rifle";
    mock_tags[1] = "community\\\\weapon_pack\\\\dw2\\\\ui\\\\standard\\\\hud\\\\bitmaps\\\\crosshairs\\\\crosshairs";
    mock_tags[2] = "community\\\\weapon_pack\\\\dw2\\\\ui\\\\standard\\\\hud\\\\bitmaps\\\\ammo_meters\\\\meters";
    mock_tags[3] = "community\\\\weapon_pack\\\\dw2\\\\ui\\\\standard\\\\hud\\\\weapon_interfaces\\\\excavator";
    mock_tags[4] = "weapons\\\\battle rifle\\\\battle rifle";
    mock_tags[5] = "dw2\\\\ui\\\\standard\\\\hud\\\\bitmaps\\\\crosshairs\\\\crosshairs";
    mock_tags[6] = "dw2\\\\ui\\\\standard\\\\hud\\\\bitmaps\\\\ammo_meters\\\\meters";
    mock_tags[7] = "weapons\\\\pistol\\\\pistol";
    mock_tags[8] = "ui\\\\hud\\\\bitmaps\\\\combined\\\\hud_reticles";
    mock_tags[9] = "ui\\\\hud\\\\bitmaps\\\\combined\\\\hud_ammo_meters";

    /* 1. Battle Rifle reticle scales 0.50 -> 0.25 (Fiesta and direct paths). */
    struct hud_placement_definition p = {{ {{0, 0}}, {{0.5f, 0.5f}}, 0, 0, {{0}} }};
    community_dw2_reticle_placement(0, 0, 0, _crosshair_state_aim, 1, 4, &p);
    assert(p.scale.i == 0.25f && p.scale.j == 0.25f);
    /* Idempotent once fixed. */
    community_dw2_reticle_placement(0, 0, 0, _crosshair_state_aim, 1, 4, &p);
    assert(p.scale.i == 0.25f && p.scale.j == 0.25f);

    p = (struct hud_placement_definition){{ {{0, 0}}, {{0.5f, 0.5f}}, 0, 0, {{0}} }};
    community_dw2_reticle_placement(4, 0, 0, _crosshair_state_aim, 5, 4, &p);
    assert(p.scale.i == 0.25f && p.scale.j == 0.25f);

    /* Non-matching weapon/sequence stays untouched. */
    p = (struct hud_placement_definition){{ {{0, 0}}, {{0.5f, 0.5f}}, 0, 0, {{0}} }};
    community_dw2_reticle_placement(7, 0, 0, _crosshair_state_aim, 8, 4, &p);
    assert(p.scale.i == 0.5f && p.scale.j == 0.5f);
    community_dw2_reticle_placement(0, 0, 0, _crosshair_state_aim, 1, 1, &p);
    assert(p.scale.i == 0.5f && p.scale.j == 0.5f);

    /* 2. Battle Rifle static (0,20) and meter (1,20) both normalize to 0.25 @ (0,20). */
    p = (struct hud_placement_definition){{ {{0, 20}}, {{0.125f, 0.125f}}, 0, 0, {{0}} }};
    community_dw2_ammo_placement(0, 1, 2, 1, &p);
    assert(p.scale.i == 0.25f && p.scale.j == 0.25f && p.offset.x == 0 && p.offset.y == 20);

    p = (struct hud_placement_definition){{ {{1, 20}}, {{0.125f, 0.125f}}, 0, 0, {{0}} }};
    community_dw2_ammo_placement(0, 1, 2, 1, &p);
    assert(p.scale.i == 0.25f && p.scale.j == 0.25f && p.offset.x == 0 && p.offset.y == 20);

    /* Excavator static (3,21) and meter (4,21) both normalize to 0.25 @ (3,21). */
    p = (struct hud_placement_definition){{ {{4, 21}}, {{0.125f, 0.125f}}, 0, 0, {{0}} }};
    community_dw2_ammo_placement(3, 1, 2, 2, &p);
    assert(p.scale.i == 0.25f && p.scale.j == 0.25f && p.offset.x == 3 && p.offset.y == 21);

    /* Stock weapons stay untouched. */
    p = (struct hud_placement_definition){{ {{1, 20}}, {{0.125f, 0.125f}}, 0, 0, {{0}} }};
    community_dw2_ammo_placement(7, 1, 9, 1, &p);
    assert(p.scale.i == 0.125f && p.offset.x == 1);

    /* 3. Swapped A8Y8 Battle Rifle meter normalization + idempotency. */
    byte *buf = calloc(512 * 128, 2);
    assert(buf != NULL);
    /* Outside bullet silhouette with non-zero A box -> must zero out. */
    buf[10 * 2 + 0] = 0;
    buf[10 * 2 + 1] = 240;
    /* Top-left bullet (A=240 -> L=10, A=255). */
    buf[1269 * 2 + 0] = 255;
    buf[1269 * 2 + 1] = 240;
    /* Bottom-right bullet (A=10 -> L=240, A=192). */
    buf[2000 * 2 + 0] = 192;
    buf[2000 * 2 + 1] = 10;

    struct bitmap_data bm = {{ 512, 128, 3, 0, 512 * 128 * 2, buf }};
    community_dw2_normalize_ammo_meter_bitmap(2, 1, &bm);
    assert(buf[10 * 2 + 0] == 0 && buf[10 * 2 + 1] == 0);
    assert(buf[1269 * 2 + 0] == 10 && buf[1269 * 2 + 1] == 255);
    assert(buf[2000 * 2 + 0] == 240 && buf[2000 * 2 + 1] == 192);

    /* Second call must be a no-op (idempotent). */
    community_dw2_normalize_ammo_meter_bitmap(2, 1, &bm);
    assert(buf[1269 * 2 + 0] == 10 && buf[1269 * 2 + 1] == 255);
    assert(buf[2000 * 2 + 0] == 240 && buf[2000 * 2 + 1] == 192);

    /* Excavator (seq 2): A=240 -> L=40, A=40 -> L=240. */
    memset(buf, 0, 512 * 128 * 2);
    buf[1391 * 2 + 0] = 255;
    buf[1391 * 2 + 1] = 240;
    buf[3000 * 2 + 0] = 200;
    buf[3000 * 2 + 1] = 40;
    community_dw2_normalize_ammo_meter_bitmap(6, 2, &bm);
    assert(buf[1391 * 2 + 0] == 40 && buf[1391 * 2 + 1] == 255);
    assert(buf[3000 * 2 + 0] == 240 && buf[3000 * 2 + 1] == 200);

    /* Stock meter tag is never modified. */
    memset(buf, 0, 512 * 128 * 2);
    buf[100 * 2 + 0] = 255;
    buf[100 * 2 + 1] = 240;
    community_dw2_normalize_ammo_meter_bitmap(9, 1, &bm);
    assert(buf[100 * 2 + 0] == 255 && buf[100 * 2 + 1] == 240);

    free(buf);
    return 0;
}}
"""

    def test_dw2_hud_fixes_and_negative_controls(self):
        weapon_text = read("source/interface/hud_weapon.c")
        draw_text = read("source/interface/hud_draw.c")
        ok = compile_and_run(self._fixture(weapon_text, draw_text))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        bad_reticle = mutated(weapon_text, "placement->scale.i = 0.25f;\n\tplacement->scale.j = 0.25f;", "(void)placement;")
        self.assertNotEqual(compile_and_run(self._fixture(bad_reticle, draw_text)).returncode, 0)

        bad_swap = mutated(draw_text, "pixels[i * 2] = (byte)(invert_sum - old_a);", "pixels[i * 2] = (byte)((invert_sum & 0u) | old_l);")
        self.assertNotEqual(compile_and_run(self._fixture(weapon_text, bad_swap)).returncode, 0)


if __name__ == "__main__":
    unittest.main()
