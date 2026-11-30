#!/usr/bin/env python3
"""The OpenGL ES renderer's lens flare counts, read without stopping for the GPU and never another flare's.

`tools/gles_visibility.c` is a GPU that runs behind the CPU. The visibility
section of production `d3d8_gl.c` is run against it with atomic counters
(OpenGL ES 3.1) and with queries (3.0), with the GPU as far behind as the
stream buffers' ring allows and with it keeping up.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "port/linux/src/d3d8_gl.c"
HEADER = ROOT / "port/linux/include/halo_flare_visibility.h"
HARNESS = ROOT / "tools/gles_visibility.c"
CASES = tuple((source, gpu) for source in ("counters", "queries") for gpu in ("behind", "keeping-up"))


def adapter(source):
    section = source.split("/* ---------- visibility (occlusion) tests */", 1)[1]
    return section.split("/* ---------- render and texture stage state */", 1)[0]


def configuration(source):
    """What a frame can list, as the renderer has it, and the flare slots the game has."""
    return "\n".join((
        re.search(r"enum\s*\{[^{}]*\bLENS_FLARE_OCCLUSION_SLOT_COUNT\b[^{}]*\};", HEADER.read_text()).group(),
        re.search(r"^#define VISIBILITY_FRAME_TESTS \d+$", source, re.M).group(),
        re.search(r"^struct visibility_frame_test\s*\{[^}]*\};", source, re.M).group(),
    ))


class VisibilityQueries(unittest.TestCase):
    def build(self, folder, code):
        source = SOURCE.read_text()
        (folder / "config.inc").write_text(configuration(source))
        (folder / "under_test.inc").write_text(code)
        executable = folder / "gles_visibility"
        compiled = subprocess.run(["clang", "-std=gnu11", "-O1", "-g", "-Wall", "-Werror", "-Wno-unused-function",
                                   "-fsanitize=address,undefined",
                                   "-fno-sanitize-recover=undefined", "-DHALO_ANDROID=1", "-DHALO_GL_FLARE_OWNERSHIP=1",
                                   "-I", str(folder), str(HARNESS), "-o", str(executable)],
                                  capture_output=True, text=True, timeout=120)
        self.assertEqual(compiled.returncode, 0, compiled.stderr[-4000:])
        return executable

    def test_counts_come_two_frames_on_without_a_wait_and_are_their_own_slots(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = self.build(Path(directory), adapter(SOURCE.read_text()))
            for case in CASES:
                with self.subTest(case=case):
                    result = subprocess.run([str(executable), *case], capture_output=True, text=True, timeout=120)
                    self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    def test_broken_variants_are_reported(self):
        code = adapter(SOURCE.read_text())
        variants = (
            ("the counters copied without the barrier OpenGL ES 3.1 asks for", ("counters", "behind"),
             "\t\tglMemoryBarrier(GL_BUFFER_UPDATE_BARRIER_BIT);\n", "", "without a barrier"),
            ("the frame just presented read, not the one the ring has waited for", ("counters", "behind"),
             "\tring = device.buffer_ring = (ring + 1) % STREAM_BUFFER_RING;\n\thost_gl_wait_frame((unsigned int)ring);\n",
             "\thost_gl_wait_frame((unsigned int)((ring + 1) % STREAM_BUFFER_RING));\n", "a wait"),
            ("a query read as soon as its test ends", ("queries", "behind"),
             "\tif (visibility_frame_list(index))\n\t\tdevice.counter_next = device.counter_active;\n",
             "\tif (visibility_frame_list(index))\n\t\tdevice.counter_next = device.counter_active;\n"
             "\tif (!xgpu_capabilities.atomic_counters)\n\t{\n\t\tGLuint now;\n\n"
             "\t\tglGetQueryObjectuiv(device.active_query, GL_QUERY_RESULT, &now);\n\t}\n", "a wait"),
            ("a count said to be the slot's newest test's, not the one it is from", ("counters", "behind"),
             "\t\t\tdevice.flare_tests_counted[listed->slot] = listed->generation;\n",
             "\t\t\tdevice.flare_tests_counted[listed->slot] = device.flare_tests_ended[listed->slot];\n",
             "is said to be test"),
            ("a dropped test counting in the ring's next counter", ("counters", "behind"),
             "\t\tdevice.counter_active = 0;\n\t\tif (device.ring_test_count[device.buffer_ring] != VISIBILITY_FRAME_TESTS)\n",
             "\t\tdevice.counter_active = 0;\n", "its own count is"),
        )
        for what, case, whole, broken, reported in variants:
            with self.subTest(what=what), tempfile.TemporaryDirectory() as directory:
                self.assertEqual(code.count(whole), 1, whole)
                executable = self.build(Path(directory), code.replace(whole, broken))
                result = subprocess.run([str(executable), *case], capture_output=True, text=True, timeout=120)
                self.assertNotEqual(result.returncode, 0, f"{case} passed with: {what}")
                self.assertIn(reported, result.stderr)


if __name__ == "__main__":
    unittest.main()
