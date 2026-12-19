"""Campaign persistent storage reads leave other builds' saves intact.

Exercises the real game_state_open_persistent_storage,
game_state_read_header_from_persistent_storage,
game_state_read_from_persistent_storage, and
game_state_create_persistent_storage from source/saved games/game_state_xbox.c.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import function, mutated, read

ROOT = Path(__file__).resolve().parent.parent


def _extract_save_parts(fault=None):
    source = read("source/saved games/game_state_xbox.c")
    funcs = [
        "game_state_open_persistent_storage",
        "game_state_read_header_from_persistent_storage",
        "game_state_read_from_persistent_storage",
        "game_state_create_persistent_storage",
    ]
    code = []
    for name in funcs:
        body = function(source, name)
        if fault == "open-write-on-read" and name == "game_state_open_persistent_storage":
            body = mutated(body, "if (!writing)", "if (0)")
        elif fault == "delete-on-read-fail" and name == "game_state_read_header_from_persistent_storage":
            body = mutated(body, "/* port: a failed read leaves the save in place */", "delete_persistent_storage();")
        code.append(body)
    return "\n\n".join(code)


HARNESS_C = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned char byte;
typedef int boolean;
typedef void *HANDLE;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define INVALID_HANDLE_VALUE ((HANDLE)(intptr_t)-1)
#define INVALID_SET_FILE_POINTER ((unsigned long)-1)
#define GENERIC_READ 1u
#define GENERIC_WRITE 2u
#define OPEN_EXISTING 3u
#define OPEN_ALWAYS 4u
#define FILE_BEGIN 0u
#define GAME_STATE_FILE_SIZE (256u * 1024u)
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define _error_silent 0
#define CHECK(c, m) do { if (!(c)) { fprintf(stderr, "FAIL: %s\n", m); exit(1); } } while (0)
#define match_vassert(f, l, c, m) ((void)(m))
#define csprintf sprintf

static char temporary[512];
static byte fake_file[512 * 1024];
static unsigned long fake_size = 0;
static unsigned long fake_high = 0;
static unsigned long fake_pos = 0;
static boolean fake_exists = FALSE;
static boolean fail_reads = FALSE;
static int delete_calls = 0;
static int write_calls = 0;

static boolean game_state_get_persistent_storage_path(char *path) { strcpy(path, "profile/"); return TRUE; }
static void delete_persistent_storage(void) { delete_calls++; fake_exists = FALSE; fake_size = 0; }
static void error(int lvl, const char *fmt, ...) { (void)lvl; (void)fmt; }
static unsigned long GetLastError(void) { return 5; }
static void sound_idle(void) {}
static void crc_new(unsigned long *crc) { *crc = 0x12345678u; }
static void crc_checksum_buffer(unsigned long *crc, const void *buf, long size) {
    const byte *p = (const byte *)buf;
    for (long i = 0; i < size; i++) *crc = (*crc * 33u) ^ p[i];
}

static HANDLE CreateFileA(const char *path, unsigned long access, unsigned long share,
                          void *sec, unsigned long disp, unsigned long flags, HANDLE tmpl) {
    (void)path; (void)share; (void)sec; (void)flags; (void)tmpl;
    if (disp == OPEN_EXISTING && !fake_exists) return INVALID_HANDLE_VALUE;
    if (disp == OPEN_ALWAYS && !fake_exists) { fake_exists = TRUE; fake_size = 0; }
    fake_pos = 0;
    return (HANDLE)(intptr_t)(access == GENERIC_READ ? 10 : 20);
}
static unsigned long GetFileSize(HANDLE h, unsigned long *high) {
    (void)h;
    if (high) *high = fake_high;
    return fake_size;
}
static unsigned long SetFilePointer(HANDLE h, long dist, long *high, unsigned long method) {
    (void)h; (void)high; (void)method;
    fake_pos = (unsigned long)dist;
    return fake_pos;
}
static boolean SetEndOfFile(HANDLE h) { (void)h; fake_size = fake_pos; return TRUE; }
static boolean WriteFile(HANDLE h, const void *buf, unsigned long count, unsigned long *written, void *ov) {
    (void)ov;
    CHECK((intptr_t)h == 20, "WriteFile requires write handle");
    write_calls++;
    memcpy(fake_file + fake_pos, buf, count);
    fake_pos += count;
    if (fake_pos > fake_size) fake_size = fake_pos;
    *written = count;
    return TRUE;
}
static boolean ReadFile(HANDLE h, void *buf, unsigned long count, unsigned long *read_out, void *ov) {
    (void)h; (void)ov;
    if (fail_reads || fake_pos + count > fake_size) { *read_out = 0; return FALSE; }
    memcpy(buf, fake_file + fake_pos, count);
    fake_pos += count;
    *read_out = count;
    return TRUE;
}
static boolean CloseHandle(HANDLE h) { (void)h; return TRUE; }

#include "under_test.inc"

int main(int argc, char **argv) {
    CHECK(argc == 2, "expected case");

    if (!strcmp(argv[1], "other-build-save-untouched")) {
        byte header[64];
        unsigned long checksum = 0;
        boolean corrupted = TRUE;
        fake_exists = TRUE;
        fake_size = 128 * 1024; /* smaller save from another build */
        memset(fake_file, 0x5A, fake_size);

        CHECK(!game_state_read_header_from_persistent_storage(header, &checksum, sizeof(header), 1024, &corrupted),
              "other build save should not load");
        CHECK(!corrupted, "other build save should not report corruption");
        CHECK(fake_exists && fake_size == 128 * 1024, "other build save size must remain unchanged");
        CHECK(write_calls == 0 && delete_calls == 0, "read must not write or delete save");
        CHECK(fake_file[0] == 0x5A && fake_file[1024] == 0x5A, "other build save header must remain intact");
        return 0;
    }

    if (!strcmp(argv[1], "failed-read-preserves-save")) {
        byte header[64];
        byte body[1024];
        unsigned long checksum = 0;
        boolean corrupted = FALSE;
        fake_exists = TRUE;
        fake_size = GAME_STATE_FILE_SIZE;
        memset(fake_file, 0x3C, fake_size);
        fail_reads = TRUE;

        CHECK(!game_state_read_header_from_persistent_storage(header, &checksum, sizeof(header), sizeof(body), &corrupted),
              "failed header read should return FALSE");
        game_state_read_from_persistent_storage(body, sizeof(body));
        CHECK(fake_exists && delete_calls == 0 && write_calls == 0,
              "failed reads must leave savegame.bin untouched");
        return 0;
    }

    if (!strcmp(argv[1], "create-resizes-and-read-loads")) {
        byte header[64];
        unsigned long checksum = 0;
        boolean corrupted = TRUE;
        fake_exists = FALSE;
        game_state_create_persistent_storage("profile/");
        CHECK(fake_exists && fake_size == GAME_STATE_FILE_SIZE && write_calls == 1,
              "create should allocate expected size");

        /* Populate valid header + checksum. */
        memset(fake_file, 0x11, 1024);
        memset(fake_file, 0, sizeof(unsigned long));
        crc_new(&checksum);
        crc_checksum_buffer(&checksum, fake_file, 1024);
        memcpy(fake_file, &checksum, sizeof(checksum));

        CHECK(game_state_read_header_from_persistent_storage(header, (unsigned long *)header, sizeof(header), 1024, &corrupted),
              "matching save with valid checksum should load");
        CHECK(!corrupted, "valid save should not be flagged corrupted");
        return 0;
    }

    return 2;
}
"""


class PersistentStorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc = shutil.which("clang") or shutil.which("cc")
        if not cls.cc:
            raise unittest.SkipTest("C compiler not available")

    def _run_case(self, case, fault=None):
        code = _extract_save_parts(fault=fault)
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

    def test_other_build_save_left_intact(self):
        res = self._run_case("other-build-save-untouched")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_other_build_save_negative_control(self):
        res = self._run_case("other-build-save-untouched", fault="open-write-on-read")
        self.assertNotEqual(res.returncode, 0)

    def test_failed_read_preserves_save(self):
        res = self._run_case("failed-read-preserves-save")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_failed_read_negative_control(self):
        res = self._run_case("failed-read-preserves-save", fault="delete-on-read-fail")
        self.assertNotEqual(res.returncode, 0)

    def test_create_resizes_and_valid_save_loads(self):
        res = self._run_case("create-resizes-and-read-loads")
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
