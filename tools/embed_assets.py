#!/usr/bin/env python3
"""Embeds the high-res HUD textures (port/assets/hud, made by
tools/hud_assets.py), the menus' titles (port/assets/titles, made by
tools/title_assets.py), the controller button pictures (port/assets/buttons,
made by tools/button_assets.py) and the fonts the text is drawn with
(port/assets/fonts) in the game as C data:

    python tools/embed_assets.py OUTPUT.c
    python tools/embed_assets.py --map-pictures OUTPUT.c

The second writes the map list's pictures (port/assets/maps, taken by
tools/map_pictures.py) as port/linux/game/map_pictures.h declares them. The
first writes OUTPUT.c with each PNG and the bitmap it stands for (its tag, index
and the checksum of its pixels, from port/assets/hud/layout.json,
port/assets/titles/titles.json and port/assets/buttons/buttons.json), as
port/linux/src/hud_hires.h declares them. The builds generate it
(hud_assets_build, called by tools/linux_build.py, windows_build.py and
android_build.py), so the PNGs are the committed source and Android needs
no files beside its guest image.

The data are 32-bit words, not bytes: the Android build passes the guest's
assembly through tools/android_asm_convert.py, which rewrites identifiers in
operands and would garble a long .ascii string of binary data.
"""

import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any, List

ROOT = Path(__file__).resolve().parent.parent
HUD_ASSETS = Path("port/assets/hud")
LAYOUT = HUD_ASSETS / "layout.json"
TITLE_ASSETS = Path("port/assets/titles")
TITLE_LIST = TITLE_ASSETS / "titles.json"
FORGE_TITLES = [TITLE_ASSETS / f"forge-{scale}x.bgra.z" for scale in (1, 4)]
BUTTON_ASSETS = Path("port/assets/buttons")
BUTTON_LIST = BUTTON_ASSETS / "buttons.json"
FONT_ASSETS = Path("port/assets/fonts")
FONT_LIST = FONT_ASSETS / "fonts.json"
TIMER_ASSETS = Path("port/assets/timer")
TIMER_LIST = TIMER_ASSETS / "manifest.json"
MAP_PICTURES = Path("port/assets/maps")
# A 128-byte DDS header, then DXT1 at 256x256 and at half that.
MAP_PICTURE_HEADER, MAP_PICTURE_BYTES = 128, 256 * 256 // 2 + 128 * 128 // 2
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def font_files() -> List[str]:
    """The font files fonts.json uses, each once."""
    if not (ROOT / FONT_LIST).is_file():
        return []
    fonts = json.loads((ROOT / FONT_LIST).read_text())["fonts"]
    return sorted({font["file"] for font in fonts})


def textures() -> List[tuple]:
    """The textures: each one's folder, its entry in its list, and whether
    it is a title."""
    result = []
    for folder, listing, title in ((HUD_ASSETS, LAYOUT, False), (TITLE_ASSETS, TITLE_LIST, True),
                                   (BUTTON_ASSETS, BUTTON_LIST, False)):
        if (ROOT / listing).is_file():
            result += [(folder, asset, title) for asset in json.loads((ROOT / listing).read_text())["assets"]]
    return result


def texture_file(asset: dict) -> str:
    """The PNG an entry is drawn from: its own, another entry's ("file": a
    drawing several bitmaps share), or none (an entry with "enlarge", whose
    texture is its bitmap's own art enlarged: port/linux/src/hud_hires.h)."""
    if "enlarge" in asset:
        return ""
    return asset.get("file", asset["name"]) + ".png"


def texture_cells(asset: dict) -> List[int]:
    """The parts of its bitmap an entry's PNG is drawn for, as left, top,
    right and bottom in the bitmap's texels: its sprites' cells, or its
    "over" cells (a drawing laid over part of the bitmap's art); none when
    it is drawn for all of it."""
    cells = [sprite["cell"] for sprite in asset.get("sprites", [])] + asset.get("over", [])
    return [value for cell in cells for value in cell]


def hud_asset_inputs() -> List[Path]:
    """The files the generated source is made from."""
    inputs = [listing for listing in (LAYOUT, TITLE_LIST, BUTTON_LIST, FONT_LIST) if (ROOT / listing).is_file()]
    if not inputs:
        return []
    files = sorted({folder / texture_file(asset) for folder, asset, _ in textures() if texture_file(asset)})
    recordings = json.loads((ROOT / TIMER_LIST).read_text())["files"]
    return [*inputs, *files, *FORGE_TITLES, *(FONT_ASSETS / name for name in font_files()),
            TIMER_LIST, Path("tools/timer_audio_pack.py"), Path("tools/import_performance_audio.py"),
            *(TIMER_ASSETS / (entry["cue"] + ".wav") for entry in recordings)]


def hud_configure_inputs() -> List[Path]:
    """What configure.py is run again for: the lists of assets (and the
    folders, for files added or removed), not each file, which a change of a
    list may rename or remove."""
    inputs = [TIMER_LIST]
    for folder, listing in ((HUD_ASSETS, LAYOUT), (TITLE_ASSETS, TITLE_LIST), (BUTTON_ASSETS, BUTTON_LIST),
                            (FONT_ASSETS, FONT_LIST)):
        if (ROOT / listing).is_file():
            inputs += [folder, listing]
    if (ROOT / MAP_PICTURES).is_dir():
        inputs.append(MAP_PICTURES)
    return inputs


def map_picture_files() -> List[Path]:
    """The maps' pictures, in the order the game searches them."""
    return [MAP_PICTURES / path.name for path in
            sorted((ROOT / MAP_PICTURES).glob("*.dds"), key=lambda path: path.stem)]


def map_pictures() -> List[str]:
    lines = ["/* generated by tools/embed_assets.py from port/assets/maps: do not edit */", "",
             '#include "../../port/linux/game/map_pictures.h"', ""]
    table = []
    for index, path in enumerate(map_picture_files()):
        data = (ROOT / path).read_bytes()
        if (len(data) != MAP_PICTURE_HEADER + MAP_PICTURE_BYTES or data[:4] != b"DDS " or data[84:88] != b"DXT1" or
                struct.unpack_from("<II", data, 12) != (256, 256)):
            sys.exit(f"{path.name}: must be a 256x256 DXT1 DDS with its half size (tools/map_pictures.py)")
        if path.stem != path.stem.lower() or len(path.stem) > 31 or not path.stem.isascii():
            sys.exit(f"{path.name}: must be a map's file name in lower case")
        lines.append(f"static const unsigned int picture{index}[] = {{")
        lines.extend(words(data[MAP_PICTURE_HEADER:]))
        lines.append("};")
        table.append(f'\t{{ "{path.stem}", picture{index} }},')
    return [*lines, "const struct map_picture_embedded map_pictures_embedded[] =", "{", *(table or ["\t{ 0, 0 },"]), "};",
            f"const unsigned int map_pictures_embedded_count = {len(table)};"]


def words(data: bytes) -> List[str]:
    """data as lines of 32-bit words (padded with zeros)."""
    padded = data + b"\0" * (-len(data) % 4)
    values = struct.unpack(f"<{len(padded) // 4}I", padded)
    return ["\t" + ", ".join(f"0x{word:08x}" for word in values[start:start + 8]) + ","
            for start in range(0, len(values), 8)]


def hud_assets_build(n: Any, prefix: str, output: Path) -> List[Path]:
    """Emits the rules that generate output, and the map pictures' source
    beside it; returns both, or nothing when there are no assets."""
    inputs = hud_asset_inputs()
    if not inputs:
        return []
    n.rule(
        name=f"{prefix}_embed_assets",
        command="$python tools/embed_assets.py $out",
        description=f"{prefix.upper()} EMBED $out",
    )
    n.build(outputs=output, rule=f"{prefix}_embed_assets", implicit=[Path("tools/embed_assets.py"), *inputs])
    pictures = output.with_name("map_pictures_assets.c")
    n.rule(
        name=f"{prefix}_embed_map_pictures",
        command="$python tools/embed_assets.py --map-pictures $out",
        description=f"{prefix.upper()} EMBED $out",
    )
    n.build(outputs=pictures, rule=f"{prefix}_embed_map_pictures",
            implicit=[Path("tools/embed_assets.py"), *map_picture_files()])
    return [output, pictures]


def png_size(data: bytes, name: str) -> tuple:
    """The width and height of an 8-bit RGBA, non-interlaced PNG (the only
    kind port/linux/src/hud_hires.c reads)."""
    if data[:8] != PNG_SIGNATURE or data[12:16] != b"IHDR":
        sys.exit(f"{name}: not a PNG")
    width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", data[16:29])
    if depth != 8 or colour != 6 or interlace != 0:
        sys.exit(f"{name}: must be 8-bit RGBA and not interlaced")
    return width, height


def timer_assets() -> List[str]:
    """Embed only the reviewed timer pack, in the mixer's cue order."""
    if __package__:
        from .timer_audio_pack import CUES, validate_manifest, validate_wav
    else:
        from timer_audio_pack import CUES, validate_manifest, validate_wav
    manifest = validate_manifest((ROOT / TIMER_LIST).read_bytes())
    entries = {entry["cue"]: entry for entry in manifest["files"]}
    lines = ['#include "timer_clips.h"']
    table = []
    for index, cue in enumerate(CUES):
        entry = entries[cue]
        data = (ROOT / TIMER_ASSETS / (cue + ".wav")).read_bytes()
        if len(data) != entry["file_bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"Timer recording does not match manifest: {cue}")
        info = validate_wav(data)
        lines.append(f"static const unsigned int timer_pcm{index}[] = {{")
        lines.extend(words(data[44:]))
        lines.append("};")
        table.append(f'    {{ "{cue}", timer_pcm{index}, {len(data)-44}, {info["sample_rate"]}, {info["channels"]} }},')
    return [*lines, "const struct timer_clip timer_clips[] = {", *table, "    { 0 }", "};"]


def write(output: Path, lines: List[str]) -> None:
    """Leaves an unchanged file alone, so that nothing is compiled again."""
    output.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(lines) + "\n"
    if not output.is_file() or output.read_text() != text:
        output.write_text(text)


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--map-pictures":
        return write(Path(sys.argv[2]), map_pictures())
    if len(sys.argv) != 2:
        sys.exit("usage: embed_assets.py [--map-pictures] OUTPUT.c")
    lines = [
        "/* generated by tools/embed_assets.py from port/assets: do not edit */",
        "",
        '#include "hud_hires.h"',
        "",
    ]
    table = []
    embedded = {}
    # A new shell item has no corresponding bitmap in the original map.
    for index, path in enumerate(FORGE_TITLES):
        data = (ROOT / path).read_bytes()
        lines.append(f"const unsigned int forge_title_{index}[] = {{")
        lines.extend(words(data))
        lines.append("};")
        lines.append(f"const unsigned int forge_title_size_{index} = {len(data)};")
    for index, (folder, asset, title) in enumerate(textures()):
        name = texture_file(asset)
        scale = asset.get("enlarge", asset.get("scale"))
        width, height = asset["width"] * scale, asset["height"] * scale
        data_name, size = "0", 0
        if name:
            data = (ROOT / folder / name).read_bytes()
            if png_size(data, name) != (width, height):
                sys.exit(f"{name}: {'x'.join(map(str, png_size(data, name)))}, not {scale}x "
                         f"{asset['name']}'s {asset['width']}x{asset['height']}")
            # (a PNG several entries are drawn from is embedded once)
            if (folder, name) not in embedded:
                embedded[(folder, name)] = f"asset{index}"
                lines.append(f"static const unsigned int asset{index}[] = {{")
                lines.extend(words(data))
                lines.append("};")
                lines.append("")
            data_name, size = embedded[(folder, name)], len(data)
        cells = texture_cells(asset)
        if any(not 0 <= value <= 65535 for value in cells):
            sys.exit(f"{asset['name']}: a cell is outside its bitmap")
        cells_name = "0"
        if cells:
            cells_name = f"cells{index}"
            lines.append(f"static const unsigned short cells{index}[] = {{ {', '.join(map(str, cells))} }};")
            lines.append("")
        tag = asset["tag"].replace("\\", "\\\\")
        coverage = int(any(cell["kind"] == "meter" for cell in asset.get("cells", [])))
        table.append(f'\t{{ "{tag}", {asset["bitmap"]}, {width}, {height}, 0x{asset["crc"]:08x}u, {coverage}, '
                     f'{int(title)}, {cells_name}, {len(cells) // 4}, {int(bool(asset.get("smooth")))}, '
                     f'{data_name}, {size} }},')
    lines.append("const struct hud_hires_embedded hud_hires_embedded[] =")
    lines.append("{")
    lines.extend(table)
    lines.append("};")
    lines.append(f"const unsigned int hud_hires_embedded_count = {len(table)};")
    # (hud_hires.c keeps this many textures at most, and would not draw the rest)
    lines.append(f"typedef char hud_hires_embedded_fits[{len(table)} <= HUD_HIRES_MAXIMUM_TEXTURES ? 1 : -1];")
    lines.append("")
    # the fonts, and which draws each font tag (text_hires.h)
    lines.append('#include "text_hires.h"')
    lines.append("")
    files = font_files()
    for index, name in enumerate(files):
        lines.append(f"static const unsigned int font{index}[] = {{")
        lines.extend(words((ROOT / FONT_ASSETS / name).read_bytes()))
        lines.append("};")
        lines.append("")
    fonts = json.loads((ROOT / FONT_LIST).read_text())["fonts"] if files else []
    lines.append("const struct text_hires_embedded text_hires_embedded[] =")
    lines.append("{")
    for font in fonts:
        index = files.index(font["file"])
        tag = font["tag"].replace("\\", "\\\\")
        size = (ROOT / FONT_ASSETS / font["file"]).stat().st_size
        lines.append(f'\t{{ "{tag}", "{font["file"]}", font{index}, {size}, {int(font.get("units_per_pixel", 0))} }},')
    if not fonts:
        lines.append("\t{ 0 },")
    lines.append("};")
    lines.append(f"const unsigned int text_hires_embedded_count = {len(fonts)};")
    lines.extend(timer_assets())
    write(Path(sys.argv[1]), lines)


if __name__ == "__main__":
    main()
