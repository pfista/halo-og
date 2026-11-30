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


def production(source):
    """The cached state setters, and what a draw binds: its textures and their samplers."""
    return "\n".join((
        between(source, "/* ---------- GL state cache", "/* ---------- vertical blank emulation */"),
        between(source, "/* ---------- per-draw state */", "static GLenum stencil_operation(DWORD operation)"),
    ))


def configuration():
    header = HEADER.read_text()
    return "\n".join(structure(header, name) for name in ("xgpu_texture_description", "xgpu_render_target"))


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class GlStateCacheTests(unittest.TestCase):
    CASES = ("textures", "samplers")

    def build(self, folder, name, code, defines):
        compiler = shutil.which("clang") or shutil.which("cc")
        (folder / "config.inc").write_text(configuration())
        (folder / "under_test.inc").write_text(code)
        executable = folder / (name + (".exe" if sys.platform == "win32" else ""))
        sanitize = [] if sys.platform == "win32" else ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"]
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
        self.run_cases(production(SOURCE.read_text()), ["-DHALO_ANDROID=1"],
                       (*self.CASES, "samplers-without-extensions"))

    def test_a_texture_bound_as_it_is_found_fails(self):
        # The order this replaced: each stage's texture bound as soon as it was found.
        code = production(SOURCE.read_text())
        for deferred, immediate in (
                ("\t\t\tgl_targets[stage] = GL_TEXTURE_2D;\n\t\t\tgl_textures[stage] = 0;\n",
                 "\t\t\tstate_texture(stage, GL_TEXTURE_2D, 0);\n"),
                ("\t\t\tgl_targets[stage] = gl_target;\n\t\t\tgl_textures[stage] = gl_texture;\n",
                 "\t\t\tstate_texture(stage, gl_target, gl_texture);\n"),
                ("\tfor (stage = 0; stage < D3DTSS_MAXSTAGES; stage++)\n"
                 "\t\tstate_texture(stage, gl_targets[stage], gl_textures[stage]);\n", "")):
            self.assertEqual(code.count(deferred), 1, deferred)
            code = code.replace(deferred, immediate)
        for defines in ([], ["-DHALO_ANDROID=1"]):
            with self.subTest(defines=defines):
                self.assertIn("the draw asked for", self.failure(code, defines, "textures"))


    def test_a_sampler_object_found_without_its_border_colour_fails(self):
        code = production(SOURCE.read_text())
        whole = "\tinputs[9] = state[D3DTSS_BORDERCOLOR];\n"
        self.assertEqual(code.count(whole), 1)
        code = code.replace(whole, "\tinputs[9] = 0;\n")
        self.assertIn("border colour", self.failure(code, [], "samplers"))


if __name__ == "__main__":
    unittest.main()
