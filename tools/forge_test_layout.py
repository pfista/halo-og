"""Write a saved Forge layout that uses every kind of objective, for the match smokes.

Pieces stand on the map's own player starts, so they are always in reach.
Record layout: port/linux/game/forge_layout.c.
"""
import hashlib
import math
from pathlib import Path
import struct
import zlib

if __package__:
    from .ogmap import map_bytes
else:
    from ogmap import map_bytes

TAG_BASE = 0x803A6000
STARTS, MARKERS = (0x354, 0x34), (0x378, 0x94)
UNITS, TURN = 256, 24
RED_FLAG, BLUE_FLAG, BALL, HILL, GATE, ENTRANCE, EXIT = range(0xFFE0, 0xFFE7)
# The game type each objective belongs to; a teleporter works in every one.
GAME_TYPES = {RED_FLAG: 1, BLUE_FLAG: 1, BALL: 3, HILL: 4, GATE: 5}


def scenario(path):
    """The player starts (x, y, z, facing, team) and markers (x, y, z, facing, type, id) of an Xbox cache."""
    data = map_bytes(path)
    if data[2048:2049] == b"\x78":
        data = data[:2048] + zlib.decompress(data[2048:])
    offset, size = struct.unpack_from("<II", data, 0x10)
    tags = data[offset:offset + size]
    entries, scenario_id = struct.unpack_from("<Ii", tags)
    body = struct.unpack_from("<I", tags, entries - TAG_BASE + (scenario_id & 0xFFFF) * 32 + 20)[0] - TAG_BASE

    def block(field, stride):
        count, address = struct.unpack_from("<iI", tags, body + field)
        return [tags[address - TAG_BASE + i * stride:][:stride] for i in range(count)]
    return ([struct.unpack_from("<4fh", start) for start in block(*STARTS)],
            [struct.unpack_from("<4fhh", marker) for marker in block(*MARKERS)])


def apart(places, count):
    """The first place and the ones furthest from those already taken."""
    taken = [places[0]]
    while len(taken) < min(count, len(places)):
        taken.append(max(places, key=lambda p: min(math.dist(p[:3], q[:3]) for q in taken)))
    return taken


def objectives(path):
    starts, markers = scenario(path)
    red = [s for s in starts if s[4] == 0] or starts
    blue = [s for s in starts if s[4] == 1] or starts[::-1]
    spread = apart(starts, 12)
    pieces = [(RED_FLAG, red[0], 0), (BLUE_FLAG, blue[0], 0)]
    pieces += [(BALL, place, 0) for place in spread[:2]]
    pieces += [(HILL, spread[2 % len(spread)], 6), (HILL, spread[3 % len(spread)], 0)]
    # Checkpoints follow the map around its middle, the way a track would.
    middle = [sum(axis) / len(starts) for axis in list(zip(*starts))[:2]]
    track = sorted(spread[:6], key=lambda p: math.atan2(p[1] - middle[1], p[0] - middle[0]))
    pieces += [(GATE, place, 0) for place in track]
    pieces += [(ENTRANCE, spread[-1], 3), (EXIT, spread[-2], 3)]
    return pieces, markers


def write(path, saves, slot=1):
    """Save the layout for this map in an isolated save folder; return how many pieces it has."""
    path = Path(path).resolve()
    pieces, _ = objectives(path)
    base = hashlib.sha256(map_bytes(path)).digest()
    body = b"OGMP\x01\x00" + bytes([len(pieces), 0]) + base
    for asset, place, value in pieces:
        yaw = round(place[3] / math.tau * TURN) % TURN
        # Just clear of the floor, as the editor puts them.
        spot = round(place[0] * UNITS), round(place[1] * UNITS), math.ceil(place[2] * UNITS) + 2
        body += struct.pack("<3iH6B", *spot, asset, GAME_TYPES.get(asset, 0), 0, yaw, 0, 0, value)
    folder = Path(saves) / "u"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"forge-{base.hex()}-{slot}.ogmap").write_bytes(body + hashlib.sha256(body).digest())
    (folder / f"forge-{base.hex()}.name").write_text(path.stem + "\n")
    return len(pieces)
