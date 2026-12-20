"""Run the iPhone import path with Foundation and the native Xbox image reader."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.test_macos_menu import disc_image, map_header

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "darwin", "Requires Apple Foundation")
class IOSImportTests(unittest.TestCase):
    def test_first_launch(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            program = base / "import"
            subprocess.run(["clang", "-fobjc-arc", "-DHALO_MACOS=1", "-DHALO_IOS=1", "-I.",
                            "-Iport/linux/src", "-Iport/ios/host", "port/ios/tests/import.m",
                            "port/ios/host/HaloImport.m", "port/macos/native/HaloPreferences.m",
                            "port/linux/src/xiso.c", "port/macos/host/posix_files.c",
                            "-framework", "Foundation", "-o", program], cwd=ROOT, check=True)
            maps = base / "maps"
            maps.mkdir()
            ui, opening = map_header("ui"), map_header("a10")
            (maps / "ui.map").write_bytes(ui)
            (maps / "a10.map").write_bytes(opening)
            (base / "disc.xiso").write_bytes(disc_image(ui, opening))
            (base / "broken.iso").write_bytes(disc_image(map_header("ui", version=7), opening))
            subprocess.run([program, maps, base], check=True, timeout=30)
            for folder in ("folder", "image"):
                self.assertEqual((base / folder / "maps/ui.map").read_bytes(), ui)
                self.assertEqual((base / folder / "maps/a10.map").read_bytes(), opening)
            self.assertFalse((base / "broken/maps").exists())
