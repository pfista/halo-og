"""Regression tests for HALO_RELEASE heap bypass and idle frame profiling.

Compiles the real source/cseries/debug_memory.c and source/cseries/profile.c
in both debug and HALO_RELEASE modes under ASan+UBSan.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

MEMORY_TEST_C = r"""
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned char boolean;
typedef unsigned char byte;
typedef unsigned short word;
typedef float real;
typedef uint32_t DWORD;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define STRINGIFY(x) #x
#define MATCH_FILE(f) (f)
#define MATCH_LINE(l) (l)

static void *system_malloc(size_t n) { return malloc(n); }
static void system_free(void *p) { free(p); }
static void *system_realloc(void *p, size_t n) { if (!n) { free(p); return NULL; } return realloc(p, n); }
static word local_random(void) { static word s = 1; s = (word)(s * 25173u + 13849u); return s; }

typedef struct { unsigned long dwAvailPhys; } MEMORYSTATUS;
static void GlobalMemoryStatus(MEMORYSTATUS *s) { s->dwAvailPhys = 64u * 1024u * 1024u; }

enum { _error_silent = 0, _error_log = 1 };
static int error_calls;
static char last_error[512];
static void error(long priority, const char *format, ...) {
    va_list ap;
    (void)priority;
    error_calls++;
    va_start(ap, format);
    vsnprintf(last_error, sizeof(last_error), format, ap);
    va_end(ap);
}
static int release_assert_calls;
static void release_assert_failed(char const *info, char const *file, long line, boolean fatal) {
    (void)info; (void)file; (void)line; (void)fatal;
    release_assert_calls++;
}
static void display_assert(char *info, char *file, long line, boolean fatal) {
    (void)info; (void)file; (void)line; (void)fatal;
    abort();
}
static void system_exit(long code) { (void)code; abort(); }
static void halt_and_catch_fire(void) { abort(); }

static char temporary[256];
static char *csprintf(char *buf, char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, 256, fmt, ap);
    va_end(ap);
    return buf;
}
static void *csmemset(void *p, long c, unsigned long n) { return memset(p, (int)c, n); }
static void *csmemcpy(void *d, const void *s, unsigned long n) { return memcpy(d, s, n); }
static long csstrcmp(const char *a, const char *b) { return strcmp(a, b); }
static void crc_new(unsigned long *crc) { *crc = 5381u; }
static void crc_checksum_buffer(unsigned long *crc, const void *buf, long size) {
    const unsigned char *p = (const unsigned char *)buf;
    for (long i = 0; i < size; i++) *crc = (*crc * 33u) ^ p[i];
}

#include "cseries_host.h"
#include "debug_memory_host.c"

int main(void) {
    debug_memory_manager_initialize();

    /* debug_malloc(clear=TRUE) zeroes memory in both debug and release modes. */
    unsigned char *z = (unsigned char *)debug_malloc(64, TRUE, __FILE__, __LINE__);
    assert(z != NULL);
    for (int i = 0; i < 64; i++) assert(z[i] == 0);

    /* match_malloc / match_realloc / match_free work, and realloc(ptr, 0) frees and returns NULL. */
    unsigned char *buf = (unsigned char *)match_malloc(__FILE__, __LINE__, 32);
    assert(buf != NULL);
    for (int i = 0; i < 32; i++) buf[i] = (unsigned char)(i + 1);
    buf = (unsigned char *)match_realloc(__FILE__, __LINE__, buf, 96);
    assert(buf != NULL);
    for (int i = 0; i < 32; i++) assert(buf[i] == (unsigned char)(i + 1));

    unsigned char *freed = (unsigned char *)match_realloc(__FILE__, __LINE__, buf, 0);
    assert(freed == NULL);

    /* debug_realloc(NULL, size) allocates cleanly. */
    void *from_null = debug_realloc(NULL, 16, __FILE__, __LINE__);
    assert(from_null != NULL);
    match_free(__FILE__, __LINE__, from_null);
    debug_free(z, __FILE__, __LINE__);

    debug_check_memory(__FILE__, __LINE__);
    debug_dump_memory();

#ifdef HALO_RELEASE
    /* Release build: match_assert calls release_assert_failed and continues. */
    match_assert(__FILE__, __LINE__, 0);
    assert(release_assert_calls == 1);
    /* Release build: match_malloc does NOT prepend a 0x20 debug_memory_header. */
    unsigned char *raw = (unsigned char *)match_malloc(__FILE__, __LINE__, 16);
    assert(raw != NULL);
    free(raw);
#endif
    return 0;
}
"""


@unittest.skipUnless(shutil.which("clang"), "clang required")
class ReleaseBuildTests(unittest.TestCase):
    def _compile_and_run(self, tmp, name, source, release):
        c_path = tmp / f"{name}.c"
        exe = tmp / name
        c_path.write_text(source, encoding="utf-8")
        cmd = [
            "clang",
            "-O1",
            "-g",
            "-fsanitize=address,undefined",
            "-fno-omit-frame-pointer",
            "-Wall",
            "-Wextra",
            "-Wno-unused-function",
            "-Wno-unused-parameter",
            "-Wno-unused-variable",
            "-Wno-format",
            "-Wno-format-security",
            "-Wno-sign-compare",
            "-Wno-for-loop-analysis",
            "-I",
            str(tmp),
            str(c_path),
            "-o",
            str(exe),
        ]
        if release:
            cmd.append("-DHALO_RELEASE")
        built = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        env = dict(os.environ)
        env.setdefault("ASAN_OPTIONS", "detect_leaks=0:abort_on_error=1")
        env.setdefault("UBSAN_OPTIONS", "halt_on_error=1:print_stacktrace=1")
        run = subprocess.run([str(exe)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_debug_memory_release_and_debug_modes(self):
        with tempfile.TemporaryDirectory(prefix="halo-release-mem-") as directory:
            tmp = Path(directory)
            # Extract the HALO_RELEASE / non-HALO_RELEASE assert & malloc macro sections from real cseries.h.
            cseries_h = (ROOT / "source/cseries/cseries.h").read_text(encoding="utf-8")
            assert_section = cseries_h[
                cseries_h.index("#ifdef HALO_RELEASE"):cseries_h.index("#define match_dassert(")
            ]
            alloc_section = cseries_h[
                cseries_h.index("#ifdef HALO_RELEASE", cseries_h.index("#ifndef BUILDING_CSERIES")):
                cseries_h.index("/* ---------- globals */")
            ]
            # Strip outer #endif belonging to #ifndef BUILDING_CSERIES.
            alloc_section = alloc_section.rsplit("#endif", 1)[0]
            (tmp / "cseries_host.h").write_text(
                "struct memory_status;\n"
                "void debug_memory_manager_initialize(void);\n"
                "void debug_check_memory(const char *file, long line);\n"
                "void debug_dump_memory(void);\n"
                "void debug_dump_memory_for_file(const char *file);\n"
                "void debug_dump_memory_by_file(void);\n"
                "void *debug_malloc(unsigned int size, boolean clear, const char *file, long line);\n"
                "void debug_free(void *pointer, const char *file, long line);\n"
                "void *debug_realloc(void *pointer, unsigned int size, const char *file, long line);\n"
                + assert_section
                + "\n"
                + alloc_section
                + "\n",
                encoding="utf-8",
            )
            debug_mem = (ROOT / "source/cseries/debug_memory.c").read_text(encoding="utf-8")
            # Strip 32-bit pointer size asserts and internal #includes so the real file compiles on 64-bit hosts.
            debug_mem = re.sub(r'#include\s+"[^"]+"\n', "", debug_mem)
            debug_mem = re.sub(r"typedef char debug_memory_\w+\[[^\]]*\];", "", debug_mem, flags=re.S)
            (tmp / "debug_memory_host.c").write_text(debug_mem, encoding="utf-8")

            for release in (True, False):
                with self.subTest(release=release):
                    self._compile_and_run(tmp, f"mem_{'rel' if release else 'dbg'}", MEMORY_TEST_C, release)

    def test_profile_idle_latch_and_first_active_frame(self):
        profile_test_c = r"""
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

typedef unsigned char boolean;
typedef unsigned char byte;
typedef float real;
#define __int64 long long
typedef union { long long QuadPart; } LARGE_INTEGER;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define MAXIMUM_WINDOWS 4
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define MATCH_FILE(f) (f)
#define MATCH_LINE(l) (l)
#define _vsnprintf vsnprintf
#define _snprintf snprintf
#define _stricmp strcasecmp
static short local_player_count(void) { return 1; }

static int qpc_calls;
static void QueryPerformanceFrequency(LARGE_INTEGER *f) { f->QuadPart = 1000000; }
static void QueryPerformanceCounter(LARGE_INTEGER *t) { t->QuadPart = ++qpc_calls * 1000; }

struct { long frame_index; } render;
struct { __int64 vertical_blank_index; } rasterizer_globals;
boolean global_frame_rate_throttle = FALSE;
boolean profile_graph = FALSE;
static void console_printf(boolean clear, const char *fmt, ...) { (void)clear; (void)fmt; }
static void *csmemset(void *p, long c, unsigned long n) { return memset(p, (int)c, n); }
static void *csmemcpy(void *d, const void *s, unsigned long n) { return memcpy(d, s, n); }
static long csstrcmp(const char *a, const char *b) { return strcmp(a, b); }
static unsigned long csstrlen(const char *s) { return (unsigned long)strlen(s); }
static char *csstrcpy(char *d, const char *s) { return strcpy(d, s); }
static char *csstrncat(char *a, const char *b, unsigned long n) { return strncat(a, b, n); }
static void display_assert(char *i, char *f, long l, boolean fatal) { (void)i; (void)f; (void)l; (void)fatal; abort(); }
static void system_exit(long code) { (void)code; abort(); }
static void halt_and_catch_fire(void) { abort(); }
#ifdef HALO_RELEASE
static void release_assert_failed(char const *i, char const *f, long l, boolean fatal) {
    (void)i; (void)f; (void)l; (void)fatal; abort();
}
#endif

#include "cseries_assert_host.h"
#include "profile_host.h"
#include "profile_host.c"

int main(void) {
    static struct profile_section test_section = { "test", NONE, TRUE, NONE };

    profile_initialize();
    profile_global_enable = FALSE;
    qpc_calls = 0;

    /* Idle frame: zero QPC calls and initialization_pending clears. */
    profile_frame_start();
    profile_tick_start();
    profile_tick_end();
    profile_render_start();
    profile_render_window_start(TRUE);
    profile_texture_start();
    profile_texture_end();
    /* Mid-frame flag flip must not fire texture timers on an idle frame. */
    profile_graph = TRUE;
    profile_texture_start();
    profile_texture_end();
    profile_graph = FALSE;
    profile_render_window_end();
    profile_render_end();
    profile_idle_start();
    profile_idle_end();
    profile_frame_end();

    assert(qpc_calls == 0);
    assert(!profile_globals.initialization_pending);

    /* First active frame: enter/exit registers section and balances stack_depth to 0. */
    profile_global_enable = TRUE;
    profile_frame_start();
    profile_tick_start();
    profile_enter(test_section);
    profile_exit(test_section);
    profile_tick_end();
    profile_render_start();
    profile_render_window_start(TRUE);
    profile_texture_start();
    profile_texture_end();
    profile_render_window_end();
    profile_render_end();
    profile_frame_end();

    assert(profile_globals.section_count == 1);
    assert(profile_globals.stack_depth == 0);
    assert(qpc_calls > 0);

    /* Symmetric profile_timebase_ticks == TRUE idle path clears initialization_pending with zero QPC calls. */
    profile_initialize();
    profile_global_enable = FALSE;
    profile_timebase_ticks = TRUE;
    qpc_calls = 0;
    profile_frame_start();
    profile_tick_start();
    profile_tick_end();
    profile_frame_end();
    assert(qpc_calls == 0);
    assert(!profile_globals.initialization_pending);
    return 0;
}
"""
        with tempfile.TemporaryDirectory(prefix="halo-release-profile-") as directory:
            tmp = Path(directory)
            cseries_h = (ROOT / "source/cseries/cseries.h").read_text(encoding="utf-8")
            assert_section = cseries_h[
                cseries_h.index("#ifdef HALO_RELEASE"):cseries_h.index("#define match_dassert(")
            ]
            (tmp / "cseries_assert_host.h").write_text(assert_section + "\n", encoding="utf-8")
            profile_h = (ROOT / "source/cseries/profile.h").read_text(encoding="utf-8")
            profile_h = re.sub(r"typedef char \w+_assert\[[^\]]*\];", "", profile_h, flags=re.S)
            (tmp / "profile_host.h").write_text(profile_h, encoding="utf-8")
            profile_c = (ROOT / "source/cseries/profile.c").read_text(encoding="utf-8")
            profile_c = re.sub(r'#include\s+[<"][^>"]+[>"]\n', "", profile_c)
            profile_c = re.sub(r"typedef char \w+_assert\[[^\]]*\];", "", profile_c, flags=re.S)
            (tmp / "profile_host.c").write_text(profile_c, encoding="utf-8")

            for release in (True, False):
                with self.subTest(release=release):
                    self._compile_and_run(tmp, f"prof_{'rel' if release else 'dbg'}", profile_test_c, release)


if __name__ == "__main__":
    unittest.main()
