/* A community map's picture is in its .ogmap, or lies beside the map as
   <map>.dds, or comes with the game, in that order.
   tools/map_pictures.py takes them. */
#include "cseries.h"
#include "bitmaps/bitmaps.h"
#include "bitmaps/bitmap_group.h"
#include "cache/cache_files.h"
#include "halo_custom_maps.h"
#include "halo_ogmap.h"
#include "../src/port_config.h"
#include "map_pictures.h"
#include <xtl.h>

enum { DDS_HEADER = 128, dxt1_format = 14, LOADED_LIMIT = 24 };

static struct
{
	char map[HALO_CUSTOM_MAP_NAME_SIZE];
	unsigned int const *embedded; /* NULL for a file */
	struct bitmap_data *bitmap;
	unsigned long used;
	boolean missing;
} pictures[HALO_CUSTOM_MAP_LIMIT];
static int picture_count;
static unsigned long picture_clock;

static unsigned int const *embedded_picture(char const *map)
{
	int low = 0, high = (int)map_pictures_embedded_count - 1;
	while (low <= high)
	{
		int middle = (low + high) / 2;
		int order = _stricmp(map, map_pictures_embedded[middle].map);
		if (!order) return map_pictures_embedded[middle].pixels;
		if (order < 0) high = middle - 1;
		else low = middle + 1;
	}
	return NULL;
}

static boolean picture_valid(HANDLE file, unsigned long start)
{
	unsigned char header[DDS_HEADER];
	unsigned long read = 0;
	return SetFilePointer(file, (long)start, NULL, FILE_BEGIN) != INVALID_SET_FILE_POINTER &&
		ReadFile(file, header, sizeof(header), &read, NULL) && read == sizeof(header) &&
		!memcmp(header, "DDS |\0\0\0", 8) && !memcmp(header + 84, "DXT1", 4) &&
		header[12] == 0 && header[13] == 1 && header[16] == 0 && header[17] == 1;
}

/* The map's own file, or the one beside it, and where its pixels start. */
static HANDLE picture_file(char const *map, unsigned long *pixels)
{
	char path[256];
	struct ogmap info;
	HANDLE file = native_map_open_ogmap(map);
	*pixels = DDS_HEADER;
	if (file != INVALID_HANDLE_VALUE)
	{
		if (ogmap_read(file, &info) && info.picture.size == DDS_HEADER + MAP_PICTURE_BYTES &&
			picture_valid(file, info.picture.offset))
		{
			*pixels += info.picture.offset;
			return file;
		}
		CloseHandle(file);
	}
	if (snprintf(path, sizeof(path), "%s%s.dds", cache_files_map_directory(), map) >= (int)sizeof(path))
		return INVALID_HANDLE_VALUE;
	file = CreateFileA(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, 0, NULL);
	if (file == INVALID_HANDLE_VALUE) return file;
	if (GetFileSize(file, NULL) == DDS_HEADER + MAP_PICTURE_BYTES && picture_valid(file, 0)) return file;
	CloseHandle(file);
	return INVALID_HANDLE_VALUE;
}

short map_picture_frame(char const *map)
{
	char const *name = native_map_basename(map);
	unsigned int const *embedded;
	unsigned long pixels;
	HANDLE file;
	int i;
	if (!*name || strlen(name) >= sizeof(pictures[0].map)) return MAP_PICTURE_UNKNOWN;
	for (i = 0; i < picture_count && _stricmp(pictures[i].map, name); i++) {}
	if (i == picture_count)
	{
		if (picture_count == NUMBEROF(pictures)) return MAP_PICTURE_UNKNOWN;
		file = picture_file(name, &pixels);
		embedded = file == INVALID_HANDLE_VALUE ? embedded_picture(name) : NULL;
		if (file != INVALID_HANDLE_VALUE) CloseHandle(file);
		csstrcpy(pictures[i].map, name);
		pictures[i].embedded = embedded;
		pictures[i].missing = file == INVALID_HANDLE_VALUE && !embedded;
		picture_count++;
	}
	return pictures[i].missing ? MAP_PICTURE_UNKNOWN : (short)(MAP_PICTURE_FRAMES + i);
}

static void forget(int i)
{
	if (pictures[i].bitmap) bitmap_delete(pictures[i].bitmap);
	pictures[i].bitmap = NULL;
}

static struct bitmap_data *load(int i, short side)
{
	unsigned long read = 0, size = side * side / 2;
	unsigned long skip = side == MAP_PICTURE_SIDE ? 0 : MAP_PICTURE_SIDE * MAP_PICTURE_SIDE / 2;
	struct bitmap_data *bitmap = bitmap_2d_new(side, side, 0, dxt1_format);
	boolean valid = FALSE;
	if (bitmap && bitmap->base_address && pictures[i].embedded)
	{
		memcpy(bitmap->base_address, (char const *)pictures[i].embedded + skip, size);
		valid = TRUE;
	}
	else if (bitmap && bitmap->base_address)
	{
		unsigned long pixels;
		HANDLE file = picture_file(pictures[i].map, &pixels);
		if (file != INVALID_HANDLE_VALUE)
		{
			SetFilePointer(file, (long)(pixels + skip), NULL, FILE_BEGIN);
			valid = ReadFile(file, bitmap->base_address, size, &read, NULL) && read == size;
			CloseHandle(file);
		}
	}
	if (valid) bitmap_rebuild(bitmap);
	else if (bitmap)
	{
		bitmap_delete(bitmap);
		bitmap = NULL;
	}
	return bitmap;
}

struct bitmap_data *map_picture_bitmap(short frame)
{
	/* The half size on an original 480-line picture, whose texels the Xbox's
	   own pictures match. */
	short side = asset_quality_upres() ? MAP_PICTURE_SIDE : MAP_PICTURE_SIDE / 2;
	int i = frame - MAP_PICTURE_FRAMES, j, loaded = 0, oldest = -1;
	if (frame < MAP_PICTURE_FRAMES || i >= picture_count || pictures[i].missing) return NULL;
	if (pictures[i].bitmap && pictures[i].bitmap->width != side) forget(i);
	if (!pictures[i].bitmap)
	{
		for (j = 0; j < picture_count; j++)
		{
			if (!pictures[j].bitmap) continue;
			loaded++;
			if (oldest < 0 || pictures[j].used < pictures[oldest].used) oldest = j;
		}
		if (loaded >= LOADED_LIMIT) forget(oldest);
		pictures[i].bitmap = load(i, side);
		pictures[i].missing = !pictures[i].bitmap;
	}
	pictures[i].used = ++picture_clock;
	return pictures[i].bitmap;
}

/* Frames already given out stay good: the picture loads again when drawn. */
void map_pictures_release(void)
{
	int i;
	for (i = 0; i < picture_count; i++) forget(i);
}
