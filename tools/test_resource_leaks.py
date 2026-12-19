"""Regression tests for memory, handle, and GPU resource leak fixes.

Compiles the real extracted functions under AddressSanitizer and
UndefinedBehaviorSanitizer against small C mocks, plus negative controls.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.harness import function, mutated, read

ROOT = Path(__file__).resolve().parents[1]


def compile_and_run(source, extra_args=()):
    with tempfile.TemporaryDirectory(prefix="halo-leak-test-") as directory:
        c_path = Path(directory) / "fixture.c"
        exe = Path(directory) / "fixture"
        c_path.write_text(source, encoding="utf-8")
        command = [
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
            *extra_args,
            str(c_path),
            "-o",
            str(exe),
        ]
        built = subprocess.run(command, capture_output=True, text=True, timeout=60)
        if built.returncode != 0:
            raise AssertionError(f"compile failed:\n{built.stdout}\n{built.stderr}")
        env = dict(os.environ)
        env.setdefault("ASAN_OPTIONS", "detect_leaks=0:abort_on_error=1")
        env.setdefault("UBSAN_OPTIONS", "halt_on_error=1:print_stacktrace=1")
        return subprocess.run([str(exe)], env=env, capture_output=True, text=True, timeout=30)


@unittest.skipUnless(shutil.which("clang"), "clang required")
class ResourceLeakTests(unittest.TestCase):
    def _build_source_leaks_fixture(self, cache_text, winsock_text, thread_text, page_text):
        invalidate = function(cache_text, "cached_map_file_invalidate")
        accept = function(winsock_text, "accept_endpoint")
        create_thread = function(thread_text, "create_thread")
        create_mutex = function(thread_text, "create_mutex")
        page_new = function(page_text, "texture_page_new")
        return f"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned char boolean;
typedef unsigned short word;
typedef int32_t long32;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define NUMBEROF(a) (sizeof(a) / sizeof((a)[0]))
#define TEST_FLAG(flags, bit) (((flags) & (1u << (bit))) != 0)
#define match_assert(file, line, cond) assert(cond)
#define match_vassert(file, line, cond, msg) assert(cond)
#define csmemset memset
#define _snprintf snprintf
#define __stdcall

/* --- cache_files_windows.c --- */
typedef void *HANDLE;
#define INVALID_HANDLE_VALUE ((HANDLE)(intptr_t)-1)
struct cached_map_file {{ HANDLE file; }};
static struct cached_map_file test_map_file;
static int closed_handles;
static HANDLE last_closed_handle;
static struct cached_map_file *cached_map_file_get(short index) {{
    assert(index == 0);
    return &test_map_file;
}}
static int CloseHandle(HANDLE h) {{
    closed_handles++;
    last_closed_handle = h;
    return 1;
}}
{invalidate}

/* --- transport_endpoint_winsock.c --- */
#define TRANSPORT_ENDPOINT_WINSOCK_FILE "test"
typedef int SOCKET;
#define INVALID_SOCKET (-1)
enum {{ _transport_error_none, _transport_error_out_of_memory, _transport_error_unknown }};
struct transport_endpoint {{ int socket; int type; int flags; int error; }};
struct sockaddr {{ int unused; }};
static boolean transport_initialized = TRUE;
static int next_accept_socket = 42;
static int closed_sockets;
static int last_closed_socket;
static int accept(int s, struct sockaddr *addr, int *len) {{
    (void)s; (void)addr; (void)len;
    return next_accept_socket;
}}
static int closesocket(int s) {{
    closed_sockets++;
    last_closed_socket = s;
    return 0;
}}
static int WSAGetLastError(void) {{ return 0; }}
static void winsock_error_to_string(int e) {{ (void)e; }}
static struct transport_endpoint *create_transport_endpoint(int type) {{
    (void)type;
    return NULL;
}}
{accept}

/* --- thread_win32.c --- */
#define CREATE_SUSPENDED 4
#define THREAD_PRIORITY_NORMAL 0
#define THREAD_PRIORITY_BELOW_NORMAL (-1)
#define THREAD_PRIORITY_ABOVE_NORMAL 1
struct thread_reference {{ HANDLE handle; boolean in_use; }};
struct mutex_reference {{ HANDLE handle; char name[32]; boolean in_use; }};
static struct {{ long mutex_index; }} thread_globals;
static struct thread_reference thread_slot;
static struct mutex_reference mutex_slot;
static HANDLE next_create_thread_result;
static int next_set_priority_result = 1;
static int next_resume_result = 1;
static HANDLE next_create_mutex_result;
static struct thread_reference *get_thread_from_pool(void) {{
    if (thread_slot.in_use) return NULL;
    thread_slot.in_use = TRUE;
    return &thread_slot;
}}
static struct mutex_reference *get_mutex_from_pool(void) {{
    if (mutex_slot.in_use) return NULL;
    mutex_slot.in_use = TRUE;
    return &mutex_slot;
}}
static HANDLE CreateThread(void *a, size_t b, unsigned long (*fn)(void *), void *arg, unsigned long f, unsigned long *id) {{
    (void)a; (void)b; (void)fn; (void)arg; (void)f; (void)id;
    return next_create_thread_result;
}}
static int SetThreadPriority(HANDLE h, long p) {{ (void)h; (void)p; return next_set_priority_result; }}
static long ResumeThread(HANDLE h) {{ (void)h; return next_resume_result; }}
static HANDLE CreateMutexA(void *a, boolean b, const char *name) {{
    (void)a; (void)b; (void)name;
    return next_create_mutex_result;
}}
{create_thread}
{create_mutex}

/* --- texture_page.c --- */
#define MAXIMUM_TEXTURES_PER_PAGE 64
struct data_array {{ int unused; }};
struct texture_page_texture {{ int unused; }};
struct texture_page {{
    short width, height, spacing;
    void *user_data;
    long texture_pixel_count, used_pixel_count;
    boolean contains_unsorted_textures;
    struct data_array *textures;
}};
static void *last_malloc_ptr;
static void *last_free_ptr;
static int free_calls;
static void *match_malloc(const char *f, long l, size_t size) {{
    (void)f; (void)l;
    last_malloc_ptr = malloc(size);
    return last_malloc_ptr;
}}
static void match_free(const char *f, long l, void *p) {{
    (void)f; (void)l;
    free_calls++;
    last_free_ptr = p;
    free(p);
}}
static struct data_array *data_new(const char *name, short count, short size) {{
    (void)name; (void)count; (void)size;
    return NULL;
}}
static void data_make_valid(struct data_array *d) {{ (void)d; }}
static void texture_page_verify(struct texture_page *p) {{ (void)p; }}
{page_new}

static unsigned long dummy_thread_fn(void *arg) {{ (void)arg; return 0; }}

int main(void) {{
    /* 1. cached_map_file_invalidate closes valid handles and skips INVALID_HANDLE_VALUE */
    HANDLE fake = (HANDLE)(intptr_t)0x1234;
    test_map_file.file = fake;
    cached_map_file_invalidate(0);
    assert(closed_handles == 1 && last_closed_handle == fake && test_map_file.file == INVALID_HANDLE_VALUE);
    cached_map_file_invalidate(0);
    assert(closed_handles == 1);

    /* 2. accept_endpoint closes accepted socket on endpoint OOM */
    struct transport_endpoint listener = {{ .socket = 7, .type = 1, .flags = 0, .error = 0 }};
    assert(accept_endpoint(&listener) == NULL);
    assert(closed_sockets == 1 && last_closed_socket == 42);
    assert(listener.error == _transport_error_out_of_memory);

    /* 3. create_thread releases pool slot on CreateThread failure and SetThreadPriority failure */
    struct thread_reference *tref = (struct thread_reference *)(intptr_t)0x1;
    next_create_thread_result = NULL;
    assert(!create_thread(0, dummy_thread_fn, NULL, &tref));
    assert(tref == NULL && !thread_slot.in_use);

    next_create_thread_result = (HANDLE)(intptr_t)0x5678;
    next_set_priority_result = 0;
    assert(!create_thread(0, dummy_thread_fn, NULL, &tref));
    assert(tref == NULL && !thread_slot.in_use && thread_slot.handle == NULL && closed_handles == 2);

    /* 4. create_mutex releases pool slot on CreateMutexA failure */
    struct mutex_reference *mref = (struct mutex_reference *)(intptr_t)0x1;
    next_create_mutex_result = NULL;
    assert(!create_mutex(&mref));
    assert(mref == NULL && !mutex_slot.in_use);

    /* 5. texture_page_new frees texture_page (not NULL textures) when data_new fails */
    assert(texture_page_new(NULL, 64, 64, 0) == NULL);
    assert(free_calls == 1 && last_free_ptr == last_malloc_ptr && last_free_ptr != NULL);
    return 0;
}}
"""

    def test_source_handle_and_allocation_leaks(self):
        cache_text = read("source/cache/cache_files_windows.c")
        winsock_text = read("source/bungie_net/network/transport_endpoint_winsock.c")
        thread_text = read("source/bungie_net/common/thread_win32.c")
        page_text = read("source/memory/texture_page.c")

        result = compile_and_run(
            self._build_source_leaks_fixture(cache_text, winsock_text, thread_text, page_text)
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        # Negative controls: reverting each fix fails the harness.
        bad_cache = mutated(cache_text, "CloseHandle(map_file->file);", "(void)map_file;")
        self.assertNotEqual(
            compile_and_run(
                self._build_source_leaks_fixture(bad_cache, winsock_text, thread_text, page_text)
            ).returncode,
            0,
        )
        bad_winsock = mutated(winsock_text, "closesocket(socket);", "(void)socket;")
        self.assertNotEqual(
            compile_and_run(
                self._build_source_leaks_fixture(cache_text, bad_winsock, thread_text, page_text)
            ).returncode,
            0,
        )
        bad_page = mutated(
            page_text,
            'match_free("c:\\\\halo\\\\SOURCE\\\\memory\\\\texture_page.c", 56, texture_page);',
            'match_free("c:\\\\halo\\\\SOURCE\\\\memory\\\\texture_page.c", 56, texture_page->textures);',
        )
        self.assertNotEqual(
            compile_and_run(
                self._build_source_leaks_fixture(cache_text, winsock_text, thread_text, bad_page)
            ).returncode,
            0,
        )

    def _build_port_leaks_fixture(self, text_src, gl_src, macos_host_sdl_src):
        xgpu_append = function(text_src, "xgpu_text_append")
        immediate_emit = function(gl_src, "immediate_emit")
        mip_forget = function(gl_src, "mip_composites_forget")
        handle_new = function(macos_host_sdl_src, "handle_new")
        handle_release = function(macos_host_sdl_src, "handle_release")
        close_gamepad = function(macos_host_sdl_src, "host_sdl_close_gamepad")
        return f"""
#include <assert.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fail_next_realloc;
static void *mock_realloc(void *ptr, size_t size) {{
    if (fail_next_realloc) {{
        fail_next_realloc = 0;
        return NULL;
    }}
    return realloc(ptr, size);
}}
#define realloc mock_realloc

/* --- xgpu_text.c --- */
struct xgpu_text {{ char *buffer; unsigned long length, capacity; }};
{xgpu_append}

/* --- d3d8_gl.c immediate_emit + mip_composites_forget --- */
typedef unsigned GLuint;
#define XGPU_VERTEX_ATTRIBUTE_COUNT 16
#define MIP_COMPOSITE_LEVELS 8
struct mip_composite {{
    struct mip_composite *next;
    unsigned long rendered_levels;
    GLuint level_sources[MIP_COMPOSITE_LEVELS];
}};
static struct mip_composite *mip_composites;
static struct {{
    unsigned long immediate_count;
    unsigned long immediate_capacity;
    float *immediate_vertices;
    float attributes[XGPU_VERTEX_ATTRIBUTE_COUNT * 4];
}} device;
{mip_forget}
{immediate_emit}

#undef realloc

/* --- host_sdl.c handle_release + host_sdl_close_gamepad --- */
#define HANDLE_COUNT 256
#define HOST_LOG_ERROR 6
enum handle_type {{ _handle_free, _handle_window, _handle_context, _handle_gamepad, _handle_audio }};
struct handle {{ int type; void *object; }};
typedef struct SDL_Gamepad SDL_Gamepad;
static struct handle handles[HANDLE_COUNT];
static pthread_mutex_t handle_lock = PTHREAD_MUTEX_INITIALIZER;
static void host_logf(int priority, const char *fmt, ...) {{ (void)priority; (void)fmt; }}
static int closed_gamepads;
static SDL_Gamepad *last_closed_gamepad;
static void SDL_CloseGamepad(SDL_Gamepad *pad) {{
    closed_gamepads++;
    last_closed_gamepad = pad;
}}
{handle_new}
{handle_release}
{close_gamepad}

int main(void) {{
    /* 1. xgpu_text_append preserves existing buffer and capacity on realloc failure */
    struct xgpu_text t = {{0}};
    xgpu_text_append(&t, "hello");
    char *saved_buf = t.buffer;
    unsigned long saved_cap = t.capacity;
    unsigned long saved_len = t.length;
    assert(saved_buf && saved_len == 5);
    fail_next_realloc = 1;
    xgpu_text_append(&t, "%0200d", 1);
    assert(t.buffer == saved_buf && t.capacity == saved_cap && t.length == saved_len);
    assert(strcmp(t.buffer, "hello") == 0);
    free(t.buffer);

    /* 2. immediate_emit preserves existing vertices on realloc failure */
    device.attributes[0] = 3.5f;
    immediate_emit();
    assert(device.immediate_count == 1 && device.immediate_capacity == 256);
    float *saved_verts = device.immediate_vertices;
    device.immediate_count = device.immediate_capacity;
    fail_next_realloc = 1;
    immediate_emit();
    assert(device.immediate_vertices == saved_verts && device.immediate_capacity == 256);
    assert(device.immediate_count == 256);
    free(device.immediate_vertices);

    /* 3. mip_composites_forget resets only matching composites and skips unrendered sentinel */
    struct mip_composite c1 = {{ .rendered_levels = 2, .level_sources = {{ 11, 22 }} }};
    struct mip_composite c2 = {{ .rendered_levels = 1, .level_sources = {{ 33 }} }};
    struct mip_composite c3 = {{ .rendered_levels = ~0UL, .level_sources = {{ 22 }} }};
    c1.next = &c2;
    c2.next = &c3;
    mip_composites = &c1;
    mip_composites_forget(22);
    assert(c1.rendered_levels == ~0UL && c2.rendered_levels == 1 && c3.rendered_levels == ~0UL);

    /* 4. host_sdl_close_gamepad releases handle and closes gamepad once */
    SDL_Gamepad *pad = (SDL_Gamepad *)(uintptr_t)0xdeadbeef;
    uint32_t h = handle_new(_handle_gamepad, pad);
    assert(h != 0);
    host_sdl_close_gamepad(h);
    assert(closed_gamepads == 1 && last_closed_gamepad == pad);
    assert(handles[h].type == _handle_free && handles[h].object == NULL);
    host_sdl_close_gamepad(h);
    assert(closed_gamepads == 1);
    return 0;
}}
"""

    def test_port_realloc_composite_and_gamepad_close(self):
        text_src = read("port/linux/src/xgpu_text.c")
        gl_src = read("port/linux/src/d3d8_gl.c")
        macos_host_sdl = read("port/macos/host/host_sdl.c")
        android_host_sdl = read("port/android/host/host_sdl.c")

        for label, host_sdl in (("macos", macos_host_sdl), ("android", android_host_sdl)):
            with self.subTest(host=label):
                result = compile_and_run(self._build_port_leaks_fixture(text_src, gl_src, host_sdl))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        # Negative control: reverting xgpu_text_append NULL check fails.
        bad_text = mutated(
            text_src,
            "if (!buffer)\n\t\t\t{\n\t\t\t\tif (text->buffer)\n\t\t\t\t\ttext->buffer[text->length] = '\\0';\n\t\t\t\treturn;\n\t\t\t}",
            "if (!buffer) (void)0;",
        )
        self.assertNotEqual(
            compile_and_run(self._build_port_leaks_fixture(bad_text, gl_src, macos_host_sdl)).returncode,
            0,
        )


if __name__ == "__main__":
    unittest.main()
