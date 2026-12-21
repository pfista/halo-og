"""Exercise the production disk format, recovery and reliable-message parser."""
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "forge_layout.h"

/* Redirect the Xbox save drive into this test's temporary directory. */
static const char *local(const char *path) {
    assert(strncmp(path, "u:\\forge-", 9) == 0 && strlen(path) < 96);
    return path + 3;
}
static FILE *open_file(const char *p, const char *mode) { return fopen(local(p), mode); }
static int move_file(const char *p, const char *q) { return rename(local(p), local(q)); }
static int delete_file(const char *p) { return remove(local(p)); }
#define fopen open_file
#define rename move_file
#define remove delete_file
#include "forge_layout.c"

int main(void) {
    struct forge_layout source={0}, out={0};
    unsigned char packet[FORGE_PACKET + 1]={0}, other[32]={0};
    char path[96];
    source.base[0]=123;
    assert(forge_encode(packet, &source)==FORGE_HEADER);
    assert(!forge_offer(packet, &source));
    forge_hello(packet);
    assert(forge_is_hello(packet, FORGE_HELLO_SIZE));
    assert(!forge_read_offer(&out, packet, FORGE_HELLO_SIZE));
    packet[8]++;
    assert(!forge_is_hello(packet, FORGE_HELLO_SIZE));
    source.count=FORGE_LIMIT;
    source.pieces[0]=(struct forge_piece){-400,123,33,65535,23,1,2};
    int length=forge_offer(packet, &source);
    assert(length==FORGE_PACKET && length<4096);
    assert(forge_read_offer(&out, packet, length) && out.count==FORGE_LIMIT);
    assert(out.pieces[0].x==-400 && out.pieces[0].asset==65535 && out.pieces[0].yaw==23);
    out.count=17;
    for (int i=0; i<length; i++) {
        assert(!forge_read_offer(&out, packet, i));
        packet[i]^=1;
        assert(!forge_read_offer(&out, packet, length));
        packet[i]^=1;
        assert(out.count==17);
    }
    assert(!forge_read_offer(&out, packet, length+1));
    for (int offset=14; offset<=19; offset++) {
        int index=8+40+offset;
        unsigned char saved=packet[index];
        packet[index]=255;
        digest(packet+8, FORGE_BYTES-32, packet+length-32);
        assert(!forge_read_offer(&out, packet, length));
        packet[index]=saved;
    }
    assert(!forge_slot_used(source.base,0));
    assert(forge_save(&source, 0) && forge_slot_used(source.base,0));
    assert(!forge_load(&out, other, 0) && !forge_load(&out, source.base, FORGE_SLOT_COUNT));
    assert(!forge_save(&source, -1) && !forge_save(&source, FORGE_SLOT_COUNT));
    source.count=1;
    assert(forge_save(&source, 0) && forge_save(&source, 5));
    assert(forge_load(&out, source.base, 0) && out.count==1);
    path_for(path,source.base,0);
    FILE *f=fopen(path,"ab");
    assert(f && fputc(0,f)==0 && fclose(f)==0);
    assert(forge_load(&out, source.base, 0) && out.count==FORGE_LIMIT);
    strcat(path, ".prev");
    assert(remove(path)==0);
    assert(!forge_load(&out,source.base,0) && forge_slot_used(source.base,0));
    source.pieces[0].z=5000*FORGE_UNITS+1;
    assert(!forge_encode(packet,&source));
    source.pieces[0].z=0;
    source.pieces[0].roll=FORGE_TURN;
    assert(!forge_encode(packet,&source));
    source.count=FORGE_LIMIT+1;
    assert(!forge_encode(packet,&source));
    return 0;
}
'''


class ForgeLayoutTests(unittest.TestCase):
    def test_round_trip_recovery_and_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "test.c"
            source.write_text(HARNESS)
            binary = root / ("test.exe" if sys.platform == "win32" else "test")
            flags = ["-D_CRT_SECURE_NO_WARNINGS"] if sys.platform == "win32" else ["-fsanitize=address,undefined"]
            subprocess.run([shutil.which("clang") or "cc", "-std=c11", "-Wall", "-Wextra", "-Werror", *flags,
                            "-iquote", str(ROOT / "port/linux/game"), "-iquote", str(ROOT / "port/linux/include"),
                            str(source), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], cwd=root, check=True)
            base = bytes([123]) + bytes(31)
            record = struct.pack("<iiiIBBBx", -400, 123, 33, 65535, 23, 1, 2)
            payload = b"HOGF\x01\x00\x01\x00" + base + record
            self.assertEqual((root / f"forge-{base.hex()}-6.hogf").read_bytes(),
                             payload + hashlib.sha256(payload).digest())


if __name__ == "__main__":
    unittest.main()
