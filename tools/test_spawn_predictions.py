"""Exercise the real forecast against known draws and changing 2v2 rosters."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.test_performance_variants import block

ROOT = Path(__file__).resolve().parents[1]

PROBE = r'''
#include <assert.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
typedef float real;
typedef int boolean;
typedef struct {real x,y,z;} real_point3d;
#define TRUE 1
#define NONE (-1)
#define VALID_INDEX(i,n) ((unsigned)(i)<(n))
#define NUMBEROF(a) (sizeof(a)/sizeof(*(a)))
#define csmemset memset
#define MAXIMUM_OBJECT_NAMES_PER_SCENARIO 512
#define __PERFORMANCE_VARIANT_H
/* OPTIONS */
#include "spawn_ratings.h"
struct player_datum {long team_index,unit_index; int quit_out_of_game;};
static struct player_datum roster[]={{0,0,0},{0,1,0},{1,2,0},{1,3,0}};
static real_point3d origins[]={{0,0,0},{1,0,0},{20,0,0},{30,0,0}};
static int size=1,teams=1,vehicle=0;
struct data_iterator {int datum_index;};
#define data_iterator_new(it,data) ((it)->datum_index=-1)
static void *data_iterator_next(struct data_iterator *it) {
    return ++it->datum_index<size?&roster[it->datum_index]:NULL;
}
static void object_get_origin(int index, real_point3d *out) {*out=origins[index];}
static real distance3d(real_point3d const *a,real_point3d const *b) {
    return hypotf(hypotf(a->x-b->x,a->y-b->y),a->z-b->z);
}
enum {game_engine_slayer=2};
static struct {int type;} engine={2},*game_engine=&engine;
static int game_engine_has_teams(void){return teams;}
static int game_engine_showing_postgame(void){return 0;}
static int game_engine_running(void){return 1;}
struct scenario {struct {int count;} players;};
static struct scenario map={{3}};
static struct scenario *global_scenario_get(void){return &map;}
struct player_starting_location {real_point3d position;short game_types[4];};
static struct player_starting_location map_starts[]={
    {{1,0,0},{2}},{{10,0,0},{2}},{{0,0,1},{1}},{{21,0,0},{2}},{{31,0,0},{2}}};
#define TAG_BLOCK_GET_ELEMENT(block,i,type) (&map_starts[i])
static int match_game_type(int type,int n,short const *modes){return n==4 && modes[0]==type;}
static int nearby_vehicle(struct player_starting_location const *start){return vehicle && start==map_starts;}
#include "spawn_predictions.inc"

int main(void) {
    /* W=16 versus W=1. The smaller uniform draw wins 1/32 of the time. */
    spawn_predictions_update(PERFORMANCE_SPAWN_FLAGS);
    const struct spawn_forecast *f=spawn_predictions_get(0,0);
    assert(f && !spawn_predictions_get(0,1));
    assert(f->best[0].position.x==1 && f->best[0].probability==31.0f/32);
    assert(f->nearby==31.0f/32 && f->best[1].probability==1.0f/32);
    vehicle=1;
    spawn_predictions_update(PERFORMANCE_SPAWN_FLAGS);
    assert(f->best[0].position.x==10 && f->nearby==0);
    vehicle=0;
    assert(spawn_distance_rating(1,2,1,1)==0 && spawn_distance_rating(1,5,1,1)==1);
    assert(spawn_distance_rating(1,3.5f,1,1)==0.5f);
    assert(spawn_distance_rating(1,0,1,0)==0 && spawn_distance_rating(1,.25f,1,0)==.1f);
    assert(spawn_add_friendly(0,.999f)==0 && spawn_add_friendly(0,6)==0);

    size=4; map.players.count=5;
    struct player_datum saved[4];
    memcpy(saved,roster,sizeof(saved));
    spawn_predictions_update(PERFORMANCE_SPAWN_FLAGS);
    /* Ally standing on start 1 is excluded. Each living opponent vetoes
       one of the two far starts. Swapping viewer changes the forecast. */
    assert(!memcmp(saved,roster,sizeof(saved)));
    assert(f->best[0].probability==31.0f/32);
    assert(spawn_predictions_get(1,0)->best[0].position.x==10);
    const struct spawn_forecast *e=spawn_predictions_get(0,1);
    assert(e && e->best[0].probability==e->best[1].probability);
    assert(e->best[0].position.x==21 && e->best[1].position.x==31);
    roster[3].unit_index=NONE;
    spawn_predictions_update(PERFORMANCE_SPAWN_FLAGS);
    assert(!spawn_predictions_get(3,0));
    assert(e->best[0].position.x==21 && e->best[0].probability>.92f);
    roster[2].unit_index=NONE;
    spawn_predictions_update(PERFORMANCE_SPAWN_FLAGS);
    assert(fabs(e->best[0].probability-1.0/3)<1e-6);
    roster[3].quit_out_of_game=1;
    spawn_predictions_update(PERFORMANCE_SPAWN_FLAGS);
    assert(!spawn_predictions_get(0,0));
    size=1;
    spawn_predictions_update(0);
    assert(!spawn_predictions_get(0,0));
    teams=0;
    spawn_predictions_update(PERFORMANCE_SPAWN_FLAGS);
    assert(!spawn_predictions_get(0,0));
    teams=1; engine.type=1;
    spawn_predictions_update(PERFORMANCE_SPAWN_FLAGS);
    assert(!spawn_predictions_get(0,0));
}
'''


class SpawnPredictions(unittest.TestCase):
    def test_team_slayer_forecast(self):
        game = ROOT / "source/game"
        options = block((game / "performance_variant.h").read_text(), "enum\n") + ";"
        with tempfile.TemporaryDirectory() as directory:
            probe = Path(directory) / "spawn.c"
            probe.write_text(PROBE.replace("/* OPTIONS */", options))
            binary = probe.with_suffix(".exe")
            subprocess.run(["cc", "-std=c11", "-ffp-contract=off", "-Wall", "-Wextra", "-Werror", "-I", str(game),
                            str(probe), "-lm", "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True)
