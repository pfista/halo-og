"""Regression tests for weapon_build_weapon_interface_state initialization."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import function, mutated, read, structure


def compile_and_run(source):
    with tempfile.TemporaryDirectory(prefix="halo-weapon-state-") as directory:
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
class WeaponInterfaceStateTests(unittest.TestCase):
    def _fixture(self, weapons_text):
        mag_struct = structure(weapons_text, "weapon_interface_magazine_state")
        state_struct = structure(weapons_text, "weapon_interface_state")
        fn = function(weapons_text, "weapon_build_weapon_interface_state")
        return f"""
#include <assert.h>
#include <stdint.h>
#include <string.h>

typedef unsigned char boolean;
typedef unsigned char byte;
typedef float real;
#define TEST_FLAG(flags, bit) (((flags) & (1u << (bit))) != 0)
#define csmemset memset
enum {{ _magazine_idle, _magazine_reloading, _magazine_chambering }};

struct weapon_magazine {{
    short state;
    short rounds_loaded;
    short rounds_total;
}};
struct weapon_magazine_definition {{
    short rounds_loaded_maximum;
    short rounds_total_maximum;
}};
struct tag_block {{
    long count;
    void *address;
}};
#define TAG_BLOCK_GET_ELEMENT(block, idx, type) (&((type *)(block)->address)[idx])

struct weapon_datum {{
    long definition_index;
    struct {{
        real heat;
        real age;
        unsigned long flags;
        struct weapon_magazine magazines[2];
    }} weapon;
}};
struct weapon_definition {{
    struct {{
        struct tag_block magazines;
    }} weapon;
}};

{mag_struct}
{state_struct}

static struct weapon_datum mock_weapon;
static struct weapon_magazine_definition mock_mag_defs[2];
static struct weapon_definition mock_def;

static struct weapon_datum *weapon_get(long idx) {{ (void)idx; return &mock_weapon; }}
static struct weapon_definition *weapon_definition_get(long idx) {{ (void)idx; return &mock_def; }}
static struct weapon_magazine *weapon_magazine_get(struct weapon_datum *w, short idx) {{
    return &w->weapon.magazines[idx];
}}

{fn}

int main(void) {{
    struct weapon_interface_state state;

    /* 0-magazine weapon (e.g. energy weapon) clears both magazine slots and padding. */
    memset(&mock_weapon, 0, sizeof(mock_weapon));
    mock_weapon.weapon.heat = 0.25f;
    mock_weapon.weapon.age = 0.5f;
    mock_weapon.weapon.flags = 1u;
    mock_def.weapon.magazines.count = 0;
    mock_def.weapon.magazines.address = mock_mag_defs;

    memset(&state, 0xA5, sizeof(state));
    weapon_build_weapon_interface_state(0, &state);
    assert(state.heat == 0.25f && state.age == 0.5f && state.overheated == 1);
    assert(state._pad09 == 0 && state.magazine_count == 0);
    for (int i = 0; i < 2; i++) {{
        assert(!state.magazines[i].reloading && !state.magazines[i].can_fire);
        assert(state.magazines[i].rounds_loaded == 0 && state.magazines[i].rounds_loaded_maximum == 0);
        assert(state.magazines[i].rounds_remaining == 0 && state.magazines[i].rounds_remaining_maximum == 0);
    }}

    /* 1-magazine weapon populates slot 0 and leaves slot 1 cleanly zeroed. */
    mock_def.weapon.magazines.count = 1;
    mock_weapon.weapon.magazines[0] = (struct weapon_magazine){{ _magazine_idle, 12, 60 }};
    mock_mag_defs[0] = (struct weapon_magazine_definition){{ 12, 120 }};
    memset(&state, 0x5A, sizeof(state));
    weapon_build_weapon_interface_state(0, &state);
    assert(state.magazine_count == 1 && state._pad09 == 0);
    assert(state.magazines[0].can_fire == 1 && !state.magazines[0].reloading);
    assert(state.magazines[0].rounds_loaded == 12 && state.magazines[0].rounds_loaded_maximum == 12);
    assert(state.magazines[0].rounds_remaining == 60 && state.magazines[0].rounds_remaining_maximum == 120);
    assert(!state.magazines[1].reloading && !state.magazines[1].can_fire);
    assert(state.magazines[1].rounds_loaded == 0 && state.magazines[1].rounds_remaining == 0);
    return 0;
}}
"""

    def test_clears_unused_magazines_and_negative_control(self):
        text = read("source/items/weapons.c")
        ok = compile_and_run(self._fixture(text))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        bad = mutated(text, "csmemset(state, 0, sizeof(*state));", "(void)state;")
        fail = compile_and_run(self._fixture(bad))
        self.assertNotEqual(fail.returncode, 0)


if __name__ == "__main__":
    unittest.main()
