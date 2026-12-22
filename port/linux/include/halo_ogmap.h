/* An .ogmap is one map in one file: the Xbox v5 map byte for byte, then what
   the game and its players know about it, then a footer. The map comes first
   so everything that reads a map from its start still can.

   The schema can change under the same file name. A file tells the schema it
   was written in and the oldest one whose readers can play it. A reader takes
   every schema up to its own, skips the parts and part versions it does not
   know, and refuses a file that needs a later reader. */
#ifndef HALO_OG_OGMAP_H
#define HALO_OG_OGMAP_H

enum
{
	OGMAP_SCHEMA = 2, /* 1 was a Forge layout alone, see forge_layout.c */
	OGMAP_FOOTER = 48,
	OGMAP_INFO_LIMIT = 1 << 20,
	OGMAP_TEXT = 32,
	OGMAP_LAYOUT_LIMIT = 6,
};

struct ogmap_part
{
	unsigned long offset, size; /* in the file; no bytes for a missing part */
};

struct ogmap
{
	unsigned long map_size; /* none for a layout on its own */
	int newer; /* it needs a later version of the game; the rest is empty */
	char title[OGMAP_TEXT], pack[OGMAP_TEXT];
	int sections; /* structure BSPs, 0 if the file does not tell */
	struct ogmap_part picture;
	struct ogmap_part layouts[OGMAP_LAYOUT_LIMIT];
	int layout_count;
};

int ogmap_name(char const *path);
/* HANDLEs, as the map loader has them. Both leave the file at its start. */
int ogmap_read(void *file, struct ogmap *out);
/* The Xbox map's own bytes: a whole .map, or an .ogmap without the rest.
   0 when the file is damaged. */
unsigned long ogmap_map_size(void *file, char const *path);

#endif
