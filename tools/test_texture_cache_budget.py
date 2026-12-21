"""Exercise production texture-budget lifecycle and LRU page pressure.

The arena, the bitmaps' pixel sizes and read completion are controlled
dependencies. The actual budget selection, borrowing, detail reduction and LRU
allocation functions run with sanitizers; the fixture does not certify physical
renderer output.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.test_runtime_ui_tags import c_block

ROOT = Path(__file__).resolve().parents[1]

PREFIX = r'''
#include <assert.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#undef LONG_MAX
#include "halo_port_capacity.h"
#include "halo_expanded_cache.h"
typedef unsigned char byte;
typedef int boolean;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define SHORT_BITS 16
#define NUMBEROF(x) (sizeof(x)/sizeof((x)[0]))
#define MAX(a,b) ((a)>(b)?(a):(b))
#define MIN(a,b) ((a)<(b)?(a):(b))
#define FLAG(n) (1u<<(n))
#define TEST_FLAG(flags,bit) (((flags)&FLAG(bit))!=0)
#define LONG_MAX 2147483647L
#define csmemset memset
#define csstrncpy strncpy
#define _stricmp strcasecmp
#define match_assert(file,line,test) assert(test)
#define match_malloc(file,line,size) malloc(size)
#define match_free(file,line,pointer) free(pointer)
#define PAGE_READWRITE 4
#define PAGE_READONLY 2
#define PAGE_WRITECOMBINE 0x400
struct data_array {
    short maximum_count,size,actual_count;
    int valid;
    byte *data,*used;
};
struct data_iterator { struct data_array *data; long datum_index,next; };
static long data_allocation_size(short count,short size) {
    (void)count;(void)size;return sizeof(struct data_array);
}
static void data_initialize(struct data_array *data,char const *name,short count,short size) {
    (void)name;memset(data,0,sizeof(*data));data->maximum_count=count;data->size=size;
    data->data=calloc((unsigned)count,(unsigned)size);data->used=calloc((unsigned)count,1);
    assert(data->data && data->used);
}
static void data_make_valid(struct data_array *data) { data->valid=TRUE; }
static void data_verify(struct data_array *data) {
    assert(data && data->valid && data->actual_count>=0 && data->actual_count<=data->maximum_count);
}
static void data_dispose(struct data_array *data) { free(data->data);free(data->used); }
static void *datum_get(struct data_array *data,long index) {
    data_verify(data);assert(index>=0 && index<data->maximum_count && data->used[index]);
    return data->data+index*data->size;
}
static long datum_new(struct data_array *data) {
    for(long i=0;i<data->maximum_count;i++) if(!data->used[i]) {
        data->used[i]=1;data->actual_count++;memset(data->data+i*data->size,0,(unsigned)data->size);return i;
    }
    return NONE;
}
static void datum_delete(struct data_array *data,long index) {
    (void)datum_get(data,index);data->used[index]=0;data->actual_count--;
}
static void data_iterator_new(struct data_iterator *iterator,struct data_array *data) {
    iterator->data=data;iterator->next=0;iterator->datum_index=NONE;
}
static void *data_iterator_next(struct data_iterator *iterator) {
    while(iterator->next<iterator->data->maximum_count) {
        long index=iterator->next++;
        if(iterator->data->used[index]) { iterator->datum_index=index;return datum_get(iterator->data,index); }
    }
    return NULL;
}
/* LRU STRUCTURES */
/* PRODUCTION LRU */
/* CACHE CONSTANTS */
static byte arena[HALO_PORT_EXPANDED_TEXTURE_CACHE_SIZE];
static void *physical_memory_get_texture_cache_base_address(void) { return arena; }
static unsigned protections;
static long last_protected_size;
static void *last_protected_address;
static void XPhysicalProtect(void *base,long size,long protection) {
    (void)protection;assert(size>0);
    assert((unsigned long)((byte *)base-arena)+(unsigned long)size<=sizeof(arena));
    protections++;last_protected_size=size;last_protected_address=base;
}
/* Just what the detail reduction asks of a bitmap: one byte per texel (DXT5),
   levels stored largest first. */
typedef struct { unsigned long Format; void *Data; } D3DBaseTexture;
struct bitmap_data {
    short width,height,type;unsigned short flags;short mipmap_count;
    long pixels_offset,pixels_size,tag_index,cache_block_index;void *base_address;
};
struct xbox_texture_cache_texture {
    short identifier,read_request_handle;boolean loaded,used;short mipmap_reduction;
    struct bitmap_data *bitmap;D3DBaseTexture hardware_format;
};
struct structure_bsp { struct { long index; } lightmap_group; };
static struct structure_bsp structure={{77}};
static short global_structure_bsp_index;
static struct structure_bsp *global_structure_bsp_get(void) { return &structure; }
static short rasterizer_xbox_bitmap_get_max_mipmap_count(struct bitmap_data *bitmap) { return bitmap->mipmap_count; }
static long bitmap_mipmap_get_pixel_data_size(struct bitmap_data *bitmap,short level) {
    assert(level>=0 && level<=bitmap->mipmap_count);
    return (long)MAX(bitmap->width>>level,4)*MAX(bitmap->height>>level,4);
}
static long rasterizer_xbox_bitmap_get_pixel_data_size(struct bitmap_data *bitmap) {
    long size=0;for(short i=0;i<=bitmap->mipmap_count;i++) size+=bitmap_mipmap_get_pixel_data_size(bitmap,i);
    return size;
}
static short initialized_reduction;
static void texture_cache_initialize_hardware_format(struct bitmap_data *bitmap,D3DBaseTexture *texture,
    byte *base_address,short mipmap_reduction) {
    (void)bitmap;texture->Data=base_address;initialized_reduction=mipmap_reduction;
}
static long last_read_offset,last_read_size;static void *last_read_buffer;static unsigned reads;
static short cache_file_read(long tag,long offset,long size,void *buffer,boolean *loaded,boolean blocking) {
    (void)tag;(void)blocking;reads++;last_read_offset=offset;last_read_size=size;last_read_buffer=buffer;*loaded=TRUE;
    assert((byte *)buffer>=arena && (byte *)buffer+size<=arena+sizeof(arena));return 0;
}
static struct data_array texture_slots;
static struct { struct data_array *textures; byte *base_address; struct lruv_cache *cache;
    boolean stolen_memory; } xbox_texture_cache_globals;
static long datum_new_at_index(struct data_array *data,long index) {
    assert(!data->used[index]);data->used[index]=1;data->actual_count++;
    memset(data->data+index*data->size,0,(unsigned)data->size);return index;
}
static long texture_cache_page_count=XBOX_TEXTURE_CACHE_PAGE_COUNT;
static long texture_cache_page_limit=LONG_MAX;
static boolean texture_cache_refused_texture=FALSE;
static boolean texture_cache_locked_block_proc(long index) {
    return !((struct xbox_texture_cache_texture *)datum_get(&texture_slots,index))->loaded;
}
static struct native_map_cache_selection selection;
struct native_map_cache_selection const *native_map_cache_current(void) { return &selection; }
/* PRODUCTION MAP NAMES */
static unsigned budget_logs;
static char budget_log[256];
void platform_log(char const *format,...) {
    va_list args;va_start(args,format);vsnprintf(budget_log,sizeof(budget_log),format,args);va_end(args);budget_logs++;
}
/* PRODUCTION TEXTURE */
'''

HARNESS = r'''
static unsigned deletion_callbacks;
static void deleted_block(long index) {
    deletion_callbacks++;
    if(texture_slots.used[index]) {
        struct xbox_texture_cache_texture *texture=datum_get(&texture_slots,index);
        texture->bitmap->cache_block_index=NONE;texture->bitmap->base_address=NULL;datum_delete(&texture_slots,index);
    }
}
static boolean locked_block(long index) { (void)index;return FALSE; }
static void setup(void) {
    data_initialize(&texture_slots,"textures",XBOX_TEXTURE_CACHE_PAGE_COUNT,sizeof(struct xbox_texture_cache_texture));
    data_make_valid(&texture_slots);
    xbox_texture_cache_globals.textures=&texture_slots;
    xbox_texture_cache_globals.cache=lruv_new("fixture",XBOX_TEXTURE_CACHE_PAGE_COUNT,14,
        XBOX_TEXTURE_CACHE_PAGE_COUNT,deleted_block,locked_block);
    xbox_texture_cache_globals.base_address=physical_memory_get_texture_cache_base_address();
}
static void teardown(void) {
    lruv_flush(xbox_texture_cache_globals.cache);lruv_delete(xbox_texture_cache_globals.cache);
    data_dispose(&texture_slots);
}
static void select_map(char const *logical,int expanded) {
    memset(&selection,0,sizeof(selection));selection.expanded=expanded;selection.generation=1;
    snprintf(selection.logical_name,sizeof(selection.logical_name),"%s",logical);
    snprintf(selection.physical_name,sizeof(selection.physical_name),"_fiesta_%s",logical);
}
static void configure(char const *name,int expanded) {
    select_map("chillout_digsite",expanded);
    texture_cache_set_map(name);
}
static void assert_budget(long size) {
    assert(texture_cache_page_count==(size>>14));
    assert(texture_cache_is_expanded()==(size>HALO_PORT_TEXTURE_CACHE_SIZE));
    assert(xbox_texture_cache_globals.cache->page_count==(size>>14));
    assert(xbox_texture_cache_globals.base_address==physical_memory_get_texture_cache_base_address());
}
static void pressure(void) {
    struct lruv_cache *cache=xbox_texture_cache_globals.cache;
    /* The observed cold-load case: every original page is pinned in the same
       allocator tick. One more read cannot fit until the map budget grows. */
    assert(lruv_block_new(cache,HALO_PORT_TEXTURE_CACHE_SIZE)!=NONE);
    long extra=lruv_block_new(cache,171*(1<<14));
#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
    assert(extra!=NONE);
#else
    assert(extra==NONE);
#endif
    /* Page-usage diagnostics must write within a buffer for the active budget. */
    byte usage[(HALO_PORT_EXPANDED_TEXTURE_CACHE_SIZE>>14)+8];memset(usage,0xA5,sizeof(usage));
    lruv_cache_get_page_usage(cache,usage);
    for(unsigned i=(unsigned)cache->page_count;i<sizeof(usage);i++) assert(usage[i]==0xA5);
    lruv_flush(cache);
}
static void borrow_and_return(void) {
    long pages=texture_cache_page_count;
    unsigned old_protections=protections;
    void *borrowed=texture_cache_steal_memory(1<<20);
    assert(borrowed && xbox_texture_cache_globals.stolen_memory);
    assert(xbox_texture_cache_globals.cache->page_count==pages-2*(0x104000>>14)-65);
    assert(protections==old_protections+3);
    texture_cache_return_memory();assert(!xbox_texture_cache_globals.stolen_memory);
    assert(xbox_texture_cache_globals.cache->page_count==pages);
    assert(last_protected_address==physical_memory_get_texture_cache_base_address());
    assert(last_protected_size==pages*(1<<14));
}
static struct bitmap_data bitmaps[64];
static void texture_new(unsigned index,short size,short mipmap_count,long tag_index) {
    struct bitmap_data *bitmap=&bitmaps[index];
    memset(bitmap,0,sizeof(*bitmap));bitmap->width=bitmap->height=size;bitmap->mipmap_count=mipmap_count;
    bitmap->flags=FLAG(_bitmap_has_power_of_two_dimensions_bit)|FLAG(_bitmap_compressed_bit);
    bitmap->pixels_offset=(long)(index+1)<<20;bitmap->pixels_size=rasterizer_xbox_bitmap_get_pixel_data_size(bitmap);
    bitmap->tag_index=tag_index;bitmap->cache_block_index=NONE;
}
static struct xbox_texture_cache_texture *texture_of(unsigned index) {
    return datum_get(&texture_slots,bitmaps[index].cache_block_index);
}
static void load(unsigned index) { assert(texture_cache_start_loading_bitmap(&bitmaps[index],TRUE)); }
static void draw(unsigned index) {
    if(bitmaps[index].cache_block_index==NONE) load(index);
    lruv_block_touch(xbox_texture_cache_globals.cache,bitmaps[index].cache_block_index);
}
static void frame(void) { texture_cache_relieve_pressure(); }
int main(int argc,char **argv) {
    assert(argc==2);setup();assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
    if(!strcmp(argv[1],"lifecycle")) {
        /* The Xbox's own maps, the menu and the campaign keep the original
           budget, whatever community selection the lobby holds. */
        configure("ui",1);assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
        configure("a10",1);assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
        configure("prisoner",1);assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
        assert(budget_logs==0);
        /* An original map takes the larger arena only for its own verified
           expanded Fiesta selection. */
        select_map("prisoner",1);(texture_cache_set_map("hangemhigh"));
        assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
        select_map("prisoner",1);(texture_cache_set_map("PRISONER"));
#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
        assert_budget(HALO_PORT_EXPANDED_TEXTURE_CACHE_SIZE);
        assert(budget_logs==1 && strstr(budget_log,"64 MiB for PRISONER"));
#else
        assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
#endif
        select_map("prisoner",0);(texture_cache_set_map("prisoner"));
        assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
        /* A community map takes it with no expanded selection at all: two
           players on a converted map lock every original page in one frame. */
        configure("chillout_digsite",0);
#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
        assert_budget(HALO_PORT_EXPANDED_TEXTURE_CACHE_SIZE);
        assert(strstr(budget_log,"64 MiB for chillout_digsite"));
#else
        assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
        assert(budget_logs==0);
#endif
        unsigned old_logs=budget_logs;
        configure("CHILLOUT_DIGSITE",1);assert(budget_logs==old_logs);
        /* A pending lobby change does not change an already-open cache or its
           borrowing budget. Only the next explicit map hook can select pages. */
        strcpy(selection.logical_name,"prisoner");selection.expanded=FALSE;
        borrow_and_return();configure("ui",1);assert_budget(HALO_PORT_TEXTURE_CACHE_SIZE);
#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
        assert(strstr(budget_log,"22 MiB for ui"));
#endif
        borrow_and_return();assert(xbox_texture_cache_globals.cache->blocks->maximum_count==1408);
    } else if(!strcmp(argv[1],"pressure")) {
        configure("chillout_digsite",1);pressure();
    } else if(!strcmp(argv[1],"stock")) {
        /* The original budget refuses what does not fit, as the Xbox does. */
        configure("prisoner",0);
        for(unsigned i=0;i<4;i++) { texture_new(i,2048,11,100+i);load(i); }
        assert(texture_of(0)->mipmap_reduction==0 && texture_of(3)->mipmap_reduction==0);
        assert(bitmaps[0].base_address==(void *)texture_of(0)->hardware_format.Data);
        texture_new(4,2048,11,104);assert(!texture_cache_start_loading_bitmap(&bitmaps[4],TRUE));
        assert(bitmaps[4].cache_block_index==NONE);
        frame();assert(texture_cache_page_limit==LONG_MAX);
        for(unsigned i=0;i<4;i++) assert(bitmaps[i].cache_block_index!=NONE);
#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
    } else if(!strcmp(argv[1],"detail")) {
        configure("chillout_digsite",0);
        /* What a frame has room for keeps every level. */
        texture_new(0,2048,11,100);load(0);
        assert(texture_of(0)->mipmap_reduction==0 && last_read_offset==bitmaps[0].pixels_offset);
        frame();assert(texture_cache_page_limit==LONG_MAX);
        /* Thirty 2048x2048 textures in one frame, 160 MiB, all find room. */
        for(unsigned i=0;i<30;i++) { if(i) texture_new(i,2048,11,100+i);draw(i); }
        assert(!texture_cache_refused_texture);
        struct xbox_texture_cache_texture *texture=texture_of(29);
        short reduction=texture->mipmap_reduction;long skipped=0;
        assert(reduction>0 && reduction==initialized_reduction);
        for(short i=0;i<reduction;i++) skipped+=bitmap_mipmap_get_pixel_data_size(&bitmaps[29],i);
        /* It reads the levels it keeps, and they are where the CPU finds them. */
        assert(last_read_offset==bitmaps[29].pixels_offset+skipped);
        assert(last_read_size==bitmaps[29].pixels_size-skipped);
        assert((byte *)bitmaps[29].base_address+skipped==(byte *)last_read_buffer);
        assert((byte *)texture->hardware_format.Data==(byte *)last_read_buffer);
        /* Then the same limit holds for all of them and a quarter stays free. */
        for(unsigned i=0;i<8;i++) { frame();for(unsigned k=0;k<30;k++) draw(k); }
        assert(texture_cache_page_limit<LONG_MAX);
        for(unsigned i=1;i<30;i++) assert(texture_of(i)->mipmap_reduction==texture_of(0)->mipmap_reduction);
        assert(texture_of(0)->mipmap_reduction==1);
        assert(lruv_get_locked_page_count(xbox_texture_cache_globals.cache)<=texture_cache_page_count*3/4);
        /* and nothing loads again while the view stays the same */
        unsigned settled=reads;
        for(unsigned i=0;i<4;i++) { frame();for(unsigned k=0;k<30;k++) draw(k); }
        assert(reads==settled);
        /* The next map starts afresh. */
        lruv_flush(xbox_texture_cache_globals.cache);
        configure("chillout_digsite",0);assert(texture_cache_page_limit==LONG_MAX);
    } else if(!strcmp(argv[1],"whole")) {
        /* A lightmap, a texture without levels, a cube map and a linear one
           keep their size however full the frame is. */
        configure("chillout_digsite",0);
        for(unsigned i=0;i<30;i++) { texture_new(i,2048,11,100+i);draw(i); }
        texture_new(30,1024,10,77);texture_new(31,512,0,131);texture_new(32,512,9,132);texture_new(33,512,9,133);
        bitmaps[32].type=_bitmap_type_cube_map;bitmaps[33].flags|=FLAG(_bitmap_linear_bit);
        for(unsigned i=30;i<34;i++) { draw(i);assert(texture_of(i)->mipmap_reduction==0); }
        /* What is only predicted leaves the last eighth to what is drawn. */
        for(unsigned i=34;i<60;i++) {
            texture_new(i,1024,0,140+i);
            boolean room=lruv_get_locked_page_count(xbox_texture_cache_globals.cache)+64<=texture_cache_page_count*7/8;
            assert(texture_cache_start_loading_bitmap(&bitmaps[i],FALSE)==room);
        }
        assert(!texture_cache_refused_texture);
        texture_new(60,1024,0,200);draw(60);
        assert(texture_of(60)->mipmap_reduction==0);
#endif
    } else return 2;
    teardown();puts("texture budget fixture passed");return 0;
}
'''


def fixture():
    texture = (ROOT / "source/cache/xbox_texture_cache.c").read_text()
    lru = (ROOT / "source/memory/lruv_cache.c").read_text()
    lru = re.sub(r'^#include.*\n', '', lru, flags=re.M)
    lru = lru.replace(c_block(lru, "void lruv_debug_to_file(\n"), "")
    header = (ROOT / "source/memory/lruv_cache.h").read_text()
    structures = header[header.index("typedef void (*lruv_delete_block_proc)"):header.index("typedef char lruv_cache_size_assert")]
    constants = "\n".join(texture[start:texture.index("};", start) + 2] for start in (
        texture.index("enum\n{\n\t" + first) for first in (
            "XBOX_TEXTURE_CACHE_PAGE_COUNT", "_bitmap_type_2d", "_bitmap_has_power_of_two_dimensions_bit")))
    functions = "\n".join(c_block(texture, signature) for signature in (
        "void texture_cache_set_map(\n", "boolean texture_cache_is_expanded(\n",
        "void *texture_cache_steal_memory(\n", "void texture_cache_return_memory(\n",
        "static boolean texture_cache_reduce_bitmap(\n", "static long texture_cache_reducible_page_count(\n",
        "static void texture_cache_relieve_pressure(\n\tvoid)\n{", "static long texture_cache_bytes_to_pages(\n",
        "static boolean texture_cache_start_loading_bitmap(\n\tstruct bitmap_data *bitmap,\n\tboolean block)\n{"))
    maps = (ROOT / "port/linux/game/custom_maps.c").read_text()
    map_names = (maps[maps.index("static char const *stock_names[]"):maps.index("static unsigned long little_u32(")])
    return (PREFIX.replace("/* LRU STRUCTURES */", structures)
            .replace("/* PRODUCTION LRU */", lru)
            .replace("/* CACHE CONSTANTS */", constants)
            .replace("/* PRODUCTION MAP NAMES */", map_names)
            .replace("/* PRODUCTION TEXTURE */", functions) + HARNESS)


class TextureCacheBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="halo-texture-budget-")
        cls.addClassCleanup(cls.temporary.cleanup)
        directory = Path(cls.temporary.name)
        source = directory / "fixture.c"
        source.write_text(fixture())
        cls.executables = {}
        for native in (False, True):
            executable = directory / ("native" if native else "retail")
            command = [shutil.which("clang") or shutil.which("cc"), "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                       "-Wno-unused-function", "-Wno-unused-variable", "-Wno-multichar", "-iquote", str(ROOT / "port/linux/include")]
            if sys.platform != "win32":
                command.append("-fsanitize=address,undefined")
            if native:
                command.append("-DHALO_PORT_MAXIMUM_NETWORK_PLAYERS=128")
            result = subprocess.run([*command, str(source), "-o", str(executable)], capture_output=True, text=True, timeout=30)
            if result.returncode:
                raise AssertionError(result.stderr)
            cls.executables[native] = executable

    def run_fixture(self, name, builds=(False, True)):
        for native in builds:
            executable = self.executables[native]
            with self.subTest(native=native):
                result = subprocess.run([str(executable), name], capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("fixture passed", result.stdout)

    def test_normal_and_expanded_transitions_and_borrowing(self):
        self.run_fixture("lifecycle")

    def test_locked_original_pages_leave_room_only_in_expanded_mode(self):
        self.run_fixture("pressure")

    def test_original_budget_never_gives_up_detail(self):
        self.run_fixture("stock")

    def test_a_crowded_frame_gives_up_detail_evenly_and_settles(self):
        self.run_fixture("detail", (True,))

    def test_what_cannot_give_way_stays_whole_and_finds_the_reserve(self):
        self.run_fixture("whole", (True,))

    def test_arenas_fit_the_memory_window(self):
        # Direct3D's own resources take about 7 MiB from the top of the window.
        source = Path(self.temporary.name) / "layout.c"
        source.write_text("""#include "halo_port_capacity.h"
#define END(name) (HALO_PORT_##name##_BASE_ADDRESS+HALO_PORT_EXPANDED_##name##_SIZE)
typedef char state[HALO_PORT_GAME_STATE_BASE_ADDRESS+HALO_PORT_GAME_STATE_SIZE<=HALO_PORT_TEXTURE_CACHE_BASE_ADDRESS?1:-1];
typedef char texture[END(TEXTURE_CACHE)<=HALO_PORT_SOUND_CACHE_BASE_ADDRESS?1:-1];
typedef char sound[END(SOUND_CACHE)+0x00C00000<=0x88000000?1:-1];
""")
        result = subprocess.run([shutil.which("clang") or shutil.which("cc"), "-fsyntax-only", "-Wall", "-Werror",
                                 "-iquote", str(ROOT / "port/linux/include"), str(source)],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_scenario_hook_runs_at_empty_cache_boundary(self):
        source = (ROOT / "source/cache/cache_files.c").read_text()
        load = c_block(source, "long scenario_tags_load(\n")
        self.assertLess(load.index("texture_cache_open()"), load.index("texture_cache_set_map(stripped_scenario_name)"))
        self.assertLess(load.index("texture_cache_set_map(stripped_scenario_name)"), load.index("cache_file_open("))
        self.assertLess(load.index("texture_cache_set_map(stripped_scenario_name)"),
                        load.index("sound_cache_set_expanded(texture_cache_is_expanded())"))
        self.assertLess(load.index("sound_cache_open()"), load.index("sound_cache_set_expanded("))

    def test_physical_header_is_self_contained_in_gnu89_ilp32(self):
        # game_state_xbox.c includes this header before cseries.h. Preserve
        # its existing built-in-only API instead of imposing a boolean typedef
        # dependency. No host SDK/library is required for this declaration check.
        source = Path(self.temporary.name) / "physical-header.c"
        source.write_text('#include "cache/physical_memory_map.h"\n'
                          'typedef char ilp32[(sizeof(void *)==4 && sizeof(long)==4)?1:-1];\n'
                          'void *(*texture_cache_base)(void)=physical_memory_get_texture_cache_base_address;\n')
        result = subprocess.run([shutil.which("clang") or shutil.which("cc"), "-target", "i386-unknown-linux-gnu",
                                 "-std=gnu89", "-fsyntax-only", "-nostdinc", "-Wall", "-Wextra", "-Werror",
                                 "-iquote", str(ROOT / "source"), str(source)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
