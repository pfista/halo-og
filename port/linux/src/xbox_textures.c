/*
XBOX_TEXTURES.C

Xbox texture decoding and the OpenGL texture cache.

An Xbox texture is a Direct3D header - Common, Data (physical address),
Lock, Format and Size - over texels in guest memory. Power-of-two textures
are swizzled (Morton order, one level after another); textures with a Size
field are linear, with a pitch, and are addressed with texel coordinates.
DXT textures are stored as plain 4x4 blocks. Everything except DXT is
converted to 32-bit BGRA on upload.

A cached texture stays valid until any page it was read from is written;
memory_watch.c detects that by write-protecting the pages.
*/

#include "xgpu.h"
#ifndef HALO_MACOS_NATIVE_METAL
void xgpu_gl_note_texture_upload(unsigned long source_bytes);
void hud_hires_gl_evict_textures(void);
unsigned long hud_hires_gl_eviction_serial(void);
#include "hud_hires.h"
#include "text_hires.h"
#include "port_config.h"
#include <SDL3/SDL.h>
#endif

#include <stdio.h>
#if defined(HALO_ANDROID) && !defined(HALO_MACOS_NATIVE_METAL)
#define GL_BGRA GL_RGBA
#endif
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <limits.h>

#ifndef GL_COMPRESSED_RGBA_S3TC_DXT1_EXT
#define GL_COMPRESSED_RGBA_S3TC_DXT1_EXT 0x83f1
#define GL_COMPRESSED_RGBA_S3TC_DXT3_EXT 0x83f2
#define GL_COMPRESSED_RGBA_S3TC_DXT5_EXT 0x83f3
#endif

/* ---------- formats */

enum texel_kind
{
	_texel_unknown,
	_texel_a8r8g8b8, _texel_x8r8g8b8, _texel_r5g6b5, _texel_a1r5g5b5, _texel_x1r5g5b5, _texel_a4r4g4b4,
	_texel_l8, _texel_al8, _texel_a8, _texel_a8l8, _texel_p8, _texel_g8b8, _texel_r8b8, _texel_r6g5b5,
	_texel_l16, _texel_v16u16, _texel_a8b8g8r8, _texel_b8g8r8a8, _texel_r8g8b8a8, _texel_r5g5b5a1,
	_texel_r4g4b4a4, _texel_yuy2, _texel_uyvy, _texel_d24s8, _texel_d16,
	_texel_dxt1, _texel_dxt3, _texel_dxt5,
};

struct format_information
{
	unsigned char kind;
	unsigned char bytes; /* per texel; per 4x4 block for DXT */
	unsigned char linear;
};

static struct format_information known_format_information(DWORD format)
{
	static const struct format_information table[0x42] =
	{
		[0x00] = { _texel_l8, 1, 0 },
		[0x01] = { _texel_al8, 1, 0 },
		[0x02] = { _texel_a1r5g5b5, 2, 0 },
		[0x03] = { _texel_x1r5g5b5, 2, 0 },
		[0x04] = { _texel_a4r4g4b4, 2, 0 },
		[0x05] = { _texel_r5g6b5, 2, 0 },
		[0x06] = { _texel_a8r8g8b8, 4, 0 },
		[0x07] = { _texel_x8r8g8b8, 4, 0 },
		[0x0b] = { _texel_p8, 1, 0 },
		[0x0c] = { _texel_dxt1, 8, 0 },
		[0x0e] = { _texel_dxt3, 16, 0 },
		[0x0f] = { _texel_dxt5, 16, 0 },
		[0x10] = { _texel_a1r5g5b5, 2, 1 },
		[0x11] = { _texel_r5g6b5, 2, 1 },
		[0x12] = { _texel_a8r8g8b8, 4, 1 },
		[0x13] = { _texel_l8, 1, 1 },
		[0x16] = { _texel_r8b8, 2, 1 },
		[0x17] = { _texel_g8b8, 2, 1 },
		[0x19] = { _texel_a8, 1, 0 },
		[0x1a] = { _texel_a8l8, 2, 0 },
		[0x1b] = { _texel_al8, 1, 1 },
		[0x1c] = { _texel_x1r5g5b5, 2, 1 },
		[0x1d] = { _texel_a4r4g4b4, 2, 1 },
		[0x1e] = { _texel_x8r8g8b8, 4, 1 },
		[0x1f] = { _texel_a8, 1, 1 },
		[0x20] = { _texel_a8l8, 2, 1 },
		[0x24] = { _texel_yuy2, 2, 1 },
		[0x25] = { _texel_uyvy, 2, 1 },
		[0x27] = { _texel_r6g5b5, 2, 0 },
		[0x28] = { _texel_g8b8, 2, 0 },
		[0x29] = { _texel_r8b8, 2, 0 },
		[0x2a] = { _texel_d24s8, 4, 0 },
		[0x2b] = { _texel_d24s8, 4, 0 },
		[0x2c] = { _texel_d16, 2, 0 },
		[0x2d] = { _texel_d16, 2, 0 },
		[0x2e] = { _texel_d24s8, 4, 1 },
		[0x2f] = { _texel_d24s8, 4, 1 },
		[0x30] = { _texel_d16, 2, 1 },
		[0x31] = { _texel_d16, 2, 1 },
		[0x32] = { _texel_l16, 2, 0 },
		[0x33] = { _texel_v16u16, 4, 0 },
		[0x35] = { _texel_l16, 2, 1 },
		[0x36] = { _texel_v16u16, 4, 1 },
		[0x37] = { _texel_r6g5b5, 2, 1 },
		[0x38] = { _texel_r5g5b5a1, 2, 0 },
		[0x39] = { _texel_r4g4b4a4, 2, 0 },
		[0x3a] = { _texel_a8b8g8r8, 4, 0 },
		[0x3b] = { _texel_b8g8r8a8, 4, 0 },
		[0x3c] = { _texel_r8g8b8a8, 4, 0 },
		[0x3d] = { _texel_r5g5b5a1, 2, 1 },
		[0x3e] = { _texel_r4g4b4a4, 2, 1 },
		[0x3f] = { _texel_a8b8g8r8, 4, 1 },
		[0x40] = { _texel_b8g8r8a8, 4, 1 },
		[0x41] = { _texel_r8g8b8a8, 4, 1 },
	};
	struct format_information unknown = { _texel_unknown, 0, 0 };

	if (format < sizeof(table) / sizeof(table[0]) && table[format].kind != _texel_unknown)
		return table[format];
	return unknown;
}

static struct format_information format_information(DWORD format)
{
	struct format_information information = known_format_information(format);
	struct format_information fallback = { _texel_a8r8g8b8, 4, 0 };

	/* Keep the legacy GL fallback; the CPU copy interface fails explicitly. */
	return information.kind == _texel_unknown ? fallback : information;
}

static BOOL kind_compressed(unsigned char kind)
{
	return kind == _texel_dxt1 || kind == _texel_dxt3 || kind == _texel_dxt5;
}

/* ---------- geometry of a texture in memory */

static unsigned long floor_log2(unsigned long value)
{
	unsigned long result = 0;

	while (value > 1)
	{
		value >>= 1;
		result++;
	}
	return result;
}

static unsigned long level_dimension(unsigned long base, unsigned long level)
{
	unsigned long value = base >> level;

	return value ? value : 1;
}

void xgpu_texture_describe(DWORD format_word, DWORD size_word, struct xgpu_texture_description *description)
{
	struct format_information information;

	memset(description, 0, sizeof(*description));
	description->format = (format_word & D3DFORMAT_FORMAT_MASK) >> D3DFORMAT_FORMAT_SHIFT;
	information = format_information(description->format);
	description->cube_map = (format_word & D3DFORMAT_CUBEMAP) != 0;
	description->compressed = kind_compressed(information.kind);
	if (size_word)
	{
		description->width = (size_word & D3DSIZE_WIDTH_MASK) + 1;
		description->height = ((size_word & D3DSIZE_HEIGHT_MASK) >> D3DSIZE_HEIGHT_SHIFT) + 1;
		description->depth = 1;
		description->levels = 1;
		description->pitch = (((size_word & D3DSIZE_PITCH_MASK) >> D3DSIZE_PITCH_SHIFT) + 1) * D3DTEXTURE_PITCH_ALIGNMENT;
		description->linear = TRUE;
	}
	else
	{
		description->width = 1UL << ((format_word & D3DFORMAT_USIZE_MASK) >> D3DFORMAT_USIZE_SHIFT);
		description->height = 1UL << ((format_word & D3DFORMAT_VSIZE_MASK) >> D3DFORMAT_VSIZE_SHIFT);
		description->depth = 1UL << ((format_word & D3DFORMAT_PSIZE_MASK) >> D3DFORMAT_PSIZE_SHIFT);
		description->levels = (format_word & D3DFORMAT_MIPMAP_MASK) >> D3DFORMAT_MIPMAP_SHIFT;
		if (!description->levels)
			description->levels = 1;
		description->linear = information.linear;
		description->pitch = description->width * information.bytes;
	}
	if ((format_word & D3DFORMAT_DIMENSION_MASK) >> D3DFORMAT_DIMENSION_SHIFT != 3)
		description->depth = 1;
}

static unsigned long level_bytes(const struct xgpu_texture_description *description, unsigned long level)
{
	struct format_information information = format_information(description->format);
	unsigned long width = level_dimension(description->width, level);
	unsigned long height = level_dimension(description->height, level);
	unsigned long depth = level_dimension(description->depth, level);

	if (description->compressed)
		return ((width + 3) / 4) * ((height + 3) / 4) * information.bytes * depth;
	if (description->linear)
		return description->pitch * height;
	return width * height * depth * information.bytes;
}

unsigned long xgpu_texture_level_offset(const struct xgpu_texture_description *description, unsigned long level)
{
	unsigned long offset = 0;
	unsigned long index;

	for (index = 0; index < level && index < description->levels; index++)
		offset += level_bytes(description, index);
	return offset;
}

unsigned long xgpu_texture_face_size(const struct xgpu_texture_description *description)
{
	unsigned long size = xgpu_texture_level_offset(description, description->levels);

	if (description->cube_map)
		size = (size + D3DTEXTURE_CUBEFACE_ALIGNMENT - 1) & ~(unsigned long)(D3DTEXTURE_CUBEFACE_ALIGNMENT - 1);
	return size;
}

unsigned long xgpu_texture_level_pitch(const struct xgpu_texture_description *description, unsigned long level)
{
	struct format_information information = format_information(description->format);

	if (description->linear)
		return description->pitch;
	if (description->compressed)
		return ((level_dimension(description->width, level) + 3) / 4) * information.bytes;
	return level_dimension(description->width, level) * information.bytes;
}

/* ---------- swizzling */

struct swizzle_masks
{
	unsigned long x, y, z;
};

static struct swizzle_masks swizzle_masks(unsigned long width, unsigned long height, unsigned long depth)
{
	struct swizzle_masks masks = { 0, 0, 0 };
	unsigned long bit = 1, mask_bit = 1;
	BOOL done;

	/* bits of x, y and z alternate until each dimension runs out */
	do
	{
		done = TRUE;
		if (bit < width)
		{
			masks.x |= mask_bit;
			mask_bit <<= 1;
			done = FALSE;
		}
		if (bit < height)
		{
			masks.y |= mask_bit;
			mask_bit <<= 1;
			done = FALSE;
		}
		if (bit < depth)
		{
			masks.z |= mask_bit;
			mask_bit <<= 1;
			done = FALSE;
		}
		bit <<= 1;
	} while (!done);
	return masks;
}

static unsigned long spread(unsigned long mask, unsigned long value)
{
	unsigned long result = 0, bit = 1;

	while (value && bit)
	{
		if (mask & bit)
		{
			if (value & 1)
				result |= bit;
			value >>= 1;
		}
		bit <<= 1;
	}
	return result;
}

/* ---------- texel conversion */

static unsigned long expand5(unsigned long v) { return (v << 3) | (v >> 2); }
static unsigned long expand6(unsigned long v) { return (v << 2) | (v >> 4); }
static unsigned long expand4(unsigned long v) { return v * 0x11; }

static unsigned long argb(unsigned long a, unsigned long r, unsigned long g, unsigned long b)
{
	return (a << 24) | (r << 16) | (g << 8) | b;
}

static unsigned char clamp_byte(long value)
{
	return (unsigned char)(value < 0 ? 0 : value > 255 ? 255 : value);
}

static unsigned long yuv_to_argb(long y, long u, long v)
{
	long c = y - 16, d = u - 128, e = v - 128;

	return argb(255, clamp_byte((298 * c + 409 * e + 128) >> 8),
		clamp_byte((298 * c - 100 * d - 208 * e + 128) >> 8),
		clamp_byte((298 * c + 516 * d + 128) >> 8));
}

static unsigned long read_u16_le(const unsigned char *source)
{
	return source[0] | ((unsigned long)source[1] << 8);
}

static unsigned long read_u32_le(const unsigned char *source)
{
	return read_u16_le(source) | ((unsigned long)source[2] << 16) | ((unsigned long)source[3] << 24);
}

static unsigned long convert_texel(unsigned char kind, const unsigned char *source, const D3DCOLOR *palette,
	unsigned long x, const unsigned char *row)
{
	switch (kind)
	{
	case _texel_a8r8g8b8: return read_u32_le(source);
	case _texel_x8r8g8b8: return read_u32_le(source) | 0xff000000UL;
	case _texel_r5g6b5:
	{
		unsigned long v16 = read_u16_le(source);

		return argb(255, expand5(v16 >> 11), expand6((v16 >> 5) & 0x3f), expand5(v16 & 0x1f));
	}
	case _texel_a1r5g5b5:
	{
		unsigned long v16 = read_u16_le(source);

		return argb((v16 & 0x8000) ? 255 : 0, expand5((v16 >> 10) & 0x1f), expand5((v16 >> 5) & 0x1f), expand5(v16 & 0x1f));
	}
	case _texel_x1r5g5b5:
	{
		unsigned long v16 = read_u16_le(source);

		return argb(255, expand5((v16 >> 10) & 0x1f), expand5((v16 >> 5) & 0x1f), expand5(v16 & 0x1f));
	}
	case _texel_a4r4g4b4:
	{
		unsigned long v16 = read_u16_le(source);

		return argb(expand4(v16 >> 12), expand4((v16 >> 8) & 0xf), expand4((v16 >> 4) & 0xf), expand4(v16 & 0xf));
	}
	case _texel_l8: return argb(255, source[0], source[0], source[0]);
	case _texel_al8: return argb(source[0], source[0], source[0], source[0]);
	case _texel_a8: return argb(source[0], 255, 255, 255);
	case _texel_a8l8: return argb(source[1], source[0], source[0], source[0]);
	case _texel_p8: return palette ? palette[source[0]] : argb(255, source[0], source[0], source[0]);
	/* V8U8 shares this format: U (the low byte) reads as red, V as green */
	case _texel_g8b8: return argb(255, source[0], source[1], 0);
	case _texel_r8b8: return argb(255, source[1], 0, source[0]);
	case _texel_r6g5b5:
	{
		unsigned long v16 = read_u16_le(source);

		return argb(255, expand6(v16 >> 10), expand5((v16 >> 5) & 0x1f), expand5(v16 & 0x1f));
	}
	case _texel_l16: return argb(255, source[1], source[1], source[1]);
	case _texel_v16u16: return argb(255, source[1], source[3], 0);
	case _texel_a8b8g8r8: return argb(source[3], source[0], source[1], source[2]);
	case _texel_b8g8r8a8: return argb(source[0], source[1], source[2], source[3]);
	case _texel_r8g8b8a8: return argb(source[0], source[3], source[2], source[1]);
	case _texel_r5g5b5a1:
	{
		unsigned long v16 = read_u16_le(source);

		return argb((v16 & 1) ? 255 : 0, expand5(v16 >> 11), expand5((v16 >> 6) & 0x1f), expand5((v16 >> 1) & 0x1f));
	}
	case _texel_r4g4b4a4:
	{
		unsigned long v16 = read_u16_le(source);

		return argb(expand4(v16 & 0xf), expand4(v16 >> 12), expand4((v16 >> 8) & 0xf), expand4((v16 >> 4) & 0xf));
	}
	case _texel_yuy2:
	{
		const unsigned char *pair = row + (x & ~1UL) * 2;

		return yuv_to_argb(pair[(x & 1) ? 2 : 0], pair[1], pair[3]);
	}
	case _texel_uyvy:
	{
		const unsigned char *pair = row + (x & ~1UL) * 2;

		return yuv_to_argb(pair[(x & 1) ? 3 : 1], pair[0], pair[2]);
	}
	case _texel_d24s8: return argb(255, source[3], source[3], source[3]);
	case _texel_d16: return argb(255, source[1], source[1], source[1]);
	default: return read_u32_le(source);
	}
}

/* one level (or 3D slice set) of an uncompressed texture into BGRA */
#ifndef HALO_MACOS_NATIVE_METAL
static void decode_level(const struct xgpu_texture_description *description, unsigned long level,
	const unsigned char *source, const D3DCOLOR *palette, unsigned long *destination)
{
	struct format_information information = format_information(description->format);
	unsigned long width = level_dimension(description->width, level);
	unsigned long height = level_dimension(description->height, level);
	unsigned long depth = level_dimension(description->depth, level);
	unsigned long x, y, z;

	if (description->linear)
	{
		for (y = 0; y < height; y++)
		{
			const unsigned char *row = source + y * description->pitch;

			for (x = 0; x < width; x++)
				destination[y * width + x] = convert_texel(information.kind, row + x * information.bytes, palette, x, row);
		}
		return;
	}
	{
		struct swizzle_masks masks = swizzle_masks(width, height, depth);
		unsigned long *x_offsets = malloc(width * sizeof(unsigned long));

		for (x = 0; x < width; x++)
			x_offsets[x] = spread(masks.x, x);
		for (z = 0; z < depth; z++)
		{
			unsigned long z_offset = spread(masks.z, z);

			for (y = 0; y < height; y++)
			{
				unsigned long y_offset = spread(masks.y, y) | z_offset;

				for (x = 0; x < width; x++)
				{
					const unsigned char *texel = source + (x_offsets[x] | y_offset) * information.bytes;

					destination[(z * height + y) * width + x] = convert_texel(information.kind, texel, palette, x, texel);
				}
			}
		}
		free(x_offsets);
	}
}
#endif

/* ---------- backend-neutral authored mip copies */

enum xgpu_texture_copy_status xgpu_texture_mip_layout(DWORD format_word, DWORD size_word,
	unsigned long face, unsigned long level, enum xgpu_texture_copy_order order,
	struct xgpu_texture_mip_layout *layout)
{
	struct xgpu_texture_description description;
	struct xgpu_texture_mip_layout result;
	struct format_information information;
	unsigned long dimension = (format_word & D3DFORMAT_DIMENSION_MASK) >> D3DFORMAT_DIMENSION_SHIFT;
	unsigned long format = (format_word & D3DFORMAT_FORMAT_MASK) >> D3DFORMAT_FORMAT_SHIFT;

	if (!layout)
		return _xgpu_texture_copy_invalid;
	memset(layout, 0, sizeof(*layout));
	if (order != _xgpu_texture_copy_rgba && order != _xgpu_texture_copy_bgra)
		return _xgpu_texture_copy_invalid;
	information = known_format_information(format);
	if (dimension != 2 || information.kind == _texel_unknown ||
		information.kind == _texel_d24s8 || information.kind == _texel_d16)
		return _xgpu_texture_copy_unsupported;
	if (kind_compressed(information.kind) && size_word)
		return _xgpu_texture_copy_unsupported;
	xgpu_texture_describe(format_word, size_word, &description);
	/* The native upload contract currently bounds each axis to 4096. This
	also bounds all pitch, face-chain and output-size arithmetic in ILP32. */
	if (description.width > 4096 || description.height > 4096)
		return _xgpu_texture_copy_unsupported;
	if (description.levels > 1 + floor_log2(description.width > description.height ?
		description.width : description.height) ||
		(description.cube_map && (description.width != description.height || description.linear)) ||
		(!description.compressed && description.pitch < description.width * information.bytes))
		return _xgpu_texture_copy_invalid;
	if (level >= description.levels || face >= (description.cube_map ? 6UL : 1UL))
		return _xgpu_texture_copy_invalid;
	memset(&result, 0, sizeof(result));
	result.texture_width = description.width;
	result.texture_height = description.height;
	result.levels = description.levels;
	result.faces = description.cube_map ? 6 : 1;
	result.face = face;
	result.level = level;
	result.width = level_dimension(description.width, level);
	result.height = level_dimension(description.height, level);
	result.source_face_pitch = xgpu_texture_face_size(&description);
	result.source_total_size = result.source_face_pitch * result.faces;
	result.source_offset = face * result.source_face_pitch + xgpu_texture_level_offset(&description, level);
	result.source_size = level_bytes(&description, level);
	result.source_row_pitch = xgpu_texture_level_pitch(&description, level);
	if ((information.kind == _texel_yuy2 || information.kind == _texel_uyvy) &&
		result.source_row_pitch < ((result.width + 1) & ~1UL) * 2)
		return _xgpu_texture_copy_invalid;
	if (description.compressed)
	{
		result.format = information.kind == _texel_dxt1 ? _xgpu_texture_copy_bc1 :
			information.kind == _texel_dxt3 ? _xgpu_texture_copy_bc2 : _xgpu_texture_copy_bc3;
		result.output_row_pitch = result.source_row_pitch;
		result.output_size = result.source_size;
	}
	else
	{
		result.format = order == _xgpu_texture_copy_rgba ? _xgpu_texture_copy_rgba8 : _xgpu_texture_copy_bgra8;
		result.output_row_pitch = result.width * 4;
		result.output_size = result.output_row_pitch * result.height;
	}
	*layout = result;
	return _xgpu_texture_copy_ok;
}

static BOOL copy_ranges_overlap(uintptr_t first, unsigned long first_bytes,
	uintptr_t second, unsigned long second_bytes)
{
	return first < second + second_bytes && second < first + first_bytes;
}

enum xgpu_texture_copy_status xgpu_texture_mip_copy(DWORD format_word, DWORD size_word,
	const void *source, unsigned long source_bytes, const D3DCOLOR *palette, unsigned long palette_entries,
	unsigned long face, unsigned long level, enum xgpu_texture_copy_order order,
	void *destination, unsigned long destination_bytes, struct xgpu_texture_mip_layout *layout)
{
	struct xgpu_texture_mip_layout result;
	struct format_information information;
	struct xgpu_texture_description description;
	enum xgpu_texture_copy_status status;
	uintptr_t source_address = (uintptr_t)source, destination_address = (uintptr_t)destination;
	unsigned char *output = destination;
	const unsigned char *input;
	unsigned long x, y;

	if (!layout)
		return _xgpu_texture_copy_invalid;
	memset(layout, 0, sizeof(*layout));
	status = xgpu_texture_mip_layout(format_word, size_word, face, level, order, &result);
	if (status != _xgpu_texture_copy_ok)
		return status;
	if (!source || !destination)
		return _xgpu_texture_copy_invalid;
	if (source_bytes < result.source_total_size || destination_bytes < result.output_size ||
		result.source_total_size > UINTPTR_MAX - source_address ||
		result.output_size > UINTPTR_MAX - destination_address)
		return _xgpu_texture_copy_bounds;
	if (copy_ranges_overlap(source_address, result.source_total_size, destination_address, result.output_size))
		return _xgpu_texture_copy_invalid;
	xgpu_texture_describe(format_word, size_word, &description);
	information = known_format_information(description.format);
	if (information.kind == _texel_p8)
	{
		uintptr_t palette_address = (uintptr_t)palette;
		unsigned long palette_bytes = 256 * sizeof(D3DCOLOR);

		if (!palette || palette_entries != 256 || palette_bytes > UINTPTR_MAX - palette_address ||
			copy_ranges_overlap(palette_address, palette_bytes, destination_address, result.output_size))
			return _xgpu_texture_copy_invalid;
	}
	input = (const unsigned char *)source + result.source_offset;
	if (description.compressed)
		memcpy(destination, input, result.output_size);
	else
	{
		struct swizzle_masks masks = swizzle_masks(result.width, result.height, 1);

		for (y = 0; y < result.height; y++)
		{
			const unsigned char *row = description.linear ? input + y * description.pitch : input;
			unsigned long y_offset = spread(masks.y, y), x_offset = 0;

			for (x = 0; x < result.width; x++)
			{
				const unsigned char *texel = description.linear ? row + x * information.bytes :
					input + (x_offset | y_offset) * information.bytes;
				unsigned char padded[4] = { 0, 0, 0, 0 };
				unsigned long value;

				/* The shared legacy converter reads a four-byte word. Padding
				keeps one/two-byte final texels inside their authored allocation. */
				memcpy(padded, texel, information.bytes);
				value = convert_texel(information.kind, padded, palette, x, row);
				output[0] = (unsigned char)(value >> (order == _xgpu_texture_copy_rgba ? 16 : 0));
				output[1] = (unsigned char)(value >> 8);
				output[2] = (unsigned char)(value >> (order == _xgpu_texture_copy_rgba ? 0 : 16));
				output[3] = (unsigned char)(value >> 24);
				output += 4;
				/* Increment a counter in the scattered x bits without allocating
				an offset table or changing the original Morton coordinate order. */
				x_offset = (x_offset - masks.x) & masks.x;
			}
		}
	}
	*layout = result;
	return _xgpu_texture_copy_ok;
}

enum xgpu_texture_copy_status xgpu_texture_volume_mip_layout(DWORD format_word, DWORD size_word,
	unsigned long face, unsigned long level, enum xgpu_texture_copy_order order,
	struct xgpu_texture_volume_mip_layout *layout)
{
	struct xgpu_texture_description description;
	struct xgpu_texture_volume_mip_layout result;
	struct format_information information;
	unsigned long maximum;
	uint64_t total = 0, offset = 0, size = 0;
	unsigned long dimension = (format_word & D3DFORMAT_DIMENSION_MASK) >> D3DFORMAT_DIMENSION_SHIFT;
	unsigned long format = (format_word & D3DFORMAT_FORMAT_MASK) >> D3DFORMAT_FORMAT_SHIFT;

	if (!layout) return _xgpu_texture_copy_invalid;
	memset(layout, 0, sizeof(*layout));
	if (order != _xgpu_texture_copy_rgba && order != _xgpu_texture_copy_bgra)
		return _xgpu_texture_copy_invalid;
	information = known_format_information(format);
	if (dimension != 3 || size_word || (format_word & D3DFORMAT_CUBEMAP) ||
		information.linear || kind_compressed(information.kind) || information.kind == _texel_unknown ||
		information.kind == _texel_d24s8 || information.kind == _texel_d16)
		return _xgpu_texture_copy_unsupported;
	xgpu_texture_describe(format_word, size_word, &description);
	if (description.width > 512 || description.height > 512 || description.depth > 512)
		return _xgpu_texture_copy_unsupported;
	maximum = description.width > description.height ? description.width : description.height;
	if (description.depth > maximum) maximum = description.depth;
	if (description.levels > 1 + floor_log2(maximum) || face || level >= description.levels)
		return _xgpu_texture_copy_invalid;
	/* Validate the entire allocation in wide arithmetic before narrowing for
	   the ILP32 guest. Independently authored levels are never regenerated. */
	for (unsigned long i = 0; i < description.levels; i++) {
		uint64_t bytes = (uint64_t)level_dimension(description.width, i) *
			level_dimension(description.height, i) * level_dimension(description.depth, i) * information.bytes;
		if (i == level) { offset = total; size = bytes; }
		total += bytes;
	}
	memset(&result, 0, sizeof(result));
	result.mip.texture_width = description.width;
	result.mip.texture_height = description.height;
	result.texture_depth = description.depth;
	result.mip.levels = description.levels;
	result.mip.faces = 1;
	result.mip.level = level;
	result.mip.width = level_dimension(description.width, level);
	result.mip.height = level_dimension(description.height, level);
	result.depth = level_dimension(description.depth, level);
	uint64_t output_size = (uint64_t)result.mip.width * result.mip.height * result.depth * 4;
	if (total > ULONG_MAX || size > ULONG_MAX || offset > ULONG_MAX || output_size > ULONG_MAX)
		return _xgpu_texture_copy_bounds;
	result.mip.source_face_pitch = result.mip.source_total_size = (unsigned long)total;
	result.mip.source_offset = (unsigned long)offset;
	result.mip.source_size = (unsigned long)size;
	result.mip.source_row_pitch = result.mip.width * information.bytes;
	result.source_image_pitch = result.mip.source_row_pitch * result.mip.height;
	result.mip.output_row_pitch = result.mip.width * 4;
	result.output_image_pitch = result.mip.output_row_pitch * result.mip.height;
	result.mip.output_size = (unsigned long)output_size;
	result.mip.format = order == _xgpu_texture_copy_rgba ? _xgpu_texture_copy_rgba8 : _xgpu_texture_copy_bgra8;
	*layout = result;
	return _xgpu_texture_copy_ok;
}

enum xgpu_texture_copy_status xgpu_texture_volume_mip_copy(DWORD format_word, DWORD size_word,
	const void *source, unsigned long source_bytes, const D3DCOLOR *palette, unsigned long palette_entries,
	unsigned long face, unsigned long level, enum xgpu_texture_copy_order order,
	void *destination, unsigned long destination_bytes, struct xgpu_texture_volume_mip_layout *layout)
{
	struct xgpu_texture_volume_mip_layout result;
	struct format_information information;
	struct xgpu_texture_description description;
	uintptr_t source_address = (uintptr_t)source, destination_address = (uintptr_t)destination;
	unsigned char *output = destination;
	const unsigned char *input;

	if (!layout) return _xgpu_texture_copy_invalid;
	memset(layout, 0, sizeof(*layout));
	enum xgpu_texture_copy_status status = xgpu_texture_volume_mip_layout(format_word, size_word,
		face, level, order, &result);
	if (status != _xgpu_texture_copy_ok) return status;
	if (!source || !destination) return _xgpu_texture_copy_invalid;
	if (source_bytes < result.mip.source_total_size || destination_bytes < result.mip.output_size ||
		result.mip.source_total_size > UINTPTR_MAX - source_address ||
		result.mip.output_size > UINTPTR_MAX - destination_address)
		return _xgpu_texture_copy_bounds;
	if (copy_ranges_overlap(source_address, result.mip.source_total_size, destination_address, result.mip.output_size))
		return _xgpu_texture_copy_invalid;
	xgpu_texture_describe(format_word, size_word, &description);
	information = known_format_information(description.format);
	if (information.kind == _texel_p8) {
		uintptr_t palette_address = (uintptr_t)palette;
		unsigned long palette_bytes = 256 * sizeof(D3DCOLOR);
		if (!palette || palette_entries != 256 || palette_bytes > UINTPTR_MAX - palette_address ||
			copy_ranges_overlap(palette_address, palette_bytes, destination_address, result.mip.output_size))
			return _xgpu_texture_copy_invalid;
	}
	input = (const unsigned char *)source + result.mip.source_offset;
	struct swizzle_masks masks = swizzle_masks(result.mip.width, result.mip.height, result.depth);
	for (unsigned long z = 0; z < result.depth; z++) {
		unsigned long z_offset = spread(masks.z, z);
		for (unsigned long y = 0; y < result.mip.height; y++) {
			unsigned long y_offset = spread(masks.y, y) | z_offset, x_offset = 0;
			for (unsigned long x = 0; x < result.mip.width; x++) {
				const unsigned char *texel = input + (x_offset | y_offset) * information.bytes;
				unsigned char padded[4] = {0, 0, 0, 0};
				memcpy(padded, texel, information.bytes);
				unsigned long value = convert_texel(information.kind, padded, palette, x, padded);
				output[0] = (unsigned char)(value >> (order == _xgpu_texture_copy_rgba ? 16 : 0));
				output[1] = (unsigned char)(value >> 8);
				output[2] = (unsigned char)(value >> (order == _xgpu_texture_copy_rgba ? 0 : 16));
				output[3] = (unsigned char)(value >> 24);
				output += 4;
				x_offset = (x_offset - masks.x) & masks.x;
			}
		}
	}
	*layout = result;
	return _xgpu_texture_copy_ok;
}

/* ---------- GL texture upload/cache */
unsigned char *xgpu_texture_level0_rgba(DWORD format_word, DWORD size_word, const void *source,
	unsigned long source_bytes, unsigned long *width, unsigned long *height)
{
	struct xgpu_texture_mip_layout layout;
	unsigned char *pixels;

	if (!width || !height ||
		xgpu_texture_mip_layout(format_word, size_word, 0, 0, _xgpu_texture_copy_rgba, &layout) != _xgpu_texture_copy_ok ||
		layout.format != _xgpu_texture_copy_rgba8 || layout.faces != 1)
		return NULL;
	pixels = malloc(layout.output_size);
	if (!pixels)
		return NULL;
	if (xgpu_texture_mip_copy(format_word, size_word, source, source_bytes, NULL, 0, 0, 0, _xgpu_texture_copy_rgba,
			pixels, layout.output_size, &layout) != _xgpu_texture_copy_ok ||
		layout.output_row_pitch != layout.width * 4)
	{
		free(pixels);
		return NULL;
	}
	*width = layout.width;
	*height = layout.height;
	return pixels;
}

#ifndef HALO_MACOS_NATIVE_METAL
#ifdef HALO_ANDROID
#include "xbox_dxt.h"
static void dxt_decode_level(unsigned char kind, const unsigned char *source, unsigned long width, unsigned long height,
	unsigned long depth, unsigned long *destination)
{
	enum dxt_format format = kind == _texel_dxt1 ? DXT1 : kind == _texel_dxt3 ? DXT3 : DXT5;
	unsigned long pitch = ((width + 3) / 4) * (format == DXT1 ? 8 : 16);
	for (unsigned long z = 0; z < depth; z++)
		dxt_decode_bgra_slice(format, source + z * pitch * ((height + 3) / 4), width, height, pitch,
			(uint32_t *)(destination + z * width * height), width);
}
#endif

static GLenum compressed_format(unsigned char kind)
{
	switch (kind)
	{
	case _texel_dxt1: return GL_COMPRESSED_RGBA_S3TC_DXT1_EXT;
	case _texel_dxt3: return GL_COMPRESSED_RGBA_S3TC_DXT3_EXT;
	default: return GL_COMPRESSED_RGBA_S3TC_DXT5_EXT;
	}
}

/* ---------- upload */

/* debug.texture_dump_directory writes level 0 of every upload as a TGA, read back from GL */
static void texture_dump(GLenum target, const struct xgpu_texture_description *description)
{
#ifdef HALO_ANDROID
	/* ES cannot read textures back */
	(void)target;
	(void)description;
}
#else
	static unsigned long dump_index = 0;
	const char *directory = *config_string("debug.texture_dump_directory") ?
		config_string("debug.texture_dump_directory") : NULL;
	unsigned long width = description->width, height = description->height;
	unsigned char header[18];
	unsigned char *pixels;
	char path[512];
	FILE *file;

	if (!directory || target != GL_TEXTURE_2D)
		return;
	pixels = malloc(width * height * 4);
	glGetTexImage(GL_TEXTURE_2D, 0, GL_BGRA, GL_UNSIGNED_BYTE, pixels);
	snprintf(path, sizeof(path), "%s/tex%05lu_fmt%02x_%lux%lu.tga", directory, dump_index++,
		(unsigned)description->format, width, height);
	file = fopen(path, "wb");
	if (file)
	{
		memset(header, 0, sizeof(header));
		header[2] = 2;
		header[12] = (unsigned char)width; header[13] = (unsigned char)(width >> 8);
		header[14] = (unsigned char)height; header[15] = (unsigned char)(height >> 8);
		header[16] = 32; header[17] = 0x28;
		fwrite(header, 1, sizeof(header), file);
		fwrite(pixels, 4, width * height, file);
		fclose(file);
	}
	free(pixels);
}
#endif

static void upload(GLuint texture, GLenum target, const struct xgpu_texture_description *description,
	const unsigned char *base, const D3DCOLOR *palette)
{
	struct format_information information = format_information(description->format);
	unsigned long face_count = description->cube_map ? 6 : 1;
	unsigned long face_size = xgpu_texture_face_size(description);
	unsigned long largest = description->width * description->height * description->depth;
	BOOL decode_compressed = FALSE;
	unsigned long *converted;
	unsigned long face, level;

#ifdef HALO_ANDROID
	decode_compressed = description->compressed && !xgpu_capabilities.s3tc;
#endif
	converted = description->compressed && !decode_compressed ? NULL : malloc(largest * sizeof(unsigned long));
	glBindTexture(target, texture);
	xgpu_gl_state_invalidate();
#ifdef HALO_ANDROID
	/* converted texels are BGRA in memory (32-bit ARGB words); ES takes
	RGBA */
	glTexParameteri(target, GL_TEXTURE_SWIZZLE_R, converted ? GL_BLUE : GL_RED);
	glTexParameteri(target, GL_TEXTURE_SWIZZLE_B, converted ? GL_RED : GL_BLUE);
#endif
	glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
	glTexParameteri(target, GL_TEXTURE_BASE_LEVEL, 0);
	glTexParameteri(target, GL_TEXTURE_MAX_LEVEL, (GLint)description->levels - 1);
	for (face = 0; face < face_count; face++)
	{
		GLenum image_target = description->cube_map ? GL_TEXTURE_CUBE_MAP_POSITIVE_X + face : target;

		for (level = 0; level < description->levels; level++)
		{
			const unsigned char *source = base + face * face_size + xgpu_texture_level_offset(description, level);
			GLsizei width = (GLsizei)level_dimension(description->width, level);
			GLsizei height = (GLsizei)level_dimension(description->height, level);
			GLsizei depth = (GLsizei)level_dimension(description->depth, level);

			if (description->compressed && !decode_compressed)
			{
				if (target == GL_TEXTURE_3D)
					glCompressedTexImage3D(image_target, (GLint)level, compressed_format(information.kind), width, height, depth, 0,
						(GLsizei)level_bytes(description, level), source);
				else
					glCompressedTexImage2D(image_target, (GLint)level, compressed_format(information.kind), width, height, 0,
						(GLsizei)level_bytes(description, level), source);
			}
			else
			{
#ifdef HALO_ANDROID
				if (decode_compressed)
					dxt_decode_level(information.kind, source, (unsigned long)width, (unsigned long)height,
						(unsigned long)depth, converted);
				else
#endif
				decode_level(description, level, source, palette, converted);
				if (target == GL_TEXTURE_3D)
					glTexImage3D(image_target, (GLint)level, GL_RGBA8, width, height, depth, 0, GL_BGRA, GL_UNSIGNED_BYTE, converted);
				else
					glTexImage2D(image_target, (GLint)level, GL_RGBA8, width, height, 0, GL_BGRA, GL_UNSIGNED_BYTE, converted);
			}
		}
	}
	free(converted);
	texture_dump(target, description);
}

/* ---------- cache */

struct texture_entry
{
	struct texture_entry *next;
	DWORD data, format_word, size_word;
	unsigned long palette_hash;
	GLuint texture;
	GLenum target;
	struct xgpu_texture_description description;
	unsigned long address, size;
	unsigned long generation;
	unsigned long last_used_frame;
	/* the high-res HUD texture drawn in its place (hud_hires.h), or -1 */
	long override;
};

#define TEXTURE_BUCKET_COUNT 4096
#define TEXTURE_SWEEP_SECONDS 10
#define TEXTURE_IDLE_SECONDS 30
#define TEXTURE_SWEEP_COUNT (TEXTURE_IDLE_SECONDS / TEXTURE_SWEEP_SECONDS)
#define MAXIMUM_PALETTE_VARIANTS 8

static struct texture_entry *texture_buckets[TEXTURE_BUCKET_COUNT];

/* Draws mostly bind the textures the draws before them bound. A lookup of a
texture that is not palettized is remembered with the memory watch serial it
started at: while no watched page has been written since, and no texture
has been dropped, the same lookup finds the same current texture. */
#define RECENT_TEXTURE_COUNT 64

static struct
{
	DWORD data, format_word, size_word;
	struct texture_entry *entry;
	unsigned long watch_serial;
	unsigned long drop_serial;
} recent_textures[RECENT_TEXTURE_COUNT];
static unsigned long texture_drop_serial = 1;
static unsigned long texture_frame = 0;
/* the frame of each of the last sweeps, a sweep apart, and when the next
is due */
static unsigned long texture_sweep_frames[TEXTURE_SWEEP_COUNT];
static unsigned long texture_sweep_count = 0;
static Uint64 texture_next_sweep = 0;

static unsigned long bucket_index(DWORD data, DWORD format_word, DWORD size_word)
{
	return ((data >> 7) ^ (format_word * 2654435761UL) ^ size_word) % TEXTURE_BUCKET_COUNT;
}

/* palettized textures are cached per palette contents: the game rewrites
palettes freely, and often cycles a texture through a few of them */
static unsigned long palette_hash(const D3DCOLOR *palette)
{
	unsigned long hash = 2166136261UL, index;

	if (!palette)
		return 0;
	for (index = 0; index < 256; index++)
		hash = (hash ^ palette[index]) * 16777619UL;
	return hash ? hash : 1;
}

/* an entry's GL texture and description: its high-res HUD texture's, if it has
one, with the bitmap's own size (which its coordinates are in) */
static GLuint texture_entry_result(struct texture_entry *entry, GLenum *target,
	struct xgpu_texture_description *description)
{
	*target = entry->target;
	*description = entry->description;
	if (entry->override >= 0)
	{
		GLuint texture = hud_hires_override_texture(entry->override, &description->levels);

		if (texture)
		{
			description->hires = TRUE;
			description->hires_coverage = hud_hires_override_coverage(entry->override);
			return texture;
		}
	}
	return entry->texture;
}

/* The core supplies RGBA8 and revisions without depending on GL. This adapter
 * uploads only rows changed since its own last bind, independently of Metal. */
static GLuint text_atlas_gl_texture;
static uint64_t text_atlas_uploaded_revision;

static void text_atlas_dispose(void)
{
	if (text_atlas_gl_texture)
	{
		glDeleteTextures(1, &text_atlas_gl_texture);
		xgpu_gl_state_invalidate();
	}
	text_atlas_gl_texture = 0;
	text_atlas_uploaded_revision = 0;
}

static GLuint text_atlas_texture(unsigned long data)
{
	static int logged;
	struct text_hires_atlas_pixels pixels;
	if (!text_hires_atlas_pixels_since(data, text_atlas_gl_texture ? text_atlas_uploaded_revision : 0, &pixels))
		return 0;
	if (!text_atlas_gl_texture)
	{
		glGenTextures(1, &text_atlas_gl_texture);
		if (!text_atlas_gl_texture)
			return 0;
		text_hires_set_atlas_dispose_proc(text_atlas_dispose);
		glBindTexture(GL_TEXTURE_2D, text_atlas_gl_texture);
		glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, 0);
		glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, 0);
		glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, (GLsizei)pixels.width, (GLsizei)pixels.height,
			0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
		pixels.dirty_top = 0;
		pixels.dirty_bottom = pixels.height;
	}
	if (pixels.dirty_top < pixels.dirty_bottom)
	{
		glBindTexture(GL_TEXTURE_2D, text_atlas_gl_texture);
		glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
		glTexSubImage2D(GL_TEXTURE_2D, 0, 0, (GLint)pixels.dirty_top,
			(GLsizei)pixels.width, (GLsizei)(pixels.dirty_bottom - pixels.dirty_top),
			GL_RGBA, GL_UNSIGNED_BYTE, pixels.rgba + (size_t)pixels.dirty_top * pixels.width * 4);
		xgpu_gl_state_invalidate();
		if (!logged)
		{
			platform_log("high-res text: GL atlas %lux%lu RGBA8", pixels.width, pixels.height);
			logged = 1;
		}
	}
	text_atlas_uploaded_revision = pixels.revision;
	return text_atlas_gl_texture;
}

GLuint xgpu_texture_get(const DWORD *resource, const D3DCOLOR *palette, GLenum *target,
	struct xgpu_texture_description *description)
{
	DWORD data = resource[1], format_word = resource[3], size_word = resource[4];
	struct texture_entry **bucket = &texture_buckets[bucket_index(data, format_word, size_word)];
	struct texture_entry *entry;
	unsigned long generation;
	BOOL palettized = ((format_word & D3DFORMAT_FORMAT_MASK) >> D3DFORMAT_FORMAT_SHIFT) == 0x0b;
	unsigned long hash = palettized ? palette_hash(palette) : 0;

	struct texture_entry *oldest_variant = NULL;
	unsigned long variant_count = 0;
	static int no_cache = -1;
	unsigned long recent = bucket_index(data, format_word, size_word) % RECENT_TEXTURE_COUNT;
	unsigned long watch_serial = memory_watch_serial();
	GLuint text_texture = text_atlas_texture(data);
	if (text_texture)
	{
		/* Retain the placeholder's logical size: glyph UVs are expressed in
		 * its texels. The actual texture is the larger single-mip atlas. */
		xgpu_texture_describe(format_word, size_word, description);
		*target = GL_TEXTURE_2D;
		description->levels = 1;
		description->hires = TRUE;
		description->hires_coverage = FALSE;
		return text_texture;
	}

	if (!palettized && recent_textures[recent].entry && recent_textures[recent].data == data &&
		recent_textures[recent].format_word == format_word && recent_textures[recent].size_word == size_word &&
		recent_textures[recent].watch_serial == watch_serial &&
		recent_textures[recent].drop_serial == texture_drop_serial)
	{
		entry = recent_textures[recent].entry;
		entry->last_used_frame = texture_frame;
		return texture_entry_result(entry, target, description);
	}

	for (entry = *bucket; entry; entry = entry->next)
	{
		if (entry->data == data && entry->format_word == format_word && entry->size_word == size_word)
		{
			if (entry->palette_hash == hash)
				break;
			variant_count++;
			if (!oldest_variant || entry->last_used_frame < oldest_variant->last_used_frame)
				oldest_variant = entry;
		}
	}
	if (!entry && variant_count >= MAXIMUM_PALETTE_VARIANTS)
	{
		/* a palette that keeps changing reuses the stalest copy */
		entry = oldest_variant;
		entry->palette_hash = hash;
		entry->generation = 0;
	}
	if (!entry)
	{
		entry = calloc(1, sizeof(*entry));
		entry->data = data;
		entry->format_word = format_word;
		entry->size_word = size_word;
		entry->palette_hash = hash;
		xgpu_texture_describe(format_word, size_word, &entry->description);
		entry->target = entry->description.cube_map ? GL_TEXTURE_CUBE_MAP :
			entry->description.depth > 1 ? GL_TEXTURE_3D : GL_TEXTURE_2D;
		entry->address = (unsigned long)PLATFORM_PHYSICAL_TO_VIRTUAL(data);
		entry->size = xgpu_texture_face_size(&entry->description) * (entry->description.cube_map ? 6 : 1);
		entry->generation = 0;
		entry->override = -1;
		glGenTextures(1, &entry->texture);
#ifndef HALO_ANDROID
		/* bound once, so that the name is a texture even if nothing is ever
		uploaded to it (memory outside the contiguous window): the desktop
		renderer binds a draw's textures with glBindTextures, which refuses a
		name that was never bound and leaves the unit's last texture there.
		Binding it to a unit by itself, as before, made it an empty texture. */
		glBindTexture(entry->target, entry->texture);
		xgpu_gl_state_invalidate();
#endif
		entry->next = *bucket;
		*bucket = entry;
	}

	if (no_cache < 0)
		no_cache = config_boolean("debug.texture_no_cache");
	generation = memory_watch_generation(entry->address, entry->size);
	if (!entry->generation || generation > entry->generation || no_cache)
	{
		/* protect first, so a write racing with the upload is noticed */
		memory_watch_protect(entry->address, entry->size);
		entry->generation = memory_watch_generation(entry->address, entry->size);
		if (!entry->generation)
			entry->generation = 1;
		/* (which bitmap is here may have changed with the pixels) */
		entry->override = -1;
		if (!palettized && !entry->description.cube_map && entry->description.depth == 1)
		{
			unsigned long levels;

			entry->override = hud_hires_override_find(entry->address, entry->description.width,
				entry->description.height, entry->description.levels > 1 ?
				xgpu_texture_level_offset(&entry->description, 1) : xgpu_texture_face_size(&entry->description));
			if (entry->override >= 0 && !hud_hires_override_texture(entry->override, &levels))
			{
				/* (one made with the bitmap's own art, the first time: hud_hires.h) */
				unsigned long original_width, original_height;
				unsigned char *original = hud_hires_override_needs_original(entry->override) &&
					platform_is_contiguous((void *)entry->address) &&
					platform_is_contiguous((void *)(entry->address + entry->size - 1)) ?
					xgpu_texture_level0_rgba(entry->format_word, entry->size_word, (const void *)entry->address,
						entry->size, &original_width, &original_height) : NULL;

				if (!original || !hud_hires_override_texture_over(entry->override, original, original_width,
					original_height, &levels))
					entry->override = -1;
				free(original);
			}
		}
		if (entry->override < 0 && platform_is_contiguous((void *)entry->address) &&
			platform_is_contiguous((void *)(entry->address + entry->size - 1)))
		{
			if (config_boolean("debug.texture_log"))
			{
				const unsigned char *bytes = (const unsigned char *)entry->address;
				unsigned long index, ones = 0, zeros = 0;

				for (index = 0; index < entry->size; index++)
				{
					ones += bytes[index] == 0xff;
					zeros += bytes[index] == 0;
				}
				platform_log("texture upload %08lx fmt %02lx %lux%lu size %lu gen %lu ff %lu%% 00 %lu%%",
					(unsigned long)data, (unsigned long)entry->description.format, entry->description.width,
					entry->description.height, entry->size, entry->generation,
					ones * 100 / entry->size, zeros * 100 / entry->size);
			}
			upload(entry->texture, entry->target, &entry->description, (const unsigned char *)entry->address, palette);
			xgpu_gl_note_texture_upload(entry->size);
		}
	}
	entry->last_used_frame = texture_frame;
	if (!palettized && !no_cache)
	{
		recent_textures[recent].data = data;
		recent_textures[recent].format_word = format_word;
		recent_textures[recent].size_word = size_word;
		recent_textures[recent].entry = entry;
		recent_textures[recent].watch_serial = watch_serial;
		recent_textures[recent].drop_serial = texture_drop_serial;
	}
	return texture_entry_result(entry, target, description);
}

void xgpu_texture_cache_begin_frame(void)
{
	static unsigned long asset_quality_seen;
	static unsigned long hud_eviction_seen;
	unsigned long asset_quality_changes = asset_quality_begin_frame();
	unsigned long hud_eviction_serial;
	unsigned long index, idle_since;
	Uint64 now;

	/* An accepted Asset Quality is drawn from the next frame: each bitmap
	that has a high-res texture is found again as if its pixels had been
	written (its own pixels may never have been uploaded: the texture stood
	for them). Switching Upres off or unloading a map also evicts stale GL
	override textures so VRAM is released and map-specific composites cannot
	leak across maps. Adapted from OpenCE b9e393c00. */
	if (asset_quality_changes != asset_quality_seen && !asset_quality_upres())
		hud_hires_gl_evict_textures();
	hud_eviction_serial = hud_hires_gl_eviction_serial();
	if (asset_quality_changes != asset_quality_seen || hud_eviction_serial != hud_eviction_seen)
	{
		asset_quality_seen = asset_quality_changes;
		hud_eviction_seen = hud_eviction_serial;
		for (index = 0; index < TEXTURE_BUCKET_COUNT; index++)
		{
			struct texture_entry *entry;

			for (entry = texture_buckets[index]; entry; entry = entry->next)
			{
				if (entry->override >= 0 ||
					hud_hires_bitmap_at(entry->address, entry->description.width, entry->description.height))
				{
					entry->generation = 0;
					entry->override = -1;
				}
			}
		}
		/* (a recent lookup does not look at the generation) */
		memset(recent_textures, 0, sizeof(recent_textures));
		xgpu_gl_state_invalidate();
	}
	texture_frame++;
	now = SDL_GetTicks();
	if (now < texture_next_sweep)
		return;
	texture_next_sweep = now + TEXTURE_SWEEP_SECONDS * 1000;
	/* drop the textures not used since the sweep half a minute ago (none
	before the first sweeps, which find frame 0). The time is counted in
	seconds, not frames: 1800 frames, half a minute at 60 frames a second, is
	five seconds at 360, and a texture out of sight that long was converted
	and uploaded again when it came back into view */
	idle_since = texture_sweep_frames[texture_sweep_count % TEXTURE_SWEEP_COUNT];
	texture_sweep_frames[texture_sweep_count % TEXTURE_SWEEP_COUNT] = texture_frame;
	texture_sweep_count++;
	for (index = 0; index < TEXTURE_BUCKET_COUNT; index++)
	{
		struct texture_entry **link = &texture_buckets[index];

		while (*link)
		{
			struct texture_entry *entry = *link;

			if (texture_frame - entry->last_used_frame > texture_frame - idle_since)
			{
				*link = entry->next;
				glDeleteTextures(1, &entry->texture);
				xgpu_gl_state_invalidate();
				texture_drop_serial++;
				free(entry);
			}
			else
			{
				link = &entry->next;
			}
		}
	}
}
#endif /* !HALO_MACOS_NATIVE_METAL */
