/*
XBOX_TEXTURE_CACHE.C

symbols in this file:
001AE410 0020:
	_texture_cache_delete (0000)
001AE430 0010:
	_texture_cache_open (0000)
001AE440 0010:
	_texture_cache_idle (0000)
001AE450 0090:
	_texture_cache_bitmap_new (0000)
001AE4E0 0040:
	_texture_cache_bitmap_delete (0000)
001AE520 00e0:
	_texture_cache_steal_memory (0000)
001AE600 0060:
	_texture_cache_return_memory (0000)
001AE660 0030:
	_texture_cache_name_block_proc (0000)
001AE690 0090:
	_bitmap_format_to_d3d_format (0000)
001AE720 0090:
	_bitmap_format_to_d3d_linear_format (0000)
001AE7B0 0030:
	_compare (0000)
001AE7E0 0010:
	_IDirect3DDevice8_IsBusy@4 (0000)
001AE7F0 0010:
	_IDirect3DDevice8_KickPushBuffer@4 (0000)
001AE800 0010:
	_IDirect3DBaseTexture8_IsBusy@4 (0000)
001AE810 0010:
	_IDirect3DBaseTexture8_Register@8 (0000)
001AE820 0020:
	_texture_cache_flush (0000)
001AE840 0040:
	_texture_cache_locked_block_proc (0000)
001AE880 00a0:
	_texture_cache_delete_block_proc (0000)
001AE920 0150:
	_texture_cache_initialize_hardware_format (0000)
001AEA70 0100:
	_render_inverse_transform_screen_point (0000)
001AEB70 00b0:
	_texture_cache_new (0000)
001AEC20 0050:
	_texture_cache_close (0000)
001AEC70 00e0:
	_texture_cache_start_loading_bitmap (0000)
001AED50 0310:
	_texture_cache_debug_render (0000)
001AF060 01f0:
	__texture_cache_bitmap_get_hardware_format (0000)
002A7BD0 0090:
	_bitmap_d3d_format_tables (0000)
002A7C60 002e:
	??_C@_0CO@EKKOPCBA@?$CBTEST_FLAG?$CIbitmap?9?$DOflags?0?5_bitma@ (0000)
002A7C90 002a:
	??_C@_0CK@BDDINKJM@c?3?2halo?2SOURCE?2cache?2xbox_textur@ (0000)
002A7CBC 002a:
	??_C@_0CK@MBCIMJKB@?$CBxbox_texture_cache_globals?4stol@ (0000)
002A7CE8 0017:
	??_C@_0BH@KHBOCJGF@remaining_page_count?$DO0?$AA@ (0000)
002A7D00 0029:
	??_C@_0CJ@MMJPDHMC@xbox_texture_cache_globals?4stole@ (0000)
002A7D2C 0014:
	??_C@_0BE@ILIIMHBE@table?$FLformat?$FN?$CB?$DNNONE?$AA@ (0000)
002A7D40 0030:
	??_C@_0DA@KFGIBCJF@texture?9?$DObitmap?9?$DOcache_block_ind@ (0000)
002A7D70 0028:
	??_C@_0CI@OLENPGPB@xbox_texture_cache_globals?4base_@ (0000)
002A7D98 0021:
	??_C@_0CB@NHIMPHNC@xbox_texture_cache_globals?4cache@ (0000)
002A7DBC 0013:
	??_C@_0BD@GPJOJANJ@xbox?5texture?5cache?$AA@ (0000)
002A7DD0 0024:
	??_C@_0CE@IHAAKOAF@xbox_texture_cache_globals?4textu@ (0000)
002A7DF4 000d:
	??_C@_0N@HJPPIHML@xbox?5texture?$AA@ (0000)
002A7E04 0025:
	??_C@_0CF@LJFHGILO@new_texture_index?$DN?$DNcache_block_i@ (0000)
002A7E2C 000b:
	??_C@_0L@PCGBDGNI@?$HMt?$CFd?$HMt?$CFs?$CFs?$AA@ (0000)
002A7E38 0044:
	??_C@_0EE@BCDFBEJK@YOU?5GOT?5STABBED?$CB?$CB?$CB?$CB?5double?9click@ (0000)
004D1198 1618:
	_texture_cache_debug_bitmaps (0000)
	_xbox_texture_cache_globals (1600)
	_texture_cache_debug_options (1610)
	_debug_texture_cache (1612)
*/

/* ---------- headers */

#include "cseries/cseries.h"
#include "cseries/cseries_windows.h"
#include "cseries/errors.h"
#include "cseries/sort.h"
#include "bitmaps/bitmap_group.h"
#include "bitmaps/bitmaps.h"
#include "cache/cache_files.h"
#include "cache/texture_cache.h"
#include "cache/physical_memory_map.h"
#include "interface/interface.h"
#include "interface/terminal.h"
#include "main/console.h"
#include "math/integer_math.h"
#include "memory/data.h"
#include "memory/lruv_cache.h"
#include "rasterizer/rasterizer.h"
#include "rasterizer/rasterizer_swizzle.h"
#include "rasterizer/xbox/rasterizer_xbox.h"
#include "rasterizer/xbox/rasterizer_xbox_internal.h"
#include "render/render.h"
#include "render/render_debug.h"
#include "scenario/scenario.h"
#include "sound/sound_manager.h"
#include "structures/structure_bsp_definitions.h"
#include "tag_files/tag_files.h"
#include "tag_files/tag_groups.h"
#include "text/draw_string.h"
#include <xtl.h>
#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
#include "halo_expanded_cache.h"
#include "halo_custom_maps.h"
#endif

/* ---------- constants */

enum
{
	XBOX_TEXTURE_CACHE_PAGE_COUNT = 0x580,
	NATIVE_EXPANDED_TEXTURE_CACHE_PAGE_COUNT =
		HALO_PORT_EXPANDED_TEXTURE_CACHE_SIZE >> 14,
	XBOX_TEXTURE_CACHE_PAGE_SIZE_BITS = 14,
	XBOX_TEXTURE_CACHE_PAGE_SIZE = 1 << XBOX_TEXTURE_CACHE_PAGE_SIZE_BITS,
	XBOX_TEXTURE_CACHE_STEAL_GUARD_SIZE = 0x104000,
	XBOX_TEXTURE_CACHE_ENTRY_SIZE = 0x20,
	XBOX_TEXTURE_CACHE_SIZE = 0x1600000,
	XBOX_TEXTURE_CACHE_PROTECTION = 0x404,
	/* a texture that has to give way keeps at least this much of its larger
	   and of its smaller dimension (texture_cache_reduce_bitmap) */
	NATIVE_REDUCED_BITMAP_MINIMUM_LARGER_DIMENSION = 128,
	NATIVE_REDUCED_BITMAP_MINIMUM_SMALLER_DIMENSION = 8,
};

enum
{
	_bitmap_type_2d,
	_bitmap_type_3d,
	_bitmap_type_cube_map,
	NUMBER_OF_BITMAP_TYPES,
};

enum
{
	_bitmap_format_a8,
	_bitmap_format_y8,
	_bitmap_format_ay8,
	_bitmap_format_a8y8,
	_bitmap_format_unused1,
	_bitmap_format_unused2,
	_bitmap_format_r5g6b5,
	_bitmap_format_unused3,
	_bitmap_format_a1r5g5b5,
	_bitmap_format_a4r4g4b4,
	_bitmap_format_x8r8g8b8,
	_bitmap_format_a8r8g8b8,
	_bitmap_format_unused4,
	_bitmap_format_unused5,
	_bitmap_format_dxt1,
	_bitmap_format_dxt3,
	_bitmap_format_dxt5,
	_bitmap_format_p8_bump,
	NUMBER_OF_BITMAP_FORMATS,
};

enum
{
	_bitmap_has_power_of_two_dimensions_bit,
	_bitmap_compressed_bit,
	_bitmap_palettized_bit,
	_bitmap_swizzled_bit,
	_bitmap_linear_bit,
	_bitmap_v16u16_bit,
	_bitmap_allocated_bit,
	_bitmap_cached_bit,
	NUMBER_OF_BITMAP_FLAGS,
};

enum
{
	_bitmap_d3d_format_table_regular,
	_bitmap_d3d_format_table_linear,
	NUMBER_OF_BITMAP_D3D_FORMAT_TABLES,
};

/* ---------- macros */

#if defined(__GNUC__) || defined(__clang__)
#define TEXTURE_ATOMIC_LOAD_ACQUIRE(ptr) __atomic_load_n((ptr), __ATOMIC_ACQUIRE)
#else
#define TEXTURE_ATOMIC_LOAD_ACQUIRE(ptr) (*(volatile boolean *)(ptr))
#endif

/* ---------- structures */

struct xbox_texture_cache_globals
{
	struct data_array *textures;
	byte *base_address;
	struct lruv_cache *cache;
	boolean stolen_memory;
};

struct xbox_texture_cache_texture
{
	short identifier;
	short read_request_handle;
	boolean loaded;
	boolean used;
	short mipmap_reduction; /* (port: padding on the Xbox) largest levels left on the disk */
	struct bitmap_data *bitmap;
	D3DBaseTexture hardware_format;
};

struct texture_cache_debug_options
{
	boolean graph;
	boolean list;
};

typedef char verify_xbox_texture_cache_textures_offset[
	offsetof(
		struct xbox_texture_cache_globals,
		textures) == 0 ? 1 : -1];
typedef char verify_xbox_texture_cache_base_address_offset[
	offsetof(
		struct xbox_texture_cache_globals,
		base_address) == 0x4 ? 1 : -1];
typedef char verify_xbox_texture_cache_cache_offset[
	offsetof(
		struct xbox_texture_cache_globals,
		cache) == 0x8 ? 1 : -1];
typedef char verify_xbox_texture_cache_stolen_memory_offset[
	offsetof(
		struct xbox_texture_cache_globals,
		stolen_memory) == 0xC ? 1 : -1];
typedef char verify_xbox_texture_cache_globals_size[
	sizeof(struct xbox_texture_cache_globals) == 0x10 ? 1 : -1];
typedef char verify_xbox_texture_cache_texture_loaded_offset[
	offsetof(
		struct xbox_texture_cache_texture,
		loaded) == 0x4 ? 1 : -1];
typedef char verify_xbox_texture_cache_texture_used_offset[
	offsetof(
		struct xbox_texture_cache_texture,
		used) == 0x5 ? 1 : -1];
typedef char verify_xbox_texture_cache_texture_bitmap_offset[
	offsetof(
		struct xbox_texture_cache_texture,
		bitmap) == 0x8 ? 1 : -1];
typedef char verify_xbox_texture_cache_texture_hardware_format_offset[
	offsetof(
		struct xbox_texture_cache_texture,
		hardware_format) == 0xC ? 1 : -1];
typedef char verify_xbox_texture_cache_texture_size[
	sizeof(struct xbox_texture_cache_texture) == 0x20 ? 1 : -1];
/* ---------- prototypes */

static boolean texture_cache_locked_block_proc(
	long block_index);
static void texture_cache_delete_block_proc(
	long block_index);
static const char *texture_cache_name_block_proc(
	long block_index);
long bitmap_format_to_d3d_format(
	short format,
	word flags);
long bitmap_format_to_d3d_linear_format(
	short format,
	word flags);
static boolean compare(
	struct bitmap_data *first,
	struct bitmap_data *second);
static void texture_cache_initialize_hardware_format(
	struct bitmap_data *bitmap,
	D3DBaseTexture *texture,
	byte *base_address,
	short mipmap_reduction);
static void render_inverse_transform_screen_point(
	real_point2d const *screen_position,
	real_point3d *world_position,
	real_vector3d *world_vector);
static boolean texture_cache_start_loading_bitmap(
	struct bitmap_data *bitmap,
	boolean block);
static void texture_cache_relieve_pressure(
	void);

/* ---------- globals */

static const long bitmap_d3d_format_tables
	[NUMBER_OF_BITMAP_D3D_FORMAT_TABLES][NUMBER_OF_BITMAP_FORMATS] =
{
	{
		D3DFMT_A8,
		D3DFMT_L8,
		D3DFMT_AL8,
		D3DFMT_A8L8,
		NONE,
		NONE,
		D3DFMT_R5G6B5,
		NONE,
		D3DFMT_A1R5G5B5,
		D3DFMT_A4R4G4B4,
		D3DFMT_X8R8G8B8,
		D3DFMT_A8R8G8B8,
		NONE,
		NONE,
		D3DFMT_DXT1,
		D3DFMT_DXT3,
		D3DFMT_DXT5,
		D3DFMT_P8,
	},
	{
		D3DFMT_LIN_A8,
		D3DFMT_LIN_L8,
		D3DFMT_LIN_AL8,
		D3DFMT_LIN_A8L8,
		NONE,
		NONE,
		D3DFMT_LIN_R5G6B5,
		NONE,
		D3DFMT_LIN_A1R5G5B5,
		D3DFMT_LIN_A4R4G4B4,
		D3DFMT_LIN_X8R8G8B8,
		D3DFMT_LIN_A8R8G8B8,
		NONE,
		NONE,
		NONE,
		NONE,
		NONE,
		NONE,
	},
};
/* provisional name: the January map leaves this .bss array unnamed; it holds the debug
 * listing's cached bitmaps */
static struct bitmap_data *texture_cache_debug_bitmaps[XBOX_TEXTURE_CACHE_PAGE_COUNT];
static struct xbox_texture_cache_globals xbox_texture_cache_globals;
struct texture_cache_debug_options texture_cache_debug_options = {0};
boolean debug_texture_cache = FALSE;
static unsigned long texture_cache_last_failure_time = 0;
/* The original structs and datum/block counts stay unchanged. Pages can grow
   for a validated global arsenal, which includes world + imported FP textures. */
static long texture_cache_page_count = XBOX_TEXTURE_CACHE_PAGE_COUNT;
/* what a texture of the current map may take while it can still be loaded with
   less detail, and whether one found no room in this frame
   (texture_cache_relieve_pressure) */
static long texture_cache_page_limit = LONG_MAX;
static boolean texture_cache_refused_texture = FALSE;

/* ---------- public code */

void texture_cache_delete(
	void)
{
	data_dispose(xbox_texture_cache_globals.textures);
	lruv_delete(xbox_texture_cache_globals.cache);

	return;
}

void texture_cache_open(
	void)
{
	data_make_valid(xbox_texture_cache_globals.textures);

	return;
}

void texture_cache_set_map(
	char const *logical_map)
{
	long page_count = XBOX_TEXTURE_CACHE_PAGE_COUNT;

#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
	struct native_map_cache_selection const *selection = native_map_cache_current();
	void platform_log(char const *format, ...);
	/* A lobby selection alone must not enlarge the UI, campaign or another
	   map. The resolver has already verified this exact accepted selection. */
	if (logical_map && selection && selection->expanded &&
		!_stricmp(logical_map, selection->logical_name))
		page_count = NATIVE_EXPANDED_TEXTURE_CACHE_PAGE_COUNT;
	/* A community map is authored beyond the Xbox's budget. With a second
	   player in view, a converted Digsite map locked all 1,408 pages in one
	   frame (8 MiB of them the other player's armour), the next texture had
	   no page, and the pass that needed it drew with whatever its stage held:
	   red and green ramps under every dynamic light, then a stage whose
	   texture was the wrong kind. Such a map takes the larger arena as well.
	   The Xbox's own maps, the menu and the campaign keep 22 MiB. */
	else if (logical_map && native_map_is_community(logical_map))
		page_count = NATIVE_EXPANDED_TEXTURE_CACHE_PAGE_COUNT;
#else
	(void)logical_map;
#endif
	match_assert(__FILE__, __LINE__, !xbox_texture_cache_globals.stolen_memory);
	match_assert(__FILE__, __LINE__, xbox_texture_cache_globals.textures->actual_count == 0);
	match_assert(__FILE__, __LINE__, xbox_texture_cache_globals.cache->blocks->actual_count == 0);
	lruv_resize(xbox_texture_cache_globals.cache, page_count);
#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
	if (page_count != texture_cache_page_count)
		platform_log("texture cache: %ld MiB for %s", (page_count * XBOX_TEXTURE_CACHE_PAGE_SIZE) >> 20,
			logical_map ? logical_map : "<none>");
#endif
	texture_cache_page_count = page_count;
	texture_cache_page_limit = LONG_MAX;
	texture_cache_refused_texture = FALSE;

	return;
}

boolean texture_cache_is_expanded(
	void)
{
	return texture_cache_page_count > XBOX_TEXTURE_CACHE_PAGE_COUNT;
}

void texture_cache_idle(
	void)
{
	texture_cache_relieve_pressure();

	return;
}

void texture_cache_bitmap_new(
	long bitmap_tag_index,
	struct bitmap_data *bitmap)
{
	struct bitmap_group *bitmap_group;

	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		157,
		!TEST_FLAG(bitmap->flags, _bitmap_cached_bit));
	SET_FLAG(bitmap->flags, _bitmap_cached_bit, TRUE);
	bitmap->cache_block_index = NONE;
	bitmap->base_address = NULL;
	bitmap->hardware_format = NULL;
	bitmap_group = bitmap_group_get(bitmap_tag_index);
	bitmap->pixels_offset += bitmap_group->pixel_data.file_offset;
	bitmap->pixels_size = bitmap_get_pixel_data_size(bitmap);
	bitmap->tag_index = bitmap_tag_index;
	bitmap->base_address = NULL;
	bitmap->hardware_format = NULL;
	bitmap->cache_block_index = NONE;

	return;
}

void texture_cache_bitmap_delete(
	struct bitmap_data *bitmap)
{
	long cache_block_index;

	if (TEST_FLAG(bitmap->flags, _bitmap_cached_bit))
	{
		cache_block_index = bitmap->cache_block_index;
		if (cache_block_index != NONE)
		{
			lruv_block_delete(
				xbox_texture_cache_globals.cache,
				cache_block_index);
		}
		SET_FLAG(bitmap->flags, _bitmap_cached_bit, FALSE);
		bitmap->cache_block_index = NONE;
		bitmap->base_address = NULL;
	}

	return;
}

void *texture_cache_steal_memory(
	long size)
{
	long page_count = size / XBOX_TEXTURE_CACHE_PAGE_SIZE + 1;
	long remaining_page_count =
		texture_cache_page_count -
		2 * (XBOX_TEXTURE_CACHE_STEAL_GUARD_SIZE / XBOX_TEXTURE_CACHE_PAGE_SIZE) - page_count;
	byte *base_address =
		(byte *)physical_memory_get_texture_cache_base_address() +
		remaining_page_count * XBOX_TEXTURE_CACHE_PAGE_SIZE;
	long stolen_size = page_count * XBOX_TEXTURE_CACHE_PAGE_SIZE;
	byte *stolen_address =
		base_address + XBOX_TEXTURE_CACHE_STEAL_GUARD_SIZE;
	byte *end_guard_address =
		base_address + XBOX_TEXTURE_CACHE_STEAL_GUARD_SIZE + stolen_size;

	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		0x13F,
		remaining_page_count>0);
	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		0x140,
		!xbox_texture_cache_globals.stolen_memory);
	lruv_resize(
		xbox_texture_cache_globals.cache,
		remaining_page_count);
	XPhysicalProtect(
		stolen_address,
		stolen_size,
		PAGE_READWRITE);
	XPhysicalProtect(
		base_address,
		XBOX_TEXTURE_CACHE_STEAL_GUARD_SIZE,
		PAGE_READONLY);
	XPhysicalProtect(
		end_guard_address,
		XBOX_TEXTURE_CACHE_STEAL_GUARD_SIZE,
		PAGE_READONLY);
	xbox_texture_cache_globals.stolen_memory = TRUE;

	return stolen_address;
}

void texture_cache_return_memory(
	void)
{
	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		345,
		xbox_texture_cache_globals.stolen_memory);
	lruv_resize(
		xbox_texture_cache_globals.cache,
		texture_cache_page_count);
	XPhysicalProtect(
		physical_memory_get_texture_cache_base_address(),
		texture_cache_page_count * XBOX_TEXTURE_CACHE_PAGE_SIZE,
		XBOX_TEXTURE_CACHE_PROTECTION);
	xbox_texture_cache_globals.stolen_memory = FALSE;

	return;
}

static const char *texture_cache_name_block_proc(
	long block_index)
{
	struct xbox_texture_cache_texture *texture = datum_get(
		xbox_texture_cache_globals.textures,
		block_index);

	return tag_get_name(texture->bitmap->tag_index);
}

long bitmap_format_to_d3d_format(
	short format,
	word flags)
{
	const long *table =
		bitmap_d3d_format_tables[_bitmap_d3d_format_table_regular];

	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		481,
		format>=0 && format<NUMBER_OF_BITMAP_FORMATS);
	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		482,
		table[format]!=NONE);
	if (TEST_FLAG(flags, _bitmap_v16u16_bit) &&
		(format == _bitmap_format_x8r8g8b8 || format == _bitmap_format_a8r8g8b8))
	{
		return D3DFMT_V16U16;
	}

	return table[format];
}

long bitmap_format_to_d3d_linear_format(
	short format,
	word flags)
{
	const long *table =
		bitmap_d3d_format_tables[_bitmap_d3d_format_table_linear];

	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		518,
		format>=0 && format<NUMBER_OF_BITMAP_FORMATS);
	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		519,
		table[format]!=NONE);
	if (TEST_FLAG(flags, _bitmap_v16u16_bit) &&
		(format == _bitmap_format_x8r8g8b8 || format == _bitmap_format_a8r8g8b8))
	{
		return D3DFMT_LIN_V16U16;
	}

	return table[format];
}

static boolean compare(
	struct bitmap_data *first,
	struct bitmap_data *second)
{
	long difference = rasterizer_xbox_bitmap_get_pixel_data_size(first) -
		rasterizer_xbox_bitmap_get_pixel_data_size(second);

	return difference > 0;
}

void texture_cache_flush(
	void)
{
	IDirect3DDevice8_KickPushBuffer(global_d3d_device);
	IDirect3DDevice8_IsBusy(global_d3d_device);
	lruv_flush(xbox_texture_cache_globals.cache);

	return;
}

static boolean texture_cache_locked_block_proc(
	long block_index)
{
	struct xbox_texture_cache_texture *texture = datum_get(
		xbox_texture_cache_globals.textures,
		block_index);

	return !TEXTURE_ATOMIC_LOAD_ACQUIRE(&texture->loaded) ||
		IDirect3DBaseTexture8_IsBusy(&texture->hardware_format);
}

static void texture_cache_delete_block_proc(
	long block_index)
{
	struct xbox_texture_cache_texture *texture;
	struct xbox_texture_cache_texture *cache_entry;

	texture = datum_get(
		xbox_texture_cache_globals.textures,
		block_index);
	for (;;)
	{
		cache_entry = datum_get(
			xbox_texture_cache_globals.textures,
			block_index);
		if (TEXTURE_ATOMIC_LOAD_ACQUIRE(&cache_entry->loaded) &&
			!IDirect3DBaseTexture8_IsBusy(&cache_entry->hardware_format))
		{
			break;
		}
		SwitchToThread();
	}

	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		0x187,
		texture->bitmap->cache_block_index==block_index);
	texture->bitmap->cache_block_index = NONE;
	texture->bitmap->base_address = NULL;
	datum_delete(
		xbox_texture_cache_globals.textures,
		block_index);

	return;
}

static void texture_cache_initialize_hardware_format(
	struct bitmap_data *bitmap,
	D3DBaseTexture *texture,
	byte *base_address,
	short mipmap_reduction)
{
	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		532,
		bitmap);
	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		533,
		texture);

	texture->Data = 0;
	texture->Lock = 0;
	texture->Common = D3DCOMMON_TYPE_TEXTURE | 1;
	if (TEST_FLAG(bitmap->flags, _bitmap_linear_bit))
	{
		texture->Format =
			(bitmap_format_to_d3d_linear_format(bitmap->format, bitmap->flags) << D3DFORMAT_FORMAT_SHIFT) |
			(1 << D3DFORMAT_MIPMAP_SHIFT) |
			(2 << D3DFORMAT_DIMENSION_SHIFT) |
			D3DFORMAT_BORDERSOURCE_COLOR |
			D3DFORMAT_DMACHANNEL_A;
		texture->Size =
			((bitmap_mipmap_get_row_pitch(bitmap, 0) / D3DTEXTURE_PITCH_ALIGNMENT - 1) << D3DSIZE_PITCH_SHIFT) |
			((bitmap->height - 1) << D3DSIZE_HEIGHT_SHIFT) |
			(bitmap->width - 1);
	}
	else
	{
		texture->Format =
			(floor_log2(bitmap->depth) << D3DFORMAT_PSIZE_SHIFT) |
			((floor_log2(bitmap->height) - mipmap_reduction) << D3DFORMAT_VSIZE_SHIFT) |
			((floor_log2(bitmap->width) - mipmap_reduction) << D3DFORMAT_USIZE_SHIFT) |
			(bitmap_format_to_d3d_format(bitmap->format, bitmap->flags) << D3DFORMAT_FORMAT_SHIFT) |
			((bitmap->type == _bitmap_type_3d ? 3 : 2) << D3DFORMAT_DIMENSION_SHIFT) |
			((rasterizer_xbox_bitmap_get_max_mipmap_count(bitmap) + 1 - mipmap_reduction) << D3DFORMAT_MIPMAP_SHIFT) |
			(bitmap->type == _bitmap_type_cube_map ? D3DFORMAT_CUBEMAP : 0) |
			D3DFORMAT_BORDERSOURCE_COLOR |
			D3DFORMAT_DMACHANNEL_A;
		texture->Size = 0;
	}
	IDirect3DBaseTexture8_Register(texture, base_address);

	return;
}

static void render_inverse_transform_screen_point(
	real_point2d const *screen_position,
	real_point3d *world_position,
	real_vector3d *world_vector)
{
	real screen_x;
	real screen_y;
	real_vector3d delta0;
	real_vector3d delta1;
	real_point3d point;

	screen_x = screen_position->x * (1.0f / 640.0f);
	screen_y = 1.0f - screen_position->y * (1.0f / 480.0f);
	add_vectors3d(
		(real_vector3d const *)&render.frustum.world_vertices[4],
		global_zero_vector3d,
		(real_vector3d *)world_position);

	delta0.i = render.frustum.world_vertices[1].n[0] - render.frustum.world_vertices[0].n[0];
	delta0.j = render.frustum.world_vertices[1].n[1] - render.frustum.world_vertices[0].n[1];
	delta0.k = render.frustum.world_vertices[1].n[2] - render.frustum.world_vertices[0].n[2];
	delta1.i = render.frustum.world_vertices[2].n[0] - render.frustum.world_vertices[0].n[0];
	delta1.j = render.frustum.world_vertices[2].n[1] - render.frustum.world_vertices[0].n[1];
	delta1.k = render.frustum.world_vertices[2].n[2] - render.frustum.world_vertices[0].n[2];

	point.x = delta0.i * screen_x + render.frustum.world_vertices[0].n[0];
	point.y = delta0.j * screen_x + render.frustum.world_vertices[0].n[1];
	point.z = delta0.k * screen_x + render.frustum.world_vertices[0].n[2];
	point.x = delta1.i * screen_y + point.x;
	point.y = delta1.j * screen_y + point.y;
	point.z = delta1.k * screen_y + point.z;

	world_vector->i = point.x - world_position->x;
	world_vector->j = point.y - world_position->y;
	world_vector->k = point.z - world_position->z;

	return;
}

void texture_cache_new(
	void)
{
	xbox_texture_cache_globals.textures = data_new(
		"xbox texture",
		XBOX_TEXTURE_CACHE_PAGE_COUNT,
		XBOX_TEXTURE_CACHE_ENTRY_SIZE);
	match_vassert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		98,
		xbox_texture_cache_globals.textures != NULL,
		"xbox_texture_cache_globals.textures");
	xbox_texture_cache_globals.cache = lruv_new(
		"xbox texture cache",
		XBOX_TEXTURE_CACHE_PAGE_COUNT,
		XBOX_TEXTURE_CACHE_PAGE_SIZE_BITS,
		XBOX_TEXTURE_CACHE_PAGE_COUNT,
		texture_cache_delete_block_proc,
		texture_cache_locked_block_proc);
	match_vassert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		102,
		xbox_texture_cache_globals.cache != NULL,
		"xbox_texture_cache_globals.cache");
	xbox_texture_cache_globals.base_address =
		physical_memory_get_texture_cache_base_address();
	match_vassert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		105,
		xbox_texture_cache_globals.base_address != NULL,
		"xbox_texture_cache_globals.base_address");

	return;
}

void texture_cache_close(
	void)
{
	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		133,
		!xbox_texture_cache_globals.stolen_memory);
	texture_cache_flush();
	data_make_invalid(xbox_texture_cache_globals.textures);

	return;
}

/* Community maps carry textures of up to 2048x2048, a quarter of the original
cache each, and no arena that fits the Xbox memory window holds every such
texture one frame of a match can show. The original cache then refuses the
texture and the pass that needs it draws with a default. A map with the
extended arena gives way by detail instead: the largest mipmap level stays on
the disk, which quarters the texture.

Leaves out one more level and returns TRUE if the texture can spare it. Only a
plain texture with its levels stored one after another can. Lightmaps stay
whole, because the lights on objects read their largest level on the CPU
(sample_lightmap); the ground color they read beside it comes from a level far
down the chain (sample_diffuse_texture), hence at most half of the levels. */
static boolean texture_cache_reduce_bitmap(
	struct bitmap_data *bitmap,
	short *mipmap_reduction,
	long *reduced_size)
{
	short reduction = *mipmap_reduction + 1;

	if (!texture_cache_is_expanded() ||
		bitmap->type != _bitmap_type_2d ||
		TEST_FLAG(bitmap->flags, _bitmap_linear_bit) ||
		!TEST_FLAG(bitmap->flags, _bitmap_has_power_of_two_dimensions_bit) ||
		reduction > rasterizer_xbox_bitmap_get_max_mipmap_count(bitmap) / 2 ||
		MAX(bitmap->width, bitmap->height) >> reduction < NATIVE_REDUCED_BITMAP_MINIMUM_LARGER_DIMENSION ||
		MIN(bitmap->width, bitmap->height) >> reduction < NATIVE_REDUCED_BITMAP_MINIMUM_SMALLER_DIMENSION ||
		(global_structure_bsp_index != NONE &&
			global_structure_bsp_get()->lightmap_group.index == bitmap->tag_index))
	{
		return FALSE;
	}

	*reduced_size += bitmap_mipmap_get_pixel_data_size(bitmap, *mipmap_reduction);
	*mipmap_reduction = reduction;

	return TRUE;
}

/* The pages of a cached texture that could be loaded with less detail, or 0. */
static long texture_cache_reducible_page_count(
	long block_index)
{
	struct xbox_texture_cache_texture *texture = datum_get(
		xbox_texture_cache_globals.textures,
		block_index);
	struct lruv_cache_block *block = datum_get(
		xbox_texture_cache_globals.cache->blocks,
		block_index);
	short mipmap_reduction = texture->mipmap_reduction;
	long reduced_size = 0;

	return texture_cache_reduce_bitmap(texture->bitmap, &mipmap_reduction, &reduced_size) ?
		block->page_count : 0;
}

/* Once the textures of one frame fill three quarters of the extended arena, the
largest of them give way for the rest of the map, all at once, so that detail
goes where it is least missed instead of from whatever texture comes last.
They are dropped here, between two frames, and load again when next drawn. The
last quarter is for what the next turn of the camera brings. */
static void texture_cache_relieve_pressure(
	void)
{
	struct lruv_cache *cache = xbox_texture_cache_globals.cache;
	struct data_iterator iterator;
	long largest_page_count = 0;

	if (!texture_cache_is_expanded() ||
		(!texture_cache_refused_texture &&
		lruv_get_locked_page_count(cache) <= cache->page_count - cache->page_count / 4))
	{
		lruv_idle(cache);
		return;
	}

	data_iterator_new(&iterator, xbox_texture_cache_globals.textures);
	while (data_iterator_next(&iterator))
	{
		if (lruv_block_touched(cache, iterator.datum_index))
		{
			long page_count = texture_cache_reducible_page_count(iterator.datum_index);

			largest_page_count = MAX(largest_page_count, page_count);
		}
	}
	lruv_idle(cache);
	texture_cache_refused_texture = FALSE;
	if (largest_page_count > 1)
	{
		texture_cache_page_limit = largest_page_count - 1;
		data_iterator_new(&iterator, xbox_texture_cache_globals.textures);
		while (data_iterator_next(&iterator))
		{
			struct xbox_texture_cache_texture *texture = datum_get(
				xbox_texture_cache_globals.textures,
				iterator.datum_index);

			/* and with them whatever gave way in haste, to load again with
			what the new limit allows */
			if (!texture_cache_locked_block_proc(iterator.datum_index) &&
				(texture->mipmap_reduction ||
				texture_cache_reducible_page_count(iterator.datum_index) > texture_cache_page_limit))
			{
				lruv_block_delete(cache, iterator.datum_index);
			}
		}
	}

	return;
}

static long texture_cache_bytes_to_pages(
	long size)
{
	return (size + XBOX_TEXTURE_CACHE_PAGE_SIZE - 1) >> XBOX_TEXTURE_CACHE_PAGE_SIZE_BITS;
}

static boolean texture_cache_start_loading_bitmap(
	struct bitmap_data *bitmap,
	boolean block)
{
	long cache_block_index;
	byte *base_address;
	long size = rasterizer_xbox_bitmap_get_pixel_data_size(bitmap);
	short mipmap_reduction = 0;
	long reduced_size = 0;

	size = MAX(size, bitmap->pixels_size);
	if (texture_cache_is_expanded())
	{
		/* Nor does a texture take more than a quarter of what this frame has
		left, so that the ones still to come find room, and far less once the
		frame is full enough for texture_cache_relieve_pressure to share the
		arena out anew after it. The last eighth is for those that are drawn
		and cannot give way: what is only wanted soon (an area's predicted
		resources all come in the frame that enters it) waits for a later
		frame. */
		struct lruv_cache *cache = xbox_texture_cache_globals.cache;
		long available_page_count = cache->page_count - cache->page_count / 8 -
			lruv_get_locked_page_count(cache);
		long page_limit = MIN(texture_cache_page_limit,
			available_page_count / (available_page_count > cache->page_count / 8 ? 4 : 16));

		while (texture_cache_bytes_to_pages(size - reduced_size) > page_limit &&
			texture_cache_reduce_bitmap(bitmap, &mipmap_reduction, &reduced_size))
		{
		}
		if (!block && texture_cache_bytes_to_pages(size - reduced_size) > available_page_count)
			return FALSE;
	}
	do
	{
		cache_block_index = lruv_block_new(
			xbox_texture_cache_globals.cache,
			size - reduced_size);
	}
	/* the pages left may not lie together */
	while (cache_block_index == NONE &&
		texture_cache_reduce_bitmap(bitmap, &mipmap_reduction, &reduced_size));
	if (cache_block_index != NONE)
	{
		long new_texture_index;
		struct xbox_texture_cache_texture *texture;

		base_address = xbox_texture_cache_globals.base_address +
			(unsigned long)lruv_block_get_address(
				xbox_texture_cache_globals.cache,
				cache_block_index);
		new_texture_index = datum_new_at_index(
			xbox_texture_cache_globals.textures,
			cache_block_index);
		texture = datum_get(
			xbox_texture_cache_globals.textures,
			cache_block_index);
		match_assert(
			"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
			431,
			new_texture_index==cache_block_index);
		bitmap->cache_block_index = cache_block_index;
		/* where the largest level would start: the levels that are present
		are then where bitmap_mipmap_address looks for them */
		bitmap->base_address = base_address - reduced_size;
		texture->bitmap = bitmap;
		texture->mipmap_reduction = mipmap_reduction;
		texture_cache_initialize_hardware_format(
			bitmap,
			&texture->hardware_format,
			base_address,
			mipmap_reduction);
		texture->read_request_handle = cache_file_read(
			bitmap->tag_index,
			bitmap->pixels_offset + reduced_size,
			bitmap->pixels_size - reduced_size,
			base_address,
			&texture->loaded,
			block);

		return TRUE;
	}
	texture_cache_refused_texture = TRUE;

	return FALSE;
}

void texture_cache_debug_render(
	void)
{
	if (texture_cache_debug_options.graph)
	{
		byte page_usage[NATIVE_EXPANDED_TEXTURE_CACHE_PAGE_COUNT];
		real_point3d world_positions[2];
		real_point2d screen_positions[2];
		real_point3d *world_position;
		real_point2d *screen_position;
		real_argb_color const *colors[4];
		short window_width;
		real distance;
		real scale;
		short x_offset;
		short y_offset;
		real_vector3d world_vector;
		long page_index;
		long state_index;
		long point_index;

		window_width = render.camera.window_bounds.x1 -
			render.camera.window_bounds.x0;
		colors[0] = global_real_argb_red;
		colors[1] = global_real_argb_green;
		colors[2] = global_real_argb_blue;
		colors[3] = NULL;
		lruv_cache_get_page_usage(xbox_texture_cache_globals.cache, page_usage);

		for (page_index = 0; page_index < xbox_texture_cache_globals.cache->page_count; page_index++)
		{
			x_offset = render.camera.window_bounds.x0 -
				render.camera.viewport_bounds.x0;
			y_offset = (render.camera.window_bounds.y0 -
				render.camera.viewport_bounds.y0) * 4;

			for (state_index = 0; state_index < 3; state_index++)
			{
				if (page_usage[page_index] & FLAG(state_index))
				{
					screen_positions[0].x = (real)(x_offset + page_index % window_width);
					screen_positions[0].y = (real)(y_offset +
						(state_index + (page_index / window_width) * 4) * 10);
					screen_positions[1].x = (real)(x_offset + page_index % window_width);
					screen_positions[1].y = (real)(y_offset +
						(state_index + (page_index / window_width) * 4) * 10 + 10);
					distance = render.camera.z_near + 0.001f;

					world_position = world_positions;
					screen_position = screen_positions;
					for (point_index = 2; point_index; point_index--)
					{
						render_inverse_transform_screen_point(
							screen_position,
							world_position,
							&world_vector);
						scale = distance /
							dot_product3d(&render.camera.forward, &world_vector);
						world_position->x += world_vector.i * scale;
						world_position->y += world_vector.j * scale;
						world_position->z += world_vector.k * scale;
						screen_position++;
						world_position++;
					}

					render_debug_line(
						TRUE,
						&world_positions[0],
						&world_positions[1],
						colors[state_index]);
				}
			}
		}
	}

	if (texture_cache_debug_options.list)
	{
		char string[1024];
		struct data_iterator iterator;
		short tab_stops[2];
		rectangle2d bounds;
		struct xbox_texture_cache_texture *texture;
		short bitmap_count = 0;
		long font_index;
		long bitmap_index;

		data_iterator_new(&iterator, xbox_texture_cache_globals.textures);
		while ((texture = data_iterator_next(&iterator)) != NULL)
		{
			struct bitmap_data *bitmap = texture->bitmap;

			if (bitmap->tag_index != NONE)
			{
				texture_cache_debug_bitmaps[bitmap_count++] = bitmap;
			}
		}
		qsort_4byte(
			(long *)texture_cache_debug_bitmaps,
			bitmap_count,
			(boolean (*)(long, long))compare);

		font_index = interface_get_tag_index(_interface_font_terminal);
		tab_stops[0] = rasterizer_globals.reserved04.frame_bounds.x0;
		tab_stops[1] = rasterizer_globals.reserved04.frame_bounds.x0 + 110;
		draw_string_set_tab_stops(tab_stops, 2);
		if (font_index != NONE)
		{
			draw_string_set_font(font_index);
		}

		for (bitmap_index = bitmap_count - 1; bitmap_index >= 0; bitmap_index--)
		{
			char const *touched_string = lruv_block_touched(
				xbox_texture_cache_globals.cache,
				texture_cache_debug_bitmaps[bitmap_index]->cache_block_index) ? "" : "*";

			sprintf(
				string,
				"|t%d|t%s%s",
				rasterizer_xbox_bitmap_get_pixel_data_size(texture_cache_debug_bitmaps[bitmap_index]),
				touched_string,
				tag_get_name(texture_cache_debug_bitmaps[bitmap_index]->tag_index));
			bounds.y0 = (bitmap_count - bitmap_index) * 10 + 35;
			bounds.x0 = 10;
			bounds.y1 = bounds.x1 = SHORT_MAX;
			draw_string_set_color(global_real_argb_yellow);
			rasterizer_draw_string(&bounds, NULL, NULL, 0, string);
		}
	}

	return;
}

void *_texture_cache_bitmap_get_hardware_format(
	struct bitmap_data *bitmap,
	boolean block,
	boolean load)
{
	void *hardware_format = NULL;

	match_assert(
		"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
		210,
		load || !block);
	if (TEST_FLAG(bitmap->flags, _bitmap_cached_bit))
	{
		if (bitmap->cache_block_index == NONE && load)
		{
			texture_cache_start_loading_bitmap(bitmap, block);
		}
		if (bitmap->cache_block_index != NONE)
		{
			struct xbox_texture_cache_texture *texture = datum_get(
				xbox_texture_cache_globals.textures,
				bitmap->cache_block_index);

			lruv_block_touch(
				xbox_texture_cache_globals.cache,
				bitmap->cache_block_index);
			if (block && !TEXTURE_ATOMIC_LOAD_ACQUIRE(&texture->loaded))
			{
				if (debug_texture_cache)
				{
					console_warning(
						"%s",
						tag_get_name(bitmap->tag_index));
				}
				cache_file_promote_read(texture->read_request_handle);
			}
			do
			{
				if (TEXTURE_ATOMIC_LOAD_ACQUIRE(&texture->loaded))
				{
					if (!texture->used)
					{
						texture->used = TRUE;
					}
					hardware_format = &texture->hardware_format;
				}
				else
				{
					if (system_milliseconds() - sound_render_time() > 132)
					{
						sound_idle();
					}
					SwitchToThread();
				}
			}
			while (!hardware_format && block);
		}
	}
	else
	{
		hardware_format = bitmap->hardware_format;
	}

	if (block && !hardware_format)
	{
		if (system_milliseconds() - texture_cache_last_failure_time > 10000)
		{
			/* (port: chatter, shown as config.toml's game.console_log says) */
			if (terminal_shows(_terminal_message_chatter))
			{
				terminal_printf(
					global_real_argb_purple,
					"!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!");
			}
			error(
				_error_silent,
				"YOU GOT STABBED!!!! double-click \"GETSTABBED.BAT\" on your PC now!!!");
			/* (port: chatter, shown as config.toml's game.console_log says) */
			if (terminal_shows(_terminal_message_chatter))
			{
				terminal_printf(
					global_real_argb_purple,
					"!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!");
			}
			lruv_debug_to_file(
				"d:\\stabbed.txt",
				tag_get_name(bitmap->tag_index),
				bitmap->pixels_size,
				xbox_texture_cache_globals.cache,
				scenario_debug_to_file,
				texture_cache_name_block_proc);
			texture_cache_last_failure_time = system_milliseconds();
		}
		hardware_format = rasterizer_get_bitmap_default_hardware_format(bitmap);
		match_assert(
			"c:\\halo\\SOURCE\\cache\\xbox_texture_cache.c",
			295,
			hardware_format);
	}

	return hardware_format;
}
