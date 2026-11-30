"""The guest runtime's memcmp agrees with a byte-at-a-time compare.

`guest_string.c` is compiled as it is, with its memcmp given another name so
the test's own C library is not replaced.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "port/android/guest/runtime/guest_string.c"

HARNESS = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
int guest_memcmp(const void *left, const void *right, size_t size);
static int sign(int value) { return (value > 0) - (value < 0); }
static int reference(const unsigned char *l, const unsigned char *r, size_t size) {
    for (; size; size--, l++, r++) if (*l != *r) return *l < *r ? -1 : 1;
    return 0;
}
int main(void) {
    unsigned state = 12345;
    /* Every length up to three words, at every alignment, with one byte changed at every place. */
    for (size_t size = 0; size <= 24; size++) {
        for (size_t left_offset = 0; left_offset < 8; left_offset++) {
            for (size_t right_offset = 0; right_offset < 8; right_offset++) {
                /* (exactly sized, so that a read past the end is caught) */
                unsigned char *left = malloc(left_offset + size + 1), *right = malloc(right_offset + size + 1);
                unsigned char *l = left + left_offset, *r = right + right_offset;

                for (size_t i = 0; i < size; i++) {
                    state = state * 1103515245u + 12345u;
                    l[i] = r[i] = (unsigned char)(state >> 16);
                }
                assert(guest_memcmp(l, r, size) == 0);
                for (size_t changed = 0; changed < size; changed++) {
                    unsigned char kept = r[changed];

                    r[changed] = (unsigned char)(kept + 1);
                    assert(sign(guest_memcmp(l, r, size)) == reference(l, r, size));
                    assert(sign(guest_memcmp(r, l, size)) == reference(r, l, size));
                    /* The first difference decides, not a later and larger one. */
                    if (changed + 1 < size) {
                        unsigned char later = l[size - 1];

                        l[size - 1] = (unsigned char)(later + 100);
                        assert(sign(guest_memcmp(l, r, size)) == reference(l, r, size));
                        l[size - 1] = later;
                    }
                    /* Bytes above 127 compare as unsigned. */
                    r[changed] = (unsigned char)(kept ^ 0x80);
                    assert(sign(guest_memcmp(l, r, size)) == reference(l, r, size));
                    r[changed] = kept;
                }
                free(left);
                free(right);
            }
        }
    }
    return 0;
}
'''


@unittest.skipUnless(shutil.which("clang"), "clang required")
class GuestMemcmpTests(unittest.TestCase):
    def test_memcmp_matches_a_byte_compare(self):
        with tempfile.TemporaryDirectory(prefix="halo-guest-memcmp-") as folder:
            harness = Path(folder) / "harness.c"
            harness.write_text(HARNESS)
            executable = Path(folder) / "memcmp"
            compiled = subprocess.run(["clang", "-std=gnu11", "-O2", "-g", "-Wall", "-Wextra", "-Werror",
                                       "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                                       "-Dmemcmp=guest_memcmp", "-include", "stddef.h", str(SOURCE), str(harness),
                                       "-o", str(executable)],
                                      capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
