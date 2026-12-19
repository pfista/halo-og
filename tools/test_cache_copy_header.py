"""Cache file precache blanks the slot header before copying and stops on write failure.

Exercises the real cache_files_precache_map_begin, cached_map_file_write_blank_header,
and cached_map_files_find_free_map from source/cache/cache_files_windows.c.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import function, mutated, read

ROOT = Path(__file__).resolve().parent.parent


def _extract_cache_parts(fault=None):
    source = read("source/cache/cache_files_windows.c")
    funcs = [
        "cached_map_files_find_free_map",
        "cached_map_file_write_blank_header",
        "cache_files_precache_map_begin",
    ]
    code = []
    for name in funcs:
        body = function(source, name)
        if fault == "no-blank" and name == "cache_files_precache_map_begin":
            body = mutated(body, "if (!cached_map_file_write_blank_header(map_file_index))", "if (0)")
        elif fault == "ignore-short-write" and name == "cached_map_file_write_blank_header":
            body = mutated(body, "written != sizeof(map_file->header)", "0")
        elif fault == "keep-closed-slot" and name == "cached_map_files_find_free_map":
            body = mutated(body, "map_file->file != INVALID_HANDLE_VALUE &&\n\t\t\t\t", "")
        code.append(body)
    return "\n\n".join(code)


HARNESS_C = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int boolean;
typedef void *HANDLE;
typedef struct { uint32_t low, high; } FILETIME;
typedef struct { unsigned long Offset, OffsetHigh; HANDLE hEvent; } OVERLAPPED;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define INVALID_HANDLE_VALUE ((HANDLE)(intptr_t)-1)
#define _error_silent 0
#define NUMBER_OF_CACHED_MAP_FILES 6
#define CHECK(c, m) do { if (!(c)) { fprintf(stderr, "FAIL: %s\n", m); exit(1); } } while (0)
#define match_assert(f, l, c) CHECK(c, #c)
#define match_vassert(f, l, c, m) CHECK(c, #c)

enum { _scenario_type_solo = 0, _scenario_type_multiplayer = 1, _scenario_type_main_menu = 2 };

struct cache_file_header {
    uint32_t header_signature;
    int32_t file_version;
    int32_t file_length;
    int32_t pad;
    int32_t tag_offset;
    int32_t tag_size;
    int32_t pad2[2];
    char name[32];
    char build_version[32];
    int16_t scenario_type;
    int16_t pad3;
    unsigned char rest[2048 - 100];
};
_Static_assert(sizeof(struct cache_file_header) == 2048, "header must be 2048 bytes");

struct cached_map_file {
    HANDLE file;
    struct cache_file_header header;
    FILETIME last_modification_date;
};

static struct {
    short open_map_file_index;
    boolean copy_in_progress;
    short copying_to_map_file_index;
    char copying_to_map_file_name[32];
    struct cached_map_file cached_map_files[NUMBER_OF_CACHED_MAP_FILES];
} cache_file_globals;

static unsigned char disk_headers[NUMBER_OF_CACHED_MAP_FILES][2048];
static int write_fail_slot = NONE;
static int write_short_slot = NONE;
static int write_calls = 0;
static int copy_begin_calls = 0;
static int copy_begin_slot = NONE;
static int steal_calls = 0;
static int damaged_media_calls = 0;
static struct cache_file_header dvd_header;

static struct cached_map_file *cached_map_file_get(short idx) {
    CHECK(idx >= 0 && idx < NUMBER_OF_CACHED_MAP_FILES, "valid slot");
    return &cache_file_globals.cached_map_files[idx];
}
static HANDLE cached_map_file_get_handle(short idx) { return cached_map_file_get(idx)->file; }
static long cached_map_file_get_size(short idx) { (void)idx; return 64 * 1024 * 1024; }
static void cached_map_file_invalidate(short idx) { cached_map_file_get(idx)->file = INVALID_HANDLE_VALUE; }
static int CompareFileTime(const FILETIME *a, const FILETIME *b) {
    uint64_t x = ((uint64_t)a->high << 32) | a->low;
    uint64_t y = ((uint64_t)b->high << 32) | b->low;
    return (x > y) - (x < y);
}
static const char *tag_name_strip_path(const char *s) { return s; }
static boolean cache_files_precache_map_loaded(const char *s) { (void)s; return FALSE; }
static boolean cache_file_read_header_from_dvd(const char *s, struct cache_file_header *out) {
    (void)s; *out = dvd_header; return TRUE;
}
static long cache_copy_buffer_size(boolean copy_map) { (void)copy_map; return 4096; }
static void *texture_cache_steal_memory(long size) { (void)size; steal_calls++; return (void *)0x1234; }
static void cache_file_get_map_path(const char *name, char *path) { strcpy(path, name); }
static void display_error_damaged_media(void) { damaged_media_calls++; }
static void error(int lvl, const char *fmt, ...) { (void)lvl; (void)fmt; }
static void cache_copy_begin(void *buf, long sz, HANDLE file, long max_sz, const char *path) {
    short slot = (short)((intptr_t)file - 100);
    (void)buf; (void)sz; (void)max_sz; (void)path;
    copy_begin_calls++;
    copy_begin_slot = slot;
    /* Disk header must already be blank before copy begins. */
    for (size_t i = 0; i < sizeof(disk_headers[slot]); i++)
        CHECK(disk_headers[slot][i] == 0, "disk header was not blanked before cache_copy_begin");
}
static int WriteFile(HANDLE file, const void *buf, unsigned long count, unsigned long *written, OVERLAPPED *ov) {
    short slot = (short)((intptr_t)file - 100);
    CHECK(slot >= 0 && slot < NUMBER_OF_CACHED_MAP_FILES, "valid write handle");
    CHECK(ov != NULL && ov->Offset == 0 && ov->OffsetHigh == 0, "positioned write at offset 0");
    write_calls++;
    if (slot == write_fail_slot) { *written = 0; return FALSE; }
    if (slot == write_short_slot) { *written = count - 1; return TRUE; }
    CHECK(count == sizeof(disk_headers[slot]), "full header write");
    memcpy(disk_headers[slot], buf, count);
    *written = count;
    return TRUE;
}

#include "under_test.inc"

static void reset(void) {
    memset(&cache_file_globals, 0, sizeof(cache_file_globals));
    cache_file_globals.open_map_file_index = NONE;
    cache_file_globals.copying_to_map_file_index = NONE;
    for (short i = 0; i < NUMBER_OF_CACHED_MAP_FILES; i++) {
        cache_file_globals.cached_map_files[i].file = (HANDLE)(intptr_t)(100 + i);
        cache_file_globals.cached_map_files[i].last_modification_date.low = (uint32_t)(i + 1);
        strcpy(cache_file_globals.cached_map_files[i].header.name, "oldmap");
        memset(disk_headers[i], 0xAB, sizeof(disk_headers[i]));
    }
    memset(&dvd_header, 0, sizeof(dvd_header));
    dvd_header.file_length = 1024 * 1024;
    dvd_header.scenario_type = _scenario_type_multiplayer;
    strcpy(dvd_header.name, "chillout");
    write_fail_slot = NONE;
    write_short_slot = NONE;
    write_calls = copy_begin_calls = steal_calls = damaged_media_calls = 0;
    copy_begin_slot = NONE;
}

int main(int argc, char **argv) {
    CHECK(argc == 2, "expected case");
    reset();

    if (!strcmp(argv[1], "blanks-before-copy")) {
        CHECK(cache_files_precache_map_begin("chillout", TRUE), "precache should start");
        CHECK(write_calls == 1 && copy_begin_calls == 1 && copy_begin_slot == 3, "expected slot 3 blanked and copied");
        CHECK(cache_file_globals.cached_map_files[3].header.name[0] == '\0', "in-memory header cleared");
        return 0;
    }
    if (!strcmp(argv[1], "short-write-stops-and-retries")) {
        write_short_slot = 3;
        CHECK(!cache_files_precache_map_begin("chillout", TRUE), "short write must stop precache");
        CHECK(copy_begin_calls == 0 && steal_calls == 0 && damaged_media_calls == 1, "must not start copy or steal memory");
        CHECK(cache_file_globals.cached_map_files[3].file == INVALID_HANDLE_VALUE, "failed slot must be invalidated");
        /* Next request skips invalidated slot 3 and uses slot 4. */
        CHECK(cache_files_precache_map_begin("chillout", FALSE), "retry should pick next writable slot");
        CHECK(copy_begin_calls == 1 && copy_begin_slot == 4, "retry must select slot 4");
        return 0;
    }
    if (!strcmp(argv[1], "failed-write-all-slots")) {
        write_fail_slot = 3;
        CHECK(!cache_files_precache_map_begin("chillout", FALSE), "failed write must return FALSE");
        CHECK(cache_file_globals.cached_map_files[3].file == INVALID_HANDLE_VALUE, "slot 3 invalidated");
        cache_file_globals.cached_map_files[4].file = INVALID_HANDLE_VALUE;
        cache_file_globals.cached_map_files[5].file = INVALID_HANDLE_VALUE;
        CHECK(cached_map_files_find_free_map(1024, _scenario_type_multiplayer) == NONE, "no writable slots left");
        return 0;
    }
    return 2;
}
"""


class CacheCopyHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc = shutil.which("clang") or shutil.which("cc")
        if not cls.cc:
            raise unittest.SkipTest("C compiler not available")

    def _run_case(self, case, fault=None):
        code = _extract_cache_parts(fault=fault)
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "under_test.inc").write_text(code, encoding="utf-8")
            src = td / "harness.c"
            exe = td / "harness"
            src.write_text(HARNESS_C, encoding="utf-8")
            comp = subprocess.run(
                [self.cc, "-std=c11", "-Wall", "-Wextra", "-fsanitize=address,undefined",
                 "-I", str(td), str(src), "-o", str(exe)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comp.returncode, 0, comp.stderr)
            return subprocess.run([str(exe), case], capture_output=True, text=True)

    def test_blanks_header_before_copy(self):
        res = self._run_case("blanks-before-copy")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_blanks_header_negative_control(self):
        res = self._run_case("blanks-before-copy", fault="no-blank")
        self.assertNotEqual(res.returncode, 0)

    def test_short_write_stops_and_retries_other_slot(self):
        res = self._run_case("short-write-stops-and-retries")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_short_write_negative_control(self):
        res = self._run_case("short-write-stops-and-retries", fault="ignore-short-write")
        self.assertNotEqual(res.returncode, 0)

    def test_closed_slot_skipped_negative_control(self):
        res = self._run_case("short-write-stops-and-retries", fault="keep-closed-slot")
        self.assertNotEqual(res.returncode, 0)

    def test_failed_write_all_slots(self):
        res = self._run_case("failed-write-all-slots")
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
