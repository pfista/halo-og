#!/usr/bin/env python3
"""Exercise the real Pause editor, disk saves and an invite join on one Mac."""
import argparse
from contextlib import ExitStack
import hashlib
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import time

from macos_multiplayer_smoke import BUILD, ROOT, prepare, read_host_invite, read_log
from menu_layout_check import Console, run_tour


# In the palette's order.
OBJECTIVES = ("Red Flag", "Blue Flag", "Ball Start", "Hill", "Checkpoint", "Teleporter In", "Teleporter Out")


def wait_for(process, folder, pattern, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and process.poll() is None:
        if re.search(pattern, read_log(folder)):
            return
        time.sleep(0.15)
    raise RuntimeError(f"{folder.name} did not reach {pattern!r}, see {folder / 'game.log'}")


def open_pause(console, folder):
    """A game's first moments ignore Start, longer on a busy Mac."""
    for _ in range(6):
        console.press("start")
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if "pause_1p" in console.screen():
                run_tour(console, folder, [("expect", "pause_1p"), ("focus", "3")])
                return
            time.sleep(0.2)
    if (folder / "screens").is_dir():
        run_tour(console, folder, [("shot", "no-pause")])
    raise RuntimeError(f"{folder.name} did not open Pause: {console.state()}")


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--port", type=int, default=24981)
    parser.add_argument("--pictures", action="store_true")
    parser.add_argument("--seconds", type=int, default=240, help="When both games end by themselves")
    parser.add_argument("--host-address", help="A configured local IPv4 address; default the main one")
    parser.add_argument("--client-address", default="127.0.0.1", help="Another one, for the joining game")
    parser.add_argument("--build", type=Path, default=BUILD, help="Folder with halo and halo_guest.elf")
    parser.add_argument("--full-budget", action="store_true", help="Also transfer a maximum-size test layout")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    host, client = output / "host", output / "client"
    address = args.host_address
    if not address:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("192.0.2.1", 9))
            address = route.getsockname()[0]
    with ExitStack() as stack:
        def launch(folder, invite=None):
            pictures = args.pictures and folder == host
            env = prepare(folder, folder.name, "invite", args.seconds, address, args.client_address, "slayer", 0,
                          screenshot_every=10 if pictures else 0)
            config = folder / "saves/config.toml"
            settings = [line for line in config.read_text().replace("[network]",
                        '[network]\npublic_games = false\ndirectory_url = ""').splitlines()
                        if not line.startswith(("test_input ", "network_test_shoot", "network_test_kill",
                                                "network_test_start", "broadcast ="))]
            # The join bot accepts the first advertised game. Keep ordinary
            # discovery away from 127.0.0.1:5150 so it only sees our invite.
            settings.insert(settings.index("[network]") + 1, 'broadcast = "127.0.0.2"')
            settings += ["network_test_start = 4.0", "ui_layout_check = true"]
            settings += ["telnet_console = true", f"telnet_console_port = {args.port + (folder == client)}"]
            if pictures:
                (folder / "screens").mkdir()
                stack.callback(shutil.rmtree, folder / "frames", ignore_errors=True)
            config.write_text("\n".join(settings + ["[display]", "render_height = 480",
                                                      "defaults_revision = 1", "fullscreen = false", ""]))
            (folder / "data/init.txt").write_text("")
            stream = stack.enter_context((folder / "game.log").open("w"))
            command = [str(args.build / "halo"), str(args.build / "halo_guest.elf")]
            if invite:
                command.append(invite)
            process = subprocess.Popen(command, env=env, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
            stack.callback(stop, process)
            return process

        server = launch(host)
        wait_for(server, host, r"network test: tick ")
        console = Console(args.port)

        def press(buttons):
            for button in buttons.split():
                console.press(button)

        def shot(name):
            if args.pictures:
                run_tour(console, host, [("shot", name)])

        open_pause(console, host)
        if not console.state()[2].endswith("\\forge"):
            raise RuntimeError("Forge row missing")
        shot("pause")
        press("a")
        wait_for(server, host, "Forge: editor opened", 5)
        shot("palette")
        press("a rb:250 lt+right lt+rsl:700 lt+rsu:900 lt+lsr:600")
        shot("holding")
        press("rt left right")
        wait_for(server, host, "Forge: Redone", 4)
        press("rt x")
        wait_for(server, host, r"Forge: Deleted \(0 placements\)", 4)
        press("left")
        wait_for(server, host, r"Forge: Undone \(1 placements\)", 4)
        # Rise before placing a pickup so it is clear of the boulder.
        press("rb:400")
        press("x right a right down right right down right a rt x right a right right rt")
        wait_for(server, host, r"Forge: placed Red Spawn \(3 placements\)", 4)
        shot("placed")
        # One of each objective. The palette opens on the last thing placed.
        press("x right")
        shot("objectives")
        press("b")
        count = 3
        for number, name in enumerate(OBJECTIVES):
            press("x " + ("down " if number else "right ") + "a " + ("right rt" if number % 2 else "left rt"))
            count += 1
            wait_for(server, host, rf"Forge: placed {name} \({count} placements\)", 6)
        shot("all-objectives")
        press("x up up up a down")
        shot("hill-properties")
        press("right right a rt")
        count += 1
        wait_for(server, host, rf"Forge: placed Hill \({count} placements\)", 6)
        press("down")
        shot("tools")
        press("up up up a a")
        wait_for(server, host, "Forge: Layout saved", 4)
        files = list((host / "saves/u").glob("*.ogmap"))
        if len(files) != 1 or files[0].stat().st_size != 72 + 20 * count:
            raise RuntimeError(f"Expected {count} saved placement records")
        named = files[0].with_name(files[0].name[:70] + ".name")
        if not named.is_file() or named.read_text() != "bloodgulch\n":
            raise RuntimeError("The save does not name its map for the map list")
        data = files[0].read_bytes()
        if data[:6] != b"OGMP\x01\x00" or data[74:76] != bytes([2, 45]):
            raise RuntimeError("Expected an OG Map V1 Slayer pickup with a 45-second respawn")
        press("down up a a")
        wait_for(server, host, r"Forge: Layout cleared \(0 placements\)", 4)
        if args.full_budget:
            placed = count
            # Grow only this isolated save. The real client must reconstruct
            # 128 placements from one reliable packet, including static props.
            data = bytearray(files[0].read_bytes()[:-32])
            count = data[6] = 128
            for i in range(count - placed):
                prop = bytearray(data[40:60])
                z = struct.unpack_from("<i", prop, 8)[0]
                struct.pack_into("<i", prop, 8, z + i + 1)
                data += prop
            files[0].write_bytes(data + hashlib.sha256(data).digest())
        press("down up up a")
        shot("load")
        press("a up")
        wait_for(server, host, f"Forge: playing {count} placements", 8)
        shot("play")
        print("Placed scenery, pickup and spawn. Undo, redo, save, clear, reload and play passed.", flush=True)
        invite = read_host_invite(host)
        if not invite:
            raise RuntimeError("Local invite not available")
        guest = launch(client, invite)
        wait_for(guest, client, f"Forge: playing {count} placements")
        for process, folder in ((server, host), (guest, client)):
            wait_for(process, folder, r"network test: tick [^\n]*player 0:[^\n]*player 1:[^\n]*received [1-9]")
            if re.search(r"ASSERTION FAILED|Halo fault|guest abort|ui layout: ", read_log(folder), re.I):
                raise RuntimeError(f"See diagnostics in {folder}")
        open_pause(console, host)
        if not console.state()[2].endswith("\\leave_game"):
            raise RuntimeError("Host should lose edit access with another machine connected")
        guest_console = Console(args.port + 1)
        open_pause(guest_console, client)
        if not guest_console.state()[2].endswith("\\forge"):
            raise RuntimeError("Guest save action missing")
        guest_console.press("a")
        guest_console.press("a")
        copies = list((client / "saves/u").glob("*.ogmap"))
        if len(copies) != 1 or copies[0].read_bytes() != files[0].read_bytes():
            raise RuntimeError("Guest did not save exactly one matching copy")
        print("Late join, two-way updates, host edit lock and byte-identical guest copy passed.")


if __name__ == "__main__":
    main()
