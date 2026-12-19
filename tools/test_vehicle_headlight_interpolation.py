"""Regression tests for Smooth Motion vehicle headlight attachment poses."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import function, mutated, read


def compile_and_run(source):
    with tempfile.TemporaryDirectory(prefix="halo-vehicle-light-") as directory:
        c_path = Path(directory) / "fixture.c"
        exe = Path(directory) / "fixture"
        c_path.write_text(source, encoding="utf-8")
        built = subprocess.run(
            [
                "clang",
                "-O1",
                "-g",
                "-fsanitize=address,undefined",
                "-fno-omit-frame-pointer",
                "-Wall",
                "-Wextra",
                "-Wno-unused-function",
                "-Wno-unused-parameter",
                "-Werror",
                str(c_path),
                "-o",
                str(exe),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if built.returncode != 0:
            raise AssertionError(f"compile failed:\n{built.stdout}\n{built.stderr}")
        env = dict(os.environ)
        env.setdefault("ASAN_OPTIONS", "detect_leaks=0:abort_on_error=1")
        env.setdefault("UBSAN_OPTIONS", "halt_on_error=1:print_stacktrace=1")
        return subprocess.run([str(exe)], env=env, capture_output=True, text=True, timeout=30)


@unittest.skipUnless(shutil.which("clang"), "clang required")
class VehicleHeadlightInterpolationTests(unittest.TestCase):
    def _fixture(self, lights_text):
        helper = function(lights_text, "light_get_attachment_pose")
        preprocess = function(lights_text, "lights_preprocess_scene")
        return f"""
#include <assert.h>
#include <stdint.h>
#include <string.h>

typedef unsigned char boolean;
typedef unsigned char byte;
typedef float real;
typedef struct {{ real x, y, z; }} real_point3d;
typedef struct {{ real i, j, k; }} real_vector3d;
typedef struct {{ real red, green, blue; }} real_rgb_color;
typedef struct {{ real a; real_rgb_color rgb; }} real_argb_color;
typedef struct {{
    real scale;
    real_vector3d forward, left, up;
    real_point3d position;
}} real_matrix4x3;
struct object_marker {{ real_matrix4x3 matrix; }};

#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define MAXIMUM_RENDERED_LIGHTS 8
#define MAXIMUM_LENS_FLARES_PER_LIGHT 4
#define LENS_FLARE_FIRST_PERSON_MARKER_FLAG 0x80
#define FLAG(b) (1u << (b))
#define TEST_FLAG(flags, bit) (((flags) & FLAG(bit)) != 0)
#define SET_FLAG(flags, bit, val) do {{ if (val) (flags) |= FLAG(bit); else (flags) &= ~FLAG(bit); }} while (0)
#define DATUM_INDEX_TO_ABSOLUTE_INDEX(i) ((i) & 0xffff)
#define DATUM_INDEX_TO_IDENTIFIER(i) (((i) >> 16) & 0xffff)
#define match_assert(f, l, c) assert(c)
#define profile_enter(s) ((void)0)
#define profile_exit(s) ((void)0)

enum {{
    _object_type_biped = 0,
    _object_type_vehicle = 1,
    _object_type_weapon = 2,
    _object_type_scenery = 6,
}};
#define _object_mask_unit (FLAG(_object_type_biped) | FLAG(_object_type_vehicle))
enum {{
    _point_light_dynamic_bit = 0,
    _point_light_attached_to_first_person_weapon_bit = 1,
}};
enum {{
    _light_definition_is_first_person_flashlight_bit = 0,
    _light_definition_dont_fade_active_camouflage_bit = 1,
}};

struct point_light_definition {{
    unsigned long flags;
    real radius;
    real radius_modifier_lower_bound;
    real radius_modifier_upper_bound;
    unsigned long color_interpolation_flags;
    real_argb_color color_lower_bound;
    real_argb_color color_upper_bound;
    real transition_duration;
    short falloff_function;
    struct {{ long index; }} lens_flare;
}};

struct light_datum {{
    unsigned long flags;
    long definition_index;
    long object_index;
    long parent_light_index;
    short attachment_marker_index;
    short function_index;
    short color_function_index;
    real intensity_scale;
    real radius;
    real_rgb_color color;
    real_point3d position;
    real_vector3d forward;
    real_vector3d up;
    short rasterizer_light_index;
    long cluster_reference;
}};

struct object_datum {{
    struct {{
        short type;
        long parent_object_index;
        real_rgb_color outgoing_change_colors[4];
    }} object;
}};

struct unit_datum {{
    struct {{ real active_camouflage; }} unit;
}};

struct rasterizer_light_submit_parameters {{
    struct point_light_definition *definition;
    real_point3d position;
    real_vector3d forward;
    real_vector3d up;
    real radius;
    real_rgb_color color;
}};

struct rasterizer_lens_flare_submit_parameters {{
    void *definition;
    uint32_t compressed_light_color;
    int8_t compressed_light_scale;
    byte compressed_window_index;
    short light_index;
    short light_identifier;
    real_point3d position;
    int32_t compressed_direction;
    int32_t compressed_up;
    short lens_flare_index;
}};

static struct {{
    short scene_point_light_count;
    long scene_point_lights[MAXIMUM_RENDERED_LIGHTS];
    short queued_lens_flare_count;
    struct rasterizer_lens_flare_submit_parameters queued_lens_flares[4];
}} lights_globals;

static struct {{
    short rendered_cluster_count;
    short window_index;
}} render;

static int light_data_dummy;
static void *light_data = &light_data_dummy;
static int light_cluster_partition;
static short debug_rasterizer_light_count;
static const real_rgb_color white_color = {{ 1.f, 1.f, 1.f }};
static const real_rgb_color *global_real_rgb_white = &white_color;

static struct light_datum mock_light;
static struct point_light_definition mock_def;
static struct object_datum mock_object;
static struct unit_datum mock_unit;
static struct object_marker mock_marker;
static short mock_marker_return = 1;
static int mock_interp_enabled = 1;
static int marker_queries = 0;
static struct rasterizer_light_submit_parameters last_submitted;
static int submit_count = 0;

static int halo_interpolation_enabled(void) {{ return mock_interp_enabled; }}
static long game_time_get(void) {{ return 100; }}
static long data_next_index(void *d, long idx) {{ (void)d; return idx == NONE ? 0x00010000 : NONE; }}
static struct light_datum *light_get(long idx) {{ (void)idx; return &mock_light; }}
static struct point_light_definition *light_definition_get(long idx) {{ (void)idx; return &mock_def; }}
static struct object_datum *object_try_and_get(long idx) {{ (void)idx; return &mock_object; }}
static struct object_datum *object_get(long idx) {{ (void)idx; return &mock_object; }}
static struct unit_datum *unit_get(long idx) {{ (void)idx; return &mock_unit; }}
static long object_get_ultimate_parent(long idx) {{ return idx; }}
static void object_get_function_value(long obj, short fn, real *out) {{ (void)obj; (void)fn; *out = 1.f; }}
static char const *object_get_attachment_marker_name(long obj, short idx) {{ (void)obj; (void)idx; return "headlight"; }}
static short object_get_marker_by_name(long obj, char const *name, struct object_marker *out, short max) {{
    (void)obj; (void)name; (void)max;
    marker_queries++;
    if (mock_marker_return > 0) out[0] = mock_marker;
    return mock_marker_return;
}}
static boolean first_person_weapon_center_flashlight(long obj, real_point3d *p, real_vector3d *f, real_vector3d *u) {{
    (void)obj; (void)p; (void)f; (void)u;
    return FALSE;
}}
static boolean first_person_weapon_adjust_light(long obj, char const *n, real_point3d *p, real_vector3d *f, real_vector3d *u) {{
    (void)obj; (void)n; (void)p; (void)f; (void)u;
    return FALSE;
}}
static short first_person_weapon_get_marker_by_name_render(long obj, char const *n, struct object_marker *m, short max) {{
    (void)obj; (void)n; (void)m; (void)max;
    return 0;
}}
static void cluster_partition_disconnect(int *p, long i, long *r) {{ (void)p; (void)i; (void)r; }}
static void datum_delete(void *d, long i) {{ (void)d; (void)i; }}
static void light_disconnect_from_map(long i) {{ (void)i; }}
static void light_reconnect_to_map(long i) {{ (void)i; }}
static void light_marker_begin(void) {{}}
static void light_marker_end(void) {{}}
static void rasterizer_lights_begin(void) {{}}
static void rasterizer_lights_end(void) {{}}
static void rasterizer_lens_flare_submit_for_cluster(short c) {{ (void)c; }}
struct rendered_cluster {{ short cluster_index; }};
static struct rendered_cluster *rendered_cluster_get(short i) {{
    static struct rendered_cluster c;
    (void)i;
    return &c;
}}
static short cluster_get_first_light(short c) {{ (void)c; return NONE; }}
static short cluster_get_next_light(short c) {{ (void)c; return NONE; }}
static void light_get_bounding_sphere(long i) {{ (void)i; }}
static boolean light_unmarked(long i) {{ (void)i; return TRUE; }}
static void light_mark(long i) {{ (void)i; }}
static short structure_visibility_find_objects(long *out, short max, void *a, void *b, void *c, void *d, void *e) {{
    (void)max; (void)a; (void)b; (void)c; (void)d; (void)e;
    out[0] = 0x00010000;
    return 1;
}}
static void render_debug_light(long i) {{ (void)i; }}
static void rgb_colors_interpolate_and_scale(real_rgb_color *out, unsigned long f, const real_argb_color *lo,
                                             const real_argb_color *hi, const real_rgb_color *s, real t) {{
    (void)f; (void)lo; (void)hi; (void)s; (void)t;
    *out = (real_rgb_color){{ 1.f, 1.f, 1.f }};
}}
static void rgb_colors_interpolate(real_rgb_color *out, unsigned long f, const real_rgb_color *lo,
                                   const real_rgb_color *hi, real t) {{
    (void)f; (void)lo; (void)hi; (void)t;
    *out = (real_rgb_color){{ 1.f, 1.f, 1.f }};
}}
static real transition_function_evaluate(short fn, real t) {{ (void)fn; return t; }}
static short rasterizer_light_submit(struct rasterizer_light_submit_parameters const *p) {{
    last_submitted = *p;
    submit_count++;
    return 0;
}}
static void *lens_flare_definition_get(long i) {{ (void)i; return NULL; }}
static uint32_t real_a_rgb_color_to_pixel32(real a, real_rgb_color const *c) {{ (void)a; (void)c; return 0; }}
static int8_t compress_real_to_int8(real v) {{ (void)v; return 0; }}
static int32_t compress_real_vector3d_to_int32_clamp(real_vector3d const *v) {{ (void)v; return 0; }}
static void rasterizer_lens_flare_submit(struct rasterizer_lens_flare_submit_parameters const *p) {{ (void)p; }}

{helper}
{preprocess}

static void reset_scene(short object_type) {{
    memset(&lights_globals, 0, sizeof(lights_globals));
    memset(&mock_light, 0, sizeof(mock_light));
    memset(&mock_def, 0, sizeof(mock_def));
    memset(&mock_object, 0, sizeof(mock_object));
    memset(&mock_unit, 0, sizeof(mock_unit));
    memset(&last_submitted, 0, sizeof(last_submitted));
    submit_count = 0;
    marker_queries = 0;

    mock_object.object.type = object_type;
    mock_object.object.parent_object_index = NONE;

    mock_def.radius = 10.f;
    mock_def.radius_modifier_lower_bound = 1.f;
    mock_def.radius_modifier_upper_bound = 1.f;
    mock_def.lens_flare.index = NONE;

    mock_light.flags = FLAG(_point_light_dynamic_bit);
    mock_light.object_index = 1;
    mock_light.parent_light_index = NONE;
    mock_light.color_function_index = NONE;
    mock_light.position = (real_point3d){{ 1.f, 2.f, 3.f }};
    mock_light.forward = (real_vector3d){{ 1.f, 0.f, 0.f }};
    mock_light.up = (real_vector3d){{ 0.f, 0.f, 1.f }};

    mock_marker.matrix.position = (real_point3d){{ 4.f, 5.f, 6.f }};
    mock_marker.matrix.forward = (real_vector3d){{ 0.f, 1.f, 0.f }};
    mock_marker.matrix.up = (real_vector3d){{ 0.f, 0.f, 1.f }};
    mock_marker_return = 1;
}}

int main(void) {{
    /* 1. Smooth Motion ON + vehicle headlight uses interpolated attachment pose. */
    mock_interp_enabled = 1;
    reset_scene(_object_type_vehicle);
    lights_preprocess_scene();
    assert(submit_count == 1 && marker_queries == 1);
    assert(last_submitted.position.x == 4.f && last_submitted.position.y == 5.f && last_submitted.position.z == 6.f);
    assert(last_submitted.forward.i == 0.f && last_submitted.forward.j == 1.f);
    assert(!TEST_FLAG(mock_light.flags, _point_light_attached_to_first_person_weapon_bit));

    /* 2. Smooth Motion OFF + vehicle headlight preserves stock Xbox tick pose. */
    mock_interp_enabled = 0;
    reset_scene(_object_type_vehicle);
    lights_preprocess_scene();
    assert(submit_count == 1 && marker_queries == 0);
    assert(last_submitted.position.x == 1.f && last_submitted.position.y == 2.f && last_submitted.position.z == 3.f);

    /* 3. Missing attachment marker falls back to tick pose rather than garbage. */
    mock_interp_enabled = 1;
    reset_scene(_object_type_vehicle);
    mock_marker_return = 0;
    lights_preprocess_scene();
    assert(submit_count == 1 && marker_queries == 1);
    assert(last_submitted.position.x == 1.f && last_submitted.position.y == 2.f && last_submitted.position.z == 3.f);

    /* 4. Non-vehicle scenery light stays on tick pose. */
    mock_interp_enabled = 1;
    reset_scene(_object_type_scenery);
    lights_preprocess_scene();
    assert(submit_count == 1 && marker_queries == 0);
    assert(last_submitted.position.x == 1.f && last_submitted.position.y == 2.f && last_submitted.position.z == 3.f);
    return 0;
}}
"""

    def test_vehicle_headlight_interpolation_and_negative_control(self):
        text = read("source/objects/object_lights.c")
        ok = compile_and_run(self._fixture(text))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        bad = mutated(
            text,
            "&& object->object.type == _object_type_vehicle)",
            "&& object->object.type == _object_type_vehicle && FALSE)",
        )
        self.assertNotEqual(compile_and_run(self._fixture(bad)).returncode, 0)


if __name__ == "__main__":
    unittest.main()
