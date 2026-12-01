/*
HUD_HIRES.H

The high-res HUD: textures drawn from the hand-made SVG redraws of the Halo PC
HUD sheets (port/assets/hud, made by tools/hud_assets.py), each 8x the size
of the bitmap of the Xbox maps it stands for (4x for the largest) and in that
bitmap's layout. The controller buttons are drawn the same way
(port/assets/buttons, made by tools/button_assets.py).
tools/embed_assets.py makes them C data (hud_hires_embedded); hud_hires.c
decodes them, and the texture cache (xbox_textures.c) draws one in place of
its bitmap whenever that bitmap's pixels are uploaded: the game still sizes
and places the bitmap by its tag, so nothing else changes.

A texture may be drawn for only some of its bitmap (the buttons among the
message icons, whose sheet also holds pictures and words that have no
redraw). The rest of such a texture is the bitmap's own art, enlarged when
the texture is made: no art of the maps is in the game's files. A texture
with no drawing at all is its bitmap's art enlarged, for the sheets of
labels and warnings.
*/

#ifndef HUD_HIRES_H
#define HUD_HIRES_H

/* an embedded texture: an 8-bit RGBA PNG, and the bitmap it stands for (its
bitmap group tag's name, its index there, and the CRC-32 of its first mip
level's pixels as the English maps have them); coverage: a meter's, whose
green is how much of each texel its shapes cover (the meter shader reads
only its blue and alpha) */
struct hud_hires_embedded
{
	const char *tag;
	int bitmap;
	unsigned int width, height;
	unsigned int crc;
	int coverage;
	/* Faithful menu title replacement; uses the same Asset Quality choice. */
	int title;
	/* the parts of the bitmap the PNG is drawn for: cell_count times left,
	top, right and bottom, in the bitmap's texels; none: all of it. The
	rest of the texture is the bitmap's own art enlarged, as the game's
	linear filter would show it, or (smooth) by Catmull-Rom interpolation */
	const unsigned short *cells;
	unsigned int cell_count;
	int smooth;
	/* NULL: no drawing, the texture is the bitmap's own art enlarged */
	const unsigned int *png;
	unsigned int png_size;
};

/* how many textures hud_hires.c keeps: tools/embed_assets.py's table must
fit, which the file it writes checks when it is compiled */
#define HUD_HIRES_MAXIMUM_TEXTURES 256

extern const struct hud_hires_embedded hud_hires_embedded[];
extern const unsigned int hud_hires_embedded_count;
void hud_hires_map_loaded(const long *assets, long count);
void hud_hires_map_unloaded(void);

/* the texture standing for the bitmap whose pixels are uploaded from address
(guest virtual) with this size, its first mip level being level0_size bytes,
or -1: none, display.high_res_hud off, or pixels other than those the
texture was drawn for (another language's maps, which have their own text,
or modified ones) */
long hud_hires_override_find(unsigned long address, unsigned long width, unsigned long height,
	unsigned long level0_size);
/* whether the pixels at address are a bitmap's that has a texture, whatever
Asset Quality says and whether or not they are the ones it was drawn for:
the bitmaps a renderer must ask about again when Asset Quality changes */
int hud_hires_bitmap_at(unsigned long address, unsigned long width, unsigned long height);
/* Decode one embedded redraw for either renderer. Returns RGBA rows, top first,
 * owned by the caller (free after upload), or NULL on failure. Width and height
 * are the redraw's physical dimensions; original tag coordinates stay intact.
 * NULL too for a texture that needs its bitmap's art (below). */
unsigned char *hud_hires_override_pixels(long asset, unsigned long *width, unsigned long *height);
/* whether the texture is made with its bitmap's own art: one drawn for only
some of its bitmap, or with no drawing */
int hud_hires_override_needs_original(long asset);
/* such a texture's pixels: original is the bitmap's first mip level as RGBA
rows, top first (xgpu_texture_level0_rgba), enlarged to the texture's size,
with the PNG's cells laid over it. As hud_hires_override_pixels otherwise. */
unsigned char *hud_hires_override_pixels_over(long asset, const unsigned char *original,
	unsigned long original_width, unsigned long original_height, unsigned long *width, unsigned long *height);
/* its GL texture (decoded and uploaded, mipmapped, on first use; 0 if it
could not be, or if it needs its bitmap's art and has not been made from it
yet), and the number of its mip levels */
#if !defined(HALO_MACOS_NATIVE_METAL)
unsigned int hud_hires_override_texture(long asset, unsigned long *levels);
/* ... made from its bitmap's art, as hud_hires_override_pixels_over */
unsigned int hud_hires_override_texture_over(long asset, const unsigned char *original,
	unsigned long original_width, unsigned long original_height, unsigned long *levels);
#endif
/* whether its green is its coverage (d3d8_gl.c, nv2a_psh.c: coverage_alpha) */
int hud_hires_override_coverage(long asset);

#endif
