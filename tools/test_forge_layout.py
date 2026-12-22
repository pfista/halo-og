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
    source.pieces[0]=(struct forge_piece){-400,123,33,65535,23,1,2,5,0,0};
    source.pieces[1]=(struct forge_piece){10,14,19,0xfff0,11,0,0,2,90,0};
    source.pieces[2]=(struct forge_piece){10,14,19,FORGE_HILL,0,0,0,4,0,7};
    int length=forge_offer(packet, &source);
    assert(length==FORGE_PACKET && length<4096);
    assert(forge_read_offer(&out, packet, length) && out.count==FORGE_LIMIT);
    assert(out.pieces[0].x==-400 && out.pieces[0].asset==65535 && out.pieces[0].yaw==23);
    assert(out.pieces[0].mode==5 && out.pieces[1].seconds==90 && out.pieces[1].mode==2);
    assert(out.pieces[2].value==7 && !out.pieces[1].value);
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
    /* Prototype saves migrate on next save, never over the wire. */
    source.pieces[0].mode=0;
    int size=forge_encode(packet,&source);
    memcpy(packet,"HOGF",4);
    digest(packet,size-32,packet+size-32);
    assert(!forge_decode(&out,packet,size));
    path_for(path,source.base,3);
    strcpy(strrchr(path,'.'),".hogf");
    f=fopen(path,"wb");
    assert(f && fwrite(packet,1,size,f)==(size_t)size && fclose(f)==0);
    assert(forge_slot_used(source.base,3) && forge_load(&out, source.base,3));
    assert(!out.pieces[0].mode && !out.pieces[0].seconds);
    /* Only a hill's size and a teleporter's link use the last byte. */
    source.pieces[0].value=1;
    assert(!forge_encode(packet,&source));
    source.pieces[0].asset=FORGE_EXIT;
    source.pieces[0].value=FORGE_MAX_VALUE;
    assert(forge_encode(packet,&source));
    source.pieces[0].value=FORGE_MAX_VALUE+1;
    assert(!forge_encode(packet,&source));
    source.pieces[0].value=0;
    source.pieces[0].asset=65535;
    /* The save's map, for the list of maps to host. */
    unsigned char named[32];
    char map[32], file[96];
    memset(file,0,sizeof(file));
    path_for(file,source.base,0);
    strcpy(file+73,".name");
    assert(!forge_named_map(file+3,named,map,sizeof(map)));
    assert(forge_name_map(source.base,"chillout") && forge_named_map(file+3,named,map,sizeof(map)));
    assert(!strcmp(map,"chillout") && !memcmp(named,source.base,32));
    assert(forge_name_map(source.base,"Chillout Cleaned") && forge_named_map(file+3,named,map,sizeof(map)));
    assert(!strcmp(map,"Chillout Cleaned"));
    f=fopen(file,"wb");
    assert(f && fputs("..\\secret\n",f)>=0 && fclose(f)==0 && !forge_named_map(file+3,named,map,sizeof(map)));
    f=fopen(file,"wb");
    assert(f && fputs("a name far too long for any map in the game\n",f)>=0 && fclose(f)==0);
    assert(!forge_named_map(file+3,named,map,sizeof(map)));
    file[20]='x';
    assert(!forge_named_map(file+3,named,map,sizeof(map)) && !forge_named_map("forge-.name",named,map,sizeof(map)));
    source.pieces[0].mode=6;
    assert(!forge_encode(packet,&source));
    source.pieces[0].mode=2;
    source.pieces[0].seconds=16;
    assert(!forge_encode(packet,&source));
    source.pieces[0].seconds=195;
    assert(!forge_encode(packet,&source));
    source.pieces[0].seconds=180;
    assert(forge_save(&source,3) && forge_load(&out,source.base,3) && out.pieces[0].seconds==180);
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
            record = struct.pack("<iiiHBBBBBx", -400, 123, 33, 65535, 5, 0, 23, 1, 2)
            payload = b"OGMP\x01\x00\x01\x00" + base + record
            self.assertEqual((root / f"forge-{base.hex()}-6.ogmap").read_bytes(),
                             payload + hashlib.sha256(payload).digest())


if __name__ == "__main__":
    unittest.main()
