"""The .ogmap files tools/ogmap.py writes, from synthetic maps."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from tools import ogmap

BASE = 0x803A6000


def small_map(name="atlas", bsps=1, compressed=True):
    """A v5 header and a tag arena with one scenario that has `bsps` BSPs."""
    tags = bytearray(4096)
    struct.pack_into("<IIII", tags, 0, BASE + 64, 0xE1740000, 0, 1)
    struct.pack_into("<4sIIIII", tags, 64, b"rncs", 0, 0, 0xE1740000, 0, BASE + 128)
    struct.pack_into("<I", tags, 128 + 0x5A4, bsps)
    body = bytes(4096) + bytes(tags)
    header = bytearray(2048)
    header[:4], header[-4:] = b"daeh", b"toof"
    struct.pack_into("<IIIII", header, 4, 5, 2048 + len(body), 0, 2048 + 4096, len(tags))
    header[32:32 + len(name)] = name.encode()
    header[64:77] = b"01.10.12.2276"
    struct.pack_into("<H", header, 96, 1)
    return bytes(header) + (zlib.compress(body) if compressed else body)


def picture():
    data = bytearray(ogmap.PICTURE_BYTES)
    data[:4], data[84:88] = b"DDS ", b"DXT1"
    return bytes(data)


class OgmapTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="halo-ogmap-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.source = self.folder / "atlas.map"
        self.source.write_bytes(small_map(bsps=2))

    def pack(self, **options):
        (self.folder / "atlas.dds").write_bytes(picture())
        return ogmap.pack(self.source, self.folder / "atlas.ogmap", "Atlas", "Digsite MP",
                          picture=self.folder / "atlas.dds", **options)

    def test_the_map_is_unchanged_and_everything_about_it_is_in_the_file(self):
        output = self.pack(author="Somebody")
        data = output.read_bytes()
        found = ogmap.read(output)
        self.assertEqual(data[:found["map_size"]], self.source.read_bytes())
        self.assertEqual([part[:2] for part in found["parts"]], [("TEXT", 1), ("PICT", 1)])
        self.assertEqual(found["parts"][1][2], picture())
        text = ogmap.text_of(found["parts"])
        self.assertEqual(text, {"id": "atlas", "title": "Atlas", "pack": "Digsite MP", "author": "Somebody",
                                "sections": "2", "map_sha256": ogmap.map_digest(self.source, found["map_size"])})
        self.assertFalse(list(self.folder.glob("*.tmp")))

    def test_plain_maps_are_counted_too(self):
        self.source.write_bytes(small_map(bsps=3, compressed=False))
        self.assertEqual(ogmap.sections(self.source), 3)

    def test_wrong_names_titles_and_pictures_are_refused(self):
        with self.assertRaisesRegex(ValueError, "atlas.ogmap"):
            ogmap.pack(self.source, self.folder / "other.ogmap")
        with self.assertRaisesRegex(ValueError, "31 characters"):
            ogmap.pack(self.source, self.folder, "A" * 32)
        with self.assertRaisesRegex(ValueError, "font"):
            ogmap.pack(self.source, self.folder, "Two\nlines")
        with self.assertRaisesRegex(ValueError, "not a picture"):
            ogmap.pack(self.source, self.folder, "Atlas", picture=self.source)
        self.assertFalse(list(self.folder.glob("*.ogmap")))

    def test_damage_is_found(self):
        output = self.pack()
        good = output.read_bytes()
        for data in (good[:-1], good + b"x", good[:-60] + b"?" + good[-59:], good[:20], b""):
            output.write_bytes(data)
            with self.assertRaises(ogmap.Damaged):
                ogmap.read(output)

    def test_migrating_changes_the_information_and_never_the_map(self):
        output = self.pack()
        size = ogmap.read(output)["map_size"]
        before = output.read_bytes()
        self.assertFalse(ogmap.migrate(output))
        self.assertEqual(output.read_bytes(), before)

        def newer(parts):
            return [*parts, ("NEWS", 1, b"new in schema 3")]
        with patch.object(ogmap, "SCHEMA", 3), patch.object(ogmap, "OLDEST_READER", 2), \
                patch.dict(ogmap.MIGRATIONS, {2: newer}):
            self.assertTrue(ogmap.migrate(output))
            found = ogmap.read(output)
            self.assertEqual((found["schema"], found["map_size"]), (3, size))
            self.assertEqual(output.read_bytes()[:size], before[:size])
            self.assertFalse(ogmap.migrate(output))

    def test_a_file_that_needs_a_later_reader_says_so(self):
        output = self.pack()
        found = ogmap.read(output)
        ogmap.write(output, self.source, found["map_size"], found["parts"], schema=9, reader=2)
        self.assertEqual(ogmap.read(output)["schema"], 9)
        ogmap.write(output, self.source, found["map_size"], found["parts"], schema=9, reader=9)
        with self.assertRaisesRegex(ValueError, "newer version of Halo OG"):
            ogmap.read(output)

    def test_a_catalog_tells_games_which_editions_a_file_replaces(self):
        first = self.pack()
        made, dropped = ogmap.prepare_catalog([first], self.folder / "one")
        entry = made["atlas"]
        self.assertEqual((self.folder / "one" / entry["object_key"]).read_bytes(), first.read_bytes())
        self.assertEqual(json.loads((self.folder / "one/catalog.json").read_text())["maps"], [entry])
        self.assertEqual((entry["title"], entry["pack"], entry["reader"], entry["replaces"], dropped),
                         ("Atlas", "Digsite MP", ogmap.OLDEST_READER, [], []))
        self.assertEqual(entry["info_sha256"], first.read_bytes()[-48:-16].hex())
        self.assertEqual(entry["map_sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, "exists"):
            ogmap.prepare_catalog([first], self.folder / "one")

        live = {"maps": [entry, {**entry, "id": "gone"}]}
        same, dropped = ogmap.prepare_catalog([first], self.folder / "same", live)
        self.assertEqual((same["atlas"], dropped), (entry, ["gone"]))
        second = self.pack(author="Somebody")
        made, _ = ogmap.prepare_catalog([second], self.folder / "two", live)
        self.assertEqual(made["atlas"]["replaces"], [entry["info_sha256"]])
        self.assertEqual(made["atlas"]["map_sha256"], entry["map_sha256"])
        third = self.pack(author="Another")
        made, _ = ogmap.prepare_catalog([third], self.folder / "three", {"maps": [made["atlas"]]})
        self.assertEqual(len(made["atlas"]["replaces"]), 2)
        # The object made for the first catalog did not change with the file.
        self.assertEqual(hashlib.sha256((self.folder / "one" / entry["object_key"]).read_bytes()).hexdigest(), entry["sha256"])

    def test_a_catalog_refuses_damaged_and_repeated_maps(self):
        path = self.pack()
        with self.assertRaisesRegex(ValueError, "twice"):
            ogmap.prepare_catalog([path, path], self.folder / "out")
        data = bytearray(path.read_bytes())
        data[2500] ^= 1
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "damaged"):
            ogmap.prepare_catalog([path], self.folder / "out")
        self.assertFalse((self.folder / "out").exists())
        self.assertFalse(list(self.folder.glob(".out-*")))


if __name__ == "__main__":
    unittest.main()
