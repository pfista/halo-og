"""A client's copy of a body keeps its pose with the body when the host moves it.

The four functions come from production `network_objects.c`, and the limp
body switch from `bipeds.c`. The object table and the mover are stubs that
record the order of what happens.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.test_performance_variants import block

ROOT = Path(__file__).resolve().parents[1]
NETWORK = ROOT / "port/linux/game/network_objects.c"
BIPEDS = ROOT / "source/units/bipeds.c"


def function(source, signature):
    return block(source[source.rindex(signature):], signature)


PREFIX = r'''
#include <assert.h>
#include <stddef.h>
typedef unsigned char boolean;
typedef float real;
typedef struct { real x,y,z; } real_point3d;
typedef struct { real i,j,k; } real_vector3d;
#define long int
#define TRUE 1
#define FALSE 0
#define FLAG(bit) (1u<<(bit))
#define TEST_FLAG(flags,bit) (((flags)&FLAG(bit))!=0)
#define SET_FLAG(flags,bit,value) ((flags)=(value) ? ((flags)|FLAG(bit)) : ((flags)&~FLAG(bit)))
enum { _object_do_not_recompute_node_matrices_bit=3 };
enum { _object_dead_bit=2 };
enum { _biped_airborne_bit=0, _biped_limp_body_physics_active_bit=5 };
enum { _biped_uses_limp_body_physics_bit=4 };
enum { _object_type_biped=0, _object_type_vehicle=1, _object_mask_biped=1 };
struct object_data {
    unsigned flags,damage_flags; real_point3d position; real_vector3d translational_velocity,angular_velocity;
};
struct biped_datum { int definition_index,type; struct object_data object; struct { unsigned flags; } biped; };
struct object_datum { int definition_index,type; struct object_data object; };
struct biped_definition { struct { unsigned flags; } biped; };
static struct biped_datum objects[4];
static struct biped_definition definitions[2]={{{FLAG(_biped_uses_limp_body_physics_bit)}},{{0}}};
static int moves,pose_fixed_at_move,corrections;
static struct object_datum *object_get(int index) { return (struct object_datum *)&objects[index]; }
static struct biped_datum *biped_get(int index) { assert(objects[index].type==_object_type_biped);return &objects[index]; }
static struct biped_definition *biped_definition_get(int index) { return &definitions[index]; }
static void *object_try_and_get_and_verify_type(int index,int mask) {
    if (index<0 || index>=4) return NULL;
    return (mask&(1<<objects[index].type)) ? &objects[index] : NULL;
}
static void object_set_position(int index,real_point3d const *position,real_vector3d const *forward,real_vector3d const *up) {
    (void)forward;(void)up;
    moves++;
    /* What matters is the pose's state at the moment the body is put somewhere. */
    pose_fixed_at_move=TEST_FLAG(objects[index].object.flags,_object_do_not_recompute_node_matrices_bit);
    objects[index].object.position=*position;
}
static void render_interpolation_correct_object(int index,real_vector3d const *offset) { (void)index;(void)offset;corrections++; }
'''

HARNESS = r'''
#undef long
static void rest(int index,int type,int definition,boolean dead) {
    objects[index]=(struct biped_datum){0};
    objects[index].type=type;objects[index].definition_index=definition;
    if (dead) objects[index].object.damage_flags=FLAG(_object_dead_bit);
    /* Lying limp: the pose stays where it is in the world. */
    objects[index].object.flags=FLAG(_object_do_not_recompute_node_matrices_bit);
    objects[index].biped.flags=FLAG(_biped_limp_body_physics_active_bit)|FLAG(_biped_airborne_bit);
    moves=corrections=0;pose_fixed_at_move=-1;
}
static boolean limp(int index) {
    return TEST_FLAG(objects[index].object.flags,_object_do_not_recompute_node_matrices_bit) &&
        TEST_FLAG(objects[index].biped.flags,_biped_limp_body_physics_active_bit);
}
int main(void) {
    real_point3d to={3,4,5};
    real_vector3d forward={1,0,0},up={0,0,1},velocity={0,0,2};

    /* The host moves a body lying limp: its pose is free before it is put there. */
    rest(0,_object_type_biped,0,TRUE);
    distributed_object_move(0,&to,&forward,&up,&velocity,NULL);
    assert(moves==1 && corrections==1 && pose_fixed_at_move==0 && !limp(0));
    assert(objects[0].object.position.x==3 && objects[0].object.translational_velocity.k==2);

    /* A living biped, a vehicle and a biped without limp bodies are moved as before. */
    rest(1,_object_type_biped,0,FALSE);
    distributed_object_move(1,&to,&forward,&up,NULL,NULL);
    assert(moves==1 && pose_fixed_at_move==1 && limp(1));
    rest(2,_object_type_vehicle,0,TRUE);
    distributed_object_move(2,&to,&forward,&up,NULL,NULL);
    assert(moves==1 && pose_fixed_at_move==1 && limp(2));
    rest(3,_object_type_biped,1,TRUE);
    distributed_object_move(3,&to,&forward,&up,NULL,NULL);
    assert(moves==1 && pose_fixed_at_move==1 && limp(3));

    /* A body the host has moving goes with it; one it has at rest is on the ground and stays limp. */
    rest(0,_object_type_biped,0,TRUE);
    distributed_body_set_at_rest(0,FALSE);
    assert(!limp(0) && TEST_FLAG(objects[0].biped.flags,_biped_airborne_bit));
    rest(0,_object_type_biped,0,TRUE);
    distributed_body_set_at_rest(0,TRUE);
    assert(limp(0) && !TEST_FLAG(objects[0].biped.flags,_biped_airborne_bit));

    /* The living and the vehicles keep their own word on both. */
    rest(1,_object_type_biped,0,FALSE);
    distributed_body_set_at_rest(1,TRUE);distributed_body_set_at_rest(1,FALSE);
    assert(limp(1) && TEST_FLAG(objects[1].biped.flags,_biped_airborne_bit));
    rest(2,_object_type_vehicle,0,TRUE);
    distributed_body_set_at_rest(2,TRUE);distributed_body_set_at_rest(2,FALSE);
    assert(limp(2) && TEST_FLAG(objects[2].biped.flags,_biped_airborne_bit));

    /* An object that is gone is no body. */
    assert(!distributed_body_get(-1) && !distributed_body_get(7));
    distributed_body_unfix_pose(-1);distributed_body_set_at_rest(-1,TRUE);
    return 0;
}
'''


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class LimpBodyMovesTests(unittest.TestCase):
    def test_a_moved_body_takes_its_pose_along(self):
        network = NETWORK.read_text()
        production = function(BIPEDS.read_text(), "void biped_stop_limp_body_physics(") + "\n" + "\n".join(
            function(network, signature) for signature in (
                "static struct biped_datum *distributed_body_get(",
                "static void distributed_body_unfix_pose(",
                "static void distributed_body_set_at_rest(",
                "static void distributed_object_move(",
            ))
        compiler = shutil.which("clang") or shutil.which("cc")
        with tempfile.TemporaryDirectory(prefix="halo-limp-body-") as folder:
            harness = Path(folder) / "harness.c"
            harness.write_text(PREFIX + production + HARNESS)
            executable = Path(folder) / "body"
            compiled = subprocess.run([compiler, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                                       "-Wno-unused-function", "-fsanitize=address,undefined",
                                       "-fno-sanitize-recover=undefined", str(harness), "-o", str(executable)],
                                      capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_way_a_client_places_a_body_frees_its_pose_first(self):
        network = NETWORK.read_text()
        reconcile = function(network, "boolean network_objects_reconcile(")
        self.assertLess(reconcile.index("distributed_body_unfix_pose(object_index);"),
                        reconcile.index("object_set_position(object_index, &blended"))
        states = function(network, "void network_objects_handle_states(")
        moving = states.index("distributed_body_unfix_pose(state->object_index);")
        self.assertLess(moving, states.index("/* (close enough where it is"))
        self.assertIn("if (!TEST_FLAG(state->flags, _distributed_object_at_rest_bit))", states[moving - 90:moving])
        self.assertIn("distributed_body_set_at_rest(state->object_index,", states)
        # Every direct placement in this file goes through one of the two guarded movers.
        self.assertEqual(network.count("object_set_position("), 2)


if __name__ == "__main__":
    unittest.main()
