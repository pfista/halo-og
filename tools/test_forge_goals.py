"""The objectives a match is played on: the map's, a layout's, and made ones."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
#undef NDEBUG
#include <assert.h>
#include <string.h>
#include "forge_goals.c"

static struct forge_marker out[FORGE_MARKERS + 1];

static int kinds(int count, int type) {
    int i, n = 0;
    for (i = 0; i < count; i++) n += out[i].type == type;
    return n;
}
static struct forge_marker *find(int count, int type, int id) {
    for (int i = 0; i < count; i++) if (out[i].type == type && out[i].id == id) return out + i;
    return NULL;
}
static void put(struct forge_layout *l, unsigned asset, int mode, int x, int y, int value) {
    struct forge_piece *p = &l->pieces[l->count++];
    memset(p, 0, sizeof(*p));
    p->asset = (unsigned short)asset; p->mode = (unsigned char)mode; p->value = (unsigned char)value;
    p->x = x * FORGE_UNITS; p->y = y * FORGE_UNITS;
}

int main(void) {
    static struct forge_layout l;
    struct forge_marker map[] = {
        {1,1,0,0,MARKER_FLAG,0}, {9,9,0,0,MARKER_FLAG,1}, {2,2,0,0,MARKER_BALL,0}, {3,3,0,0,MARKER_BALL,1},
        {4,4,0,0,MARKER_GATE,0}, {5,5,0,0,MARKER_GATE,1}, {6,6,0,0,MARKER_HILL,0}, {7,7,0,0,MARKER_HILL,1},
        {8,8,0,0,MARKER_ENTRANCE,0}, {0,8,0,0,MARKER_EXIT,0}, {0,9,0,0,1,0}
    };
    int size = sizeof(map) / sizeof(map[0]), count;

    /* Without a layout, or with one that places no objective, the map as it is. */
    assert(forge_goals_merge(out, map, size, NULL, PLAY_CTF) == size && !memcmp(out, map, sizeof(map)));
    put(&l, 40, 0, 1, 1, 0);
    put(&l, FORGE_RED_START, 0, 1, 1, 0);
    assert(forge_goals_merge(out, map, size, &l, PLAY_CTF) == size && !memcmp(out, map, sizeof(map)));

    /* One team's flag moves. The other stays, and so does every other kind. */
    put(&l, FORGE_BLUE_FLAG, PLAY_CTF, 20, 0, 0);
    count = forge_goals_merge(out, map, size, &l, PLAY_CTF);
    assert(count == size && kinds(count, MARKER_FLAG) == 2);
    assert(find(count, MARKER_FLAG, 0)->x == 1 && find(count, MARKER_FLAG, 1)->x == 20);
    /* In a match of another kind the flags do not matter, and none is left. */
    assert(!find(forge_goals_merge(out, map, size, &l, PLAY_KING), MARKER_FLAG, 1));

    /* Placed gates are the whole track, in the order of the layout. */
    put(&l, FORGE_GATE, PLAY_RACE, 30, 0, 0);
    put(&l, FORGE_GATE, PLAY_RACE, 31, 0, 0);
    put(&l, FORGE_GATE, PLAY_RACE, 32, 0, 0);
    count = forge_goals_merge(out, map, size, &l, PLAY_RACE);
    assert(kinds(count, MARKER_GATE) == 3 && find(count, MARKER_GATE, 2)->x == 32);
    assert(forge_goal_order(&l, l.count - 1) == 2 && forge_goal_count(&l, FORGE_GATE) == 3);

    /* A hill becomes eight corners at its size. */
    put(&l, FORGE_HILL, PLAY_KING, 50, 50, 0);
    put(&l, FORGE_HILL, PLAY_KING, 60, 50, 6);
    count = forge_goals_merge(out, map, size, &l, PLAY_KING);
    assert(kinds(count, MARKER_HILL) == 16);
    assert(find(count, MARKER_HILL, 0)->x == 52 && find(count, MARKER_HILL, 1)->x == 63);

    /* Teleporters join the map's, on links of their own, in the types chosen. */
    put(&l, FORGE_ENTRANCE, 0, 70, 0, 0);
    put(&l, FORGE_EXIT, 0, 80, 0, 0);
    put(&l, FORGE_ENTRANCE, PLAY_CTF, 71, 0, 1);
    count = forge_goals_merge(out, map, size, &l, PLAY_RACE);
    assert(kinds(count, MARKER_ENTRANCE) == 2 && kinds(count, MARKER_EXIT) == 2);
    assert(find(count, MARKER_ENTRANCE, FORGE_LINK_BASE)->x == 70 && find(count, MARKER_EXIT, FORGE_LINK_BASE)->x == 80);
    assert(kinds(forge_goals_merge(out, map, size, &l, PLAY_CTF), MARKER_ENTRANCE) == 3);

    /* Limits: a team's second flag, too many hills, too many markers. */
    assert(forge_goals_fit(&l));
    put(&l, FORGE_BLUE_FLAG, PLAY_CTF, 1, 1, 0);
    assert(!forge_goals_fit(&l));
    l.count--;
    while (forge_goal_count(&l, FORGE_HILL) <= FORGE_MAXIMUM_HILLS) put(&l, FORGE_HILL, PLAY_KING, 1, 1, 0);
    assert(!forge_goals_fit(&l));
    static struct forge_marker full[FORGE_MARKERS + 1];
    full[0].type = MARKER_FLAG;
    for (int i = 0; i <= FORGE_MARKERS; i++) full[i].type = 1;
    assert(forge_goals_merge(out, full, FORGE_MARKERS, NULL, 0) == FORGE_MARKERS);
    assert(forge_goals_merge(out, full, FORGE_MARKERS + 1, NULL, 0) == -1);
    assert(forge_goals_merge(out, full, FORGE_MARKERS - 7, &l, PLAY_KING) == -1);

    /* A complete map is left alone in every type. */
    struct forge_start starts[24];
    for (int i = 0; i < 24; i++) {
        starts[i].x = (float)(i % 6 * 10); starts[i].y = (float)(i / 6 * 10); starts[i].z = 0;
        starts[i].team = i % 6 >= 3;
    }
    count = forge_goals_merge(out, map, size, NULL, 0);
    for (int mode = 0; mode <= PLAY_RACE; mode++) {
        assert(forge_goals_complete(out, count, starts, 24, mode) == count);
        assert(!memcmp(out, map, sizeof(map)));
    }

    /* An empty one gets a base for each team on its own side, balls, a hill
       and a loop of gates, all where players start. */
    count = forge_goals_complete(out, 0, starts, 24, PLAY_CTF);
    assert(count == 2 && find(count, MARKER_FLAG, 0)->x < 30 && find(count, MARKER_FLAG, 1)->x >= 30);
    assert(forge_goals_complete(out, 0, starts, 24, PLAY_ODDBALL) == 4 && find(4, MARKER_BALL, 3));
    assert(forge_goals_complete(out, 0, starts, 24, PLAY_KING) == 1 && find(1, MARKER_HILL, 0));
    count = forge_goals_complete(out, 0, starts, 24, PLAY_RACE);
    assert(count == 8);
    float turned = 0, x = 0, y = 0;
    for (int i = 0; i < 8; i++) { x += out[i].x / 8; y += out[i].y / 8; }
    for (int i = 0; i < 8; i++) {
        struct forge_marker *a = out + i, *b = out + (i + 1) % 8;
        assert(a->id == i && (a->x != b->x || a->y != b->y));
        turned += (a->x - x) * (b->y - y) - (a->y - y) * (b->x - x) > 0;
    }
    assert(turned == 8); /* always the same way round */

    /* Without teams, the two bases are far apart. A lone start still works. */
    for (int i = 0; i < 24; i++) starts[i].team = 0;
    count = forge_goals_complete(out, 0, starts, 24, PLAY_CTF);
    assert(count == 2 && (out[0].x != out[1].x || out[0].y != out[1].y));
    for (int mode = PLAY_CTF; mode <= PLAY_RACE; mode++) {
        assert(forge_goals_complete(out, 0, starts, 0, mode) == 0);
        count = forge_goals_complete(out, 0, starts, 1, mode);
        assert(mode == 2 ? !count : count >= 1);
    }
    /* A match opens on hill 0: a map that numbers from one is renumbered. */
    struct forge_marker hills[] = {{1,1,0,0,MARKER_HILL,2}, {2,2,0,0,MARKER_HILL,3}, {3,3,0,0,MARKER_HILL,2}};
    memcpy(out, hills, sizeof(hills));
    assert(forge_goals_complete(out, 3, starts, 24, PLAY_KING) == 3);
    assert(out[0].id == 0 && out[1].id == 3 && out[2].id == 0);
    return 0;
}
'''


class ForgeGoalTests(unittest.TestCase):
    def test_merge_limits_and_made_objectives(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "test.c"
            source.write_text(HARNESS)
            binary = Path(folder) / ("test.exe" if sys.platform == "win32" else "test")
            flags = [] if sys.platform == "win32" else ["-fsanitize=address,undefined"]
            subprocess.run([shutil.which("clang") or "cc", "-std=c11", "-Wall", "-Wextra", "-Werror", *flags,
                            "-iquote", str(ROOT / "port/linux/game"), str(source), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()
