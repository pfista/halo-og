/*
HUD_HIRES.C

The high-res HUD's textures (hud_hires.h): which one stands for a bitmap being
uploaded, and each one's GL texture.

Which bitmap is at an address the game knows (from the loaded map's tags:
port/linux/game/hud_hires_tags.c). Each texture is decoded from its PNG when
first drawn and kept: about 90 of the HUD's and the buttons', some 245 MB
with their mip levels, though a game draws only some (the scopes' only when
zoomed), and the menus' titles.
Both renderers upload these pixels with linear filtering and mip levels,
as the redraws are larger than they appear.

The PNGs are the ones tools/hud_assets.py and tools/button_assets.py write,
so only what they write is read: 8-bit RGBA, not interlaced, its data
inflated with the game's zlib.

A texture drawn for only some of its bitmap, or with no drawing, is made
with the bitmap's own art (hud_hires_override_pixels_over): the art is
enlarged to the texture's size and the PNG's cells are laid over it.
*/

#include "hud_hires.h"
#include "platform.h"
#include "port_config.h"
#if !defined(HALO_MACOS_NATIVE_METAL)
#include "xgpu.h"
#endif

#include "memory/zlib/zlib.h"

#if !defined(HALO_ANDROID) && !defined(HALO_IOS) && !defined(HALO_WEB)
#define HUD_HIRES_DECODE_AHEAD
#include <pthread.h>
#endif
#include <stdlib.h>
#include <string.h>

/* the game's (port/linux/game/hud_hires_tags.c) */
long hud_hires_asset_at(unsigned long address, long width, long height);

#define MAXIMUM_TEXTURES HUD_HIRES_MAXIMUM_TEXTURES

enum { _decode_none, _decode_queued, _decode_decoding, _decode_done };

static struct
{
	int decode_state;
	unsigned char *pixels;
	unsigned int texture;
	unsigned long levels;
	int failed;
	int other_pixels_logged;
} textures[MAXIMUM_TEXTURES];

#ifdef HUD_HIRES_DECODE_AHEAD
/* (the thread, detached, is waited for by its decode_running) */
static pthread_mutex_t decode_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t decode_finished = PTHREAD_COND_INITIALIZER;
static int decode_running, decode_stopping;
#endif

long hud_hires_asset_count(void)
{
	return hud_hires_embedded_count < MAXIMUM_TEXTURES ? (long)hud_hires_embedded_count : MAXIMUM_TEXTURES;
}

char const *hud_hires_asset_tag(long asset)
{
	return hud_hires_embedded[asset].tag;
}

long hud_hires_asset_bitmap(long asset)
{
	return hud_hires_embedded[asset].bitmap;
}

/* whether the texture can stand for a bitmap of this size: a whole multiple
of it, the same both ways */
long hud_hires_asset_fits(long asset, long width, long height)
{
	const struct hud_hires_embedded *embedded = &hud_hires_embedded[asset];

	return width > 0 && height > 0 && embedded->width % width == 0 && embedded->height % height == 0 &&
		embedded->width / width == embedded->height / height && embedded->width / width > 1;
}

long hud_hires_override_find(unsigned long address, unsigned long width, unsigned long height,
	unsigned long level0_size)
{
	long asset;

	/* (asked again whenever the pixels are uploaded: a renderer forgets what
	it found when Asset Quality changes, asset_quality_begin_frame) */
	if (!asset_quality_upres())
		return -1;
	asset = hud_hires_asset_at(address, (long)width, (long)height);
	if (asset < 0 || asset >= hud_hires_asset_count())
		return -1;
	if (crc32(0L, (const Bytef *)address, (uInt)level0_size) != hud_hires_embedded[asset].crc)
	{
		if (!textures[asset].other_pixels_logged)
		{
			platform_log("high-res hud: %s bitmap %d is not the one its texture was drawn for here "
				"(another language's or a modified map): drawn as it is",
				hud_hires_embedded[asset].tag, hud_hires_embedded[asset].bitmap);
			textures[asset].other_pixels_logged = 1;
		}
		return -1;
	}
	return asset;
}

int hud_hires_bitmap_at(unsigned long address, unsigned long width, unsigned long height)
{
	long asset = hud_hires_asset_at(address, (long)width, (long)height);

	return asset >= 0 && asset < hud_hires_asset_count();
}

int hud_hires_override_coverage(long asset)
{
	return asset >= 0 && asset < hud_hires_asset_count() && hud_hires_embedded[asset].coverage;
}

int hud_hires_override_needs_original(long asset)
{
	return asset >= 0 && asset < hud_hires_asset_count() &&
		(hud_hires_embedded[asset].cell_count || !hud_hires_embedded[asset].png);
}

/* ---------- decoding */

static unsigned long big_endian_long(const unsigned char *bytes)
{
	return ((unsigned long)bytes[0] << 24) | ((unsigned long)bytes[1] << 16) |
		((unsigned long)bytes[2] << 8) | bytes[3];
}

static unsigned char paeth(unsigned char left, unsigned char up, unsigned char up_left)
{
	int estimate = (int)left + up - up_left;
	int to_left = abs(estimate - left), to_up = abs(estimate - up), to_up_left = abs(estimate - up_left);

	if (to_left <= to_up && to_left <= to_up_left)
		return left;
	return to_up <= to_up_left ? up : up_left;
}

/* the PNG's texels, RGBA in rows top first; NULL if it is not one that
tools/hud_assets.py writes */
static unsigned char *png_decode(const struct hud_hires_embedded *embedded)
{
	const unsigned char *data = (const unsigned char *)embedded->png;
	unsigned long size = embedded->png_size, position = 8;
	unsigned long width = embedded->width, height = embedded->height;
	unsigned long stride = width * 4, filtered_size = height * (stride + 1);
	unsigned char *compressed = NULL, *filtered = NULL, *pixels = NULL;
	unsigned long compressed_size = 0, row, column;
	uLongf inflated_size = filtered_size;
	int result;

	if (size < 33 || memcmp(data, "\x89PNG\r\n\x1a\n", 8) || memcmp(data + 12, "IHDR", 4) ||
		big_endian_long(data + 16) != width || big_endian_long(data + 20) != height ||
		data[24] != 8 || data[25] != 6 || data[28] != 0)
		return NULL;
	compressed = malloc(size);
	while (compressed && position + 12 <= size)
	{
		unsigned long length = big_endian_long(data + position);

		if (length > size - position - 12)
			break;
		if (!memcmp(data + position + 4, "IDAT", 4))
		{
			memcpy(compressed + compressed_size, data + position + 8, length);
			compressed_size += length;
		}
		else if (!memcmp(data + position + 4, "IEND", 4))
		{
			break;
		}
		position += 12 + length;
	}
	filtered = compressed ? malloc(filtered_size) : NULL;
	pixels = filtered ? malloc(stride * height) : NULL;
	if (!pixels)
		goto failed;
	result = uncompress(filtered, &inflated_size, compressed, compressed_size);
	/* (the game's zlib is 1.1, which can stop short of saying the stream has
	ended when the output is exactly full: all of it is enough) */
	if ((result != Z_OK && result != Z_BUF_ERROR) || inflated_size != filtered_size)
		goto failed;
	/* (each row by its filter, the first pixel's 4 bytes, which have none to
	their left, apart; the first row has none above: zeroes) */
	for (row = 0; row < height; row++)
	{
		const unsigned char *line = filtered + row * (stride + 1) + 1;
		unsigned char filter = line[-1];
		unsigned char *out = pixels + row * stride;
		const unsigned char *above = row ? out - stride : NULL;

		if (filter > 4)
			goto failed;
		if (!above && filter == 2)
			filter = 0; /* (up: zero) */
		else if (!above && filter == 4)
			filter = 1; /* (Paeth of left, zero and zero: left) */
		switch (filter)
		{
		case 0:
			memcpy(out, line, stride);
			break;
		case 1:
			memcpy(out, line, 4);
			for (column = 4; column < stride; column++)
				out[column] = (unsigned char)(line[column] + out[column - 4]);
			break;
		case 2:
			for (column = 0; column < stride; column++)
				out[column] = (unsigned char)(line[column] + above[column]);
			break;
		case 3:
			for (column = 0; column < 4; column++)
				out[column] = (unsigned char)(line[column] + (above ? above[column] : 0) / 2);
			for (column = 4; column < stride; column++)
				out[column] = (unsigned char)(line[column] +
					((unsigned)out[column - 4] + (above ? above[column] : 0)) / 2);
			break;
		default:
			/* (Paeth of zero, up and zero: up) */
			for (column = 0; column < 4; column++)
				out[column] = (unsigned char)(line[column] + above[column]);
			for (column = 4; column < stride; column++)
				out[column] = (unsigned char)(line[column] + paeth(out[column - 4], above[column], above[column - 4]));
			break;
		}
	}
	free(compressed);
	free(filtered);
	return pixels;

failed:
	free(compressed);
	free(filtered);
	free(pixels);
	return NULL;
}

static unsigned char *take_png_pixels(long asset)
{
#ifdef HUD_HIRES_DECODE_AHEAD
	unsigned char *pixels;
	pthread_mutex_lock(&decode_lock);
	while (textures[asset].decode_state == _decode_decoding)
		pthread_cond_wait(&decode_finished, &decode_lock);
	pixels = textures[asset].pixels;
	textures[asset].pixels = NULL;
	textures[asset].decode_state = _decode_none;
	pthread_mutex_unlock(&decode_lock);
	if (pixels)
		return pixels;
#endif
	return png_decode(&hud_hires_embedded[asset]);
}

unsigned char *hud_hires_override_pixels(long asset, unsigned long *width, unsigned long *height)
{
	const struct hud_hires_embedded *embedded;
	unsigned char *pixels;

	if (width) *width = 0;
	if (height) *height = 0;
	if (!width || !height || asset < 0 || asset >= hud_hires_asset_count() || textures[asset].failed ||
		hud_hires_override_needs_original(asset))
		return NULL;
	embedded = &hud_hires_embedded[asset];
	pixels = take_png_pixels(asset);
	if (!pixels)
	{
		platform_log("high-res hud: could not decode the texture for %s bitmap %d", embedded->tag, embedded->bitmap);
		textures[asset].failed = 1;
		return NULL;
	}
	*width = embedded->width;
	*height = embedded->height;
	return pixels;
}

/* ---------- the bitmap's own art, enlarged */

/* how much each of the four texels around a point counts: the point is t of
the way from the second to the third. Linear is what the game's own filter
shows of a bitmap drawn larger than it is; Catmull-Rom (adapted from OpenCE
f8b3eecb3) keeps edges straighter. Texel centres stay at (x + 0.5), so the
art stays where the bitmap's is. */
static void enlarge_weights(float t, int smooth, float *weights)
{
	if (smooth)
	{
		float square = t * t, cube = square * t;

		weights[0] = -0.5f * t + square - 0.5f * cube;
		weights[1] = 1.0f - 2.5f * square + 1.5f * cube;
		weights[2] = 0.5f * t + 2.0f * square - 1.5f * cube;
		weights[3] = -0.5f * square + 0.5f * cube;
	}
	else
	{
		weights[0] = 0.0f;
		weights[1] = 1.0f - t;
		weights[2] = t;
		weights[3] = 0.0f;
	}
}

/* each texel of a row or column of `size` enlarged `scale` times: the first
of its four source texels (clamped to the edge when read) and their weights */
static int enlarge_taps(unsigned long size, unsigned long scale, int smooth, long **first, float **weights)
{
	unsigned long index;

	*first = malloc(size * scale * sizeof(**first));
	*weights = malloc(size * scale * 4 * sizeof(**weights));
	if (!*first || !*weights)
		return 0;
	for (index = 0; index < size * scale; index++)
	{
		float position = ((float)index + 0.5f) / (float)scale - 0.5f;
		long whole = (long)position;

		if (position < (float)whole)
			whole--;
		(*first)[index] = whole - 1;
		enlarge_weights(position - (float)whole, smooth, *weights + index * 4);
	}
	return 1;
}

/* RGBA rows enlarged scale times each way (rows first, then columns); NULL
without memory */
static unsigned char *enlarge_pixels(const unsigned char *rgba, unsigned long width, unsigned long height,
	unsigned long scale, int smooth)
{
	unsigned long out_width = width * scale, out_height = height * scale, x, y, channel;
	long *first_x = NULL, *first_y = NULL;
	float *weights_x = NULL, *weights_y = NULL;
	float *rows = malloc(out_width * height * 4 * sizeof(*rows));
	unsigned char *out = malloc(out_width * out_height * 4);
	int tap;

	if (!rows || !out || !enlarge_taps(width, scale, smooth, &first_x, &weights_x) ||
		!enlarge_taps(height, scale, smooth, &first_y, &weights_y))
	{
		free(out);
		out = NULL;
		goto done;
	}
	for (y = 0; y < height; y++)
	{
		for (x = 0; x < out_width; x++)
		{
			float sum[4] = { 0.0f, 0.0f, 0.0f, 0.0f };

			for (tap = 0; tap < 4; tap++)
			{
				long column = first_x[x] + tap;
				const unsigned char *texel;

				if (column < 0) column = 0;
				if (column >= (long)width) column = (long)width - 1;
				texel = rgba + (y * width + (unsigned long)column) * 4;
				for (channel = 0; channel < 4; channel++)
					sum[channel] += (float)texel[channel] * weights_x[x * 4 + tap];
			}
			memcpy(rows + (y * out_width + x) * 4, sum, sizeof(sum));
		}
	}
	for (y = 0; y < out_height; y++)
	{
		for (x = 0; x < out_width; x++)
		{
			float sum[4] = { 0.0f, 0.0f, 0.0f, 0.0f };

			for (tap = 0; tap < 4; tap++)
			{
				long row = first_y[y] + tap;
				const float *texel;

				if (row < 0) row = 0;
				if (row >= (long)height) row = (long)height - 1;
				texel = rows + ((unsigned long)row * out_width + x) * 4;
				for (channel = 0; channel < 4; channel++)
					sum[channel] += texel[channel] * weights_y[y * 4 + tap];
			}
			for (channel = 0; channel < 4; channel++)
				out[(y * out_width + x) * 4 + channel] = (unsigned char)(sum[channel] < 0.0f ? 0.0f :
					sum[channel] > 255.0f ? 255.0f : sum[channel] + 0.5f);
		}
	}

done:
	free(rows);
	free(first_x);
	free(first_y);
	free(weights_x);
	free(weights_y);
	return out;
}

unsigned char *hud_hires_override_pixels_over(long asset, const unsigned char *original,
	unsigned long original_width, unsigned long original_height, unsigned long *width, unsigned long *height)
{
	const struct hud_hires_embedded *embedded;
	unsigned char *pixels, *redraw = NULL;
	unsigned long scale, cell, row;

	if (width) *width = 0;
	if (height) *height = 0;
	if (!width || !height || !original || !hud_hires_override_needs_original(asset) || textures[asset].failed)
		return NULL;
	embedded = &hud_hires_embedded[asset];
	/* (hud_hires_asset_fits, said again of the pixels given here) */
	if (!original_width || !original_height || embedded->width % original_width ||
		embedded->height % original_height || embedded->width / original_width < 2 ||
		embedded->width / original_width != embedded->height / original_height)
		return NULL;
	scale = embedded->width / original_width;
	if (embedded->png)
	{
		redraw = take_png_pixels(asset);
		if (!redraw)
		{
			platform_log("high-res hud: could not decode the texture for %s bitmap %d", embedded->tag,
				embedded->bitmap);
			textures[asset].failed = 1;
			return NULL;
		}
	}
	pixels = enlarge_pixels(original, original_width, original_height, scale, embedded->smooth);
	if (!pixels)
	{
		free(redraw);
		return NULL;
	}
	for (cell = 0; redraw && cell < embedded->cell_count; cell++)
	{
		const unsigned short *bounds = embedded->cells + cell * 4;
		unsigned long left = bounds[0], top = bounds[1], right = bounds[2], bottom = bounds[3];

		if (left >= right || top >= bottom || right > original_width || bottom > original_height)
			continue;
		for (row = top * scale; row < bottom * scale; row++)
			memcpy(pixels + (row * embedded->width + left * scale) * 4,
				redraw + (row * embedded->width + left * scale) * 4, (right - left) * scale * 4);
	}
	free(redraw);
	*width = embedded->width;
	*height = embedded->height;
	return pixels;
}

#if !defined(HALO_MACOS_NATIVE_METAL)
static unsigned long gl_eviction_serial;

static void hud_hires_gl_evict_all(void)
{
	long asset;
	int evicted = 0;

	for (asset = 0; asset < MAXIMUM_TEXTURES; asset++)
	{
		if (textures[asset].texture)
		{
			GLuint texture = textures[asset].texture;

			glDeleteTextures(1, &texture);
			textures[asset].texture = 0;
			textures[asset].levels = 0;
			evicted = 1;
		}
	}
	if (evicted)
	{
		gl_eviction_serial++;
		xgpu_gl_state_invalidate();
	}
}

unsigned long hud_hires_gl_eviction_serial(void)
{
	return gl_eviction_serial;
}

/* the asset's GL texture made of these pixels (freed here), and kept */
static unsigned int override_upload(long asset, unsigned char *pixels, unsigned long width, unsigned long height,
	unsigned long *levels)
{
	unsigned long largest;
	GLuint texture;

	if (!pixels)
		return 0;
	textures[asset].levels = 1;
	for (largest = width > height ? width : height; largest > 1; largest >>= 1)
		textures[asset].levels++;
	glGenTextures(1, &texture);
	glBindTexture(GL_TEXTURE_2D, texture);
	xgpu_gl_state_invalidate();
	glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, 0);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, (GLint)textures[asset].levels - 1);
	glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, (GLsizei)width, (GLsizei)height, 0,
		GL_RGBA, GL_UNSIGNED_BYTE, pixels);
	glGenerateMipmap(GL_TEXTURE_2D);
	xgpu_gl_state_invalidate();
	free(pixels);
	textures[asset].texture = texture;
	*levels = textures[asset].levels;
	platform_log("high-res hud: OpenGL asset %ld uploaded %lux%lu, %lu mip levels",
		asset, width, height, textures[asset].levels);
	return texture;
}

unsigned int hud_hires_override_texture(long asset, unsigned long *levels)
{
	unsigned long width, height;

	if (asset < 0 || asset >= hud_hires_asset_count() || textures[asset].failed)
		return 0;
	if (textures[asset].texture)
	{
		*levels = textures[asset].levels;
		return textures[asset].texture;
	}
	unsigned char *pixels = hud_hires_override_pixels(asset, &width, &height);
	return override_upload(asset, pixels, width, height, levels);
}

unsigned int hud_hires_override_texture_over(long asset, const unsigned char *original,
	unsigned long original_width, unsigned long original_height, unsigned long *levels)
{
	unsigned long width, height;

	if (asset < 0 || asset >= hud_hires_asset_count() || textures[asset].failed)
		return 0;
	if (textures[asset].texture)
	{
		*levels = textures[asset].levels;
		return textures[asset].texture;
	}
	unsigned char *pixels = hud_hires_override_pixels_over(asset, original, original_width,
		original_height, &width, &height);
	return override_upload(asset, pixels, width, height, levels);
}
#endif

/* ---------- decoding ahead */

#ifdef HUD_HIRES_DECODE_AHEAD
static void *decode_thread_main(void *unused)
{
	long asset, count = hud_hires_asset_count();

	(void)unused;
	for (asset = 0; asset < count; asset++)
	{
		const struct hud_hires_embedded *embedded = &hud_hires_embedded[asset];
		unsigned char *pixels;

		pthread_mutex_lock(&decode_lock);
		if (decode_stopping)
		{
			pthread_mutex_unlock(&decode_lock);
			break;
		}
		if (textures[asset].decode_state != _decode_queued)
		{
			pthread_mutex_unlock(&decode_lock);
			continue;
		}
		textures[asset].decode_state = _decode_decoding;
		pthread_mutex_unlock(&decode_lock);
		pixels = png_decode(embedded);
		pthread_mutex_lock(&decode_lock);
		textures[asset].pixels = pixels;
		textures[asset].decode_state = _decode_done;
		pthread_cond_broadcast(&decode_finished);
		pthread_mutex_unlock(&decode_lock);
	}
	pthread_mutex_lock(&decode_lock);
	decode_running = 0;
	pthread_cond_broadcast(&decode_finished);
	pthread_mutex_unlock(&decode_lock);
	return NULL;
}
#endif

void hud_hires_map_unloaded(void)
{
#ifdef HUD_HIRES_DECODE_AHEAD
	long asset;

	pthread_mutex_lock(&decode_lock);
	decode_stopping = 1;
	while (decode_running)
		pthread_cond_wait(&decode_finished, &decode_lock);
	pthread_mutex_unlock(&decode_lock);
	for (asset = 0; asset < MAXIMUM_TEXTURES; asset++)
	{
		free(textures[asset].pixels);
		textures[asset].pixels = NULL;
		textures[asset].decode_state = _decode_none;
	}
#endif
#if !defined(HALO_MACOS_NATIVE_METAL)
	hud_hires_gl_evict_all();
#endif
}

#if !defined(HALO_MACOS_NATIVE_METAL)
void hud_hires_gl_evict_textures(void)
{
	hud_hires_map_unloaded();
}
#endif

void hud_hires_map_loaded(const long *assets, long count)
{
#ifdef HUD_HIRES_DECODE_AHEAD
	long index, queued = 0;
	pthread_t thread;

	hud_hires_map_unloaded();
	/* (none for a test's run that draws nothing, or with the high-res HUD
	off: then each is decoded when first drawn, as titles are) */
	if (!asset_quality_upres() || config_boolean("debug.null_renderer"))
		return;
	for (index = 0; index < count; index++)
	{
		long asset = assets[index];

		if (asset >= 0 && asset < hud_hires_asset_count() && hud_hires_embedded[asset].png && !hud_hires_embedded[asset].title &&
			!textures[asset].texture && !textures[asset].failed)
		{
			textures[asset].decode_state = _decode_queued;
			queued++;
		}
	}
	if (!queued)
		return;
	decode_stopping = 0;
	decode_running = 1;
	if (pthread_create(&thread, NULL, decode_thread_main, NULL) == 0)
	{
		pthread_detach(thread);
	}
	else
	{
		decode_running = 0;
		for (index = 0; index < MAXIMUM_TEXTURES; index++)
			textures[index].decode_state = _decode_none;
	}
#else
	(void)assets;
	(void)count;
#endif
}
