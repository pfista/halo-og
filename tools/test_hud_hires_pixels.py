"""Check the shared HUD decoder with bundled zlib on any host.

Pillow is an independent oracle for all HUD, button and menu title PNGs. No
system zlib, DLL exports, game data or graphics context is needed by this
fixture. Textures made with their bitmap's own art (a drawing for only some
sprites, or none) are checked on made-up art against the enlargement written
out again here.
"""
import io
import json
import math
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

try:
    from PIL import Image
except ImportError:
    Image = None

ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
#define __HALO_LINUX_PLATFORM_H
#define HALO_MACOS_NATIVE_METAL 1
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned char Byte;
static int enabled = 1, lookups;
void platform_log(const char *format, ...) { (void)format; }
int config_boolean(const char *name) {
    if (!strcmp(name, "debug.null_renderer")) return 0;
    assert(!strcmp(name, "display.high_res_hud")); return enabled;
}
int asset_quality_upres(void) { return config_boolean("display.high_res_hud"); }
long hud_hires_asset_at(unsigned long address, long width, long height) {
    (void)address; (void)width; (void)height; lookups++; return 0;
}
#include "hud_hires.c"
#include "text_hires.h"
static struct { int ready; } device;
static int prepared[HUD_HIRES_MAXIMUM_TEXTURES];
typedef int D3DBaseTexture;
static D3DBaseTexture prompt;
static int prompt_requests, prompt_uploads;
void *hud_hires_pickup_texture(long asset) {
    assert(hud_hires_override_needs_original(asset));
    ++prompt_requests;
    return &prompt;
}
static void texture_get(D3DBaseTexture *texture, void *palette, unsigned stage) {
    assert(texture == &prompt && !palette && stage == 0);
    ++prompt_uploads;
}
static void hud_texture_get(long asset, void *texture, unsigned long bytes) {
    assert(!texture && !bytes && !hud_hires_override_needs_original(asset));
    prepared[asset]++;
}
/* WEAPON PREPARATION */
int main(int argc, char **argv) {
    assert(argc == 3);
    if (!strcmp(argv[1], "weapons")) {
        long assets[HUD_HIRES_MAXIMUM_TEXTURES], count = hud_hires_asset_count();
        for (long i=0; i<count; ++i) assets[i] = i;
        metal_prepare_weapon_hud(assets, count);
        device.ready = 1;
        enabled = 0;
        metal_prepare_weapon_hud(assets, count);
        for (long i=0; i<count; ++i) assert(!prepared[i]);
        assert(!prompt_requests && !prompt_uploads);
        enabled = 1;
        metal_prepare_weapon_hud(assets, count);
        assert(prompt_requests == 1 && prompt_uploads == 1);
        int sniper = 0, pistol = 0;
        unsigned long bytes = 0;
        for (long i=0; i<count; ++i) {
            const struct hud_hires_embedded *sheet = &hud_hires_embedded[i];
            if (!prepared[i]) continue;
            assert(prepared[i] == 1 && !sheet->title && !strstr(sheet->tag,"_sm") && !strstr(sheet->tag,"split"));
            bytes += sheet->width * sheet->height * 4;
            sniper |= strstr(sheet->tag,"sniper_scope_mask2") != NULL;
            pistol |= strstr(sheet->tag,"pistol_scope_mask") != NULL;
        }
        assert(sniper && pistol && bytes <= 40 * 1024 * 1024);
    } else if (!strcmp(argv[1], "decode")) {
        for (long asset = 0; asset < hud_hires_asset_count(); asset++) {
            unsigned long width, height;
            const struct hud_hires_embedded *embedded = &hud_hires_embedded[asset];
            unsigned char *pixels = hud_hires_override_pixels(asset, &width, &height);
            int needs = hud_hires_override_needs_original(asset);
            assert(needs == (embedded->cell_count || !embedded->png));
            /* One made with its bitmap's art has no pixels without that art. */
            assert(!pixels == needs && (pixels || (!width && !height)));
            if (pixels) {
                char path[4096];
                assert(snprintf(path, sizeof(path), "%s/%ld.rgba", argv[2], asset) > 0);
                FILE *file = fopen(path, "wb"); assert(file);
                assert(fwrite(pixels, 1, width * height * 4, file) == width * height * 4);
                assert(!fclose(file)); free(pixels);
            }
            printf("%ld %u %u %d %d %u %d %d\n", asset, embedded->width, embedded->height,
                embedded->title, embedded->coverage, embedded->cell_count, embedded->smooth, embedded->png != NULL);
        }
    } else if (!strcmp(argv[1], "over")) {
        /* <folder>/original.rgba holds every asset's art, one after another. */
        char path[4096];
        assert(snprintf(path, sizeof(path), "%s/original.rgba", argv[2]) > 0);
        FILE *input = fopen(path, "rb"); assert(input);
        for (long asset = 0; asset < hud_hires_asset_count(); asset++) {
            const struct hud_hires_embedded *embedded = &hud_hires_embedded[asset];
            unsigned long scale = (unsigned long)embedded->bitmap, width, height;
            unsigned long original_width = embedded->width / scale, original_height = embedded->height / scale;
            unsigned char *original = malloc(original_width * original_height * 4);
            assert(original && fread(original, 1, original_width * original_height * 4, input) ==
                original_width * original_height * 4);
            /* Art of another size is refused and leaves the texture usable. */
            assert(!hud_hires_override_pixels_over(asset, original, original_width / 2, original_height, &width, &height));
            assert(!hud_hires_override_pixels_over(asset, NULL, original_width, original_height, &width, &height));
            unsigned char *pixels = hud_hires_override_pixels_over(asset, original, original_width, original_height,
                &width, &height);
            assert(pixels && width == embedded->width && height == embedded->height);
            assert(snprintf(path, sizeof(path), "%s/over%ld.rgba", argv[2], asset) > 0);
            FILE *file = fopen(path, "wb"); assert(file);
            assert(fwrite(pixels, 1, width * height * 4, file) == width * height * 4);
            assert(!fclose(file)); free(pixels); free(original);
        }
        assert(!fclose(input));
    } else if (!strcmp(argv[1], "fonts")) {
        for (unsigned int i = 0; i < text_hires_embedded_count; i++) {
            const struct text_hires_embedded *font = &text_hires_embedded[i];
            const unsigned char *data = (const unsigned char *)font->data;
            assert(font->size > 12 && data[0] == 0 && data[1] == 1 && data[2] == 0 && data[3] == 0);
            for (unsigned int j = 0; j < i; j++)
                if (!strcmp(font->file, text_hires_embedded[j].file))
                    assert(font->data == text_hires_embedded[j].data);
            char path[4096];
            assert(snprintf(path, sizeof(path), "%s/font%u.ttf", argv[2], i) > 0);
            FILE *file = fopen(path, "wb"); assert(file);
            assert(fwrite(font->data, 1, font->size, file) == font->size);
            assert(!fclose(file));
            printf("%s %s %u\n", font->tag, font->file, font->size);
        }
    } else if (!strcmp(argv[1], "invalid")) {
        const long invalid[] = {-1, (long)hud_hires_embedded_count, 1L << 30};
        for (unsigned i = 0; i < sizeof(invalid)/sizeof(invalid[0]); i++) {
            unsigned long width = 123, height = 456;
            assert(!hud_hires_override_pixels(invalid[i], &width, &height));
            assert(!width && !height);
        }
        unsigned long dimension = 123;
        assert(!hud_hires_override_pixels(0, NULL, &dimension) && !dimension);
        dimension = 123;
        assert(!hud_hires_override_pixels(0, &dimension, NULL) && !dimension);
    } else {
        assert(!strcmp(argv[1], "original") || !strcmp(argv[1], "modified"));
        enabled = !strcmp(argv[1], "modified");
        /* An empty modified level has CRC zero, unlike the authored bitmap.
         * Avoid pointer-to-32-bit-long conversion on Windows hosts. */
        assert(hud_hires_embedded[0].crc != 0);
        assert(hud_hires_override_find(0, 128, 128, 0) == -1);
        assert(lookups == enabled);
    }
    return 0;
}
'''


def words(data):
    """Bytes as the 32-bit words tools/embed_assets.py embeds."""
    padded = data + b"\0" * (-len(data) % 4)
    return ", ".join(f"0x{word:08x}u" for word in struct.unpack(f"<{len(padded) // 4}I", padded))


def enlarged(original, width, height, scale, smooth):
    """An RGBA picture (its bytes, rows top first) enlarged as hud_hires.h says:
    texel centres kept at (x + 0.5), edges clamped, each way in turn; linear,
    or Catmull-Rom. Returns rows of texels of four unrounded channels."""
    def taps(size):
        result = []
        for index in range(size * scale):
            position = (index + 0.5) / scale - 0.5
            whole = math.floor(position)
            t = position - whole
            weights = ((-0.5 * t + t ** 2 - 0.5 * t ** 3, 1 - 2.5 * t ** 2 + 1.5 * t ** 3,
                        0.5 * t + 2 * t ** 2 - 1.5 * t ** 3, -0.5 * t ** 2 + 0.5 * t ** 3)
                       if smooth else (0.0, 1 - t, t, 0.0))
            result.append([(min(max(whole - 1 + tap, 0), size - 1), weights[tap]) for tap in range(4)])
        return result

    across, down = taps(width), taps(height)
    rows = [[[sum(original[(y * width + column) * 4 + channel] * weight for column, weight in across[x])
              for channel in range(4)] for x in range(width * scale)] for y in range(height)]
    return [[[min(max(sum(rows[row][x][channel] * weight for row, weight in down[y]), 0), 255)
              for channel in range(4)] for x in range(width * scale)] for y in range(height * scale)]


@unittest.skipUnless(Image and shutil.which("clang"), "Pillow and clang required")
class HudHiresPixelsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix="halo-hud-pixels-")
        folder = Path(cls.directory.name)
        embedded = folder / "embedded.c"
        subprocess.run([sys.executable, str(ROOT / "tools/embed_assets.py"), str(embedded)], check=True)
        wrapper = folder / "decoder.c"
        from tools.test_metal_backbuffer_history import function
        metal = (ROOT / "port/linux/src/d3d8_metal.c").read_text()
        wrapper.write_text(HARNESS.replace("/* WEAPON PREPARATION */", function(metal, "metal_prepare_weapon_hud")))
        # Only the game's allocator boundary is supplied by the host. Inflate,
        # PNG filters and checksums all remain production implementations.
        shim = folder / "cseries.h"
        shim.write_text('#ifndef HUD_TEST_CSERIES_H\n#define HUD_TEST_CSERIES_H\n'
                        '#include <stdlib.h>\ntypedef unsigned char Byte;\n#define TRUE 1\n'
                        '#define debug_malloc(size,clear,file,line) calloc(1,size)\n'
                        '#define debug_free(ptr,file,line) free(ptr)\n#endif\n')
        cls.executable = folder / ("decoder.exe" if sys.platform == "win32" else "decoder")
        # Exercise the game's old inflate and its exact Z_BUF_ERROR behavior.
        sources = [ROOT / "source/memory/zlib" / (name + ".c") for name in (
            "uncompr", "inflate", "infblock", "infcodes", "inffast", "inftrees",
            "infutil", "adler32", "crc32", "zutil")]
        command = ["clang", "-std=c11", "-O2", "-Wno-deprecated-non-prototype",
                   "-include", str(shim), "-I", str(folder),
                   "-I", str(ROOT / "port/linux/src"), "-I", str(ROOT / "source"),
                   str(wrapper), str(embedded), *map(str, sources), "-o", str(cls.executable)]
        result = subprocess.run(command, text=True, capture_output=True)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        cls.assets = [("port/assets/hud", asset, 0) for asset in
            json.loads((ROOT / "port/assets/hud/layout.json").read_text())["assets"]]
        cls.assets += [("port/assets/titles", asset, 1) for asset in
            json.loads((ROOT / "port/assets/titles/titles.json").read_text())["assets"]]
        cls.assets += [("port/assets/buttons", asset, 0) for asset in
            json.loads((ROOT / "port/assets/buttons/buttons.json").read_text())["assets"]]
        cls.command, cls.wrapper = command, wrapper

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def run_fixture(self, mode):
        result = subprocess.run([str(self.executable), mode, self.directory.name],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_all_embedded_redraws_decode_to_exact_rgba(self):
        decoded = [tuple(map(int, line.split())) for line in self.run_fixture("decode").splitlines()]
        self.assertEqual(len(decoded), len(self.assets))
        for index, width, height, title, coverage, cell_count, smooth, has_png in decoded:
            folder, asset, expected_title = self.assets[index]
            with self.subTest(asset=asset["name"]):
                scale = asset.get("enlarge", asset.get("scale"))
                self.assertEqual(title, expected_title)
                self.assertEqual(coverage, int(any(cell["kind"] == "meter" for cell in asset.get("cells", []))))
                self.assertEqual((width, height), (asset["width"] * scale, asset["height"] * scale))
                self.assertEqual(cell_count, len(asset.get("sprites", [])))
                self.assertEqual(smooth, int(bool(asset.get("smooth"))))
                self.assertEqual(has_png, int("enlarge" not in asset))
                written = Path(self.directory.name) / f"{index}.rgba"
                if cell_count or not has_png:
                    self.assertFalse(written.exists())
                    continue
                with Image.open(ROOT / folder / (asset["name"] + ".png")) as image:
                    self.assertEqual((width, height), image.size)
                    self.assertEqual(written.read_bytes(), image.convert("RGBA").tobytes())

    def test_textures_made_with_their_bitmaps_art_enlarge_it_and_lay_their_cells_over(self):
        folder = Path(self.directory.name) / "over"
        folder.mkdir()
        chance = random.Random(20261130)
        drawing = bytes(chance.randrange(256) for _ in range(64 * 64 * 4))
        png = io.BytesIO()
        Image.frombytes("RGBA", (64, 64), drawing).save(png, "PNG")
        # (original size, scale, smooth, cells, has a drawing); the scale is in the table's bitmap field.
        cases = [((8, 4), 4, 1, [], False), ((8, 4), 2, 0, [], False),
                 ((8, 8), 8, 0, [(1, 2, 4, 5), (6, 0, 8, 8)], True), ((16, 16), 4, 1, [(0, 0, 3, 16)], True),
                 ((4, 2), 16, 1, [], False), ((2, 2), 32, 0, [(0, 0, 1, 1)], True)]
        table, originals = [], []
        source = '#include "hud_hires.h"\n#include "text_hires.h"\n'
        source += f"static const unsigned int drawing[] = {{ {words(png.getvalue())} }};\n"
        for index, ((width, height), scale, smooth, cells, has_png) in enumerate(cases):
            if cells:
                flat = ", ".join(str(value) for cell in cells for value in cell)
                source += f"static const unsigned short cells{index}[] = {{ {flat} }};\n"
            table.append(f'{{ "made up", {scale}, {width * scale}, {height * scale}, 1u, 0, 0, '
                         f'{"cells%d" % index if cells else "0"}, {len(cells)}, {smooth}, '
                         f'{"drawing" if has_png else "0"}, {len(png.getvalue()) if has_png else 0} }}')
            originals.append(bytes(chance.randrange(256) for _ in range(width * height * 4)))
        rows = ",\n".join(table)
        source += f"const struct hud_hires_embedded hud_hires_embedded[] = {{\n{rows}\n}};\n"
        source += f"const unsigned int hud_hires_embedded_count = {len(cases)};\n"
        source += ("const struct text_hires_embedded text_hires_embedded[] = { { 0 } };\n"
                   "const unsigned int text_hires_embedded_count = 0;\n")
        (folder / "embedded.c").write_text(source)
        (folder / "original.rgba").write_bytes(b"".join(originals))
        executable = folder / ("over.exe" if sys.platform == "win32" else "over")
        embedded = str(Path(self.directory.name) / "embedded.c")
        command = [str(folder / "embedded.c") if part == embedded else part for part in self.command[:-1]]
        result = subprocess.run(command + [str(executable)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = subprocess.run([str(executable), "over", str(folder)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for index, (((width, height), scale, smooth, cells, has_png), original) in enumerate(zip(cases, originals)):
            with self.subTest(case=index):
                made = (folder / f"over{index}.rgba").read_bytes()
                self.assertEqual(len(made), width * scale * height * scale * 4)
                expected = enlarged(original, width, height, scale, smooth)
                worst, outside = 0.0, []
                for y in range(height * scale):
                    for x in range(width * scale):
                        texel = made[(y * width * scale + x) * 4:(y * width * scale + x) * 4 + 4]
                        if any(left * scale <= x < right * scale and top * scale <= y < bottom * scale
                               for left, top, right, bottom in cells):
                            # A cell of the drawing is the drawing's own texels.
                            self.assertEqual(texel, drawing[(y * 64 + x) * 4:(y * 64 + x) * 4 + 4], (x, y))
                        else:
                            # Everything else is the art, enlarged.
                            worst = max(worst, *(abs(texel[channel] - expected[y][x][channel]) for channel in range(4)))
                            outside.extend(texel)
                self.assertLessEqual(worst, 0.51)
                if not smooth:
                    # Linear enlargement never leaves the range of the texels it lies between.
                    self.assertGreaterEqual(min(outside), min(original))
                    self.assertLessEqual(max(outside), max(original))

    def test_embedded_fonts_use_real_ttf_data_and_share_reused_font_files(self):
        fonts = json.loads((ROOT / "port/assets/fonts/fonts.json").read_text())["fonts"]
        expected = [(font["tag"], font["file"],
            str((ROOT / "port/assets/fonts" / font["file"]).stat().st_size)) for font in fonts]
        self.assertEqual([tuple(line.split()) for line in self.run_fixture("fonts").splitlines()], expected)
        for index, font in enumerate(fonts):
            with self.subTest(font=font["tag"]):
                self.assertEqual((Path(self.directory.name) / f"font{index}.ttf").read_bytes(),
                                 (ROOT / "port/assets/fonts" / font["file"]).read_bytes())

    def test_invalid_asset_and_missing_dimensions_are_rejected(self):
        self.run_fixture("invalid")

    def test_ios_prepares_weapon_sheets_and_validates_pickup_art_separately(self):
        self.run_fixture("weapons")

    def test_modified_bitmap_does_not_select_redraw(self):
        self.run_fixture("modified")

    def test_original_mode_does_not_look_up_replacements(self):
        self.run_fixture("original")


if __name__ == "__main__":
    unittest.main()
