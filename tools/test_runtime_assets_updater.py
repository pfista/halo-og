"""Focused regression tests for Workstream 5: runtime, audio, I/O, asset distribution, and self-updater.

All tests compile and execute production C code from halo-og/ against isolated,
synthetic, network-free fixtures (no original game assets or network access).
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest

from tools.test_save_migration import function as extract_function
from tools.test_desktop_map_downloads import SDL_HEADER, cache as synthetic_map_cache, entry as map_catalog_entry
from tools.import_performance_audio import CUES as TIMER_CUES, canonical_wav

ROOT = Path(__file__).resolve().parents[1]
SDL_PREFIX = Path(os.environ.get("HALO_MACOS_SDL_PREFIX", "/opt/homebrew/opt/sdl3"))


def compile_c(sources, output, flags=()):
    compiler = shutil.which("clang") or shutil.which("cc")
    if not compiler:
        raise unittest.SkipTest("A C compiler is required")
    command = [compiler, *flags, *map(str, sources), "-o", str(output)]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise AssertionError(f"Compilation failed:\n{' '.join(command)}\n{result.stdout}\n{result.stderr}")
    return output


def make_xiso(ui_version=5, ui_magic=b"daeh", ui_footer=b"toof", build=b"01.10.12.2276"):
    data = bytearray(44 * 2048)
    magic = b"MICROSOFT*XBOX*MEDIA"
    data[32 * 2048:32 * 2048 + 20] = magic
    data[33 * 2048 - 20:33 * 2048] = magic
    struct.pack_into("<II", data, 32 * 2048 + 20, 40, 32)
    root = struct.pack("<HHIIBB", 0, 0, 41, 80, 0x10, 4) + b"maps"
    data[40 * 2048:40 * 2048 + len(root)] = root
    for offset, right, sector, name in ((0, 10, 42, b"ui.map"), (40, 0, 43, b"a10.map")):
        entry = struct.pack("<HHIIBB", 0, right, sector, 2048, 0, len(name)) + name
        data[41 * 2048 + offset:41 * 2048 + offset + len(entry)] = entry
    header = bytearray(2048)
    struct.pack_into("<4sII", header, 0, ui_magic, ui_version, 2048)
    header[64:64 + len(build)] = build
    header[-4:] = ui_footer
    data[42 * 2048:43 * 2048] = header
    data[43 * 2048:44 * 2048] = bytes(range(256)) * 8
    return bytes(data)


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class ReverbBitExactTests(unittest.TestCase):
    """Compare production dsound_xbox_reverb.inl bit-for-bit against the reference % + 8-onset implementation."""

    def test_reverb_output_is_bit_exact_across_environments_and_transitions(self):
        prod_reverb = (ROOT / "port/linux/src/dsound_xbox_reverb.inl").read_text()

        # Construct the exact pre-optimization reference implementation (original % wraparound and 8-onset loop).
        ref_reverb = prod_reverb
        # Rename symbols in reference copy so both compile in the same binary and compare byte-for-byte.
        ref_source = r'''
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int BOOL;
typedef long LONG;
#define TRUE 1
#define FALSE 0
#define OUTPUT_RATE 48000
#define DSBVOLUME_MIN (-10000)

typedef struct {
    LONG lRoom;
    LONG lRoomHF;
    float flRoomRolloffFactor;
    float flDecayTime;
    float flDecayHFRatio;
    LONG lReflections;
    float flReflectionsDelay;
    LONG lReverb;
    float flReverbDelay;
    float flDiffusion;
    float flDensity;
    float flHFReference;
} DSI3DL2LISTENER;

static float clamp_real(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }
static float flush_denormal(float v) { return fabsf(v) < 1.0e-30f ? 0.0f : v; }
static BOOL reverb_enabled = TRUE;
static unsigned long environment_serial = 1;
static DSI3DL2LISTENER environment;
static int output_channels = 2;

/* ---------- production reverb */
#include "prod_reverb.inl"

/* ---------- reference reverb (original modulo wraparound and 8-onset loop) */
#define xbox_reverb ref_xbox_reverb
#define xbox_reverb_reflection_weights ref_reflection_weights
#define xbox_reverb_reflection_taps ref_reflection_taps
#define xbox_reverb_comb_parts ref_comb_parts
#define xbox_reverb_comb_seconds ref_comb_seconds
#define xbox_reverb_comb_gains ref_comb_gains
#define xbox_reverb_comb_sizes ref_comb_sizes
#define xbox_reverb_line_lengths ref_line_lengths
#define xbox_reverb_onset_taps ref_onset_taps
#define xbox_reverb_onset_signs ref_onset_signs
#define xbox_reverb_chain_taps ref_chain_taps
#define xbox_reverb_filter ref_xbox_reverb_filter
#define xbox_reverb_parameters ref_xbox_reverb_parameters
#define xbox_reverb_whole ref_whole
#define xbox_reverb_word_up ref_word_up
#define xbox_reverb_word_down ref_word_down
#define xbox_reverb_gain ref_gain
#define xbox_reverb_filter_set ref_filter_set
#define xbox_reverb_decay_filter ref_decay_filter
#define xbox_reverb_parameters_set ref_parameters_set
#define xbox_reverb_update ref_update
#define xbox_reverb_sync_positions ref_sync_positions
#define xbox_reverb_clear ref_clear
#define xbox_reverb_initialize ref_initialize
#define xbox_reverb_delays_step ref_delays_step
#define xbox_reverb_blend ref_blend
#define xbox_reverb_tap ref_tap
#define xbox_reverb_read ref_read
#define xbox_reverb_write ref_write
#define xbox_reverb_frame ref_frame
#define xbox_reverb_process ref_process
#define xbox_reverb_sent ref_sent
#include "ref_reverb.inl"
#undef xbox_reverb
#undef xbox_reverb_update
#undef xbox_reverb_clear
#undef xbox_reverb_initialize
#undef xbox_reverb_process
#undef xbox_reverb_tap

static const DSI3DL2LISTENER environments[] = {
    /* Hallway */
    { -1000, -300, 0.0f, 1.49f, 0.59f, -1219, 0.007f, 441, 0.011f, 100.0f, 100.0f, 5000.0f },
    /* Cave (RoomHF == 0 inverted polarity) */
    { -1000, 0, 0.0f, 2.91f, 1.30f, -602, 0.015f, -302, 0.022f, 100.0f, 100.0f, 5000.0f },
    /* Mountains (long delays wrapping around 6000-sample input ring) */
    { -1000, -2500, 0.0f, 1.49f, 0.21f, -2780, 0.300f, -2014, 0.100f, 27.0f, 100.0f, 5000.0f },
    /* Outdoors / reflections off */
    { -10000, -10000, 0.0f, 0.10f, 0.10f, -10000, 0.000f, -10000, 0.000f, 0.0f, 0.0f, 5000.0f },
    /* Short room */
    { -1000, -454, 0.0f, 0.40f, 0.83f, -1646, 0.002f, 53, 0.003f, 100.0f, 100.0f, 5000.0f },
};

int main(void) {
    enum { CHUNK = 512, TOTAL_CHUNKS = 30 };
    float send[CHUNK];
    float prod_out[CHUNK * 6];
    float ref_out[CHUNK * 6];
    unsigned int seed = 0x12345678u;

    for (int ch_mode = 0; ch_mode < 2; ch_mode++) {
        output_channels = ch_mode == 0 ? 2 : 6;
        environment = environments[0];
        environment_serial = 1;
        xbox_reverb_initialize();
        ref_initialize();

        for (int chunk = 0; chunk < TOTAL_CHUNKS; chunk++) {
            /* Change environments across chunks to exercise fade, delay hold, and delay crossfade. */
            if (chunk == 4 || chunk == 10 || chunk == 16 || chunk == 22) {
                const DSI3DL2LISTENER *next = &environments[(chunk / 4) % (int)(sizeof(environments) / sizeof(environments[0]))];
                environment_serial++;
                xbox_reverb_update(next, environment_serial);
                ref_update(next, environment_serial);
            }
            for (int i = 0; i < CHUNK; i++) {
                seed = seed * 1664525u + 1013904223u;
                float noise = ((float)(int)(seed >> 8) / 8388608.0f) - 1.0f;
                send[i] = (chunk % 5 == 0 && i == 0) ? 1.0f : noise * 0.25f;
            }
            memset(prod_out, 0, sizeof(prod_out));
            memset(ref_out, 0, sizeof(ref_out));
            xbox_reverb_process(send, prod_out, CHUNK, 1.0f);
            ref_process(send, ref_out, CHUNK, 1.0f);
            if (memcmp(prod_out, ref_out, (size_t)CHUNK * (size_t)output_channels * sizeof(float)) != 0) {
                for (int i = 0; i < CHUNK * output_channels; i++) {
                    uint32_t a, b;
                    memcpy(&a, &prod_out[i], 4);
                    memcpy(&b, &ref_out[i], 4);
                    if (a != b) {
                        fprintf(stderr, "MISMATCH mode=%d chunk=%d sample=%d prod=%08x (%g) ref=%08x (%g)\n",
                                output_channels, chunk, i, a, prod_out[i], b, ref_out[i]);
                        return 1;
                    }
                }
            }
        }
    }

    /* Direct tap boundary sweep matching ring-wrap edge cases */
    float ring[64];
    for (int i = 0; i < 64; i++) ring[i] = (float)(i + 1);
    for (unsigned long pos = 0; pos < 192; pos++) {
        xbox_reverb.position = pos;
        ref_xbox_reverb.position = pos;
        for (long delay = -8; delay < 260; delay++) {
            float a = xbox_reverb_tap(ring, 64, delay);
            float b = ref_tap(ring, 64, delay);
            if (memcmp(&a, &b, sizeof(float)) != 0) {
                fprintf(stderr, "TAP MISMATCH pos=%lu delay=%ld prod=%g ref=%g\n", pos, delay, a, b);
                return 2;
            }
        }
    }
    return 0;
}
'''
        # Build the reference modulo + 8-onset-tap implementation directly from the
        # production parameter/filter setup (no dependency on git history in shallow CI clones).
        prefix_end = prod_reverb.index("/* the sample of a delay line")
        process_start = prod_reverb.index("/* adds the reverberation of send")
        ref_core = r'''
static float xbox_reverb_tap(const float *line, long size, long delay)
{
	long position = (long)(xbox_reverb.position % (unsigned long)size);

	delay = delay < 16 ? 16 : (delay - 16) % size + 16;
	return line[(position - delay % size + size) % size];
}

static float xbox_reverb_read(const float *line, long size, long from, long to, float fade)
{
	float sample = xbox_reverb_tap(line, size, from);

	return from == to ? sample : sample + (xbox_reverb_tap(line, size, to) - sample) * fade;
}

static void xbox_reverb_write(float *line, long size, float value)
{
	line[xbox_reverb.position % (unsigned long)size] = flush_denormal(value);
}

static float xbox_reverb_filter(struct xbox_reverb_filter from, struct xbox_reverb_filter to, float fade, float *state, float x)
{
	*state = flush_denormal(xbox_reverb_blend(from.a, to.a, fade) * *state + xbox_reverb_blend(from.b, to.b, fade) * x);
	return *state;
}

static void xbox_reverb_frame(float input, float fade, float *channels)
{
	const struct xbox_reverb_parameters *from = &xbox_reverb.from, *to = &xbox_reverb.to, *dfrom = &xbox_reverb.delays_from;
	float dfade = xbox_reverb.delay_hold ? 0.0f : 1.0f - (float)xbox_reverb.delay_fade / XBOX_REVERB_FADE_FRAMES;
	float onset[2 * XBOX_REVERB_LINES], taps[XBOX_REVERB_LINES], chain[XBOX_REVERB_CHAIN][2], sums[2], loops[2];
	float reflections, network_input, loop_input, mean = 0.0f, late_gain;
	int index;

	reflections = xbox_reverb_read(xbox_reverb.input, XBOX_REVERB_INPUT_SIZE, dfrom->reflections_delay, to->reflections_delay, dfade);
	for (index = 0; index < XBOX_REVERB_CHANNELS; index++)
	{
		float value = reflections + xbox_reverb_read(xbox_reverb.input, XBOX_REVERB_INPUT_SIZE,
			dfrom->reflection_taps[index], to->reflection_taps[index], dfade) +
			xbox_reverb_comb_gains[index] * xbox_reverb_read(xbox_reverb.combs[index], xbox_reverb_comb_sizes[index],
			dfrom->comb_delays[index], to->comb_delays[index], dfade);

		xbox_reverb_write(xbox_reverb.combs[index], xbox_reverb_comb_sizes[index], value);
		channels[index] = value * xbox_reverb_blend(from->reflections_gains[index], to->reflections_gains[index], fade);
	}
	for (index = 0; index < 2 * XBOX_REVERB_LINES; index++)
	{
		long tap = xbox_reverb_onset_taps[index % XBOX_REVERB_LINES];

		onset[index] = xbox_reverb_read(xbox_reverb.input, XBOX_REVERB_INPUT_SIZE, dfrom->late_delay + tap, to->late_delay + tap, dfade);
	}
	for (index = 0; index < XBOX_REVERB_LINES; index++)
	{
		taps[index] = xbox_reverb_tap(xbox_reverb.lines[index], xbox_reverb_line_lengths[index], xbox_reverb_line_lengths[index]) +
			xbox_reverb_blend(from->onset_gains[2 * index], to->onset_gains[2 * index], fade) * onset[2 * index] +
			xbox_reverb_blend(from->onset_gains[2 * index + 1], to->onset_gains[2 * index + 1], fade) * onset[2 * index + 1];
		mean += 0.5f * taps[index];
	}
	for (index = 0; index < XBOX_REVERB_CHAIN; index++)
	{
		const float *line = index ? xbox_reverb.chain[index - 1] : xbox_reverb.input;

		chain[index][0] = xbox_reverb_read(line, XBOX_REVERB_INPUT_SIZE, dfrom->chain[index][0], to->chain[index][0], dfade);
		chain[index][1] = xbox_reverb_read(line, XBOX_REVERB_INPUT_SIZE, dfrom->chain[index][1], to->chain[index][1], dfade);
	}
	sums[0] = chain[0][1] + chain[1][0] + chain[2][0] + chain[3][1];
	sums[1] = chain[0][0] + chain[1][1] + chain[2][1] + chain[3][0];
	network_input = xbox_reverb_blend(from->network_input, to->network_input, fade) * (sums[0] + sums[1]);
	loop_input = xbox_reverb_blend(from->loop_input, to->loop_input, fade);
	for (index = 0; index < 2; index++)
	{
		loops[index] = loop_input * sums[index] +
			xbox_reverb_read(xbox_reverb.loops[index], XBOX_REVERB_LOOP_SIZE, dfrom->loop_length, to->loop_length, dfade);
		xbox_reverb_write(xbox_reverb.loops[index], XBOX_REVERB_LOOP_SIZE,
			xbox_reverb_filter(from->loop_filter, to->loop_filter, fade, &xbox_reverb.loop_state[index], loops[index]));
	}
	for (index = 0; index < XBOX_REVERB_CHAIN - 1; index++)
	{
		xbox_reverb_write(xbox_reverb.chain[index], XBOX_REVERB_INPUT_SIZE,
			xbox_reverb_filter(from->chain_filter, to->chain_filter, fade, &xbox_reverb.chain_state[index], chain[index][1]));
	}
	for (index = 0; index < XBOX_REVERB_LINES; index++)
	{
		xbox_reverb_write(xbox_reverb.lines[index], xbox_reverb_line_lengths[index],
			xbox_reverb_filter(from->lines[index], to->lines[index], fade, &xbox_reverb.line_state[index],
			taps[index] - mean + network_input));
	}
	xbox_reverb_write(xbox_reverb.input, XBOX_REVERB_INPUT_SIZE, input);
	xbox_reverb.position++;
	late_gain = xbox_reverb_blend(from->late_gain, to->late_gain, fade);
	for (index = 0; index < XBOX_REVERB_CHANNELS; index++)
		channels[index] += late_gain * (taps[index] + 0.5f * loops[index / 2]);
}
'''
        base_reverb = prod_reverb[:prefix_end] + ref_core + prod_reverb[process_start:]

        with tempfile.TemporaryDirectory(prefix="halo-reverb-bitexact-") as tmp:
            td = Path(tmp)
            (td / "prod_reverb.inl").write_text(prod_reverb)
            (td / "ref_reverb.inl").write_text(base_reverb)
            (td / "compare.c").write_text(ref_source)
            exe = compile_c(
                [td / "compare.c"], td / "compare",
                flags=("-std=gnu11", "-O2", "-ffp-contract=off", "-Wall", "-Wextra",
                       "-Wno-unused-function", "-I", str(td), "-lm"),
            )
            res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class HandleTableReuseTests(unittest.TestCase):
    """Exercise host_sdl.c handles[256] allocation, refcounting, and reuse across >300 cycles."""

    @unittest.skipUnless((SDL_PREFIX / "include/SDL3/SDL.h").exists(), "SDL3 headers required")
    def test_macos_host_sdl_reuses_freed_handles_beyond_256(self):
        harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <SDL3/SDL.h>

static int stub_open_calls, stub_close_calls;
static struct { int open_count; } fake_pads[400];

static SDL_Gamepad *stub_SDL_OpenGamepad(SDL_JoystickID id) {
    stub_open_calls++;
    assert(id > 0 && id < 400);
    fake_pads[id].open_count++;
    return (SDL_Gamepad *)&fake_pads[id];
}
static SDL_Gamepad *stub_SDL_GetGamepadFromID(SDL_JoystickID id) {
    assert(id > 0 && id < 400);
    return fake_pads[id].open_count > 0 ? (SDL_Gamepad *)&fake_pads[id] : NULL;
}
static void stub_SDL_CloseGamepad(SDL_Gamepad *gp) {
    stub_close_calls++;
    for (int i = 1; i < 400; i++) {
        if ((SDL_Gamepad *)&fake_pads[i] == gp) {
            assert(fake_pads[i].open_count > 0);
            fake_pads[i].open_count--;
            return;
        }
    }
    abort();
}
static const char *stub_SDL_GetGamepadName(SDL_Gamepad *gp) { (void)gp; return "StubPad"; }
static SDL_GamepadType stub_SDL_GetGamepadType(SDL_Gamepad *gp) { (void)gp; return SDL_GAMEPAD_TYPE_XBOXONE; }
static Uint16 stub_SDL_GetGamepadVendor(SDL_Gamepad *gp) { (void)gp; return 0x045e; }
static Uint16 stub_SDL_GetGamepadProduct(SDL_Gamepad *gp) { (void)gp; return 0x02ea; }

#define SDL_OpenGamepad stub_SDL_OpenGamepad
#define SDL_GetGamepadFromID stub_SDL_GetGamepadFromID
#define SDL_CloseGamepad stub_SDL_CloseGamepad
#define SDL_GetGamepadName stub_SDL_GetGamepadName
#define SDL_GetGamepadType stub_SDL_GetGamepadType
#define SDL_GetGamepadVendor stub_SDL_GetGamepadVendor
#define SDL_GetGamepadProduct stub_SDL_GetGamepadProduct

#include "port/macos/host/host_sdl.c"

void host_logf(int priority, const char *format, ...) { (void)priority; (void)format; }
void host_fatal(const char *format, ...) { fprintf(stderr, "%s\n", format); exit(1); }
void host_menu_initialize_application(void) {}
int host_menu_open_stats_url(const char *url) { (void)url; return 0; }
void host_menu_window_changed(void) {}
void host_menu_style_window(void *window) { (void)window; }
int host_menu_set_fullscreen(int enabled) { (void)enabled; return 0; }
int host_native_thread_create(void *(*fn)(void *), void *arg, size_t size) { (void)fn; (void)arg; (void)size; return 0; }
uint32_t host_call_guest(uint32_t cb, uint32_t u, uint32_t a, uint32_t b, uint32_t c) {
    (void)cb; (void)u; (void)a; (void)b; (void)c; return 0;
}
int host_is_discord_launch_url(const char *u) { (void)u; return 0; }
int host_invite_received(const char *u) { (void)u; return 0; }

int main(void) {
    /* 1. Open and close 350 distinct gamepads sequentially: must reuse slots and never exhaust 256. */
    for (uint32_t i = 1; i <= 350; i++) {
        uint32_t h = host_sdl_open_gamepad(i);
        assert(h != 0 && h < HANDLE_COUNT);
        assert(host_sdl_gamepad_from_id(i) == h);
        host_sdl_close_gamepad(h);
        assert(handle_get(h, _handle_gamepad) == NULL);
        assert(fake_pads[i].open_count == 0);
    }

    /* 2. Double-open refcounting keeps handle valid until matching close count. */
    uint32_t h1 = host_sdl_open_gamepad(10);
    uint32_t h2 = host_sdl_open_gamepad(10);
    assert(h1 != 0 && h1 == h2);
    assert(fake_pads[10].open_count == 2);
    host_sdl_close_gamepad(h1);
    assert(handle_get(h1, _handle_gamepad) != NULL);
    assert(fake_pads[10].open_count == 1);
    host_sdl_close_gamepad(h1);
    assert(handle_get(h1, _handle_gamepad) == NULL);
    assert(fake_pads[10].open_count == 0);

    /* 3. Exhausting all 255 slots closes the leaked SDL_Gamepad cleanly on handle_alloc failure. */
    uint32_t active[HANDLE_COUNT];
    for (uint32_t i = 1; i < HANDLE_COUNT; i++) {
        active[i] = host_sdl_open_gamepad(i);
        assert(active[i] != 0);
    }
    int closes_before = stub_close_calls;
    assert(host_sdl_open_gamepad(300) == 0);
    assert(stub_close_calls == closes_before + 1);
    assert(fake_pads[300].open_count == 0);
    for (uint32_t i = 1; i < HANDLE_COUNT; i++)
        host_sdl_close_gamepad(active[i]);
    /* Slot immediately reusable after bulk close. */
    uint32_t reused = host_sdl_open_gamepad(301);
    assert(reused != 0);
    host_sdl_close_gamepad(reused);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-handle-reuse-") as tmp:
            td = Path(tmp)
            src = td / "handle_test.c"
            src.write_text(harness)
            exe = compile_c(
                [src], td / "handle_test",
                flags=("-std=gnu11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-unused-parameter",
                       "-DHALO_MACOS=1", "-DHALO_MACOS_NATIVE_METAL=1",
                       "-I", str(ROOT), "-I", str(ROOT / "port/macos/host"),
                       "-I", str(ROOT / "port/android/include"), "-I", str(SDL_PREFIX / "include"),
                       f"-L{SDL_PREFIX / 'lib'}", "-lSDL3", f"-Wl,-rpath,{SDL_PREFIX / 'lib'}"),
            )
            res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


@unittest.skipIf(sys.platform == "win32", "POSIX symlink/rename fallback tests")
@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class SymlinkAncestorAndFatFallbackTests(unittest.TestCase):
    """Verify ancestor symlinks (e.g. /home -> /var/home) work and FAT32/exFAT EPERM link fallback works."""

    def test_community_maps_ancestor_symlink_and_eperm_link_fallback(self):
        harness = r'''
#include <SDL3/SDL.h>
#include "community_maps_download.h"
#include "update.h"
#undef link
#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static const char *root, *fixtures, *mode;
static unsigned calls, map_calls;
static unsigned long long ticks;
int config_boolean(const char *name) { return !strcmp(name, "community_maps.auto_download"); }
const char *platform_data_root(void) { return root; }
void platform_log(const char *format, ...) {
    va_list a; va_start(a, format); vfprintf(stderr, format, a); va_end(a); fputc('\n', stderr);
}
int SDL_CompareAndSwapAtomicInt(SDL_AtomicInt *v, int old, int next) {
    if (v->value != old) return 0; v->value = next; return 1;
}
SDL_Thread *SDL_CreateThread(int (*fn)(void *), const char *name, void *ctx) {
    static SDL_Thread t; (void)name; fn(ctx); return &t;
}
void SDL_DetachThread(SDL_Thread *t) { (void)t; }
const char *SDL_GetError(void) { return "stub"; }
uint64_t SDL_GetTicksNS(void) { return ++ticks; }
int test_link(const char *src, const char *dst) {
    if (!strcmp(mode, "eperm")) { errno = EPERM; return -1; }
    if (!strcmp(mode, "enotsup")) { errno = ENOTSUP; return -1; }
    if (!strcmp(mode, "eexist")) { errno = EEXIST; return -1; }
    return link(src, dst);
}
int update_download_limited(const char *url, const char *target, unsigned long long cap,
    update_progress_proc progress, void *ctx, char *err, int err_sz) {
    (void)progress; (void)ctx; (void)err; (void)err_sz;
    char source[2048];
    int catalog = strstr(url, "/catalogs/testing/current.json") != NULL;
    /* There is no .ogmap catalog here. */
    if (strstr(url, "/catalogs/testing/ogmaps.json")) return 0;
    calls++;
    if (catalog) snprintf(source, sizeof(source), "%s/catalog.json", fixtures);
    else { map_calls++; snprintf(source, sizeof(source), "%s/%s", fixtures, strrchr(url, '/') + 1); }
    FILE *in = fopen(source, "rb"), *out = fopen(target, "wb");
    if (!in || !out) { if (in) fclose(in); if (out) fclose(out); return 0; }
    unsigned char buf[4096]; size_t n; unsigned long long total = 0;
    while ((n = fread(buf, 1, sizeof(buf), in)) > 0) {
        if (n > cap - total) { fclose(in); fclose(out); return 0; }
        fwrite(buf, 1, n, out); total += n;
    }
    fclose(in); fclose(out); return 1;
}
int main(int argc, char **argv) {
    if (argc != 4) return 2;
    root = argv[1]; fixtures = argv[2]; mode = argv[3];
    community_maps_download_start();
    printf("calls=%u maps=%u\n", calls, map_calls);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-symlink-ancestor-") as tmp:
            td = Path(tmp).resolve()
            (td / "SDL3").mkdir()
            (td / "SDL3/SDL.h").write_text(SDL_HEADER)
            (td / "harness.c").write_text(harness)
            (td / "sha-config.h").write_text("#define MBEDTLS_SHA256_C\n")
            mbed = ROOT / "port/third_party/mbedtls"
            exe = compile_c(
                [ROOT / "port/linux/src/community_maps_download.c", td / "harness.c",
                 mbed / "library/sha256.c", mbed / "library/platform_util.c"],
                td / "maps_dl",
                flags=("-std=c11", "-Wall", "-Wextra", "-Werror", "-D_GNU_SOURCE",
                       '-DMBEDTLS_CONFIG_FILE="sha-config.h"',
                       "-Dlink=test_link",
                       "-I", str(td), "-I", str(ROOT / "port/linux/src"),
                       "-I", str(mbed / "include"), "-I", str(mbed / "library")),
            )

            # Create /var/home equivalent + symlinked ancestor /home -> /var/home
            real_home = td / "var_home"
            (real_home / "user/halo/maps").mkdir(parents=True)
            home_link = td / "home"
            home_link.symlink_to(real_home, target_is_directory=True)
            data_via_ancestor_link = home_link / "user/halo"

            for logical, kind in (("bloodgulch", 1), ("a10", 0), ("ui", 2)):
                (data_via_ancestor_link / "maps" / f"{logical}.map").write_bytes(synthetic_map_cache(logical, kind))

            fixtures = td / "fixtures"
            fixtures.mkdir()
            custom = synthetic_map_cache("downrush", 1)
            (fixtures / "downrush.map").write_bytes(custom)
            catalog = {"schema_version": 1, "profile": "stock-xbox-ntsc", "maps": [map_catalog_entry("downrush", custom)]}
            (fixtures / "catalog.json").write_text(json.dumps(catalog))

            # 1. Ancestor symlink above data_root MUST SUCCEED
            res = subprocess.run([str(exe), str(data_via_ancestor_link), str(fixtures), "normal"],
                                 capture_output=True, text=True, check=True)
            self.assertIn("calls=2 maps=1", res.stdout, res.stderr)
            self.assertEqual((data_via_ancestor_link / "maps/downrush.map").read_bytes(), custom)

            # 2. FAT32/exFAT EPERM link() fallback publishes cleanly via rename
            (data_via_ancestor_link / "maps/downrush.map").unlink()
            res = subprocess.run([str(exe), str(data_via_ancestor_link), str(fixtures), "eperm"],
                                 capture_output=True, text=True, check=True)
            self.assertIn("calls=2 maps=1", res.stdout, res.stderr)
            self.assertEqual((data_via_ancestor_link / "maps/downrush.map").read_bytes(), custom)

            # 3. ENOTSUP link() fallback also publishes cleanly
            (data_via_ancestor_link / "maps/downrush.map").unlink()
            res = subprocess.run([str(exe), str(data_via_ancestor_link), str(fixtures), "enotsup"],
                                 capture_output=True, text=True, check=True)
            self.assertEqual((data_via_ancestor_link / "maps/downrush.map").read_bytes(), custom)

            # 4. EEXIST link() MUST NOT fall back to rename
            (data_via_ancestor_link / "maps/downrush.map").unlink()
            res = subprocess.run([str(exe), str(data_via_ancestor_link), str(fixtures), "eexist"],
                                 capture_output=True, text=True, check=True)
            self.assertFalse((data_via_ancestor_link / "maps/downrush.map").exists())

            # 5. Symlink AT data_root itself MUST still be refused
            root_link = td / "root_alias"
            root_link.symlink_to(real_home / "user/halo", target_is_directory=True)
            res = subprocess.run([str(exe), str(root_link), str(fixtures), "normal"],
                                 capture_output=True, text=True, check=True)
            self.assertIn("calls=0 maps=0", res.stdout)

    def test_timer_audio_ancestor_symlink_and_enotsup_rename_fallback(self):
        harness = r'''
#include <SDL3/SDL.h>
#include "timer_audio_download.h"
#include "update.h"
#undef renamex_np
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static const char *root, *fixtures, *mode;
static unsigned calls, clips;
static unsigned long long ticks;
int config_boolean(const char *name) { return !strcmp(name, "timer_audio.auto_download"); }
const char *platform_save_root(void) { return root; }
void platform_log(const char *format, ...) {
    va_list a; va_start(a, format); vfprintf(stderr, format, a); va_end(a); fputc('\n', stderr);
}
int SDL_CompareAndSwapAtomicInt(SDL_AtomicInt *v, int old, int next) {
    if (v->value != old) return 0; v->value = next; return 1;
}
SDL_Thread *SDL_CreateThread(int (*fn)(void *), const char *name, void *ctx) {
    static SDL_Thread t; (void)name; fn(ctx); return &t;
}
void SDL_DetachThread(SDL_Thread *t) { (void)t; }
const char *SDL_GetError(void) { return "stub"; }
uint64_t SDL_GetTicksNS(void) { return ++ticks; }
#if defined(__APPLE__)
int test_renamex_np(const char *src, const char *dst, unsigned flags) {
    (void)src; (void)dst; (void)flags;
    if (!strcmp(mode, "enotsup")) { errno = ENOTSUP; return -1; }
    return renameatx_np(AT_FDCWD, src, AT_FDCWD, dst, flags);
}
#endif
int update_download_limited(const char *url, const char *target, unsigned long long cap,
    update_progress_proc progress, void *ctx, char *err, int err_sz) {
    (void)progress; (void)ctx; (void)err; (void)err_sz;
    char source[2048];
    int manifest = strstr(url, "/current.json") != NULL;
    calls++;
    if (manifest) snprintf(source, sizeof(source), "%s/manifest.json", fixtures);
    else { clips++; snprintf(source, sizeof(source), "%s/%s", fixtures, strrchr(url, '/') + 1); }
    FILE *in = fopen(source, "rb"), *out = fopen(target, "wb");
    if (!in || !out) { if (in) fclose(in); if (out) fclose(out); return 0; }
    unsigned char buf[4096]; size_t n; unsigned long long total = 0;
    while ((n = fread(buf, 1, sizeof(buf), in)) > 0) {
        if (n > cap - total) { fclose(in); fclose(out); return 0; }
        fwrite(buf, 1, n, out); total += n;
    }
    fclose(in); fclose(out); return 1;
}
int main(int argc, char **argv) {
    if (argc != 4) return 2;
    root = argv[1]; fixtures = argv[2]; mode = argv[3];
    timer_audio_download_start();
    printf("calls=%u clips=%u\n", calls, clips);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-timer-ancestor-") as tmp:
            td = Path(tmp).resolve()
            (td / "SDL3").mkdir()
            (td / "SDL3/SDL.h").write_text(SDL_HEADER)
            (td / "harness.c").write_text(harness)
            (td / "sha-config.h").write_text("#define MBEDTLS_SHA256_C\n")
            mbed = ROOT / "port/third_party/mbedtls"
            extra = ["-Drenamex_np=test_renamex_np"] if sys.platform == "darwin" else []
            exe = compile_c(
                [ROOT / "port/linux/src/timer_audio_download.c", td / "harness.c",
                 mbed / "library/sha256.c", mbed / "library/platform_util.c"],
                td / "timer_dl",
                flags=("-std=c11", "-Wall", "-Wextra", "-Werror", "-D_GNU_SOURCE",
                       '-DMBEDTLS_CONFIG_FILE="sha-config.h"', *extra,
                       "-I", str(td), "-I", str(ROOT / "port/linux/src"),
                       "-I", str(mbed / "include"), "-I", str(mbed / "library")),
            )
            real_home = td / "var_home"
            (real_home / "user/saves").mkdir(parents=True)
            home_link = td / "home"
            home_link.symlink_to(real_home, target_is_directory=True)
            saves_via_ancestor = home_link / "user/saves"

            fixtures = td / "fixtures"
            fixtures.mkdir()
            wav = canonical_wav(22050, 1, b"\x01\x00" * 64)
            digest = hashlib.sha256(wav).hexdigest()
            files = []
            for cue in TIMER_CUES:
                (fixtures / f"{cue}.wav").write_bytes(wav)
                files.append({"cue": cue, "file_bytes": len(wav), "sha256": digest,
                              "object_key": f"audio/timer/sha256/{digest}/{cue}.wav"})
            (fixtures / "manifest.json").write_text(json.dumps({
                "schema_version": 1, "pack_id": "performance-timer-v1", "files": files,
            }))

            # Ancestor symlink + ENOTSUP fallback publishes cleanly
            res = subprocess.run([str(exe), str(saves_via_ancestor), str(fixtures), "enotsup"],
                                 capture_output=True, text=True, check=True)
            self.assertIn("calls=47 clips=46", res.stdout, res.stderr)
            self.assertTrue((saves_via_ancestor / "sounds/performance/timerbeep.wav").is_file())


@unittest.skipIf(sys.platform == "win32", "POSIX executable permission test")
@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class PosixUpdatePermissionsTests(unittest.TestCase):
    """Verify update_replace_file preserves/ensures 0755 executable permissions on Linux binaries."""

    def test_update_replace_file_sets_0755_on_elf_and_preserves_existing_mode(self):
        source = (ROOT / "port/linux/src/posix_update.c").read_text()
        # Extract update_replace_file and its helper file_looks_executable directly.
        helper = extract_function(source, "static int file_is_executable_image(")
        replace_fn = extract_function(source, "int update_replace_file(")
        harness = f'''
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
{helper}
{replace_fn}
int main(int argc, char **argv) {{
    if (argc != 4) return 2;
    return update_replace_file(argv[1], argv[2], argv[3]) ? 0 : 1;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-exec-mode-") as tmp:
            td = Path(tmp)
            src = td / "replace.c"
            src.write_text(harness)
            exe = compile_c([src], td / "replace", flags=("-std=gnu11", "-Wall", "-Wextra", "-Werror"))

            # 1. New ELF binary with mode 0600 gets chmod 0755
            new_elf = td / "new_halo"
            new_elf.write_bytes(b"\x7fELF\x01\x01\x01\x00" + b"\x00" * 32)
            os.chmod(new_elf, 0o600)
            target = td / "halo"
            backup = td / "halo.old"
            subprocess.run([str(exe), str(target), str(new_elf), str(backup)], check=True)
            self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o755)

            # 2. Replacing an existing 0755 executable preserves executable bit even for non-ELF bytes
            new_bin = td / "new_halo2"
            new_bin.write_bytes(b"updated binary payload")
            os.chmod(new_bin, 0o644)
            backup2 = td / "halo.old2"
            subprocess.run([str(exe), str(target), str(new_bin), str(backup2)], check=True)
            self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o755)

            # 3. Non-executable data file stays non-executable (0644)
            data_new = td / "readme.new"
            data_new.write_text("hello")
            os.chmod(data_new, 0o644)
            data_dst = td / "readme.txt"
            subprocess.run([str(exe), str(data_dst), str(data_new), str(td / "readme.old")], check=True)
            self.assertEqual(stat.S_IMODE(os.stat(data_dst).st_mode) & 0o111, 0)


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class XisoHeaderValidationTests(unittest.TestCase):
    """Verify xiso_extract_maps rejects PC v7 or corrupt ui.map before creating maps.partial or copying."""

    def test_xiso_extract_rejects_pc_v7_and_corrupt_ui_before_creating_partial(self):
        harness = r'''
#include <stdio.h>
#include "xiso.h"
int main(int argc, char **argv) {
    char error[512] = "";
    if (argc != 3) return 2;
    int ok = xiso_extract_maps(argv[1], argv[2], NULL, NULL, error, sizeof(error));
    printf("%d\n%s\n", ok, error);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-xiso-check-") as tmp:
            td = Path(tmp).resolve()
            (td / "main.c").write_text(harness)
            posix_src = (
                ROOT / "port/macos/host/posix_files.c"
                if sys.platform == "darwin"
                else ROOT / "port/linux/src/posix_files.c"
            )
            exe = compile_c(
                [td / "main.c", ROOT / "port/linux/src/xiso.c", posix_src],
                td / "xiso_test",
                flags=("-std=gnu11", "-Wall", "-Wextra", "-Werror", "-DHALO_MACOS",
                       "-I", str(ROOT / "port/linux/src")),
            )

            for label, kwargs in (
                ("pc_v7", {"ui_version": 7}),
                ("bad_magic", {"ui_magic": b"BAD!"}),
                ("bad_footer", {"ui_footer": b"NOPE"}),
            ):
                with self.subTest(case=label):
                    iso = td / f"{label}.iso"
                    iso.write_bytes(make_xiso(**kwargs))
                    dest = td / f"dest_{label}"
                    dest.mkdir()
                    res = subprocess.run([str(exe), str(iso), str(dest)], capture_output=True, text=True, check=True)
                    self.assertTrue(res.stdout.startswith("0\n"), res.stdout)
                    self.assertIn("original Xbox Halo cache", res.stdout)
                    self.assertEqual(list(dest.iterdir()), [], "Must not create maps.partial before validating ui.map")

            # Valid Xbox v5 succeeds (even with a non-probe build string)
            good = td / "good.iso"
            good.write_bytes(make_xiso(ui_version=5, build=b"01.08.15.1749"))
            dest_good = td / "dest_good"
            dest_good.mkdir()
            res = subprocess.run([str(exe), str(good), str(dest_good)], capture_output=True, text=True, check=True)
            self.assertTrue(res.stdout.startswith("1\n"), res.stdout)
            self.assertTrue((dest_good / "maps/ui.map").is_file())
            self.assertTrue((dest_good / "maps/a10.map").is_file())


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class RumbleAndGuestMiscTests(unittest.TestCase):
    """Test xinput_sdl.c main-thread rumble deduplication and guest_misc.c memset_pattern4/8/16."""

    def test_rumble_deduplicates_zero_writes_and_never_calls_sdl_off_thread(self):
        source = (ROOT / "port/linux/src/xinput_sdl.c").read_text()
        rumble_block = source[source.index("struct rumble_state"):source.index("/* ---------- mouse */")]
        set_state_fn = extract_function(source, "DWORD WINAPI XInputSetState(")
        harness = f'''
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
typedef unsigned short WORD;
typedef unsigned long DWORD;
typedef uint32_t Uint32;
typedef uint16_t Uint16;
typedef uint64_t Uint64;
typedef void *HANDLE;
typedef struct {{ int id; }} SDL_Gamepad;
typedef struct {{ struct {{ DWORD dwStatus; }} Header; struct {{ WORD wLeftMotorSpeed, wRightMotorSpeed; }} Rumble; }} XINPUT_FEEDBACK, *PXINPUT_FEEDBACK;
#define WINAPI
#define TRUE 1
#define FALSE 0
#define PORT_COUNT 4
#define ERROR_SUCCESS 0
#define ERROR_INVALID_PARAMETER 87
#define ERROR_DEVICE_NOT_CONNECTED 1167
static Uint64 fake_ticks = 1000;
static int rumble_calls;
static Uint16 last_low, last_high;
static Uint32 last_duration;
static SDL_Gamepad *last_pad;
static Uint64 SDL_GetTicks(void) {{ return fake_ticks; }}
static int SDL_RumbleGamepad(SDL_Gamepad *gp, Uint16 lo, Uint16 hi, Uint32 ms) {{
    rumble_calls++; last_pad = gp; last_low = lo; last_high = hi; last_duration = ms; return 1;
}}
static int controller_port(HANDLE h) {{ return (int)(intptr_t)h - 1; }}
{rumble_block}
{set_state_fn}
int main(void) {{
    SDL_Gamepad pad1 = {{1}}, pad2 = {{2}};
    XINPUT_FEEDBACK fb = {{0}};
    HANDLE dev = (HANDLE)(intptr_t)1;
    rumble_reset_port(0);

    /* 1. XInputSetState must NEVER call SDL_RumbleGamepad directly (thread-safe). */
    fb.Rumble.wLeftMotorSpeed = 0; fb.Rumble.wRightMotorSpeed = 0;
    for (int i = 0; i < 60; i++) {{
        assert(XInputSetState(dev, &fb) == ERROR_SUCCESS);
        assert(rumble_calls == 0);
        rumble_apply_port(0, &pad1);
        assert(rumble_calls == 0); /* 0 -> 0 produces zero USB/BT writes! */
        fake_ticks += 33;
    }}

    /* 2. Starting rumble sends once; keeping same non-zero rumble refreshes only after RUMBLE_REFRESH_MS. */
    fb.Rumble.wLeftMotorSpeed = 40000; fb.Rumble.wRightMotorSpeed = 20000;
    assert(XInputSetState(dev, &fb) == ERROR_SUCCESS);
    assert(rumble_calls == 0);
    rumble_apply_port(0, &pad1);
    assert(rumble_calls == 1 && last_low == 40000 && last_high == 20000 && last_duration == 100);
    fake_ticks += 16;
    rumble_apply_port(0, &pad1);
    assert(rumble_calls == 1); /* Too soon to refresh */
    fake_ticks += 50;
    rumble_apply_port(0, &pad1);
    assert(rumble_calls == 2); /* Keep-alive refresh */

    /* 3. Transitioning to (0, 0) sends ONE stop write, then stops completely. */
    fb.Rumble.wLeftMotorSpeed = 0; fb.Rumble.wRightMotorSpeed = 0;
    assert(XInputSetState(dev, &fb) == ERROR_SUCCESS);
    rumble_apply_port(0, &pad1);
    assert(rumble_calls == 3 && last_low == 0 && last_high == 0 && last_duration == 0);
    for (int i = 0; i < 60; i++) {{
        fake_ticks += 33;
        assert(XInputSetState(dev, &fb) == ERROR_SUCCESS);
        rumble_apply_port(0, &pad1);
    }}
    assert(rumble_calls == 3);

    /* 4. Reconnecting a new gamepad re-arms active rumble immediately. */
    fb.Rumble.wLeftMotorSpeed = 12345; fb.Rumble.wRightMotorSpeed = 0;
    assert(XInputSetState(dev, &fb) == ERROR_SUCCESS);
    rumble_apply_port(0, &pad1);
    assert(rumble_calls == 4 && last_pad == &pad1);
    rumble_apply_port(0, &pad2);
    assert(rumble_calls == 5 && last_pad == &pad2 && last_low == 12345);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-rumble-") as tmp:
            td = Path(tmp)
            src = td / "rumble.c"
            src.write_text(harness)
            exe = compile_c([src], td / "rumble", flags=("-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread"))
            res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_memset_pattern_4_8_16_exact_across_alignments_and_sizes(self):
        source = (ROOT / "port/android/guest/runtime/guest_misc.c").read_text()
        body = source[source.index("/* no_builtin: the loop"):source.index("void __stack_chk_fail")]
        harness = f'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t __attribute__((aligned(1), may_alias)) guest_unaligned_u32;
typedef uint64_t __attribute__((aligned(1), may_alias)) guest_unaligned_u64;
{body}
static void check_one(int width) {{
    unsigned char raw_pat[20];
    unsigned char actual[512], expected[512];
    for (int i = 0; i < 20; i++) raw_pat[i] = (unsigned char)(0xA1 + i * 13);
    for (int pat_off = 0; pat_off < 4; pat_off++) {{
        const unsigned char *pat = raw_pat + pat_off;
        for (int dst_off = 0; dst_off < 16; dst_off++) {{
            for (size_t size = 0; size <= 259; size++) {{
                memset(actual, 0x5A, sizeof(actual));
                memset(expected, 0x5A, sizeof(expected));
                for (size_t i = 0; i < size; i++)
                    expected[dst_off + i] = pat[i & (size_t)(width - 1)];
                if (width == 4) memset_pattern4(actual + dst_off, pat, size);
                else if (width == 8) memset_pattern8(actual + dst_off, pat, size);
                else memset_pattern16(actual + dst_off, pat, size);
                assert(memcmp(actual, expected, sizeof(actual)) == 0);
            }}
        }}
    }}
}}
int main(void) {{
    check_one(4);
    check_one(8);
    check_one(16);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-memset-pat-") as tmp:
            td = Path(tmp)
            src = td / "mp.c"
            src.write_text(harness)
            exe = compile_c([src], td / "mp", flags=("-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                                                     "-fsanitize=address,undefined"))
            res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


@unittest.skipIf(sys.platform == "win32", "POSIX memory_watch coalescing test")
@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class MemoryWatchCoalescingTests(unittest.TestCase):
    """Verify memory_watch.c coalesces contiguous mprotect runs and avoids per-frame sigaction syscalls."""

    def test_contiguous_mprotect_coalescing_and_periodic_begin_frame(self):
        source = (ROOT / "port/linux/src/memory_watch.c").read_text()
        protect_fn = extract_function(source, "void memory_watch_protect(")
        prepare_fn = extract_function(source, "void memory_watch_prepare_write(")
        begin_fn = extract_function(source, "void memory_watch_begin_frame(")
        harness = f'''
#include <assert.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define PLATFORM_CONTIGUOUS_BASE 0x80000000UL
#define PLATFORM_CONTIGUOUS_SIZE 0x00100000UL
#define WATCH_PAGE_SIZE 0x1000UL
#define WATCH_PAGE_COUNT (PLATFORM_CONTIGUOUS_SIZE / WATCH_PAGE_SIZE)
#define WATCH_HANDLER_RECHECK_INTERVAL 300UL
#define PROT_READ 1
#define PROT_WRITE 2
static unsigned char page_protected[WATCH_PAGE_COUNT];
static unsigned long page_generation[WATCH_PAGE_COUNT];
static volatile unsigned long current_generation = 1;
static BOOL watch_active = TRUE;
static volatile sig_atomic_t crash_chaining = 0;
static unsigned long watch_frame_counter = 0;
static int mprotect_calls, install_calls;
static unsigned long last_addr, last_len;
static int last_prot;
static BOOL platform_is_contiguous(const void *p) {{
    unsigned long a = (unsigned long)p;
    return a >= PLATFORM_CONTIGUOUS_BASE && a - PLATFORM_CONTIGUOUS_BASE < PLATFORM_CONTIGUOUS_SIZE;
}}
static unsigned long page_index(unsigned long address) {{
    return (address - PLATFORM_CONTIGUOUS_BASE) / WATCH_PAGE_SIZE;
}}
static int mprotect(void *addr, size_t len, int prot) {{
    mprotect_calls++; last_addr = (unsigned long)addr; last_len = (unsigned long)len; last_prot = prot; return 0;
}}
static BOOL crash_handlers_install(void) {{ install_calls++; crash_chaining = 0; return TRUE; }}
{protect_fn}
{prepare_fn}
{begin_fn}
int main(void) {{
    /* 16 contiguous pages -> ONE mprotect(PROT_READ) call of 64 KiB */
    memory_watch_protect(PLATFORM_CONTIGUOUS_BASE, 16 * WATCH_PAGE_SIZE);
    assert(mprotect_calls == 1 && last_addr == PLATFORM_CONTIGUOUS_BASE &&
           last_len == 16 * WATCH_PAGE_SIZE && last_prot == PROT_READ);

    /* Already protected -> ZERO mprotect calls */
    memory_watch_protect(PLATFORM_CONTIGUOUS_BASE, 16 * WATCH_PAGE_SIZE);
    assert(mprotect_calls == 1);

    /* Unprotect middle 4 pages -> ONE mprotect(PROT_READ|PROT_WRITE) of 16 KiB */
    memory_watch_prepare_write((void *)(PLATFORM_CONTIGUOUS_BASE + 4 * WATCH_PAGE_SIZE), 4 * WATCH_PAGE_SIZE);
    assert(mprotect_calls == 2 && last_addr == PLATFORM_CONTIGUOUS_BASE + 4 * WATCH_PAGE_SIZE &&
           last_len == 4 * WATCH_PAGE_SIZE && last_prot == (PROT_READ | PROT_WRITE));

    /* Prepare write across all 16 pages: skips already-writable middle 4, coalesces into 2 runs (0..3 and 8..15) */
    mprotect_calls = 0;
    memory_watch_prepare_write((void *)PLATFORM_CONTIGUOUS_BASE, 16 * WATCH_PAGE_SIZE);
    assert(mprotect_calls == 2 && last_addr == PLATFORM_CONTIGUOUS_BASE + 8 * WATCH_PAGE_SIZE &&
           last_len == 8 * WATCH_PAGE_SIZE);

    /* memory_watch_begin_frame: runs on frame 0, then silent for frames 1..299, re-checks on frame 300 */
    for (int f = 0; f < 300; f++)
        memory_watch_begin_frame();
    assert(install_calls == 1);
    memory_watch_begin_frame();
    assert(install_calls == 2);
    /* If crash_chaining is left set (foreign handler longjmp), next frame immediately reinstalls */
    crash_chaining = 1;
    memory_watch_begin_frame();
    assert(install_calls == 3 && crash_chaining == 0);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-mw-coalesce-") as tmp:
            td = Path(tmp)
            src = td / "mw.c"
            src.write_text(harness)
            exe = compile_c([src], td / "mw", flags=("-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror"))
            res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class XboxFilesLookupAndBouncePoolTests(unittest.TestCase):
    """Verify xbox_files.c tries exact-case stat before directory scan and reuses 256 KiB bounce buffers."""

    def test_exact_case_stat_skips_readdir_and_bounce_pool_reuses_buffers(self):
        source = (ROOT / "port/linux/src/xbox_files.c").read_text()
        translate_fn = extract_function(source, "void platform_translate_path(")
        pool_start = source.index("#define READ_BOUNCE_SIZE")
        pool_end = source.index("static BOOL write_at(")
        read_block = source[pool_start:pool_end]
        harness = f'''
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "posix.h"
typedef int BOOL;
typedef unsigned long DWORD;
typedef DWORD *LPDWORD;
typedef void *LPVOID;
#define TRUE 1
#define FALSE 0
#define ERROR_NOT_ENOUGH_MEMORY 8
static int scan_calls, malloc_calls, free_calls;
static const char *data_dir, *save_dir;
static const char *platform_data_root(void) {{ return data_dir; }}
static const char *platform_save_root(void) {{ return save_dir; }}
static void SetLastError(DWORD e) {{ (void)e; }}
static void platform_set_last_error_from_errno(int e) {{ (void)e; }}
static BOOL platform_is_contiguous(const void *p) {{ (void)p; return TRUE; }}
struct platform_file {{ int descriptor; char path[1024]; }};
static int stub_posix_stat(const char *path, struct posix_file_information *info) {{
    struct stat st; if (stat(path, &st) != 0) return -1;
    memset(info, 0, sizeof(*info)); return 0;
}}
static int stub_posix_make_directory(const char *path) {{ return mkdir(path, 0700); }}
static int stub_posix_find_ci(const char *dir, const char *name, char *out, unsigned long cap) {{
    (void)dir; (void)name; (void)out; (void)cap;
    scan_calls++;
    return 0;
}}
static void *counted_malloc(size_t n) {{ malloc_calls++; return malloc(n); }}
static void counted_free(void *p) {{ if (p) free_calls++; free(p); }}
#define posix_stat stub_posix_stat
#define posix_make_directory stub_posix_make_directory
#define posix_find_entry_case_insensitive stub_posix_find_ci
{translate_fn}
#define malloc counted_malloc
#define free counted_free
{read_block}
#undef malloc
#undef free
int main(int argc, char **argv) {{
    assert(argc == 3);
    data_dir = argv[1]; save_dir = argv[2];
    char out[1024];
    /* Exact-case d:\\maps\\ui.map must succeed with 0 opendir/readdir scans */
    platform_translate_path("d:\\\\maps\\\\ui.map", out, sizeof(out));
    assert(scan_calls == 0);
    /* Exact-case z:\\cache000.map must succeed with 0 scans */
    platform_translate_path("z:\\\\cache000.map", out, sizeof(out));
    assert(scan_calls == 0);
    /* Missing file falls back to case-insensitive scan once */
    platform_translate_path("d:\\\\maps\\\\MISSING.MAP", out, sizeof(out));
    assert(scan_calls == 1);

    /* Bounce pool allocates once and reuses across 20 reads into contiguous memory */
    int fd = open(out, O_RDONLY);
    (void)fd;
    char ui_path[1024];
    snprintf(ui_path, sizeof(ui_path), "%s/maps/ui.map", data_dir);
    struct platform_file pf = {{ .descriptor = open(ui_path, O_RDONLY) }};
    assert(pf.descriptor >= 0);
    unsigned char dest[4096];
    DWORD got = 0;
    for (int i = 0; i < 20; i++) {{
        assert(read_at(&pf, dest, sizeof(dest), &got, TRUE, 0));
        assert(got == sizeof(dest));
    }}
    close(pf.descriptor);
    assert(malloc_calls == 1 && free_calls == 0);
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(prefix="halo-xbox-files-") as tmp:
            td = Path(tmp).resolve()
            (td / "data/maps").mkdir(parents=True)
            (td / "data/maps/ui.map").write_bytes(b"\xAB" * 4096)
            (td / "saves/z").mkdir(parents=True)
            (td / "saves/z/cache000.map").write_bytes(b"\xCD" * 64)
            src = td / "xf.c"
            src.write_text(harness)
            exe = compile_c(
                [src], td / "xf",
                flags=("-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-pthread",
                       "-I", str(ROOT / "port/linux/src")),
            )
            res = subprocess.run([str(exe), str(td / "data"), str(td / "saves")],
                                 capture_output=True, text=True, timeout=15)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
