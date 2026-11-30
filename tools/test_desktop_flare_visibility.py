"""Exercise desktop flare ownership and the GL count/generation pair without game assets."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.test_metal_backbuffer_history import function

ROOT = Path(__file__).resolve().parents[1]
LIGHTS = ROOT / "source/rasterizer/rasterizer_lights.c"
GL = ROOT / "port/linux/src/d3d8_gl.c"
HEADER = ROOT / "port/linux/include/halo_flare_visibility.h"


def declaration(source, name):
    return re.search(r"^struct " + name + r"\s*\{[^}]*\};", source, re.M).group()


def enum(source, member):
    return re.search(r"\benum\s*\{[^{}]*?\b" + member + r"\b[^{}]*\};", source).group()


class DesktopFlareTests(unittest.TestCase):
    def test_which_builds_keep_a_slot_for_each_flare_and_which_read_a_query_buffer(self):
        port = "-DHALO_PORT_MAXIMUM_NETWORK_PLAYERS=128"
        # target, its defines, flare ownership, the desktop's query buffer
        cases = (("Linux", [port, "-D__linux__"], True, True),
                 ("Windows", [port, "-D_WIN32"], True, True),
                 ("Xbox", ["-D_WIN32"], False, False),
                 ("Android", [port, "-D__linux__", "-DHALO_ANDROID"], True, False),
                 ("Apple guest", [port, "-D__linux__", "-DHALO_ANDROID", "-DHALO_MACOS"], False, False),
                 ("Metal", [port, "-D__linux__", "-DHALO_ANDROID", "-DHALO_MACOS_NATIVE_METAL"], False, False))
        for target, defines, ownership, query_buffer in cases:
            with self.subTest(target=target):
                preprocessed = subprocess.check_output(["clang", "-undef", "-E", "-P", "-dD", "-x", "c",
                                                       *defines, str(HEADER)], text=True)
                self.assertEqual("xgpu_visibility_tests_ended" in preprocessed, ownership)
                self.assertEqual("#define HALO_GL_FLARE_OWNERSHIP 1" in preprocessed, ownership)
                self.assertEqual("#define HALO_DESKTOP_GL_FLARE_QUERIES 1" in preprocessed, query_buffer)

    def run_fixture(self, name, files, cases, fails=False, ownership=True):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for filename, contents in files.items():
                (folder / filename).write_text(contents)
            windows = sys.platform == "win32"
            probe = folder / (name + ".exe" if windows else name)
            sanitize = [] if windows else ["-fsanitize=address,undefined"]
            math_library = [] if windows else ["-lm"]
            subprocess.run(["clang", "-std=c11", "-O1", "-g", "-Wall", "-Werror",
                            *sanitize, *(["-DHALO_GL_FLARE_OWNERSHIP=1", "-DHALO_DESKTOP_GL_FLARE_QUERIES=1"]
                                         if ownership else []),
                            "-I", str(folder), str(ROOT / f"tools/{name}.c"), *math_library, "-o", str(probe)],
                           check=True)
            for case in cases:
                with self.subTest(case=case):
                    if fails:
                        # (a broken variant of the production code: the fixture must stop at an assertion)
                        result = subprocess.run([str(probe), case], capture_output=True, timeout=10)
                        self.assertNotEqual(result.returncode, 0, f"{case} passed with broken code")
                    else:
                        subprocess.run([str(probe), case], check=True, timeout=10)

    def occlusion_fixture(self, ownership):
        source = LIGHTS.read_text()
        capacity = enum(HEADER.read_text(), "LENS_FLARE_OCCLUSION_SLOT_COUNT")
        config = [capacity, enum(source, "_lens_flare_first_person_weapon_flag"),
                  enum(source, "_lens_flare_dynamic_light_flag"), enum(source, "LENS_FLARE_OCCLUSION_SLOT_PROBES")]
        config += [declaration(source, name) for name in ("lens_flare_occlusion_test_results",
                   "rasterizer_lens_flare_submit_parameters", "lens_flare_occlusion_slot")]
        implementations = source.split("/* ---------- private code */", 1)[1]
        names = ("lens_flare_parameters_get", "lens_flare_occlusion_test_results_get",
                 *(("lens_flare_occlusion_test_index", "lens_flare_occlusion_visible_pixels") if ownership else ()),
                 "rasterizer_lights_begin_for_new_frame", "rasterizer_lights_reset_for_new_map")
        code = "\n".join(function(implementations, name) for name in names)
        return {"config.inc": "\n".join(config), "under_test.inc": code}

    def test_reordered_reused_and_delayed_flare_slots(self):
        self.run_fixture("desktop_flare_occlusion", self.occlusion_fixture(True),
                         ("own-counts", "stable-slots", "reused-late", "reused-dropped", "no-slot",
                          "split-screen", "new-map", "occlusion-off"))

    def test_late_counts_light_the_wrong_flare_without_a_slot_for_each(self):
        # The game as the Xbox, Metal and (until now) OpenGL ES have it: a flare is tested at its place in
        # the frame's list. Read at once, each count is its own flare's. Two frames late, it is not.
        files = self.occlusion_fixture(False)
        self.run_fixture("desktop_flare_occlusion", files, ("at-once",), ownership=False)
        self.run_fixture("desktop_flare_occlusion", files, ("late",), fails=True, ownership=False)

    def query_fixture(self):
        source = GL.read_text()
        config = "\n".join((enum(HEADER.read_text(), "LENS_FLARE_OCCLUSION_SLOT_COUNT"),
                            enum(source, "FLARE_BATCH_COUNT"), declaration(source, "flare_query_record"),
                            declaration(source, "flare_query_batch")))
        adapter = source.split("/* ---------- visibility (occlusion) tests */", 1)[1]
        adapter = adapter.split("/* ---------- render and texture stage state */", 1)[0]
        return config, adapter

    def test_desktop_query_buffer_ownership_and_synchronous_fallback(self):
        config, adapter = self.query_fixture()
        self.run_fixture("desktop_flare_queries", {"config.inc": config, "under_test.inc": adapter},
                         ("buffer", "frame", "direct"))

    def test_flare_counts_copied_early_or_from_a_reused_query_fail(self):
        config, adapter = self.query_fixture()
        noted = "\tbatch->records[batch->count++] = (struct flare_query_record){\n"
        each = "\treturn batch->queries[batch->count];\n"
        for what, whole, broken in (
                ("a count copied as its test ends, which makes the GPU wait for the test", noted,
                 "\tglGetQueryBufferObjectuiv(device.active_query, device.visibility_results_buffer, GL_QUERY_RESULT,\n"
                 "\t\t(GLintptr)((VISIBILITY_TEST_SLOTS + device.flare_write_bank * FLARE_BATCH_CAPACITY + batch->count) *\n"
                 "\t\tsizeof(GLuint)));\n" + noted),
                ("every test of a frame on one query, so that only the last count survives", each,
                 "\treturn batch->queries[0];\n")):
            with self.subTest(what=what):
                self.assertEqual(adapter.count(whole), 1)
                self.run_fixture("desktop_flare_queries",
                                 {"config.inc": config, "under_test.inc": adapter.replace(whole, broken)},
                                 ("frame",), fails=True)
