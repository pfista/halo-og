"""Validate the optional title/font imports without game maps or image tools."""
import ast
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from tools import ci_build

ROOT = Path(__file__).resolve().parents[1]


class MenuAssetManifestTests(unittest.TestCase):
    def test_forge_uses_home_title_metrics_in_both_display_modes(self):
        for scale in (1, 4):
            path = ROOT / f"port/assets/titles/forge-{scale}x.bgra.z"
            pixels = zlib.decompress(path.read_bytes())
            width, height = 128 * scale, 32 * scale
            self.assertEqual(len(pixels), 2 * width * height * 4)
            plain, focus = pixels[:len(pixels) // 2], pixels[len(pixels) // 2:]
            self.assertEqual(max(plain[3::4]), 119)
            self.assertEqual(max(focus[3::4]), 255)
            # Baseline and capitals match Settings. White focus ink sits
            # over the same glyphs, with extra coverage for the blue glow.
            ink = [i for i, a in enumerate(plain[3::4]) if a >= 60]
            self.assertAlmostEqual((ink[-1] // width + 1) / scale, 26, delta=0.5)
            self.assertAlmostEqual((ink[-1] // width - ink[0] // width + 1) / scale, 19.5, delta=1)
            self.assertTrue(all(focus[i * 4 + 3] >= 127 for i in ink))
            self.assertGreater(sum(a > 0 for a in focus[3::4]), sum(a > 0 for a in plain[3::4]))

    def test_title_manifest_preserves_the_authored_english_words_and_original_bitmap_sizes(self):
        # Read only the literal title inventory: rebuilding pictures would need
        # an original UI map and optional Pillow/NumPy/SciPy dependencies.
        tree = ast.parse((ROOT / "tools/title_assets.py").read_text())
        inventory = [node for node in tree.body if isinstance(node, ast.Assign) and
            any(isinstance(target, ast.Name) and target.id in ("MENU", "TEXTS") for target in node.targets)]
        namespace = {}
        exec(compile(ast.Module(body=inventory, type_ignores=[]), "title inventory", "exec"), namespace)
        expected = {(tag, index): text for tag, texts in namespace["TEXTS"].items()
                    for index, text in enumerate(texts)}
        manifest = json.loads((ROOT / "port/assets/titles/titles.json").read_text())
        assets = manifest["assets"]
        self.assertEqual(len(assets), len(expected))
        self.assertEqual(manifest["font"], "OpenCE-Regular.ttf")
        self.assertEqual({(asset["tag"], asset["bitmap"]): asset["text"] for asset in assets}, expected)
        self.assertEqual(len({asset["name"] for asset in assets}), len(assets))
        for asset in assets:
            with self.subTest(asset=asset["name"]):
                self.assertGreater(asset["crc"], 0)
                self.assertLessEqual(asset["crc"], 0xffffffff)
                self.assertNotIn("postgame", asset["tag"])
                self.assertEqual(len(asset["lefts"]), len(asset["text"].replace(" ", "")))
                self.assertTrue((ROOT / "port/assets/titles" / (asset["name"] + ".png")).is_file())
                self.assertLessEqual(max(asset["width"], asset["height"]) * asset["scale"], 2048)
        self.assertIn("SYSTEM LINK GAMES", expected.values())
        self.assertIn("CAMPAIGN", expected.values())
        self.assertNotIn("OPEN CE", expected.values())

    def test_font_manifest_draws_each_tag_with_the_font_rebuilt_from_its_own_letters(self):
        fonts = json.loads((ROOT / "port/assets/fonts/fonts.json").read_text())["fonts"]
        self.assertEqual({font["tag"]: font["file"] for font in fonts}, {
            "ui\\large_ui": "OGMenuLarge.ttf", "ui\\interstate": "OGMessage.ttf",
            "ui\\small_ui": "OGMenuSmall.ttf", "ui\\og_build_label": "OGConsole.ttf"})
        # (tools/og_font.py writes 64 font units to one pixel of the tag; the version label's tag is made by
        # the game for the console's font at three quarters of its size)
        self.assertEqual({font["tag"]: font["units_per_pixel"] for font in fonts}, {
            "ui\\large_ui": 64, "ui\\interstate": 64, "ui\\small_ui": 64, "ui\\og_build_label": 85})
        for font in fonts:
            self.assertTrue((ROOT / "port/assets/fonts" / font["file"]).is_file())

    def test_local_xbox_ui_map_matches_every_title_bitmap_crc_and_dimensions(self):
        from tools.primary_checkout import PRIMARY
        map_path = PRIMARY / "assets/maps/ui.map"
        if not map_path.is_file():
            self.skipTest("An original English Xbox UI map is needed for the source bitmap oracle")
        try:
            from tools.hud_assets import FORMATS, XboxMap, level0_size
        except ImportError:
            self.skipTest("Pillow and NumPy are needed to read the source Xbox map")
        xbox_map = XboxMap(map_path)
        assets = json.loads((ROOT / "port/assets/titles/titles.json").read_text())["assets"]
        for asset in assets:
            with self.subTest(asset=asset["name"]):
                bitmap = xbox_map.bitmap_group(asset["tag"])["bitmaps"][asset["bitmap"]]
                self.assertEqual((bitmap["width"], bitmap["height"], FORMATS[bitmap["format"]]),
                                 (asset["width"], asset["height"], asset["format"]))
                self.assertEqual(zlib.crc32(bitmap["pixels"][:level0_size(bitmap)]), asset["crc"])

    def test_local_xbox_maps_match_every_hud_and_button_bitmap_crc_and_dimensions(self):
        # The game draws a texture only for pixels with the CRC its list records, so a wrong CRC
        # silently leaves the Xbox art in place. The maps are the oracle; they are not in the repository.
        try:
            from tools.hud_assets import FORMATS, XboxMap, level0_size
            from tools.primary_checkout import PRIMARY
        except ImportError:
            self.skipTest("Pillow and NumPy are needed to read the source Xbox maps")
        maps = [PRIMARY / "assets/maps" / name for name in ("bloodgulch.map", "ui.map")]
        if not all(path.is_file() for path in maps):
            self.skipTest("Original English Xbox maps are needed for the source bitmap oracle")
        maps = [XboxMap(path) for path in maps]
        for listing in ("port/assets/hud/layout.json", "port/assets/buttons/buttons.json"):
            for asset in json.loads((ROOT / listing).read_text())["assets"]:
                with self.subTest(asset=asset["name"]):
                    source = next(xbox_map for xbox_map in maps if ("bitm", asset["tag"]) in xbox_map.tags)
                    bitmap = source.bitmap_group(asset["tag"])["bitmaps"][asset["bitmap"]]
                    self.assertEqual((bitmap["width"], bitmap["height"], FORMATS[bitmap["format"]]),
                                     (asset["width"], asset["height"], asset["format"]))
                    self.assertEqual(zlib.crc32(bitmap["pixels"][:level0_size(bitmap)]), asset["crc"])
                    # A drawing for some sprites names cells inside its bitmap, none overlapping.
                    cells = [sprite["cell"] for sprite in asset.get("sprites", [])]
                    for index, (left, top, right, bottom) in enumerate(cells):
                        self.assertTrue(0 <= left < right <= asset["width"] and 0 <= top < bottom <= asset["height"])
                        for other in cells[:index]:
                            self.assertTrue(right <= other[0] or other[2] <= left or bottom <= other[1] or other[3] <= top)

    def test_ci_distribution_carries_the_font_licenses_and_provenance(self):
        notices = {
            "port/assets/fonts/Overpass-OFL.txt": "Overpass-OFL.txt",
            "port/assets/fonts/OpenCE-OFL.txt": "OpenCE-OFL.txt",
            "port/assets/fonts/Newtown-LICENSE.txt": "Newtown-LICENSE.txt",
            "port/assets/fonts/README.md": "fonts-README.md",
            "port/third_party/stb/LICENSE": "stb-LICENSE.txt",
        }
        with tempfile.TemporaryDirectory(prefix="halo-menu-license-package-") as directory:
            fixture = Path(directory)
            for source in (*notices, "build/linux/halo", "build/windows/halo.exe", "build/windows/SDL3.dll",
                           ci_build.APKS["debug"], "port/third_party/extract-xiso/LICENSE.TXT",
                           "port/third_party/miniupnpc/LICENSE", "port/third_party/mbedtls/LICENSE"):
                path = fixture / source
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((ROOT / source).read_bytes() if source in notices else b"fixture")
            for platform in ("linux", "windows", "android"):
                with self.subTest(platform=platform):
                    with patch.object(ci_build, "ROOT", fixture), patch.object(ci_build, "run"), \
                            patch.object(ci_build.release_discovery, "required_ci_source_identity", return_value=None), \
                            patch.object(ci_build.sys, "argv", ["ci_build.py", platform, "debug"]), \
                            patch.dict(ci_build.os.environ):
                        self.assertEqual(ci_build.main(), 0)
                    dist = fixture / f"dist/halo-{platform}-debug"
                    for source, name in notices.items():
                        with self.subTest(notice=name):
                            self.assertEqual((dist / name).read_bytes(), (ROOT / source).read_bytes())


if __name__ == "__main__":
    unittest.main()
