#!/usr/bin/env python3
"""Take the map list's pictures of community maps, in the game.

    uv run --with pillow --with numpy python tools/map_pictures.py take --output build/pictures MAP.map ...
    uv run --with pillow --with numpy python tools/map_pictures.py sheet --output build/pictures
    uv run --with pillow --with numpy python tools/map_pictures.py make --output build/pictures [--to port/assets/maps]

"take" starts each map alone in an isolated game and photographs it from its
best views, which the game finds itself (port/linux/game/map_view.c).
"sheet" lays the candidates out to choose from. "make" writes the chosen ones,
from the "choices.json" beside them ({"map": number}; the first when a map is
not in it), as <map>.dds: DXT1, 256x256, stretched from the 140x114 the Xbox
draws its own pictures at, with the half size after it.

The game embeds port/assets/maps (tools/embed_assets.py). A <map>.dds beside a
map in the maps folder is used instead, so any map can have a picture.
"""
import argparse
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from menu_layout_check import Console  # noqa: E402
from primary_checkout import PRIMARY  # noqa: E402

ASPECT = 140 / 114
SIDE = 256
DARK = 56  # average level, of 255, a picture is lifted to
HEIGHT = 960
PICTURES = ROOT / "port/assets/maps"


def start(folder, source, args, port):
    saves, data, frames = folder / "saves", folder / "data", folder / "frames"
    for directory in (saves, data / "maps", frames):
        directory.mkdir(parents=True)
    for cache in (PRIMARY / "assets/maps").glob("*.map"):
        (data / "maps" / cache.name).symlink_to(cache.resolve())
    link = data / "maps" / source.name
    if not link.exists():
        link.symlink_to(source.resolve())
    (data / "init.txt").write_text(f'game_variant slayer\nmap_name "{source.stem}"\n')
    (saves / "config.toml").write_text(f'''[network]
online = false
public_games = false
allow_upnp = false
join_from_clipboard = false
[discord]
application_id = ""
[update]
auto = false
[display]
fullscreen = false
interpolation = false
render_height = {HEIGHT}
defaults_revision = 1
[audio]
enabled = false
[debug]
hidden_window = true
telnet_console = true
telnet_console_port = {port}
screenshot_every = 12
screenshot_directory = {json.dumps(str(frames))}
exit_after = {args.timeout}.0
''')
    environment = dict(os.environ, HALO_DATA_ROOT=str(data), HALO_SAVE_ROOT=str(saves), HALO_WINDOWED="1",
                       HALO_SCREEN_WIDTH="640", HALO_WINDOW_SCALE="1", HALO_VOLUME="0", HALO_NO_AUDIO="1")
    with (folder / "game.log").open("w") as log:
        return subprocess.Popen([str(args.executable), str(args.guest)], env=environment, cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT)


def take(source, args):
    """Photograph one map; return the candidates' file names, best first."""
    from PIL import Image
    folder = args.output / source.stem
    if (folder / "views.json").exists():
        return json.loads((folder / "views.json").read_text())
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    game = start(folder, source, args, port)
    console = Console(port)
    frames = folder / "frames"
    deadline = time.monotonic() + args.timeout - 5

    def ask(command):
        reply = console.command(command, until="view: ", timeout=30)
        return next((line.split("view: ", 1)[1].strip() for line in reply.splitlines() if "view: " in line), "")

    def frame_after(moment, count):
        """The newest whole picture, once `count` have been started since `moment`."""
        while time.monotonic() < deadline and game.poll() is None:
            fresh = sorted(f for f in frames.glob("*.bmp") if f.stat().st_mtime > moment)
            if len(fresh) > count:
                return fresh[-2]
            time.sleep(0.05)
        raise RuntimeError("no pictures")
    try:
        found = 0
        while not found:
            if time.monotonic() > deadline or game.poll() is not None:
                raise RuntimeError("the map did not start")
            time.sleep(1)
            match = re.match(r"(\d+) found", ask("view"))
            found = int(match[1]) if match else 0
        views = []
        for number in range(1, min(found, args.views) + 1):
            place = ask(f"view {number}")
            moment = time.time()
            time.sleep(args.settle)
            shot = frame_after(moment, 3)
            with Image.open(shot) as picture:
                picture = picture.convert("RGB")
                width = min(picture.width, round(picture.height * ASPECT))
                left = (picture.width - width) // 2
                picture = picture.crop((left, 0, left + width, picture.height))
                picture.save(folder / f"{number:02}.png")
            for frame in sorted(frames.glob("*.bmp"))[:-1]:
                frame.unlink()
            views.append({"file": f"{number:02}.png", "view": place})
        (folder / "views.json").write_text(json.dumps(views, indent=2) + "\n")
        return views
    finally:
        game.terminate()
        try:
            game.wait(timeout=5)
        except subprocess.TimeoutExpired:
            game.kill()
        for name in ("frames", "data", "saves"):
            shutil.rmtree(folder / name, ignore_errors=True)


def sheet(args):
    """Rows of candidates, a few maps to a page."""
    from PIL import Image, ImageDraw
    maps = sorted(p.parent for p in args.output.glob("*/views.json"))
    if args.maps:
        maps = [m for m in maps if m.name in {Path(name).stem for name in args.maps}]
    cell, rows = (280, 228), args.rows
    for page in range(0, len(maps), rows):
        group = maps[page:page + rows]
        canvas = Image.new("RGB", (cell[0] * args.views, (cell[1] + 18) * len(group)), (24, 24, 24))
        draw = ImageDraw.Draw(canvas)
        for row, folder in enumerate(group):
            top = row * (cell[1] + 18)
            draw.text((6, top + 3), folder.name, fill=(255, 220, 90))
            for view in json.loads((folder / "views.json").read_text())[:args.views]:
                number = int(view["file"][:2])
                with Image.open(folder / view["file"]) as picture:
                    canvas.paste(picture.resize(cell, Image.LANCZOS), ((number - 1) * cell[0], top + 18))
                draw.text(((number - 1) * cell[0] + 6, top + 22), str(number), fill=(255, 255, 255))
        name = args.output / f"sheet-{page // rows + 1:02}.png"
        canvas.save(name)
        print(name, " ".join(folder.name for folder in group))


def legible(picture):
    """A night map's picture, lifted until it reads at the size of a thumbnail."""
    from PIL import ImageStat
    for gamma in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5):
        lifted = picture.point([round(255 * (level / 255) ** gamma) for level in range(256)] * 3)
        if ImageStat.Stat(lifted.convert("L")).mean[0] >= DARK:
            break
    return lifted


def dds(picture):
    """DXT1 at SIDE and half of it, in one file."""
    from PIL import Image
    levels = []
    for side in (SIDE, SIDE // 2):
        level = io.BytesIO()
        picture.resize((side, side), Image.LANCZOS, reducing_gap=3).save(level, "DDS", pixel_format="DXT1")
        levels.append(level.getvalue())
    header = bytearray(levels[0][:128])
    header[8:12] = (0x0A1007).to_bytes(4, "little")  # with a linear size and mipmaps
    header[20:24] = (SIDE * SIDE // 2).to_bytes(4, "little")
    header[28:32] = (2).to_bytes(4, "little")
    header[108:112] = (0x401008).to_bytes(4, "little")
    return bytes(header) + levels[0][128:] + levels[1][128:]


def make(args):
    from PIL import Image
    choices = args.output / "choices.json"
    chosen = json.loads(choices.read_text()) if choices.exists() else {}
    args.to.mkdir(parents=True, exist_ok=True)
    count = 0
    for folder in sorted(p.parent for p in args.output.glob("*/views.json")):
        with Image.open(folder / f"{chosen.get(folder.name, 1):02}.png") as picture:
            data = dds(legible(picture.convert("RGB")))
        (args.to / (folder.name.lower() + ".dds")).write_bytes(data)
        count += 1
    print(f"{count} pictures in {args.to}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                     fromfile_prefix_chars="@")
    parser.add_argument("action", choices=("take", "sheet", "make"))
    parser.add_argument("maps", nargs="*", help="take: map files, or @FILE with one on each line; sheet: map names")
    parser.add_argument("--output", type=Path, required=True, help="Folder for the candidates; finished maps are kept")
    parser.add_argument("--to", type=Path, default=PICTURES)
    parser.add_argument("--views", type=int, default=6)
    parser.add_argument("--rows", type=int, default=6)
    parser.add_argument("--settle", type=float, default=0.8, help="Seconds for a view's textures to load")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--executable", type=Path, default=ROOT / "build/macos-metal/halo")
    parser.add_argument("--guest", type=Path, default=ROOT / "build/macos-metal/halo_guest.elf")
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.action == "sheet":
        return sheet(args)
    if args.action == "make":
        return make(args)
    failed = []
    for name in args.maps:
        source = Path(name)
        started = time.monotonic()
        for attempt in range(2):
            try:
                views = take(source, args)
                print(f"{source.stem}: {len(views)} views, {time.monotonic() - started:.0f} s", flush=True)
                break
            except (OSError, RuntimeError) as error:
                print(f"{source.stem}: {error}", flush=True)
        else:
            failed.append(source.stem)
    if failed:
        sys.exit("No pictures of " + ", ".join(failed))


if __name__ == "__main__":
    main()
