"""The OpenGL renderer's cached state leaves OpenGL holding what each draw asked for.

`tools/gl_state_cache.c` is an OpenGL that only keeps state. Production
functions from `d3d8_gl.c` are driven through sequences of draws against it,
as the desktop renderer and as the OpenGL ES one, and every draw is checked.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.test_performance_variants import block

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "port/linux/src/d3d8_gl.c"
HEADER = ROOT / "port/linux/src/xgpu.h"
HARNESS = ROOT / "tools/gl_state_cache.c"


def between(source, first, last):
    """The production text from one marker up to another."""
    return source[source.index(first):source.index(last)]


def structure(source, name):
    return block(source, f"struct {name}\n{{") + ";"


def production(source, gles=False):
    """The cached state setters, and what a draw binds: its textures, their samplers and its vertex streams."""
    lookup = "static struct vertex_array_entry *vertex_array_get(const struct vertex_layout *layout)\n{\n"
    if lookup in source:
        # Counted, to show when a draw looks its layout's vertex array up and when it does not.
        source = source.replace(lookup, lookup + "\tvertex_array_lookups++;\n")
    return "\n".join((
        between(source, "/* ---------- GL state cache", "/* ---------- vertical blank emulation */"),
        # The render targets: finding one, and binding a draw's or a clear's.
        between(source, "struct render_target_entry\n{", "/* ---------- the device */"),
        block(source, "static struct render_target_entry *render_target_get(const D3DSurface *surface)"),
        block(source, "static struct render_target_entry *render_target_find(unsigned long data)"),
        block(source, "struct xgpu_render_target *xgpu_render_target_find(unsigned long data)"),
        "static unsigned long long render_target_write_serial;",
        block(source, "static BOOL bind_targets(BOOL *has_depth)"),
        between(source, "/* ---------- per-draw state */", "static GLenum stencil_operation(DWORD operation)"),
        *(block(source, signature) for signature in (
            "static void stream_reserve(unsigned long size)",
            "static unsigned long stream_upload(const void *data, unsigned long size)",
            "static unsigned long stream_upload_swizzled(",
            "static unsigned long index_upload(const void *data, unsigned long size)",
            "static void attribute_format(",
            "static BOOL stream_has_colors(",
            "static void setup_streams(unsigned long first, unsigned long count)",
            "static GLenum primitive_mode(D3DPRIMITIVETYPE type)",
            "static WORD *quad_indices(",
        )),
        # An indexed draw, and (OpenGL ES) which entry point gives it a base vertex.
        between(source, "/* the smallest and largest index of an index range the mirror holds", "/* ---------- vertex data */"),
        block(source, "static const char *base_vertex_select(BOOL es32)") if gles else "",
        block(source, "void WINAPI D3DDevice_DrawIndexedVertices("),
        block(source, "void WINAPI D3DDevice_End(void)"),
    ))


def configuration(source):
    header = HEADER.read_text()
    return "\n".join((
        *(structure(header, name) for name in ("xgpu_texture_description", "xgpu_render_target")),
        *(structure(source, name) for name in ("vertex_element", "vertex_shader_object")),
    ))


@unittest.skipIf(sys.platform == "win32", "the fixture keeps addresses in unsigned long")
@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class GlStateCacheTests(unittest.TestCase):
    CASES = ("textures", "samplers", "vertex-streams", "indexed-draws", "rendered-levels")

    def build(self, folder, name, code, defines):
        compiler = shutil.which("clang") or shutil.which("cc")
        (folder / "config.inc").write_text(configuration(SOURCE.read_text()))
        (folder / "under_test.inc").write_text(code)
        executable = folder / name
        sanitize = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"]
        compiled = subprocess.run([compiler, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                                   "-Wno-unused-function", "-Wno-unused-parameter", "-Wno-unused-variable",
                                   *sanitize, *defines, "-I", str(folder), str(HARNESS), "-lm", "-o", str(executable)],
                                  capture_output=True, text=True, timeout=120)
        self.assertEqual(compiled.returncode, 0, compiled.stderr[-4000:])
        return executable

    def run_cases(self, code, defines, cases):
        with tempfile.TemporaryDirectory(prefix="halo-gl-state-") as directory:
            executable = self.build(Path(directory), "gl_state_cache", code, defines)
            for case in cases:
                with self.subTest(case=case, defines=defines):
                    result = subprocess.run([str(executable), case], capture_output=True, text=True, timeout=120)
                    self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    def failure(self, code, defines, case):
        """What a case reports for production code with one line changed."""
        with tempfile.TemporaryDirectory(prefix="halo-gl-state-") as directory:
            executable = self.build(Path(directory), "gl_state_cache", code, defines)
            result = subprocess.run([str(executable), case], capture_output=True, text=True, timeout=120)
            self.assertNotEqual(result.returncode, 0, f"{case} passed with the change taken out")
            return result.stderr

    def test_desktop_renderer(self):
        self.run_cases(production(SOURCE.read_text()), [], self.CASES)

    def test_gles_renderer(self):
        self.run_cases(production(SOURCE.read_text(), gles=True), ["-DHALO_ANDROID=1"],
                       (*self.CASES, "samplers-without-extensions", "indexed-draws-rebased", "rendered-levels-by-blit"))

    def test_a_texture_bound_as_it_is_found_fails(self):
        # The order this replaced: each stage's texture bound as soon as it was found.
        # (OpenGL ES still binds a stage at a time; the desktop renderer has no such order to put back.)
        code = production(SOURCE.read_text(), gles=True)
        for deferred, immediate in (
                ("\t\t\tgl_targets[stage] = GL_TEXTURE_2D;\n\t\t\tgl_textures[stage] = 0;\n",
                 "\t\t\tstate_texture(stage, GL_TEXTURE_2D, 0);\n"),
                ("\t\t\tgl_targets[stage] = gl_target;\n\t\t\tgl_textures[stage] = gl_texture;\n",
                 "\t\t\tstate_texture(stage, gl_target, gl_texture);\n"),
                ("\tfor (stage = 0; stage < D3DTSS_MAXSTAGES; stage++)\n"
                 "\t\tstate_texture(stage, gl_targets[stage], gl_textures[stage]);\n", "")):
            self.assertEqual(code.count(deferred), 1, deferred)
            code = code.replace(deferred, immediate)
        self.assertIn("the draw asked for", self.failure(code, ["-DHALO_ANDROID=1"], "textures"))

    def test_a_unit_unbound_whole_but_remembered_in_part_fails(self):
        # Binding no texture in the one call unbinds every target of the unit, not only the 2D one.
        code = production(SOURCE.read_text())
        whole = "\t\t\t\t\tmemset(gl_state.textures[stage], 0, sizeof(gl_state.textures[stage]));\n"
        self.assertEqual(code.count(whole), 1)
        code = code.replace(whole, "\t\t\t\t\tgl_state.textures[stage][0] = 0;\n")
        self.assertIn("the draw asked for", self.failure(code, [], "textures"))


    def test_a_sampler_object_found_without_its_border_colour_fails(self):
        code = production(SOURCE.read_text())
        whole = "\tinputs[9] = state[D3DTSS_BORDERCOLOR];\n"
        self.assertEqual(code.count(whole), 1)
        code = code.replace(whole, "\tinputs[9] = 0;\n")
        self.assertIn("border colour", self.failure(code, [], "samplers"))


    def test_vertex_arrays_that_would_draw_from_the_wrong_place_fail(self):
        code = production(SOURCE.read_text())
        for what, whole, broken, reported in (
                ("the index buffer taken as bound in a vertex array just switched to",
                 "\t\tglBindVertexArray(entry->vertex_array);\n"
                 "\t\t/* (the index buffer's binding is the vertex array's) */\n"
                 "\t\tgl_state.element_array_buffer = (GLuint)-1;\n\t}\n\tcurrent_vertex_array = entry;",
                 "\t\tglBindVertexArray(entry->vertex_array);\n\t}\n\tcurrent_vertex_array = entry;",
                 "no buffer is bound"),
                ("a stream that moved within its buffer left where it was",
                 "if (vertex_binding->buffer != buffer || vertex_binding->offset != offset || vertex_binding->stride != stride)",
                 "if (vertex_binding->buffer != buffer || vertex_binding->stride != stride)",
                 "reads other bytes"),
                ("two layouts of the same attributes given one vertex array",
                 "\tfor (index = 0; index < sizeof(*layout); index++)\n"
                 "\t\thash = (hash ^ bytes[index]) * 16777619UL;\n"
                 "\tbucket = &vertex_array_buckets[hash % VERTEX_ARRAY_BUCKET_COUNT];\n"
                 "\tfor (entry = *bucket; entry; entry = entry->next)\n\t{\n"
                 "\t\tif (entry->hash == hash && !memcmp(&entry->layout, layout, sizeof(*layout)))",
                 "\thash = layout->enabled;\n"
                 "\tbucket = &vertex_array_buckets[hash % VERTEX_ARRAY_BUCKET_COUNT];\n"
                 "\tfor (entry = *bucket; entry; entry = entry->next)\n\t{\n"
                 "\t\tif (entry->hash == hash)",
                 "reads other bytes"),
                ("a declaration's vertex array kept when one of its streams is taken away",
                 "if (!declaration->vertex_array || declaration->vertex_array_streams != streams_used)",
                 "if (!declaration->vertex_array)",
                 "reads an array no stream feeds")):
            with self.subTest(what=what):
                self.assertEqual(code.count(whole), 1)
                self.assertIn(reported, self.failure(code.replace(whole, broken), [], "vertex-streams"))


    def test_a_rendered_texture_left_as_it_was_after_a_level_was_drawn_into_fails(self):
        # A level's surface drawn into without that being noted leaves the bound texture behind it.
        code = production(SOURCE.read_text())
        noted = "\t\tcolor->written = ++render_target_write_serial;\n"
        self.assertEqual(code.count(noted), 1)
        self.assertIn("its surface", self.failure(code.replace(noted, ""), [], "rendered-levels"))


    def test_an_extension_chosen_but_the_core_entry_point_still_called_fails(self):
        # OpenGL ES 3.0 and 3.1 have no glDrawElementsBaseVertex of their own to call.
        code = production(SOURCE.read_text(), gles=True)
        redirected = "\t\thalo_glDrawElementsBaseVertex = halo_glDrawElementsBaseVertexEXT;\n"
        self.assertEqual(code.count(redirected), 1)
        self.assertIn("both extensions", self.failure(code.replace(redirected, ""), ["-DHALO_ANDROID=1"], "indexed-draws"))


if __name__ == "__main__":
    unittest.main()
