#!/usr/bin/env python3
"""Make, read and migrate .ogmap files: one Halo OG map in one file.

    python3 tools/ogmap.py pack MAP.map --title "Chill Out" --pack "Digsite MP" --picture MAP.dds --output maps/
    python3 tools/ogmap.py pack-all tools/map_packs/digsite-mp.json --maps FOLDER --pictures FOLDER --output maps/
    python3 tools/ogmap.py show FILE.ogmap ...
    python3 tools/ogmap.py unpack FILE.ogmap --output FILE.map
    python3 tools/ogmap.py migrate FILE.ogmap|FOLDER ...
    python3 tools/ogmap.py catalog FILE.ogmap|FOLDER ... --output NEW_FOLDER [--previous LIVE_CATALOG.json]

The file is the converted Xbox v5 map unchanged, the information about it, and
a 48-byte footer. Everything is little-endian.

    map            the .map, byte for byte
    information    parts: 4-character name, u16 part version, u16 zero, u32 size, bytes
    footer         SHA-256 of the information, u32 map size, u32 information size,
                   "OGMP", u8 schema, u8 oldest schema whose readers can play it, u16 zero

    TEXT 1   "name=value" lines: id, title, pack, author, sections (structure
             BSPs), map_sha256. The game shows the title and pack: up to 31
             printable ASCII characters.
    PICT 1   the map list's picture, a .dds from tools/map_pictures.py

The game knows a map by the SHA-256 of the map alone. Changing the rest,
or migrating it to a later schema, leaves saved layouts and joins working.

To change the schema: add a part, a line of TEXT or a new version of a part,
raise SCHEMA here and OGMAP_SCHEMA in halo_ogmap.h, and add a step to
MIGRATIONS. Raise OLDEST_READER only when older games cannot play the result.

`catalog` makes what tools/publish_map_catalog.py uploads. Installed games get a
new edition of a map when its entry's "replaces" names the edition they have:
give the live catalog as --previous and it does. Games skip entry fields they
do not know, so new ones are fine; those there now must keep their meaning.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import zlib

if __package__:
    from .map_catalog import MAX_CATALOG_BYTES, MAX_MAPS, publish_directory, validate_map
else:
    from map_catalog import MAX_CATALOG_BYTES, MAX_MAPS, publish_directory, validate_map

SCHEMA = OLDEST_READER = 2
INFO_LIMIT = 1 << 20
FOOTER = struct.Struct("<32sII4sBBH")
PART = struct.Struct("<4sHHI")
PICTURE_BYTES = 41088
# From a schema to the next: a function that takes and returns the list of
# (name, version, bytes) parts. The map itself never changes.
MIGRATIONS = {}


class Damaged(ValueError):
    pass


def split_parts(info):
    parts, at = [], 0
    while at < len(info):
        if len(info) - at < PART.size:
            raise Damaged("A part is cut off")
        name, version, zero, size = PART.unpack_from(info, at)
        at += PART.size
        if zero or size > len(info) - at:
            raise Damaged("A part is cut off")
        parts.append((name.decode("ascii"), version, info[at:at + size]))
        at += size
    return parts


def join_parts(parts):
    return b"".join(PART.pack(name.encode("ascii"), version, 0, len(data)) + data for name, version, data in parts)


def footer_for(info, map_size, schema=SCHEMA, reader=OLDEST_READER):
    if len(info) > INFO_LIMIT:
        raise ValueError("The information about the map is over 1 MiB")
    return FOOTER.pack(hashlib.sha256(info).digest(), map_size, len(info), b"OGMP", schema, reader, 0)


def read(path):
    """The file's map size, schema and parts. The map's bytes are the first `map_size`."""
    size = path.stat().st_size
    with path.open("rb") as stream:
        if size < FOOTER.size:
            raise Damaged(f"{path} is not an .ogmap file")
        stream.seek(size - FOOTER.size)
        digest, map_size, info_size, magic, schema, reader, _ = FOOTER.unpack(stream.read(FOOTER.size))
        if magic != b"OGMP" or schema < 2 or not 2 <= reader <= schema:
            raise Damaged(f"{path} is not an .ogmap file")
        if reader > SCHEMA:
            raise ValueError(f"{path} needs a newer version of Halo OG (schema {reader}, this one reads {SCHEMA})")
        if info_size > INFO_LIMIT or map_size + info_size + FOOTER.size != size:
            raise Damaged(f"{path} is cut off or has extra bytes")
        stream.seek(map_size)
        info = stream.read(info_size)
    if hashlib.sha256(info).digest() != digest:
        raise Damaged(f"{path} is damaged")
    return {"map_size": map_size, "schema": schema, "reader": reader, "info_sha256": digest.hex(), "parts": split_parts(info)}


def map_bytes(path):
    """The Xbox map in a .map or .ogmap file."""
    path = Path(path)
    data = path.read_bytes()
    return data[:read(path)["map_size"]] if path.suffix.casefold() == ".ogmap" else data


def text_of(parts):
    data = next((data for name, version, data in parts if (name, version) == ("TEXT", 1)), b"")
    return dict(line.split("=", 1) for line in data.decode("ascii").splitlines() if "=" in line)


def text_part(values):
    lines = []
    for name, value in values.items():
        value = str(value)
        if not value:
            continue
        if any(not " " <= letter <= "~" for letter in value):
            raise ValueError(f"The {name} has letters the game's font cannot draw: {value}")
        if name in ("title", "pack") and len(value) > 31:
            raise ValueError(f"The {name} is over 31 characters: {value}")
        lines.append(f"{name}={value}\n")
    return "TEXT", 1, "".join(lines).encode("ascii")


def map_digest(path, size):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while size:
            chunk = stream.read(min(size, 1 << 20))
            if not chunk:
                raise Damaged(f"{path} is cut off")
            digest.update(chunk)
            size -= len(chunk)
    return digest.hexdigest()


def sections(path):
    """How many structure BSPs the map has. Forge edits maps with one."""
    data = map_bytes(path)
    length, offset, size = struct.unpack_from("<I4xII", data, 8)
    whole = data if len(data) == length else data[:2048] + zlib.decompressobj().decompress(data[2048:])
    tags = whole[offset:offset + size]
    base = 0x803A6000
    instances, scenario = struct.unpack_from("<II", tags)
    for index in range(struct.unpack_from("<I", tags, 12)[0]):
        entry = instances - base + index * 32
        if struct.unpack_from("<I", tags, entry + 12)[0] == scenario:
            address = struct.unpack_from("<I", tags, entry + 20)[0] - base
            count = struct.unpack_from("<I", tags, address + 0x5A4)[0]
            if not 1 <= count <= 16:
                raise ValueError(f"{path} has {count} structure BSPs")
            return count
    raise ValueError(f"{path} has no scenario")


def write(output, source, map_size, parts, schema=None, reader=None):
    """The map's bytes from `source` and the parts, in one step or not at all."""
    info = join_parts(parts)
    staged = output.with_name(output.name + ".tmp")
    try:
        with source.open("rb") as stream, staged.open("wb") as out:
            left = map_size
            while left:
                chunk = stream.read(min(left, 1 << 20))
                if not chunk:
                    raise Damaged(f"{source} is cut off")
                out.write(chunk)
                left -= len(chunk)
            out.write(info + footer_for(info, map_size, schema or SCHEMA, reader or OLDEST_READER))
            out.flush()
            os.fsync(out.fileno())
        os.replace(staged, output)
    finally:
        staged.unlink(missing_ok=True)


def pack(source, output, title="", pack_name="", author="", picture=None):
    header = validate_map(source)
    size = source.stat().st_size
    parts = [text_part({"id": header["name"], "title": title, "pack": pack_name, "author": author,
                        "sections": sections(source), "map_sha256": header["sha256"]})]
    if picture:
        data = picture.read_bytes()
        if len(data) != PICTURE_BYTES or data[:4] != b"DDS " or data[84:88] != b"DXT1":
            raise ValueError(f"{picture} is not a picture from tools/map_pictures.py")
        parts.append(("PICT", 1, data))
    if output.is_dir():
        output /= header["name"] + ".ogmap"
    if output.name != header["name"] + ".ogmap":
        raise ValueError(f"The game finds this map as {header['name']}.ogmap")
    write(output, source, size, parts)
    return output


def pack_all(manifest, maps, pictures, output):
    pack_info = json.loads(manifest.read_text())
    output.mkdir(parents=True, exist_ok=True)
    made = []
    for entry in pack_info["maps"]:
        picture = pictures / (entry["id"] + ".dds") if pictures else None
        if picture and not picture.exists():
            print(f"{entry['id']}: no picture yet", file=sys.stderr)
            picture = None
        made.append(pack(maps / (entry["id"] + ".map"), output, entry["title"], pack_info["pack"],
                         entry.get("author", pack_info.get("author", "")), picture))
    return made


def migrate(path):
    """Bring one file to the newest schema. True if it changed."""
    found = read(path)
    if found["schema"] >= SCHEMA:
        return False
    parts = found["parts"]
    for schema in range(found["schema"], SCHEMA):
        parts = MIGRATIONS[schema](parts)
    write(path, path, found["map_size"], parts)
    return True


def catalog_entry(path, replaces=()):
    """What the download catalog tells of one file."""
    header, found = validate_map(path, ".ogmap"), read(path)
    text = text_of(found["parts"])
    if text.get("map_sha256") != map_digest(path, found["map_size"]):
        raise Damaged(f"The map in {path} is damaged")
    name = header["name"]
    if name != name.lower() or text.get("id") != name:
        raise ValueError(f"{path} needs a lowercase name to be downloaded")
    return {"id": name, "title": text.get("title", ""), "pack": text.get("pack", ""), "sha256": header["sha256"],
            "file_bytes": header["file_bytes"], "map_sha256": text["map_sha256"], "info_sha256": found["info_sha256"],
            "reader": found["reader"], "object_key": f"maps/sha256/{header['sha256']}/{name}.ogmap",
            "replaces": list(replaces)}


def prepare_catalog(files, output, previous=None):
    """A new folder with catalog.json and the files under the names they are served by."""
    if output.exists():
        raise ValueError(f"{output} exists")
    live = {entry["id"]: entry for entry in previous["maps"]} if previous else {}
    output.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=f".{output.name}-", dir=output.parent))
    try:
        entries = {}
        for path in files:
            entry = catalog_entry(path)
            if entry["id"] in entries:
                raise ValueError(f"{entry['id']} is there twice")
            if old := live.get(entry["id"]):
                editions = [old["info_sha256"], *old["replaces"]]
                entry["replaces"] = [edition for edition in editions if edition != entry["info_sha256"]]
            entries[entry["id"]] = entry
            target = staged / entry["object_key"]
            target.parent.mkdir(parents=True)
            try:
                os.link(path, target)  # gigabytes; write() never changes a file in place
            except OSError:
                shutil.copyfile(path, target)
        data = (json.dumps({"schema_version": 1, "profile": "stock-xbox-ntsc",
                            "maps": [entries[name] for name in sorted(entries)]}, indent=1) + "\n").encode("ascii")
        if not 1 <= len(entries) <= MAX_MAPS or len(data) > MAX_CATALOG_BYTES:
            raise ValueError(f"The game takes 1 to {MAX_MAPS} maps in a catalog of up to 1 MiB")
        (staged / "catalog.json").write_bytes(data)
        publish_directory(staged, output)
        return entries, sorted(live.keys() - entries.keys())
    finally:
        shutil.rmtree(staged, ignore_errors=True)


def ogmaps_in(paths):
    return [file for path in paths for file in (sorted(path.glob("*.ogmap")) if path.is_dir() else [path])]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("pack", help="Make one .ogmap from a converted .map")
    one.add_argument("map", type=Path)
    one.add_argument("--title", default="")
    one.add_argument("--pack", default="")
    one.add_argument("--author", default="")
    one.add_argument("--picture", type=Path)
    one.add_argument("--output", type=Path, required=True, help="A folder, or the .ogmap to write")
    every = commands.add_parser("pack-all", help="Make a whole map pack")
    every.add_argument("manifest", type=Path)
    every.add_argument("--maps", type=Path, required=True)
    every.add_argument("--pictures", type=Path)
    every.add_argument("--output", type=Path, required=True)
    show = commands.add_parser("show", help="Tell what is in a file, and check the map in it")
    show.add_argument("files", type=Path, nargs="+")
    back = commands.add_parser("unpack", help="Write the .map out again")
    back.add_argument("file", type=Path)
    back.add_argument("--output", type=Path, required=True)
    newer = commands.add_parser("migrate", help="Bring files to the newest schema, in place")
    newer.add_argument("paths", type=Path, nargs="+")
    listed = commands.add_parser("catalog", help="Prepare files for tools/publish_map_catalog.py")
    listed.add_argument("paths", type=Path, nargs="+")
    listed.add_argument("--output", type=Path, required=True, help="A new folder")
    listed.add_argument("--previous", type=Path, help="The catalog games have now, so they update to new editions")
    args = parser.parse_args()
    try:
        if args.command == "pack":
            print(pack(args.map, args.output, args.title, args.pack, args.author, args.picture))
        elif args.command == "pack-all":
            print(len(pack_all(args.manifest, args.maps, args.pictures, args.output)), "maps packed")
        elif args.command == "show":
            for path in args.files:
                found = read(path)
                text = text_of(found["parts"])
                if text.get("map_sha256") != map_digest(path, found["map_size"]):
                    raise Damaged(f"The map in {path} is damaged")
                print(json.dumps({"file": path.name, "schema": found["schema"], "map_bytes": found["map_size"], **text,
                                  "parts": [f"{name} {version}, {len(data)} bytes" for name, version, data in found["parts"]]}))
        elif args.command == "unpack":
            found = read(args.file)
            if args.output.exists():
                raise ValueError(f"{args.output} exists")
            with args.file.open("rb") as stream, args.output.open("xb") as out:
                out.write(stream.read(found["map_size"]))
        elif args.command == "catalog":
            previous = json.loads(args.previous.read_text()) if args.previous else None
            entries, dropped = prepare_catalog(ogmaps_in(args.paths), args.output, previous)
            print(f"{len(entries)} maps, {sum(entry['file_bytes'] for entry in entries.values()):,} bytes, in {args.output}")
            print("Nothing is uploaded." + (f" No longer in the catalog: {', '.join(dropped)}" if dropped else ""))
        else:
            files = ogmaps_in(args.paths)
            changed = sum(migrate(file) for file in files)
            print(f"{changed} of {len(files)} files brought to schema {SCHEMA}")
    except (OSError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
