"""The Forge camera: which way it looks, and that its horizon stays level."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CSERIES = r'''
#pragma once
#include <math.h>
#include <stddef.h>
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define TRUE 1
#define FALSE 0
'''
MATH = r'''
#pragma once
typedef float real;
#define _pi 3.14159265f
#define sine(a) ((real)sin(a))
#define cosine(a) ((real)cos(a))
typedef struct { real x, y, z; } real_point3d;
typedef struct { real i, j, k; } real_vector3d;
typedef struct { real yaw, pitch; } real_euler_angles2d;
static inline real_vector3d *vector3d_from_euler_angles2d(real_vector3d *v, real_euler_angles2d const *a) {
    v->i = cosf(a->yaw) * cosf(a->pitch); v->j = sinf(a->yaw) * cosf(a->pitch); v->k = sinf(a->pitch);
    return v;
}
'''
HARNESS = r'''
#undef NDEBUG
#include <assert.h>
#include <string.h>
#include "forge_flight.c"

static int near(real a, real b) { return fabs(a - b) < 0.001; }
static real dot(real_vector3d a, real_vector3d b) { return a.i * b.i + a.j * b.j + a.k * b.k; }

static void looking(void) {
    for (int degrees = 0; degrees < 360; degrees += 15) {
        struct forge_flight f = {0};
        real heading = degrees * _pi / 180;
        forge_look(&f, heading, 0);
        assert(near(f.forward.i, cosf(heading)) && near(f.forward.j, sinf(heading)) && near(f.forward.k, 0));
        /* Up is up from every heading, and it neither turns nor rolls the view. */
        real_vector3d left = f.left;
        forge_look(&f, 0, 0.7f);
        assert(near(f.forward.k, sinf(0.7f)) && f.up.k > 0);
        assert(near(atan2f(f.forward.j, f.forward.i), atan2f(sinf(heading), cosf(heading))) ||
            near(fabsf(atan2f(f.forward.j, f.forward.i)), _pi));
        assert(near(f.left.k, 0) && near(dot(f.left, left), 1));
        assert(near(dot(f.forward, f.left), 0) && near(dot(f.forward, f.up), 0) && near(dot(f.left, f.up), 0));
        assert(near(dot(f.up, f.up), 1));
        /* Turning left goes left. Straight up or down is as far as it tips. */
        real_vector3d before = f.left;
        forge_look(&f, 0.2f, -0.7f);
        assert(dot(f.forward, before) > 0);
        forge_look(&f, 0, 9);
        assert(f.forward.k > 0.99f && f.up.k > 0 && dot(f.up, f.up) > 0.99f);
        forge_look(&f, 0, -20);
        assert(f.forward.k < -0.99f && f.up.k > 0);
    }
}

int main(void) {
    looking();
    return 0;
}
'''


class ForgeFlightTests(unittest.TestCase):
    def test_flight(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "math").mkdir()
            (folder / "cseries.h").write_text(CSERIES)
            (folder / "math/real_math.h").write_text(MATH)
            source = folder / "test.c"
            source.write_text(HARNESS)
            binary = folder / ("test.exe" if sys.platform == "win32" else "test")
            flags = [] if sys.platform == "win32" else ["-fsanitize=address,undefined"]
            subprocess.run([shutil.which("clang") or shutil.which("cc") or "gcc", "-std=gnu11", "-g", *flags,
                            "-I", str(folder), "-I", str(ROOT / "port/linux/game"), str(source),
                            "-o", str(binary), *([] if sys.platform == "win32" else ["-lm"])], check=True)
            subprocess.run([str(binary)], check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
