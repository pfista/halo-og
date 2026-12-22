/* The map list's pictures of community maps (docs/community-maps.md). */
#ifndef HALO_OG_MAP_PICTURES_H
#define HALO_OG_MAP_PICTURES_H

struct bitmap_data;

enum
{
	/* The Xbox's picture for a map it does not know, and the size its own
	   pictures are drawn at. */
	MAP_PICTURE_UNKNOWN = 13, MAP_PICTURE_WIDTH = 140, MAP_PICTURE_HEIGHT = 114,
	/* Frames from here are a picture's place in this file's list. */
	MAP_PICTURE_FRAMES = 0x4000,
	/* A picture is DXT1, stretched to fill a square, with its half size after it. */
	MAP_PICTURE_SIDE = 256,
	MAP_PICTURE_BYTES = MAP_PICTURE_SIDE * MAP_PICTURE_SIDE / 2 + MAP_PICTURE_SIDE * MAP_PICTURE_SIDE / 8
};

/* Made by tools/embed_assets.py from port/assets/maps, in order of name. */
struct map_picture_embedded { char const *map; unsigned int const *pixels; };
extern struct map_picture_embedded const map_pictures_embedded[];
extern unsigned int const map_pictures_embedded_count;

/* The widget frame for a map: its picture's, or the unknown map's. */
short map_picture_frame(char const *map);
/* The picture a frame stands for; NULL for the Xbox's own frames. */
struct bitmap_data *map_picture_bitmap(short frame);
void map_pictures_release(void);

#endif
