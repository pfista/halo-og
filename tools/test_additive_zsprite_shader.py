#!/usr/bin/env python3
"""Tests for the OpenGL black additive z-sprite particle depth-lookup skip.

Verifies:
1. additive_zsprite_draw() in d3d8_gl.c and black_zsprite_adds_nothing() in
   nv2a_psh.c agree across desktop GLSL and Android GLES, preserving depth-map
   derivatives (dFdx/dFdy before discard before textureGrad) and z-sprite depth.
2. Every non-additive / extra-output / debug / border-emulation guard falls
   back to the ordinary lookup.
3. struct nv2a_pixel_shader_key remains 260 bytes and Metal MSL output is
   completely unchanged even if XGPU_PS_ADDITIVE_ZSPRITE_BIT is set.
"""

from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PORT = ROOT / "port/linux/src"


def extract_c_function(source: str, signature_prefix: str) -> str:
    start = source.index(signature_prefix)
    brace = source.index("{", start)
    depth = 0
    for idx in range(brace, len(source)):
        ch = source[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start : idx + 1]
    raise AssertionError(f"unterminated function {signature_prefix}")


HARNESS_C = r"""
#include <stdarg.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define XGPU_SHADER_STANDALONE 1
#include "xgpu_shader_standalone.h"

/* On 32-bit guest (unsigned long = 4 bytes) this struct must remain 260 bytes:
   57*4 + 4 + 5*4 + 4 + 4 = 260. Verify no field was added after coverage_alpha. */
_Static_assert(offsetof(struct nv2a_pixel_shader_key, coverage_alpha) ==
    offsetof(struct nv2a_pixel_shader_key, alpha_test_function) + sizeof(unsigned long) + 3,
    "nv2a_pixel_shader_key layout changed");
_Static_assert(sizeof(struct nv2a_pixel_shader_key) ==
    ((offsetof(struct nv2a_pixel_shader_key, coverage_alpha) + 1 + _Alignof(struct nv2a_pixel_shader_key) - 1) &
     ~(_Alignof(struct nv2a_pixel_shader_key) - 1)),
    "nv2a_pixel_shader_key must not grow past coverage_alpha");

enum {
    GL_ONE = 1,
    GL_FUNC_ADD = 0x8006,
    D3DTSS_MIPMAPLODBIAS = 19,
};

static struct {
    int blend;
    int blend_equation;
    int blend_source;
    int blend_destination;
    int color_mask;
    int depth_mask;
    int stencil_test;
    int stencil_write_mask;
} gl_state;

static struct {
    int visibility_test_active;
} device;

static DWORD D3D__TextureState[4][32];
static const char *test_debug_expression = "";
static BOOL test_debug_texture0 = FALSE;
static BOOL test_debug_flat = FALSE;

static const char *test_config_string(const char *name)
{
    if (strcmp(name, "debug.gpu_debug_expression") == 0)
        return test_debug_expression;
    return "";
}

static BOOL test_config_boolean(const char *name)
{
    if (strcmp(name, "debug.gpu_debug_texture0") == 0)
        return test_debug_texture0;
    if (strcmp(name, "debug.gpu_debug_flat") == 0)
        return test_debug_flat;
    return FALSE;
}

#define config_string test_config_string
#define config_boolean test_config_boolean

#include "xgpu_text_append.inc"
#include "nv2a_psh.c"

/* Pull additive_zsprite_draw() directly from port/linux/src/d3d8_gl.c. */
#include "additive_zsprite_draw.inc"

struct xgpu_capabilities xgpu_capabilities = { 1, "300 es" };

static int failures = 0;

#define CHECK(cond, msg) do { \
    if (!(cond)) { \
        fprintf(stderr, "FAIL line %d: %s\n", __LINE__, msg); \
        failures++; \
    } \
} while (0)

static void check_translation(struct nv2a_pixel_shader_key key, BOOL expect_early_out,
    const char *label)
{
    char *glsl;
    const char *grad, *discard, *lookup;

    if (additive_zsprite_draw(&key))
        key.coverage_alpha |= XGPU_PS_ADDITIVE_ZSPRITE_BIT;
    else
        key.coverage_alpha &= (unsigned char)~XGPU_PS_ADDITIVE_ZSPRITE_BIT;

    glsl = nv2a_pixel_shader_to_glsl(&key);
    CHECK(glsl != NULL, label);
    if (!glsl)
        return;

    grad = strstr(glsl, "dFdy(depth_uv)");
    discard = strstr(glsl, "if (all(equal(t0.rgb, vec3(0.0)))) discard;");
    lookup = strstr(glsl, "textureGrad(tex1, depth_uv, dx, dy)");
    if (expect_early_out)
    {
        CHECK(grad && discard && lookup && grad < discard && discard < lookup, label);
    }
    else
    {
        CHECK(!discard && !lookup, label);
        CHECK(strstr(glsl, "t1 = texture(tex1") != NULL ||
              strstr(glsl, "t1 = sample_border1(") != NULL, label);
    }
    CHECK(strstr(glsl, "clamp((dot2 / dot3) / 16777215.0") != NULL, label);
    free(glsl);
}

int main(void)
{
    struct nv2a_pixel_shader_key key;
    DWORD *state = key.combiner_state;

    memset(&key, 0, sizeof(key));
    key.texture_modes = 0x00054421;
    key.sampler_type[0] = _xgpu_sampler_2d;
    key.sampler_type[1] = _xgpu_sampler_2d;
    state[D3DRS_PSFINALCOMBINERINPUTSABCD] = 0x0000000c;
    state[D3DRS_PSRGBINPUTS0] = 0x08050000;
    state[D3DRS_PSRGBOUTPUTS0] = 0xc0;
    state[D3DRS_PSCOMBINERCOUNT] = 1;

    gl_state.blend = TRUE;
    gl_state.blend_equation = GL_FUNC_ADD;
    gl_state.blend_source = GL_ONE;
    gl_state.blend_destination = GL_ONE;
    gl_state.color_mask = 7;
    gl_state.depth_mask = FALSE;
    gl_state.stencil_test = TRUE;
    gl_state.stencil_write_mask = 0;

    /* 1-stage stock particle tint */
    check_translation(key, TRUE, "1-stage additive zsprite");

    /* 2-stage fog-modulated stock particle tint */
    state[D3DRS_PSCOMBINERCOUNT] = 2;
    state[D3DRS_PSRGBINPUTS0 + 1] = 0x0c140000;
    state[D3DRS_PSRGBOUTPUTS0 + 1] = 0xc00;
    check_translation(key, TRUE, "2-stage additive zsprite");

    /* Metal MSL must remain completely identical with or without the GL-only bit. */
    {
        struct nv2a_pixel_shader_msl_options opts = { 1, XGPU_MSL_DEPTH_RAW_D24, 0, 0 };
        struct nv2a_pixel_shader_key k_plain = key;
        struct nv2a_pixel_shader_key k_flagged = key;
        char *msl_plain, *msl_flagged;

        k_plain.coverage_alpha = 0;
        k_flagged.coverage_alpha = XGPU_PS_ADDITIVE_ZSPRITE_BIT;
        msl_plain = nv2a_pixel_shader_to_msl_with_options(&k_plain, &opts);
        msl_flagged = nv2a_pixel_shader_to_msl_with_options(&k_flagged, &opts);
        CHECK(msl_plain != NULL && msl_flagged != NULL, "MSL compiles zsprite shader");
        if (msl_plain && msl_flagged)
        {
            CHECK(strcmp(msl_plain, msl_flagged) == 0,
                "Metal MSL output ignores XGPU_PS_ADDITIVE_ZSPRITE_BIT");
            CHECK(strstr(msl_flagged, "depth_uv") == NULL,
                "Metal MSL does not emit GL-only additive z-sprite discard");
        }
        free(msl_plain);
        free(msl_flagged);
    }

#define CHECK_FALLBACK(field, val, label) do { \
    DWORD saved_ = (DWORD)(field); \
    (field) = (val); \
    check_translation(key, FALSE, label); \
    (field) = saved_; \
} while (0)

    CHECK_FALLBACK(gl_state.color_mask, 15, "alpha write mask disables early out");
    CHECK_FALLBACK(gl_state.depth_mask, TRUE, "depth write disables early out");
    CHECK_FALLBACK(gl_state.stencil_write_mask, 1, "stencil write disables early out");
    CHECK_FALLBACK(device.visibility_test_active, TRUE, "visibility test disables early out");
    CHECK_FALLBACK(gl_state.blend, FALSE, "blend off disables early out");
    CHECK_FALLBACK(gl_state.blend_source, 0, "wrong blend src disables early out");
    CHECK_FALLBACK(gl_state.blend_destination, 0, "wrong blend dst disables early out");
    CHECK_FALLBACK(gl_state.blend_equation, 0x800a, "wrong blend eq disables early out");
    CHECK_FALLBACK(D3D__TextureState[1][D3DTSS_MIPMAPLODBIAS], 0x3f800000, "mip bias disables early out");
    CHECK_FALLBACK(key.alpha_kill[0], TRUE, "alpha_kill[0] disables early out");
    CHECK_FALLBACK(key.border_axes[1], 1, "border_axes[1] disables early out");
    CHECK_FALLBACK(key.coverage_alpha, XGPU_PS_COVERAGE_ALPHA_BIT, "coverage_alpha bit disables early out");
    CHECK_FALLBACK(key.sampler_type[1], _xgpu_sampler_cube, "non-2D depth sampler disables early out");
    CHECK_FALLBACK(state[D3DRS_PSFINALCOMBINERINPUTSABCD], 0x01, "wrong final combiner disables early out");
    CHECK_FALLBACK(state[D3DRS_PSRGBINPUTS0 + 1], 0x0c142034, "wrong stage1 combiner disables early out");
    CHECK_FALLBACK(state[D3DRS_PSRGBINPUTS0], 0x08080000, "wrong stage0 combiner disables early out");
    CHECK_FALLBACK(test_debug_flat, TRUE, "gpu_debug_flat disables early out");
    CHECK_FALLBACK(test_debug_texture0, TRUE, "gpu_debug_texture0 disables early out");

    test_debug_expression = "t1.b";
    check_translation(key, FALSE, "gpu_debug_expression disables early out");
    test_debug_expression = "";

    return failures ? 1 : 0;
}
"""


class AdditiveZSpriteShaderTests(unittest.TestCase):
    def _run_harness(self, *, android_gles: bool):
        d3d8_gl = (PORT / "d3d8_gl.c").read_text(encoding="utf-8")
        xgpu_text_c = (PORT / "xgpu_text.c").read_text(encoding="utf-8")
        helper = extract_c_function(
            d3d8_gl, "static BOOL additive_zsprite_draw(const struct nv2a_pixel_shader_key *key)"
        )
        append_fn = extract_c_function(
            xgpu_text_c, "void xgpu_text_append(struct xgpu_text *text, const char *format, ...)"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "additive_zsprite_draw.inc").write_text(helper + "\n", encoding="utf-8")
            (tmp_path / "xgpu_text_append.inc").write_text(append_fn + "\n", encoding="utf-8")
            harness_c = tmp_path / "harness.c"
            harness_c.write_text(HARNESS_C, encoding="utf-8")
            exe = tmp_path / "harness"
            cmd = [
                "clang",
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wno-unused-function",
                "-fsanitize=address,undefined",
                "-fno-omit-frame-pointer",
                f"-I{PORT}",
                f"-I{tmp_path}",
            ]
            if android_gles:
                cmd.append("-DHALO_ANDROID=1")
            cmd.extend([str(harness_c), "-o", str(exe)])
            compile_res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(
                compile_res.returncode,
                0,
                f"compile failed (android_gles={android_gles}):\n{compile_res.stderr}",
            )
            run_res = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(
                run_res.returncode,
                0,
                f"harness failed (android_gles={android_gles}):\n{run_res.stdout}\n{run_res.stderr}",
            )

    def test_desktop_glsl_and_metal_parity(self):
        self._run_harness(android_gles=False)

    def test_android_gles_and_metal_parity(self):
        self._run_harness(android_gles=True)


if __name__ == "__main__":
    unittest.main()
