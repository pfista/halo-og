#!/usr/bin/env python3
"""ASan+UBSan regression tests for Workstream 4: OpenGL/GLES display & shader
parity, texture decode OOB fix, GL safety/speed cleanups, Smooth Motion pacing,
and Windows high-resolution waitable timer sleep."""

import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
D3D8_GL = ROOT / "port/linux/src/d3d8_gl.c"
SDL_PLATFORM = ROOT / "port/linux/src/sdl_platform.c"
GL_H = ROOT / "port/linux/src/gl.h"
NV2A_VSH = ROOT / "port/linux/src/nv2a_vsh.c"
NV2A_PSH = ROOT / "port/linux/src/nv2a_psh.c"
XBOX_TEXTURES = ROOT / "port/linux/src/xbox_textures.c"
HOST_GL_MACOS = ROOT / "port/macos/host/host_gl.c"
PROGRAM_CACHE = ROOT / "port/linux/src/gl_program_cache.inc"
HUD_HIRES = ROOT / "port/linux/src/hud_hires.c"
MAIN_C = ROOT / "source/main/main.c"
GAME_TIME_C = ROOT / "source/game/game_time.c"
RENDER_INTERP = ROOT / "port/linux/game/render_interpolation.c"
WIN32_POSIX = ROOT / "port/windows/src/win32_posix.c"


def extract_c_block(source: str, marker: str) -> str:
    start = source.index(marker)
    brace = source.index("{", start)
    depth = 0
    for idx in range(brace, len(source)):
        ch = source[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start:idx + 1]
    raise ValueError(f"Unclosed block for {marker!r}")


def compile_and_run_c(directory: Path, name: str, code: str, *, extra_flags=(),
                      sanitize: bool = True) -> subprocess.CompletedProcess:
    compiler = shutil.which("clang") or shutil.which("cc")
    if not compiler:
        raise unittest.SkipTest("A C compiler is required")
    src = directory / f"{name}.c"
    exe = directory / (f"{name}.exe" if os.name == "nt" else name)
    src.write_text(code)
    flags = ["-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", *extra_flags]
    if sanitize and os.name != "nt":
        flags += ["-fsanitize=address,undefined"]
    compiled = subprocess.run([compiler, *flags, str(src), "-o", str(exe)],
                              capture_output=True, text=True, timeout=60)
    if compiled.returncode != 0:
        raise AssertionError(f"Compilation failed for {name}:\n{compiled.stderr}")
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    if run.returncode != 0:
        raise AssertionError(f"Execution failed for {name} (rc={run.returncode}):\n"
                             f"{run.stdout}\n{run.stderr}")
    return run


def run_glslang(directory: Path, name: str, stage: str, source: str) -> None:
    validator = shutil.which("glslangValidator")
    if not validator:
        return
    path = directory / f"{name}.{stage}"
    path.write_text(source)
    res = subprocess.run([validator, "-S", stage, str(path)],
                         capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        raise AssertionError(f"glslangValidator failed for {name}:\n{res.stdout}\n{res.stderr}\n"
                             f"--- SOURCE ---\n{source}")


class GlDisplayAndStartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="halo-ws4-gl-")
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def test_startup_commit_resizes_back_and_depth_buffers_and_ui_pointer_survives_zero_size(self):
        d3d8 = D3D8_GL.read_text()
        create_device = extract_c_block(d3d8, "HRESULT WINAPI Direct3D_CreateDevice(")
        # device.created must be set before platform_video_initialize/gl_initialize
        self.assertLess(create_device.index("device.created = TRUE;"),
                        create_device.index("platform_video_initialize"))
        self.assertIn("device.presentation.BackBufferWidth = (UINT)width;", create_device)

        commit_fn = extract_c_block(d3d8, "long halo_screen_commit(void)\n{")
        ui_fn = extract_c_block(d3d8, "static void ui_point_from_window(")

        harness = f"""
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

typedef int BOOL;
typedef unsigned int UINT;
typedef unsigned long DWORD;
#define TRUE 1
#define FALSE 0
#define SCREEN_HEIGHT 480
#define D3DFMT_LIN_A8R8G8B8 0x12
#define D3DFMT_LIN_D24S8 0x2e

struct surface {{ unsigned long width, height, format; }};
struct render_target {{ unsigned long width, height, gl_width, gl_height; }};
struct render_target_entry {{ struct render_target target; }};
struct device_state {{
    BOOL created;
    BOOL gl_ready;
    struct {{ UINT BackBufferWidth, BackBufferHeight; }} presentation;
    struct surface back_buffer, depth_buffer;
    struct surface *render_target;
    struct {{ DWORD Width, Height; }} viewport;
}} device;

static long screen_width;
static float screen_scale[2];
static long chosen_width = 854;
static float chosen_scale[2] = {{ 3.0f, 3.0f }};
static int resize_calls, retire_calls, viewport_updates;
static int mock_win_w, mock_win_h, mock_pix_w, mock_pix_h;
static struct render_target_entry mock_rt;
static int mock_rt_valid = 1;

static void platform_log(const char *fmt, ...) {{ (void)fmt; }}
static void screen_render_targets_retire(long old_w) {{ (void)old_w; retire_calls++; }}
static void viewport_update_constants(void) {{ viewport_updates++; }}
static void screen_mode_choose(long *w, float s[2]) {{
    *w = chosen_width; s[0] = chosen_scale[0]; s[1] = chosen_scale[1];
}}
static long halo_screen_width(void) {{
    if (!screen_width) screen_mode_choose(&screen_width, screen_scale);
    return screen_width;
}}
static void d3d8_surface_resize(struct surface *s, unsigned long fmt, unsigned long w, unsigned long h) {{
    s->format = fmt; s->width = w; s->height = h; resize_calls++;
}}
static struct render_target_entry *render_target_get(struct surface *s) {{
    (void)s; return mock_rt_valid ? &mock_rt : NULL;
}}
static void platform_video_window_size(int *w, int *h) {{ *w = mock_win_w; *h = mock_win_h; }}
static void platform_video_drawable_size(int *w, int *h) {{ *w = mock_pix_w; *h = mock_pix_h; }}

{ui_fn}
{commit_fn}

int main(void) {{
    /* Case 1: screen_width started at 640 before SDL, then gl_initialize() commits 854x480@3x */
    device.created = TRUE;
    device.gl_ready = TRUE;
    device.presentation.BackBufferWidth = 640;
    device.back_buffer.width = 640; device.back_buffer.height = 480;
    device.depth_buffer.width = 640; device.depth_buffer.height = 480;
    device.render_target = &device.back_buffer;
    device.viewport.Width = 640;
    screen_width = 640; screen_scale[0] = 1.0f; screen_scale[1] = 1.0f;
    assert(halo_screen_commit() == 854);
    assert(device.presentation.BackBufferWidth == 854);
    assert(device.back_buffer.width == 854 && device.depth_buffer.width == 854);
    assert(device.viewport.Width == 854 && viewport_updates == 1);
    assert(resize_calls == 2 && retire_calls == 1);

    /* Case 2: screen_width was 0 before commit (never queried prior to gl_initialize) */
    screen_width = 0;
    device.presentation.BackBufferWidth = 640;
    device.back_buffer.width = 640;
    device.depth_buffer.width = 640;
    resize_calls = 0;
    assert(halo_screen_commit() == 854);
    assert(device.back_buffer.width == 854 && device.depth_buffer.width == 854);
    assert(resize_calls == 2);

    /* Case 3: ui_point_from_window survives 0x0 minimized windows, 0x0 drawables, 0x0 RT, extreme ratios */
    short x, y;
    mock_rt.target.width = 854; mock_rt.target.height = 480;
    mock_rt.target.gl_width = 2562; mock_rt.target.gl_height = 1440;
    mock_win_w = 0; mock_win_h = 0; mock_pix_w = 0; mock_pix_h = 0;
    ui_point_from_window(10.0f, 10.0f, &x, &y);
    assert(x == -1 && y == -1);

    mock_win_w = 1280; mock_win_h = 720; mock_pix_w = 0; mock_pix_h = 0;
    ui_point_from_window(10.0f, 10.0f, &x, &y);
    assert(x == -1 && y == -1);

    mock_pix_w = 1; mock_pix_h = 10000; /* height = 0 after int truncation? check width/height > 0 */
    mock_rt.target.gl_width = 10000; mock_rt.target.gl_height = 1;
    ui_point_from_window(0.5f, 5000.0f, &x, &y);
    assert(x == -1 && y == -1);

    mock_rt.target.gl_width = 0; mock_rt.target.gl_height = 480;
    mock_pix_w = 1280; mock_pix_h = 720;
    ui_point_from_window(640.0f, 360.0f, &x, &y);
    assert(x == -1 && y == -1);

    /* Normal 16:9 center maps cleanly to UI (320, 240) */
    mock_rt.target.width = 854; mock_rt.target.height = 480;
    mock_rt.target.gl_width = 2562; mock_rt.target.gl_height = 1440;
    mock_win_w = 1280; mock_win_h = 720; mock_pix_w = 2560; mock_pix_h = 1440;
    ui_point_from_window(640.0f, 360.0f, &x, &y);
    assert(x == 320 && y == 240);
    return 0;
}}
"""
        compile_and_run_c(self.dir, "startup_and_ui", harness)

        sdl = SDL_PLATFORM.read_text()
        self.assertIn("SDL_SyncWindow(platform_window);", sdl)
        drawable_fn = extract_c_block(sdl, "void platform_video_drawable_size(")
        self.assertIn("if (width) *width = 0;", drawable_fn)
        window_fn = extract_c_block(sdl, "void platform_video_window_size(")
        self.assertIn("if (height) *height = 0;", window_fn)

    def test_android_copy_image_extension_selection_and_gl_header(self):
        gl_h_text = GL_H.read_text()
        self.assertIn("X(glCopyImageSubDataEXT)", gl_h_text)
        self.assertIn("X(glCopyImageSubDataOES)", gl_h_text)

        d3d8 = D3D8_GL.read_text()
        copy_fn = extract_c_block(d3d8, "static const char *copy_image_select(BOOL es32)")
        harness = f"""
#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef int BOOL;
#define TRUE 1
#define FALSE 0

static struct {{ BOOL copy_image; }} xgpu_capabilities;
static const char *active_exts = "";
static int host_gl_has_extension(const char *name) {{
    return strstr(active_exts, name) != NULL;
}}

typedef void (*copy_fn_t)(void);
static void stub_core(void) {{}}
static void stub_ext(void) {{}}
static void stub_oes(void) {{}}
static copy_fn_t halo_glCopyImageSubData;
static copy_fn_t halo_glCopyImageSubDataEXT;
static copy_fn_t halo_glCopyImageSubDataOES;

{copy_fn}

int main(void) {{
    /* ES 3.2 with core entry point */
    halo_glCopyImageSubData = stub_core;
    halo_glCopyImageSubDataEXT = stub_ext;
    halo_glCopyImageSubDataOES = stub_oes;
    active_exts = "";
    assert(strcmp(copy_image_select(TRUE), "core") == 0);
    assert(xgpu_capabilities.copy_image == TRUE);
    assert(halo_glCopyImageSubData == stub_core);

    /* ES 3.1 with GL_EXT_copy_image resolves and redirects pointer */
    halo_glCopyImageSubData = NULL;
    halo_glCopyImageSubDataEXT = stub_ext;
    halo_glCopyImageSubDataOES = stub_oes;
    active_exts = "GL_EXT_copy_image GL_OES_copy_image";
    assert(strcmp(copy_image_select(FALSE), "GL_EXT_copy_image") == 0);
    assert(xgpu_capabilities.copy_image == TRUE);
    assert(halo_glCopyImageSubData == stub_ext);

    /* ES 3.1 with GL_OES_copy_image only */
    halo_glCopyImageSubData = NULL;
    halo_glCopyImageSubDataEXT = NULL;
    halo_glCopyImageSubDataOES = stub_oes;
    active_exts = "GL_OES_copy_image";
    assert(strcmp(copy_image_select(FALSE), "GL_OES_copy_image") == 0);
    assert(xgpu_capabilities.copy_image == TRUE);
    assert(halo_glCopyImageSubData == stub_oes);

    /* ES 3.0 advertises extension, but driver did not resolve symbol -> disabled */
    halo_glCopyImageSubData = NULL;
    halo_glCopyImageSubDataEXT = NULL;
    halo_glCopyImageSubDataOES = NULL;
    active_exts = "GL_EXT_copy_image GL_OES_copy_image";
    assert(strcmp(copy_image_select(FALSE), "none") == 0);
    assert(xgpu_capabilities.copy_image == FALSE);
    assert(halo_glCopyImageSubData == NULL);

    /* ES 3.0 without extension -> disabled even if non-NULL stub present */
    halo_glCopyImageSubData = stub_core;
    halo_glCopyImageSubDataEXT = stub_ext;
    halo_glCopyImageSubDataOES = stub_oes;
    active_exts = "GL_EXT_texture_border_clamp";
    assert(strcmp(copy_image_select(FALSE), "none") == 0);
    assert(xgpu_capabilities.copy_image == FALSE);
    return 0;
}}
"""
        compile_and_run_c(self.dir, "copy_image_select", harness)

        # Verify android_gl_stubs.py parses the updated gl.h cleanly when GLES headers exist
        gles_include = Path("/Users/pfista/src/halo/halo-og/build/macos/toolchain/gl")
        if (gles_include / "GLES3/gl32.h").exists() and (gles_include / "GLES2/gl2ext.h").exists():
            out_c = self.dir / "guest_gl.c"
            out_imp = self.dir / "guest_gl.imports"
            res = subprocess.run(
                [sys.executable, str(ROOT / "tools/android_gl_stubs.py"),
                 str(GL_H),
                 str(gles_include / "GLES3/gl32.h"),
                 str(gles_include / "GLES2/gl2ext.h"),
                 str(out_c), str(out_imp)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)
            generated = out_c.read_text()
            self.assertIn("guest_glCopyImageSubDataEXT", generated)
            self.assertIn("guest_glCopyImageSubDataOES", generated)

    def test_gl_safety_cleanups_fences_program_cache_hud_eviction_and_frame_limit(self):
        d3d8 = D3D8_GL.read_text()
        kick_fn = extract_c_block(d3d8, "void WINAPI D3DDevice_KickPushBuffer(void)")
        self.assertNotIn("glFlush", kick_fn)
        self.assertIn("unsigned long long uniforms_serial;", d3d8)
        self.assertIn("static unsigned long long draw_uniforms_serial;", d3d8)
        self.assertIn("gl_frame_limit_wait();", d3d8)
        self.assertIn("program_cache_flush();", d3d8)

        bind_fn = extract_c_block(d3d8, "static void bind_textures(")
        self.assertIn("mode == 0x0a", bind_fn)

        # 1) Test macOS host_gl.c fence fallback under ASan+UBSan
        host_gl = HOST_GL_MACOS.read_text()
        fence_block = (
            extract_c_block(host_gl, "static void finish_frame_without_fence(void)") + "\n" +
            extract_c_block(host_gl, "void host_gl_fence_frame(uint32_t slot)") + "\n" +
            extract_c_block(host_gl, "void host_gl_wait_frame(uint32_t slot)")
        )
        fence_harness = f"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef void *GLsync;
typedef unsigned int GLenum;
typedef unsigned int GLbitfield;
typedef uint64_t GLuint64;
#define FRAME_FENCE_SLOTS 8
#define HOST_LOG_WARN 5
#define GL_SYNC_GPU_COMMANDS_COMPLETE 0x9117
#define GL_SYNC_FLUSH_COMMANDS_BIT 0x00000001
#define GL_ALREADY_SIGNALED 0x911A
#define GL_TIMEOUT_EXPIRED 0x911B
#define GL_CONDITION_SATISFIED 0x911C
#define GL_WAIT_FAILED 0x911D

static GLsync frame_fences[FRAME_FENCE_SLOTS];
static GLsync next_fence;
static GLenum next_wait_status = GL_CONDITION_SATISFIED;
static int finishes, deletes, logs;
static void host_logf(int prio, const char *fmt, ...) {{ (void)prio; (void)fmt; logs++; }}
static void glFinish(void) {{ finishes++; }}
static GLsync glFenceSync(GLenum cond, GLbitfield flags) {{ (void)cond; (void)flags; return next_fence; }}
static GLenum glClientWaitSync(GLsync s, GLbitfield f, GLuint64 t) {{ (void)s; (void)f; (void)t; return next_wait_status; }}
static void glDeleteSync(GLsync s) {{ assert(s != NULL); deletes++; }}

{fence_block}

int main(void) {{
    int dummy = 1;
    /* NULL fence -> glFinish fallback, logged once */
    next_fence = NULL;
    host_gl_fence_frame(0);
    assert(finishes == 1 && logs == 1 && frame_fences[0] == NULL);
    host_gl_fence_frame(0);
    assert(finishes == 2 && logs == 1);

    /* Valid fence + satisfied wait -> no glFinish, fence deleted */
    next_fence = &dummy;
    host_gl_fence_frame(1);
    assert(finishes == 2 && frame_fences[1] == &dummy);
    next_wait_status = GL_CONDITION_SATISFIED;
    host_gl_wait_frame(1);
    assert(finishes == 2 && deletes == 1 && frame_fences[1] == NULL);

    /* Valid fence + timeout wait -> glFinish fallback, fence deleted */
    next_fence = &dummy;
    host_gl_fence_frame(2);
    next_wait_status = GL_TIMEOUT_EXPIRED;
    host_gl_wait_frame(2);
    assert(finishes == 3 && deletes == 2 && frame_fences[2] == NULL);

    /* Out-of-bounds slot is ignored safely */
    host_gl_fence_frame(FRAME_FENCE_SLOTS);
    host_gl_wait_frame(FRAME_FENCE_SLOTS);
    assert(finishes == 3 && deletes == 2);
    return 0;
}}
"""
        compile_and_run_c(self.dir, "host_gl_fences", fence_harness)

        # 2) Test gl_program_cache.inc defers fflush until program_cache_flush()
        cache_src = PROGRAM_CACHE.read_text()
        cache_src_no_inc = re.sub(r'^#include "posix\.h"\s*\n', "", cache_src, flags=re.M)
        cache_harness = f"""
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

typedef int BOOL;
typedef unsigned int GLuint;
typedef int GLint;
typedef unsigned int GLenum;
typedef int GLsizei;
#define TRUE 1
#define FALSE 0
#define GL_NUM_PROGRAM_BINARY_FORMATS 0x87FE
#define GL_VENDOR 0x1F00
#define GL_RENDERER 0x1F01
#define GL_VERSION 0x1F02
#define GL_LINK_STATUS 0x8B82
#define GL_PROGRAM_BINARY_LENGTH 0x8741

static int flush_count;
static int tracked_fflush(FILE *f) {{ flush_count++; return fflush(f); }}
#define fflush tracked_fflush

static char cache_root[512];
static const char *platform_save_root(void) {{ return cache_root; }}
static void posix_make_directory(const char *path) {{ (void)path; }}
static int config_boolean(const char *name) {{ (void)name; return 1; }}
static void platform_log(const char *fmt, ...) {{ (void)fmt; }}
static const unsigned char *glGetString(GLenum e) {{ (void)e; return (const unsigned char *)"mock"; }}
static void glGetIntegerv(GLenum p, GLint *v) {{ (void)p; *v = 1; }}
static const char mock_bin[] = "PROGRAM_BINARY_PAYLOAD_1234";
static void glGetProgramiv(GLuint p, GLenum pname, GLint *v) {{
    (void)p;
    if (pname == GL_PROGRAM_BINARY_LENGTH) *v = (GLint)sizeof(mock_bin);
    else if (pname == GL_LINK_STATUS) *v = 1;
}}
static void glGetProgramBinary(GLuint p, GLsizei buf, GLsizei *len, GLenum *fmt, void *bin) {{
    (void)p; assert(buf >= (GLsizei)sizeof(mock_bin));
    *len = (GLsizei)sizeof(mock_bin); *fmt = 0x1234; memcpy(bin, mock_bin, sizeof(mock_bin));
}}
static GLuint loaded_program_id = 42;
static char loaded_payload[64];
static GLuint glCreateProgram(void) {{ return loaded_program_id; }}
static void glDeleteProgram(GLuint p) {{ (void)p; }}
static void glProgramBinary(GLuint p, GLenum fmt, const void *bin, GLsizei len) {{
    (void)p; assert(fmt == 0x1234); assert(len == (GLsizei)sizeof(mock_bin));
    memcpy(loaded_payload, bin, (size_t)len);
}}

{cache_src_no_inc}

int main(void) {{
    snprintf(cache_root, sizeof(cache_root), "{self.dir}");
    program_cache.file = fopen("{self.dir}/prog.bin", "w+b");
    assert(program_cache.file != NULL);
    program_cache.enabled = TRUE;
    program_cache.end = 0;

    program_cache_store(1, 111ULL, 222ULL);
    program_cache_store(2, 333ULL, 444ULL);
    assert(program_cache.written == 2);
    assert(program_cache.dirty == TRUE);
    /* No per-shader fflush during store */
    assert(flush_count == 0);

    program_cache_flush();
    assert(flush_count == 1 && program_cache.dirty == FALSE);
    /* Second flush when clean does nothing */
    program_cache_flush();
    assert(flush_count == 1);

    /* Reload written binary cleanly */
    assert(program_cache_load(111ULL, 222ULL) == 42);
    assert(memcmp(loaded_payload, mock_bin, sizeof(mock_bin)) == 0);
    fclose(program_cache.file);
    return 0;
}}
"""
        compile_and_run_c(self.dir, "program_cache", cache_harness,
                          extra_flags=["-Wno-unused-function"])

        # 3) Test hud_hires.c GL eviction on map unload & Asset Quality off
        hud_text = HUD_HIRES.read_text()
        evict_block = (
            extract_c_block(hud_text, "static void hud_hires_gl_evict_all(void)") + "\n" +
            extract_c_block(hud_text, "unsigned long hud_hires_gl_eviction_serial(void)")
        )
        hud_harness = f"""
#include <assert.h>
typedef unsigned int GLuint;
typedef int GLsizei;
#define MAXIMUM_TEXTURES 8
static struct {{ unsigned int texture; unsigned long levels; }} textures[MAXIMUM_TEXTURES];
static unsigned long gl_eviction_serial;
static int deleted_count, invalidations;
static GLuint deleted_ids[MAXIMUM_TEXTURES];
static void glDeleteTextures(GLsizei n, const GLuint *ids) {{
    assert(n == 1 && ids[0] != 0);
    deleted_ids[deleted_count++] = ids[0];
}}
static void xgpu_gl_state_invalidate(void) {{ invalidations++; }}

{evict_block}

int main(void) {{
    /* Empty eviction does not touch GL or bump serial */
    hud_hires_gl_evict_all();
    assert(deleted_count == 0 && invalidations == 0 && hud_hires_gl_eviction_serial() == 0);

    textures[1].texture = 101; textures[1].levels = 4;
    textures[5].texture = 205; textures[5].levels = 6;
    hud_hires_gl_evict_all();
    assert(deleted_count == 2 && deleted_ids[0] == 101 && deleted_ids[1] == 205);
    assert(textures[1].texture == 0 && textures[1].levels == 0);
    assert(textures[5].texture == 0 && textures[5].levels == 0);
    assert(invalidations == 1 && hud_hires_gl_eviction_serial() == 1);

    /* Second eviction is a no-op */
    hud_hires_gl_evict_all();
    assert(deleted_count == 2 && invalidations == 1 && hud_hires_gl_eviction_serial() == 1);
    return 0;
}}
"""
        compile_and_run_c(self.dir, "hud_evict", hud_harness)


class ShaderParityAndOobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="halo-ws4-shader-")
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def test_android_early_fragment_tests_and_glsl_dot_zw_and_nonsampling_stages(self):
        # Compile an ASan+UBSan executable that links directly with nv2a_psh.c
        for android in (False, True):
            android_flag = ["-DHALO_ANDROID=1"] if android else []
            dump_dir = self.dir / f"psh_out_{int(android)}"
            dump_dir.mkdir()
            driver = f"""
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "xgpu_shader_standalone.h"

static void write_shader(const char *name, const char *src) {{
    char path[512];
    snprintf(path, sizeof(path), "{dump_dir}/%s.frag", name);
    FILE *f = fopen(path, "wb");
    assert(f != NULL);
    fputs(src, f);
    fclose(f);
}}

int main(void) {{
#ifdef HALO_ANDROID
    xgpu_capabilities.shading_language = "310 es";
#endif
    /* 1) Plain opaque shader with count_samples=1 */
    struct nv2a_pixel_shader_key plain;
    memset(&plain, 0, sizeof(plain));
    plain.texture_modes = 0x01; /* stage 0: _mode_project2d */
    plain.sampler_type[0] = _xgpu_sampler_2d;
    plain.count_samples = 1;
    char *s_plain = nv2a_pixel_shader_to_glsl(&plain);
    assert(s_plain != NULL);
    write_shader("plain", s_plain);
#ifdef HALO_ANDROID
    assert(strstr(s_plain, "layout(early_fragment_tests) in;") != NULL);
    assert(strstr(s_plain, "atomicCounterIncrement(visible_samples);") != NULL);
#endif
    free(s_plain);

    /* 2) Alpha test disables early_fragment_tests */
    struct nv2a_pixel_shader_key alpha_test = plain;
    alpha_test.alpha_test_function = D3DCMP_GREATER;
    char *s_at = nv2a_pixel_shader_to_glsl(&alpha_test);
    assert(s_at != NULL);
    write_shader("alpha_test", s_at);
#ifdef HALO_ANDROID
    assert(strstr(s_at, "layout(early_fragment_tests) in;") == NULL);
    assert(strstr(s_at, "atomicCounterIncrement(visible_samples);") != NULL);
#endif
    free(s_at);

    /* 3) alpha_kill on sampling stage disables early_fragment_tests */
    struct nv2a_pixel_shader_key ak = plain;
    ak.alpha_kill[0] = 1;
    char *s_ak = nv2a_pixel_shader_to_glsl(&ak);
    assert(s_ak != NULL);
    assert(strstr(s_ak, "if (t0.a == 0.0) discard;") != NULL);
    write_shader("alpha_kill", s_ak);
#ifdef HALO_ANDROID
    assert(strstr(s_ak, "layout(early_fragment_tests) in;") == NULL);
#endif
    free(s_ak);

    /* 4) Stale alpha_kill and color_sign on non-sampling stages (_mode_passthru, _mode_dot_product)
       must NOT emit discard or signed_byte, and must NOT suppress early_fragment_tests */
    struct nv2a_pixel_shader_key nonsample = plain;
    nonsample.texture_modes = 0x01u | (0x04u << 5) | (0x08u << 10); /* 0: proj2d, 1: passthru, 2: dot_product */
    nonsample.alpha_kill[1] = 1;
    nonsample.color_sign[1] = 0x0f;
    nonsample.alpha_kill[2] = 1;
    nonsample.color_sign[2] = 0x0f;
    char *s_ns = nv2a_pixel_shader_to_glsl(&nonsample);
    assert(s_ns != NULL);
    assert(strstr(s_ns, "if (t1.a == 0.0)") == NULL);
    assert(strstr(s_ns, "if (t2.a == 0.0)") == NULL);
    assert(strstr(s_ns, "t1.r = signed_byte") == NULL);
    assert(strstr(s_ns, "t2.r = signed_byte") == NULL);
    write_shader("nonsample", s_ns);
#ifdef HALO_ANDROID
    assert(strstr(s_ns, "layout(early_fragment_tests) in;") != NULL);
#endif
    free(s_ns);

    /* 5) _mode_dot_zw discards behind-near / out-of-range / non-finite and omits early_fragment_tests */
    struct nv2a_pixel_shader_key dot_zw = plain;
    dot_zw.texture_modes = 0x01u | (0x08u << 10) | (0x0au << 15); /* 2: dot_product, 3: dot_zw */
    dot_zw.alpha_kill[3] = 1; /* stale alpha_kill on dot_zw must not emit t3.a == 0 discard */
    char *s_dzw = nv2a_pixel_shader_to_glsl(&dot_zw);
    assert(s_dzw != NULL);
    assert(strstr(s_dzw, "float dot_z = dot3 > 0.0 ? (dot2 / dot3) / 16777215.0 : -1.0;") != NULL);
    assert(strstr(s_dzw, "if (!(dot_z >= 0.0 && dot_z <= 1.0)) discard;") != NULL);
    assert(strstr(s_dzw, "gl_FragDepth = clamp((dot2 / dot3) / 16777215.0, 0.0, 1.0);") != NULL);
    assert(strstr(s_dzw, "if (t3.a == 0.0)") == NULL);
    write_shader("dot_zw", s_dzw);
#ifdef HALO_ANDROID
    assert(strstr(s_dzw, "layout(early_fragment_tests) in;") == NULL);
#endif
    free(s_dzw);

    /* 6) _mode_clipplane omits early_fragment_tests */
    struct nv2a_pixel_shader_key clip = plain;
    clip.texture_modes = 0x01u | (0x05u << 5); /* 1: clipplane */
    char *s_clip = nv2a_pixel_shader_to_glsl(&clip);
    assert(s_clip != NULL);
    write_shader("clipplane", s_clip);
#ifdef HALO_ANDROID
    assert(strstr(s_clip, "layout(early_fragment_tests) in;") == NULL);
#endif
    free(s_clip);

    /* 7) Additive z-sprite discard omits early_fragment_tests */
    struct nv2a_pixel_shader_key zsprite;
    memset(&zsprite, 0, sizeof(zsprite));
    zsprite.texture_modes = 0x01u | (0x01u << 5);
    zsprite.sampler_type[0] = _xgpu_sampler_2d;
    zsprite.sampler_type[1] = _xgpu_sampler_2d;
    zsprite.coverage_alpha = XGPU_PS_ADDITIVE_ZSPRITE_BIT;
    zsprite.combiner_state[D3DRS_PSCOMBINERCOUNT] = 1;
    zsprite.combiner_state[D3DRS_PSFINALCOMBINERINPUTSABCD] = 0x0000000c;
    zsprite.combiner_state[D3DRS_PSRGBINPUTS0] = 0x08050000;
    zsprite.combiner_state[D3DRS_PSRGBOUTPUTS0] = 0xc0;
    zsprite.count_samples = 1;
    char *s_zs = nv2a_pixel_shader_to_glsl(&zsprite);
    assert(s_zs != NULL);
    assert(strstr(s_zs, "if (all(equal(t0.rgb, vec3(0.0)))) discard;") != NULL);
    write_shader("zsprite", s_zs);
#ifdef HALO_ANDROID
    assert(strstr(s_zs, "layout(early_fragment_tests) in;") == NULL);
#endif
    free(s_zs);
    return 0;
}}
"""
            compile_and_run_c(
                self.dir, f"psh_driver_{int(android)}", driver,
                extra_flags=[
                    str(NV2A_PSH),
                    str(ROOT / "port/macos/metal-poc/shader_text.c"),
                    "-I", str(ROOT / "port/linux/src"),
                    "-DXGPU_SHADER_STANDALONE=1",
                    *android_flag,
                ],
            )
            for frag in sorted(dump_dir.glob("*.frag")):
                run_glslang(self.dir, f"{int(android)}_{frag.stem}", "frag", frag.read_text())

    def test_nv2a_lit_and_metal_clip_guard(self):
        vsh = NV2A_VSH.read_text()
        self.assertIn("s.y > 0.0 ? pow(s.y, power) : (power == 0.0 ? 1.0 : 0.0)", vsh)
        self.assertIn("if (!(isfinite(output.position.w) && abs(output.position.w) > 0.0))", vsh)

    def test_decode_level_small_texel_formats_under_asan_ubsan(self):
        # Extract xbox_textures.c up through decode_level() and compile under ASan+UBSan
        # to verify 1-byte and 2-byte formats NEVER read past the end of an exact-sized
        # heap allocation in decode_level() (linear or swizzled).
        tex_src = XBOX_TEXTURES.read_text()
        end_marker = "/* one level (or 3D slice set) of an uncompressed texture into BGRA */"
        decode_start = tex_src.index(end_marker)
        decode_fn = extract_c_block(tex_src[decode_start:], "static void decode_level(")
        # Keep everything from enum texel_kind through convert_texel
        body_start = tex_src.index("enum texel_kind")
        body_prefix = tex_src[body_start:decode_start]

        xdk = (ROOT / "port/include/xdk/xdk_d3d8.h").read_text()
        masks = "\n".join(
            line for line in xdk.splitlines()
            if re.match(r"#define (D3DFORMAT_|D3DSIZE_|D3DTEXTURE_(PITCH|CUBEFACE)_ALIGNMENT)", line)
        )

        harness = f"""
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>

typedef uint32_t DWORD;
typedef uint32_t D3DCOLOR;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
{masks}

struct xgpu_texture_description {{
    DWORD format;
    unsigned long width, height, depth, levels, pitch;
    BOOL cube_map, compressed, linear, hires, hires_coverage;
}};

{body_prefix}
{decode_fn}

static void check_exact_decode(DWORD fmt, int linear, unsigned long w, unsigned long h, unsigned long bpp) {{
    struct xgpu_texture_description d;
    memset(&d, 0, sizeof(d));
    d.format = fmt;
    d.width = w;
    d.height = h;
    d.depth = 1;
    d.levels = 1;
    d.linear = linear;
    d.pitch = w * bpp;

    size_t src_size = (size_t)w * h * bpp;
    unsigned char *src = malloc(src_size);
    unsigned long *dst = malloc((size_t)w * h * sizeof(unsigned long));
    D3DCOLOR palette[256];
    assert(src && dst);
    for (size_t i = 0; i < src_size; i++) src[i] = (unsigned char)(0x21 + i * 17);
    for (int i = 0; i < 256; i++) palette[i] = 0xff000000u | (unsigned)i;

    decode_level(&d, 0, src, palette, dst);
    /* Verify specific known pixel values for 1-byte L8 and 2-byte R5G6B5 */
    if (fmt == 0x00 && w == 1 && h == 1) {{
        unsigned char l = src[0];
        assert(dst[0] == (0xff000000UL | ((unsigned long)l << 16) | ((unsigned long)l << 8) | l));
    }}
    if (fmt == 0x11 && w == 1 && h == 1) {{
        unsigned long v16 = src[0] | ((unsigned long)src[1] << 8);
        unsigned long r = expand5(v16 >> 11), g = expand6((v16 >> 5) & 0x3f), b = expand5(v16 & 0x1f);
        assert(dst[0] == argb(255, r, g, b));
    }}
    free(src);
    free(dst);
}}

int main(void) {{
    /* 1-byte formats (would previously OOB read 3 bytes past 1x1 heap buffer under ASan!) */
    const DWORD one_byte[] = {{ 0x00, 0x01, 0x0b, 0x13, 0x19, 0x1b, 0x1f }};
    for (size_t i = 0; i < sizeof(one_byte)/sizeof(one_byte[0]); i++) {{
        check_exact_decode(one_byte[i], 0, 1, 1, 1);
        check_exact_decode(one_byte[i], 1, 1, 1, 1);
        check_exact_decode(one_byte[i], 0, 4, 4, 1);
        check_exact_decode(one_byte[i], 1, 3, 3, 1);
    }}
    /* 2-byte formats (would previously OOB read 2 bytes past 1x1 heap buffer under ASan!) */
    const DWORD two_byte[] = {{
        0x02, 0x03, 0x04, 0x05, 0x10, 0x11, 0x16, 0x17, 0x1a, 0x1c, 0x1d,
        0x20, 0x27, 0x28, 0x29, 0x2c, 0x30, 0x32, 0x35, 0x37, 0x38, 0x39, 0x3d, 0x3e
    }};
    for (size_t i = 0; i < sizeof(two_byte)/sizeof(two_byte[0]); i++) {{
        check_exact_decode(two_byte[i], 0, 1, 1, 2);
        check_exact_decode(two_byte[i], 1, 1, 1, 2);
        check_exact_decode(two_byte[i], 0, 4, 4, 2);
        check_exact_decode(two_byte[i], 1, 3, 3, 2);
    }}
    /* 4-byte formats */
    const DWORD four_byte[] = {{ 0x06, 0x07, 0x12, 0x1e, 0x2a, 0x33, 0x3a, 0x3b, 0x3c }};
    for (size_t i = 0; i < sizeof(four_byte)/sizeof(four_byte[0]); i++) {{
        check_exact_decode(four_byte[i], 0, 1, 1, 4);
        check_exact_decode(four_byte[i], 1, 2, 2, 4);
    }}
    return 0;
}}
"""
        compile_and_run_c(self.dir, "decode_level_oob", harness,
                          extra_flags=["-Wno-unused-function"])


class SmoothMotionAndTimingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="halo-ws4-timing-")
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def test_main_reset_time_prevents_unthrottled_catchup_burst(self):
        main_src = MAIN_C.read_text()
        self.assertIn("static LARGE_INTEGER unthrottled_previous_counter;", main_src)
        reset_fn = extract_c_block(main_src, "static void main_reset_time(")
        unthrottled_fn = extract_c_block(main_src, "static void main_update_time_unthrottled(")

        harness = f"""
#include <assert.h>
#include <math.h>
#include <stdint.h>

typedef float real;
typedef unsigned char boolean;
typedef union {{ int64_t QuadPart; }} LARGE_INTEGER;
enum {{ _game_connection_local = 0, _game_connection_network_client = 1 }};
#define PIN(v, lo, hi) ((v) < (lo) ? (lo) : (v) > (hi) ? (hi) : (v))
#define CEILING(v, hi) ((v) > (hi) ? (hi) : (v))

static struct {{
    unsigned long frame_start_milliseconds;
    int64_t rasterizer_target_index;
    int64_t rasterizer_initial_index;
    real seconds_elapsed;
    real recording_dt;
    boolean movie;
    int connection;
}} main_globals;
static struct {{
    int64_t vertical_blank_index;
    int64_t frame_and_vertical_blank_index;
}} rasterizer_globals;
static boolean debug_force_frame_rate_update;
static int64_t mock_qpc = 1000000;
static const int64_t mock_freq = 1000000;

static unsigned long system_milliseconds(void) {{ return (unsigned long)(mock_qpc / 1000); }}
static void QueryPerformanceCounter(LARGE_INTEGER *v) {{ v->QuadPart = mock_qpc; }}
static void QueryPerformanceFrequency(LARGE_INTEGER *v) {{ v->QuadPart = mock_freq; }}
static void profile_seconds_elapsed(real dt) {{ (void)dt; }}

static LARGE_INTEGER unthrottled_previous_counter;
{reset_fn}
{unthrottled_fn}

int main(void) {{
    /* Multiplayer connection: unreset 10s stall would clamp to 1.0s (30 ticks!) */
    main_globals.connection = _game_connection_network_client;
    main_update_time_unthrottled();
    assert(main_globals.seconds_elapsed == 0.0f);

    /* Normal 8 ms frame (125 Hz) */
    mock_qpc += 8000;
    main_update_time_unthrottled();
    assert(fabsf(main_globals.seconds_elapsed - 0.008f) < 1e-5f);

    /* Simulate a 10-second map load / window drag followed by main_reset_time() */
    mock_qpc += 10000000;
    main_reset_time();
    main_update_time_unthrottled();
    assert(main_globals.seconds_elapsed == 0.0f);

    /* Next frame is a normal 8 ms again */
    mock_qpc += 8000;
    main_update_time_unthrottled();
    assert(fabsf(main_globals.seconds_elapsed - 0.008f) < 1e-5f);
    return 0;
}}
"""
        compile_and_run_c(self.dir, "main_reset_time", harness)

    def test_render_interpolation_reuses_object_blend_within_same_frame(self):
        from tools import test_render_interpolation as tri

        production = re.sub(r'^#include "[^"\n]+"\s*\n', "", RENDER_INTERP.read_text(), flags=re.M)
        accessor = extract_c_block((ROOT / "source/objects/objects.c").read_text(),
                                   "real_matrix4x3 *object_get_node_matrices(\n")
        stub = (
            "static struct object_datum *object_try_and_get(long index) {\n"
            "    return index == 0 && object_present ? &fixture_object : NULL;\n"
            "}\n"
        )
        # Count calls to matrix_blend_rotations inside render_interpolation_object_node_matrices
        instrumented = production.replace(
            "matrix_blend_rotations(&previous[node_index],",
            "blend_count++; matrix_blend_rotations(&previous[node_index],",
            1,
        )
        assert "blend_count++;" in instrumented

        extra_main = r"""
static int blend_count;
static void duplicate_begin_same_frame_reuses_blend(void) {
    reset_fixture(10, TRUE);
    tracking_draw(1.0f, TRUE, 1.0f);
    advance(1);
    /* Simulate game_time.c:497 (game_frame) followed by main.c:3531 (main_game_render)
       in the same frame with identical tick and clock_fraction. */
    blend_count = 0;
    clock_fraction = 0.25f;
    render_interpolation_frame_begin();
    int32_t frame_after_game_frame = interpolation_frame;
    real_matrix4x3 *first = object_get_node_matrices(0);
    REQUIRE(blend_count == 2, "expected initial blend of 2 nodes in game_frame");
    real first_x = first[0].position.x;
    render_interpolation_frame_end();

    /* Between game_frame and main_game_render, director/observer see raw poses */
    REQUIRE(render_interpolation_object_node_matrices(0) == NULL,
            "interpolation leaked between game_frame and main_game_render");

    render_interpolation_frame_begin();
    REQUIRE(interpolation_frame == frame_after_game_frame,
            "second render_interpolation_frame_begin in same frame bumped interpolation_frame");
    real_matrix4x3 *second = object_get_node_matrices(0);
    REQUIRE(blend_count == 2, "object blend was recomputed a second time in the same frame");
    REQUIRE(close(second[0].position.x, first_x), "reused pose differed");
    render_interpolation_frame_end();

    /* Next zero-tick frame with a new fraction MUST re-blend */
    clock_fraction = 0.75f;
    render_interpolation_frame_begin();
    REQUIRE(interpolation_frame != frame_after_game_frame,
            "new fraction did not advance interpolation_frame");
    real_matrix4x3 *third = object_get_node_matrices(0);
    REQUIRE(blend_count == 4, "new fraction did not re-blend object");
    REQUIRE(third[0].position.x > first_x, "new fraction did not advance object position");
    render_interpolation_frame_end();

    /* Network correction at the same tick & fraction MUST invalidate blended_frame */
    real_vector3d offset = { 0.5f, 0.0f, 0.0f };
    render_interpolation_correct_object(0, &offset);
    render_interpolation_frame_begin();
    (void)object_get_node_matrices(0);
    REQUIRE(blend_count == 6, "network correction did not recompute object blend");
    render_interpolation_frame_end();
}
"""
        text = tri.PREFIX.replace("/* PRODUCTION TRANSLATION UNIT */",
                                  "static int blend_count;\n" + stub + instrumented)
        text = text.replace("/* PRODUCTION OBJECT ACCESSOR */", accessor)
        cases = tri.CASES.split("int main(")[0]
        main_fn = """
int main(void) {
    catch_up_tracking();
    first_frame_and_resume();
    ordinary_zero_one_ticks();
    fallback_camera_holds();
    map_reset();
    disabled_and_toggled();
    ordinary_cuts();
    wrapping_tick_clock();
    corrected_tracking();
    direct_enabled = 1;
    direct_camera_override();
    direct_enabled = 0;
    scripted_camera_rides_object();
    scripted_first_person_camera_blends();
    duplicate_begin_same_frame_reuses_blend();
    reset_fixture(0, FALSE);
    return 0;
}
"""
        full = text + cases + extra_main.replace("static int blend_count;\n", "") + main_fn
        full = re.sub(r"\blong\b", "int32_t", full).replace("unsigned int32_t", "uint32_t")
        compile_and_run_c(self.dir, "render_interp_cache", full)

    def test_vertical_blank_clamps_next_after_sleep(self):
        d3d8 = D3D8_GL.read_text()
        vblank_fn = extract_c_block(d3d8, "static void vertical_blank_next_deadline(")
        harness = f"""
#include <assert.h>
#include <time.h>

#define VERTICAL_BLANK_NANOSECONDS (1000000000L / 60)

{vblank_fn}

int main(void) {{
    /* Normal 0.2ms wakeup jitter preserves 60 Hz phase without drift */
    struct timespec next = {{ 100, 16666666 }};
    struct timespec now = {{ 100, 16866666 }};
    vertical_blank_next_deadline(&next, &now);
    assert(next.tv_sec == 100 && next.tv_nsec == 33333332);

    /* 1-hour system sleep resets to now + 1 interval instead of spinning 216,000x */
    next = (struct timespec){{ 100, 16666666 }};
    now = (struct timespec){{ 3700, 995000000 }};
    vertical_blank_next_deadline(&next, &now);
    assert(next.tv_sec == 3701);
    assert(next.tv_nsec == (995000000L + VERTICAL_BLANK_NANOSECONDS - 1000000000L));
    assert(next.tv_nsec >= 0 && next.tv_nsec < 1000000000L);
    return 0;
}}
"""
        compile_and_run_c(self.dir, "vblank_clamp", harness)

    def test_windows_clock_nanosleep_uses_high_res_timer_and_falls_back(self):
        win_src = WIN32_POSIX.read_text()
        start = win_src.index("typedef HANDLE (WINAPI *create_waitable_timer_ex_proc)")
        end = win_src.index("int sched_yield(void)")
        snippet = win_src[start:end]

        harness = f"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>

#define WINAPI
#define CALLBACK
typedef void *HANDLE;
typedef void *PVOID;
typedef void *LPVOID;
typedef void *HMODULE;
typedef const void *LPSECURITY_ATTRIBUTES;
typedef const wchar_t *LPCWSTR;
typedef unsigned int DWORD;
typedef int BOOL;
typedef void VOID;
typedef union {{ int64_t QuadPart; }} LARGE_INTEGER;
typedef struct {{ int done; }} INIT_ONCE, *PINIT_ONCE;
#define INIT_ONCE_STATIC_INIT {{ 0 }}
#define TRUE 1
#define FALSE 0
#define FLS_OUT_OF_INDEXES 0xffffffffu
#define INVALID_HANDLE_VALUE ((HANDLE)(intptr_t)-1)
#define TIMER_MODIFY_STATE 0x0002u
#define SYNCHRONIZE 0x00100000u
#define INFINITE 0xffffffffu
#ifndef TIMER_ABSTIME
#define TIMER_ABSTIME 1
#endif

static int64_t mock_now_ns;
static int create_timer_calls, set_timer_calls, wait_calls, sleep_calls, switch_calls, pause_calls, close_calls;
static int support_high_res = 1;
static int64_t last_due_100ns;
static void *fls_value;
static void (*fls_destructor)(PVOID);

static void YieldProcessor(void) {{ pause_calls++; mock_now_ns += 50000; }}
#undef _M_IX86
#undef _M_X64
#undef __i386__
#undef __x86_64__

static int mock_clock_gettime(clockid_t c, struct timespec *t) {{
    (void)c;
    t->tv_sec = (time_t)(mock_now_ns / 1000000000LL);
    t->tv_nsec = (long)(mock_now_ns % 1000000000LL);
    return 0;
}}
static int mock_nanosleep(const struct timespec *d, struct timespec *r) {{ (void)d; (void)r; return 0; }}
#define clock_gettime mock_clock_gettime
#define nanosleep mock_nanosleep
#define clock_nanosleep test_win32_clock_nanosleep
static void Sleep(DWORD ms) {{ sleep_calls++; mock_now_ns += (int64_t)ms * 1000000LL; }}
static void SwitchToThread(void) {{ switch_calls++; mock_now_ns += 100000; }}
static int CloseHandle(HANDLE h) {{ assert(h != NULL && h != INVALID_HANDLE_VALUE); close_calls++; return 1; }}
static HMODULE GetModuleHandleW(LPCWSTR name) {{ (void)name; return (HMODULE)1; }}
static DWORD FlsAlloc(void (*cb)(PVOID)) {{ fls_destructor = cb; return 7; }}
static PVOID FlsGetValue(DWORD slot) {{ assert(slot == 7); return fls_value; }}
static BOOL FlsSetValue(DWORD slot, PVOID v) {{ assert(slot == 7); fls_value = v; return TRUE; }}
static BOOL InitOnceExecuteOnce(PINIT_ONCE o, BOOL (*fn)(PINIT_ONCE, PVOID, PVOID *), PVOID p, PVOID *c) {{
    if (!o->done) {{ fn(o, p, c); o->done = 1; }}
    return TRUE;
}}
static HANDLE mock_create_timer(LPSECURITY_ATTRIBUTES a, LPCWSTR n, DWORD flags, DWORD access) {{
    (void)a; (void)n; (void)access;
    create_timer_calls++;
    assert((flags & 0x00000002u) != 0);
    return support_high_res ? (HANDLE)(intptr_t)0x1234 : NULL;
}}
static void *GetProcAddress(HMODULE m, const char *name) {{
    (void)m; (void)name;
    return (void *)mock_create_timer;
}}
static BOOL SetWaitableTimer(HANDLE t, const LARGE_INTEGER *due, long p, void *cb, void *arg, BOOL res) {{
    (void)p; (void)cb; (void)arg; (void)res;
    assert(t == (HANDLE)(intptr_t)0x1234);
    assert(due->QuadPart < 0);
    set_timer_calls++;
    last_due_100ns = due->QuadPart;
    return TRUE;
}}
static DWORD WaitForSingleObject(HANDLE t, DWORD ms) {{
    (void)t; (void)ms;
    wait_calls++;
    mock_now_ns += (-last_due_100ns) * 100LL;
    return 0;
}}

{snippet}

int main(void) {{
    /* 1) Windows 10 1803+ high-res waitable timer path */
    mock_now_ns = 1000000000LL;
    struct timespec target = {{ 1, 16666666 }};
    assert(clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, NULL) == 0);
    assert(create_timer_calls == 1);
    assert(set_timer_calls == 1 && wait_calls == 1);
    assert(sleep_calls == 0 && switch_calls == 0);
    /* Waitable timer slept until ~0.2ms before deadline (rounded up to 100ns); short pause tail finished the rest */
    assert(last_due_100ns == -((16666666LL - 200000LL + 99LL) / 100LL));
    assert(pause_calls == 4);

    /* Second call on same thread reuses FLS timer handle without creating another */
    target = (struct timespec){{ 1, 33333333 }};
    assert(clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, NULL) == 0);
    assert(create_timer_calls == 1 && set_timer_calls == 2);

    /* Thread exit FLS callback closes timer cleanly */
    fls_destructor(fls_value);
    assert(close_calls == 1);

    /* 2) Fallback on older Windows (CREATE_WAITABLE_TIMER_HIGH_RESOLUTION unsupported) */
    fls_value = NULL;
    support_high_res = 0;
    create_timer_calls = set_timer_calls = wait_calls = sleep_calls = switch_calls = pause_calls = 0;
    mock_now_ns = 2000000000LL;
    target = (struct timespec){{ 2, 16666666 }};
    assert(clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, NULL) == 0);
    assert(create_timer_calls == 1); /* probed once, cached INVALID_HANDLE_VALUE sentinel */
    assert(set_timer_calls == 0 && sleep_calls >= 1 && pause_calls > 0);
    /* Second call does NOT re-probe CreateWaitableTimerExW */
    target = (struct timespec){{ 2, 33333333 }};
    assert(clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, NULL) == 0);
    assert(create_timer_calls == 1);
    /* Sentinel must not be passed to CloseHandle on thread exit */
    fls_destructor(fls_value);
    assert(close_calls == 1);
    return 0;
}}
"""
        compile_and_run_c(self.dir, "win32_high_res_sleep", harness)


if __name__ == "__main__":
    unittest.main()
