"""The Forge camera: which way it looks, how it flies past walls, and how a piece tips."""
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
#include <string.h>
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
static real along(real_vector3d a, real_vector3d b) { return a.i * b.i + a.j * b.j + a.k * b.k; }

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
        assert(near(f.left.k, 0) && near(along(f.left, left), 1));
        assert(near(along(f.forward, f.left), 0) && near(along(f.forward, f.up), 0) && near(along(f.left, f.up), 0));
        assert(near(along(f.up, f.up), 1));
        /* Turning left goes left. Straight up or down is as far as it tips. */
        real_vector3d before = f.left;
        forge_look(&f, 0.2f, -0.7f);
        assert(along(f.forward, before) > 0);
        forge_look(&f, 0, 9);
        assert(f.forward.k > 0.99f && f.up.k > 0 && along(f.up, f.up) > 0.99f);
        forge_look(&f, 0, -20);
        assert(f.forward.k < -0.99f && f.up.k > 0);
    }
}

/* A room from 0 to 10 on each axis with a ramp of 45 degrees in one corner,
   and one more wall across another. */
static struct { real_vector3d n; real d; } planes[] = {
    {{1,0,0}, 0}, {{-1,0,0}, -10}, {{0,1,0}, 0}, {{0,-1,0}, -10}, {{0,0,1}, 0}, {{0,0,-1}, -10},
    {{-0.70710678f, 0, 0.70710678f}, -4.2426407f}, {{0.70710678f, 0.70710678f, 0}, 1.4142136f}
};
static real side(int i, real_point3d const *p) {
    return planes[i].n.i * p->x + planes[i].n.j * p->y + planes[i].n.k * p->z - planes[i].d;
}
static int open_at(real_point3d const *p) {
    for (int i = 0; i < 8; i++) if (side(i, p) <= 0) return 0;
    return 1;
}
static int wall_at(real_point3d const *p, real_vector3d const *way, real_vector3d *normal, real *t) {
    int hit = 0;
    *t = 1;
    for (int i = 0; i < 8; i++) {
        real towards = -along(*way, planes[i].n), at = towards > 0 ? side(i, p) / towards : 2;
        if (at >= 0 && at <= *t) { *t = at; *normal = planes[i].n; hit = 1; }
    }
    return hit;
}
static struct forge_space const room = {open_at, wall_at};

static struct forge_flight at(real x, real y, real z, real yaw, real pitch) {
    struct forge_flight f = {0};
    f.eye.x = x; f.eye.y = y; f.eye.z = z;
    forge_look(&f, yaw, pitch);
    return f;
}
static void run(struct forge_flight *f, real ahead, real left, real rise, real seconds, int rate) {
    for (int i = 0; i < seconds * rate; i++) {
        real_point3d was = f->eye;
        forge_fly(f, ahead, left, rise, 4, 1.f / rate, &room);
        real x = f->eye.x - was.x, y = f->eye.y - was.y, z = f->eye.z - was.z;
        assert(open_at(&f->eye) && sqrt(x * x + y * y + z * z) <= 4.01 / rate);
    }
}

static void flying(void) {
    real x, y;
    /* Full speed, and the same way in the same time at any frame rate. */
    struct forge_flight slow = at(2, 5, 5, 0, 0), fast = slow;
    run(&slow, 1, 0, 0, 1, 30);
    run(&fast, 1, 0, 0, 1, 240);
    assert(slow.eye.x > 5.5f && fabs(slow.eye.x - fast.eye.x) < 0.1 && near(slow.eye.y, 5) && near(slow.eye.z, 5));
    /* It stops soon after the stick does, and stays. */
    run(&fast, 0, 0, 0, 1, 240);
    assert(fast.velocity.i == 0 && fast.eye.x - slow.eye.x < 0.6f);
    /* A corner is no faster than straight ahead. Half a push is a quarter. */
    struct forge_flight f = at(5, 5, 5, 0, 0);
    run(&f, 1, 1, 0, 1, 60);
    assert(near(along(f.velocity, f.velocity), 16));
    f = at(5, 5, 5, 0, 0);
    run(&f, 0.5f, 0, 0, 1, 60);
    assert(near(f.velocity.i, 1));
    /* Rising is straight up wherever the view points. */
    f = at(5, 5, 2, 1, -1);
    run(&f, 0, 0, 1, 1, 60);
    assert(near(f.eye.x, 5) && near(f.eye.y, 5) && f.eye.z > 5);

    /* Looking down at the floor and pushing ahead glides along it, clear of
       it, without shaking. So does a wall, a ceiling and one across. */
    f = at(2, 5, 1, _pi / 2, -0.6f);
    run(&f, 1, 0, 0, 1, 60);
    assert(f.eye.y > 7 && near(f.eye.z, 0.1f) && near(f.eye.x, 2));
    f = at(5, 9, 5, _pi / 4 * 3, 0.4f);
    run(&f, 1, 0, 0, 1, 60);
    assert(near(f.eye.y, 9.9f) && f.eye.x < 3 && f.eye.z > 6);
    /* Head on it just stops, and the way back is free. */
    f = at(5, 9, 5, _pi / 2, 0);
    run(&f, 1, 0, 0, 2, 60);
    assert(near(f.eye.y, 9.9f) && near(f.eye.x, 5));
    run(&f, -1, 0, 0, 1, 60);
    assert(f.eye.y < 7);
    /* Up a ramp, into a corner, and through a narrowing one. */
    f = at(5, 5, 0.5f, 0, 0);
    run(&f, 1, 0, 0, 2, 60);
    assert(f.eye.x > 8 && f.eye.z > 2);
    f = at(1, 9, 9, _pi / 4 * 3, 0.5f);
    run(&f, 1, 0, 0, 3, 60);
    assert(near(f.eye.x, 0.1f) && near(f.eye.y, 9.9f) && near(f.eye.z, 9.9f));
    f = at(5, 5, 5, -_pi / 4 * 3, 0);
    run(&f, 1, 0, 0, 3, 60);
    assert(f.eye.x + f.eye.y > 2.1f && f.eye.x + f.eye.y < 2.2f);

    /* A stick reaches both ends in a corner, and the middle is still. */
    forge_stick(0, 0, &x, &y);
    assert(x == 0 && y == 0);
    forge_stick(23170, -23170, &x, &y);
    assert(near(x, 1) && near(y, -1));
    forge_stick(16384, 0, &x, &y);
    assert(near(x, 0.5f) && y == 0);
}

/* The game's own matrix4x3_rotation_from_angles, as a layout is placed. */
static real_vector3d placed(real_vector3d v, int turn, int pitch, int roll) {
    real step = 2 * _pi / 24, cy = cosf(turn * step), sy = sinf(turn * step), cp = cosf(pitch * step),
        sp = sinf(pitch * step), cr = cosf(roll * step), sr = sinf(roll * step);
    real_vector3d a = {cy * v.i - sy * v.j, sy * v.i + cy * v.j, v.k};
    real_vector3d b = {cp * a.i - sp * a.k, a.j, sp * a.i + cp * a.k};
    return (real_vector3d){b.i, cr * b.j - sr * b.k, sr * b.j + cr * b.k};
}

static void tipping(void) {
    /* From any side, up raises the far end and right lowers the right one. */
    for (int degrees = 0; degrees < 360; degrees += 10) {
        struct forge_flight f = at(5, 5, 5, degrees * _pi / 180, 0);
        for (int turn = 0; turn < 24; turn += 5) {
            unsigned char pitch = 0, roll = 0;
            /* the piece's own point that is at the far end, and at the right */
            real_vector3d far_end = placed(f.forward, -turn, 0, 0), right = placed(f.left, -turn, 0, 0);
            right.i = -right.i; right.j = -right.j;
            forge_tip(f.look.yaw, 1, 0, 24, &pitch, &roll);
            assert(placed(far_end, turn, pitch, roll).k > 0.15f && (pitch == 0) != (roll == 0));
            forge_tip(f.look.yaw, -1, 0, 24, &pitch, &roll);
            assert(!pitch && !roll);
            forge_tip(f.look.yaw, 0, 1, 24, &pitch, &roll);
            assert(placed(right, turn, pitch, roll).k < -0.15f && (pitch == 0) != (roll == 0));
        }
    }
}

int main(void) {
    looking();
    flying();
    tipping();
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
