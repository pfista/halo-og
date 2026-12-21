"""Regression checks for the native Mac map smoke's post-spawn evidence."""
from pathlib import Path
import tempfile
import unittest

from tools.macos_map_collection_smoke import map_faults, metal_frame_summary


def frame(number, draws=4, presented=1, initialized=1):
    sequence = number + 10
    return (f"Native Metal packet: sequence {sequence}, commands 10, draws {draws}, passes 1\n"
            f"Native flush: frame {number - 1}, sequence {sequence}, reason Present\n"
            f"Native Metal completion: sequence {sequence}, presented {presented}, "
            f"gpu_start_ns 1, gpu_end_ns 2, gpu_ns 1\n"
            f"Native timing: frame {number}, monotonic {number * 10000000} ns, tick 5, initialized {initialized}\n")


class MapSmokeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "game.log"
        self.before = "".join(frame(i) for i in range(1, 40))
        self.ready = len(self.before.encode())
        self.after = "".join(frame(i) for i in range(40, 69))

    def test_failed_texture_allocations_are_faults_even_when_rendering_continues(self):
        root = self.path.parent
        self.assertEqual(map_faults(root, "Game exited (0)"), [])
        self.assertEqual(map_faults(root, "YOU GOT STABBED!!!!"), ["Texture cache exhausted"])
        (root / "data").mkdir()
        (root / "data/stabbed.txt").touch()
        self.assertEqual(map_faults(root, "Game exited (0)"), ["Texture cache exhausted"])

    def test_names_the_sound_cache_when_that_was_the_full_one(self):
        root = self.path.parent
        self.assertEqual(map_faults(root, "SOUND CACHE BLOWN!!!!"), ["Sound cache exhausted"])
        (root / "data").mkdir()
        (root / "data/stabbed.txt").write_text("xbox sound cache (v1: only blocks used this frame are locked)\n")
        self.assertEqual(map_faults(root, "Game exited (0)"), ["Sound cache exhausted"])

    def test_a_draw_left_out_is_a_fault(self):
        self.assertEqual(map_faults(self.path.parent, "Native Metal: left out a draw whose stage 0 reads a 2D texture"),
                         ["Draw with a texture of the wrong shape"])

    def test_only_counts_completed_draws_after_player_creation(self):
        self.path.write_bytes((self.before + self.after + frame(69)).encode())
        result = metal_frame_summary(self.path, self.ready)
        self.assertEqual(result["rendered_frames_after_player_ready"], 30)
        self.assertEqual(result["median_frame_ms"], 10)

    def test_rejects_short_run_even_with_pre_spawn_or_incomplete_draws(self):
        for extra in ("", frame(69, draws=0), frame(69, presented=0), frame(69, initialized=0),
                      frame(69).replace("completion: sequence 79", "completion: sequence 98")):
            with self.subTest(extra=extra):
                self.path.write_bytes((self.before + self.after + extra).encode())
                with self.assertRaisesRegex(ValueError, "Fewer than 30"):
                    metal_frame_summary(self.path, self.ready)


if __name__ == "__main__":
    unittest.main()
