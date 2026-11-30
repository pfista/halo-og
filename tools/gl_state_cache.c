/* The OpenGL renderer keeps a shadow of the state it has set and skips calls
   that would not change it. This drives production d3d8_gl.c through
   sequences of draws against an OpenGL that only keeps state, and checks at
   every draw that OpenGL holds what that draw asked for.

   under_test.inc is production code, taken by name (test_gl_state_cache.py).
   Built twice: as the desktop renderer, and with HALO_ANDROID as the ES one. */
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int BOOL;
typedef unsigned int DWORD, UINT, D3DCOLOR;
typedef unsigned short WORD;
typedef unsigned int GLuint, GLenum, GLbitfield;
typedef int GLint, GLsizei;
typedef unsigned char GLboolean;
typedef float GLfloat;
typedef intptr_t GLintptr, GLsizeiptr;
#define TRUE 1
#define FALSE 0
#define WINAPI
#define CHECK(condition, ...) \
	do \
	{ \
		if (!(condition)) \
		{ \
			fprintf(stderr, "%s:%d: check failed: %s: ", __FILE__, __LINE__, #condition); \
			fprintf(stderr, __VA_ARGS__); \
			fputc('\n', stderr); \
			exit(1); \
		} \
	} while (0)

/* ---------- the Direct3D and OpenGL names production uses (values are the fixture's own) */

enum { D3DTSS_MAXSTAGES = 4, XGPU_VERTEX_ATTRIBUTE_COUNT = 16 };
enum
{
	D3DTSS_ADDRESSU, D3DTSS_ADDRESSV, D3DTSS_ADDRESSW, D3DTSS_MAGFILTER, D3DTSS_MINFILTER, D3DTSS_MIPFILTER,
	D3DTSS_MIPMAPLODBIAS, D3DTSS_MAXMIPLEVEL, D3DTSS_MAXANISOTROPY, D3DTSS_BORDERCOLOR, D3DTSS_MAX
};
enum { D3DTEXF_NONE, D3DTEXF_POINT, D3DTEXF_LINEAR, D3DTEXF_ANISOTROPIC };
enum { D3DTADDRESS_WRAP = 1, D3DTADDRESS_MIRROR, D3DTADDRESS_CLAMP, D3DTADDRESS_BORDER, D3DTADDRESS_CLAMPTOEDGE };
enum { D3DRS_PSTEXTUREMODES, D3DRS_MAX };
enum
{
	D3DVSDT_NONE, D3DVSDT_FLOAT1, D3DVSDT_FLOAT2, D3DVSDT_FLOAT3, D3DVSDT_FLOAT4, D3DVSDT_D3DCOLOR,
	D3DVSDT_SHORT1, D3DVSDT_SHORT2, D3DVSDT_SHORT3, D3DVSDT_SHORT4, D3DVSDT_NORMSHORT1, D3DVSDT_NORMSHORT2,
	D3DVSDT_NORMSHORT3, D3DVSDT_NORMSHORT4, D3DVSDT_NORMPACKED3, D3DVSDT_PBYTE1, D3DVSDT_PBYTE2, D3DVSDT_PBYTE3,
	D3DVSDT_PBYTE4, D3DVSDT_FLOAT2H
};
typedef enum
{
	D3DPT_POINTLIST = 1, D3DPT_LINELIST, D3DPT_LINELOOP, D3DPT_LINESTRIP, D3DPT_TRIANGLELIST, D3DPT_TRIANGLESTRIP,
	D3DPT_TRIANGLEFAN, D3DPT_QUADLIST, D3DPT_QUADSTRIP, D3DPT_POLYGON
} D3DPRIMITIVETYPE;
enum { _xgpu_sampler_none, _xgpu_sampler_2d, _xgpu_sampler_3d, _xgpu_sampler_cube };

enum
{
	GL_FALSE, GL_TRUE,
	GL_TEXTURE_2D = 0x100, GL_TEXTURE_CUBE_MAP, GL_TEXTURE_3D,
	GL_TEXTURE0 = 0x200,
	GL_FRAMEBUFFER = 0x300, GL_READ_FRAMEBUFFER, GL_DRAW_FRAMEBUFFER, GL_READ_FRAMEBUFFER_BINDING,
	GL_DRAW_FRAMEBUFFER_BINDING, GL_COLOR_ATTACHMENT0, GL_COLOR_BUFFER_BIT, GL_SCISSOR_TEST,
	GL_ARRAY_BUFFER = 0x400, GL_ELEMENT_ARRAY_BUFFER, GL_STREAM_DRAW,
	GL_FLOAT = 0x500, GL_UNSIGNED_INT, GL_UNSIGNED_BYTE, GL_SHORT, GL_UNSIGNED_SHORT, GL_RGBA, GL_RGBA8,
#ifndef HALO_ANDROID
	GL_BGRA,
#endif
	GL_NEAREST = 0x600, GL_LINEAR, GL_NEAREST_MIPMAP_NEAREST, GL_NEAREST_MIPMAP_LINEAR, GL_LINEAR_MIPMAP_NEAREST,
	GL_LINEAR_MIPMAP_LINEAR,
	GL_REPEAT = 0x700, GL_MIRRORED_REPEAT, GL_CLAMP_TO_EDGE, GL_CLAMP_TO_BORDER,
	GL_TEXTURE_MIN_FILTER = 0x800, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_TEXTURE_WRAP_R,
	GL_TEXTURE_LOD_BIAS, GL_TEXTURE_MIN_LOD, GL_TEXTURE_MAX_ANISOTROPY, GL_TEXTURE_BORDER_COLOR,
	GL_TEXTURE_BASE_LEVEL, GL_TEXTURE_MAX_LEVEL,
	GL_POINTS = 0x900, GL_LINES, GL_LINE_LOOP, GL_LINE_STRIP, GL_TRIANGLES, GL_TRIANGLE_STRIP, GL_TRIANGLE_FAN
};
#ifdef HALO_ANDROID
#define GL_BGRA GL_RGBA
#define GL_TEXTURE_MAX_ANISOTROPY_EXT GL_TEXTURE_MAX_ANISOTROPY
#endif

struct D3DResource { DWORD Common, Data, Lock, Format, Size; };
typedef struct D3DResource D3DBaseTexture, D3DSurface, D3DPalette;
#define PLATFORM_PHYSICAL_TO_VIRTUAL(address) ((void *)(uintptr_t)(address))

struct nv2a_pixel_shader_key
{
	unsigned char sampler_type[4], border_axes[4], border_filter[4], coverage_alpha;
};

#include "config.inc"

static DWORD D3D__RenderState[D3DRS_MAX];
static DWORD D3D__TextureState[D3DTSS_MAXSTAGES][D3DTSS_MAX];
#ifdef HALO_ANDROID
static struct { BOOL copy_image, border_clamp, anisotropy; } xgpu_capabilities;
#endif

static struct
{
	D3DBaseTexture *textures[D3DTSS_MAXSTAGES];
	D3DPalette *palettes[D3DTSS_MAXSTAGES];
	GLuint samplers[D3DTSS_MAXSTAGES];
} device;

static float dword_to_float(DWORD value)
{
	float result;

	memcpy(&result, &value, sizeof(result));
	return result;
}

static void color_to_vec4(D3DCOLOR color, float *out)
{
	out[0] = ((color >> 16) & 0xff) / 255.0f;
	out[1] = ((color >> 8) & 0xff) / 255.0f;
	out[2] = (color & 0xff) / 255.0f;
	out[3] = ((color >> 24) & 0xff) / 255.0f;
}

/* ---------- OpenGL, as state only */

enum { UNITS = 8, NAMES = 4096 };

static struct
{
	unsigned long active_texture, bind_texture, bind_textures, bind_sampler, sampler_parameter, generated_samplers;
} calls;

static struct
{
	GLuint active_unit;
	/* per unit: what is bound to GL_TEXTURE_2D, GL_TEXTURE_CUBE_MAP and GL_TEXTURE_3D */
	GLuint textures[UNITS][3];
	GLuint samplers[UNITS];
	/* the target a texture was made for */
	GLenum texture_target[NAMES];
	/* each sampler object's parameters, by GL_TEXTURE_MIN_FILTER and so on */
	struct sampler_object
	{
		BOOL made;
		GLint integers[GL_TEXTURE_WRAP_R - GL_TEXTURE_MIN_FILTER + 1];
		GLfloat floats[GL_TEXTURE_MAX_ANISOTROPY - GL_TEXTURE_LOD_BIAS + 1];
		GLfloat border[4];
	} sampler_objects[NAMES];
	GLuint next_name;
} gl = { .next_name = 1 };

static int target_index(GLenum target)
{
	CHECK(target == GL_TEXTURE_2D || target == GL_TEXTURE_CUBE_MAP || target == GL_TEXTURE_3D, "target %x", target);
	return (int)(target - GL_TEXTURE_2D);
}

static GLuint new_name(void)
{
	CHECK(gl.next_name < NAMES, "out of names");
	return gl.next_name++;
}

static void glEnable(GLenum capability) { (void)capability; }
static void glDisable(GLenum capability) { (void)capability; }
static void glUseProgram(GLuint program) { (void)program; }
static void glBindFramebuffer(GLenum target, GLuint framebuffer) { (void)target; (void)framebuffer; }
static void glBindBuffer(GLenum target, GLuint buffer) { (void)target; (void)buffer; }
static void glEnableVertexAttribArray(GLuint index) { (void)index; }
static void glDisableVertexAttribArray(GLuint index) { (void)index; }
static void glVertexAttribPointer(GLuint index, GLint size, GLenum type, GLboolean normalized, GLsizei stride,
	const void *offset)
{
	(void)index; (void)size; (void)type; (void)normalized; (void)stride; (void)offset;
}
static void glVertexAttribIPointer(GLuint index, GLint size, GLenum type, GLsizei stride, const void *offset)
{
	(void)index; (void)size; (void)type; (void)stride; (void)offset;
}
static void glVertexAttrib4fv(GLuint index, const GLfloat *value) { (void)index; (void)value; }
static void glVertexAttribI4ui(GLuint index, GLuint x, GLuint y, GLuint z, GLuint w)
{
	(void)index; (void)x; (void)y; (void)z; (void)w;
}

static void glActiveTexture(GLenum unit)
{
	CHECK(unit >= GL_TEXTURE0 && unit < GL_TEXTURE0 + UNITS, "unit %x", unit);
	gl.active_unit = unit - GL_TEXTURE0;
	calls.active_texture++;
}

static void glBindTexture(GLenum target, GLuint texture)
{
	CHECK(texture < NAMES, "texture %u", texture);
	if (texture)
	{
		/* (a texture keeps the target it is first bound to) */
		if (!gl.texture_target[texture])
			gl.texture_target[texture] = target;
		CHECK(gl.texture_target[texture] == target, "texture %u bound to a second target", texture);
	}
	gl.textures[gl.active_unit][target_index(target)] = texture;
	calls.bind_texture++;
}

static void glGenTextures(GLsizei count, GLuint *textures)
{
	while (count--)
		*textures++ = new_name();
}

static void glGenSamplers(GLsizei count, GLuint *samplers)
{
	while (count--)
	{
		*samplers = new_name();
		gl.sampler_objects[*samplers].made = TRUE;
		/* (an object's own defaults, which the renderer never relies on) */
		gl.sampler_objects[*samplers].floats[GL_TEXTURE_MAX_ANISOTROPY - GL_TEXTURE_LOD_BIAS] = 1.0f;
		samplers++;
		calls.generated_samplers++;
	}
}

static void glBindSampler(GLuint unit, GLuint sampler)
{
	CHECK(unit < UNITS && sampler < NAMES, "unit %u sampler %u", unit, sampler);
	CHECK(!sampler || gl.sampler_objects[sampler].made, "sampler %u was never made", sampler);
	gl.samplers[unit] = sampler;
	calls.bind_sampler++;
}

static struct sampler_object *sampler_object(GLuint sampler)
{
	CHECK(sampler && sampler < NAMES && gl.sampler_objects[sampler].made, "sampler %u was never made", sampler);
	return &gl.sampler_objects[sampler];
}

static void glSamplerParameteri(GLuint sampler, GLenum name, GLint value)
{
	CHECK(name >= GL_TEXTURE_MIN_FILTER && name <= GL_TEXTURE_WRAP_R, "integer parameter %x", name);
	sampler_object(sampler)->integers[name - GL_TEXTURE_MIN_FILTER] = value;
	calls.sampler_parameter++;
}

static void glSamplerParameterf(GLuint sampler, GLenum name, GLfloat value)
{
	CHECK(name >= GL_TEXTURE_LOD_BIAS && name <= GL_TEXTURE_MAX_ANISOTROPY, "float parameter %x", name);
	sampler_object(sampler)->floats[name - GL_TEXTURE_LOD_BIAS] = value;
	calls.sampler_parameter++;
}

static void glSamplerParameterfv(GLuint sampler, GLenum name, const GLfloat *value)
{
	CHECK(name == GL_TEXTURE_BORDER_COLOR, "vector parameter %x", name);
	memcpy(sampler_object(sampler)->border, value, sizeof(gl.sampler_objects[0].border));
	calls.sampler_parameter++;
}

static void glTexParameteri(GLenum target, GLenum name, GLint value) { (void)target; (void)name; (void)value; }
static void glTexImage2D(GLenum target, GLint level, GLint format, GLsizei width, GLsizei height, GLint border,
	GLenum source_format, GLenum type, const void *pixels)
{
	(void)target; (void)level; (void)format; (void)width; (void)height; (void)border; (void)source_format;
	(void)type; (void)pixels;
}
static void glGenerateMipmap(GLenum target) { (void)target; }
static void glCopyImageSubData(GLuint source, GLenum source_target, GLint source_level, GLint source_x, GLint source_y,
	GLint source_z, GLuint destination, GLenum destination_target, GLint destination_level, GLint x, GLint y, GLint z,
	GLsizei width, GLsizei height, GLsizei depth)
{
	(void)source; (void)source_target; (void)source_level; (void)source_x; (void)source_y; (void)source_z;
	(void)destination; (void)destination_target; (void)destination_level; (void)x; (void)y; (void)z;
	(void)width; (void)height; (void)depth;
}
#ifdef HALO_ANDROID
static void glGetIntegerv(GLenum name, GLint *value) { (void)name; *value = 0; }
static void glGenFramebuffers(GLsizei count, GLuint *framebuffers)
{
	while (count--)
		*framebuffers++ = new_name();
}
static void glFramebufferTexture2D(GLenum target, GLenum attachment, GLenum texture_target, GLuint texture, GLint level)
{
	(void)target; (void)attachment; (void)texture_target; (void)texture; (void)level;
}
static void glBlitFramebuffer(GLint x0, GLint y0, GLint x1, GLint y1, GLint destination_x0, GLint destination_y0,
	GLint destination_x1, GLint destination_y1, GLbitfield mask, GLenum filter)
{
	(void)x0; (void)y0; (void)x1; (void)y1; (void)destination_x0; (void)destination_y0; (void)destination_x1;
	(void)destination_y1; (void)mask; (void)filter;
}
static GLuint framebuffer_get(GLuint color, GLuint depth) { (void)depth; return color; }
#endif

/* ---------- the game's textures */

enum { TEXTURES = 12 };

/* a texture the game can put in a stage; its header's Data is its index here plus one */
static struct game_texture
{
	D3DBaseTexture header;
	GLenum target;
	unsigned long levels;
	BOOL hires;
	/* the OpenGL texture, made at its first use */
	GLuint name;
	/* its next use uploads it: binds it on the selected unit, as xbox_textures.c does */
	BOOL upload;
} game_textures[TEXTURES];

static void xgpu_gl_state_invalidate(void);

static struct xgpu_render_target *xgpu_render_target_find(unsigned long data) { (void)data; return NULL; }
static unsigned long xgpu_texture_level_offset(const struct xgpu_texture_description *description, unsigned long level)
{
	(void)description; (void)level;
	return 0;
}

static void xgpu_texture_describe(DWORD format, DWORD size, struct xgpu_texture_description *description)
{
	(void)format; (void)size;
	memset(description, 0, sizeof(*description));
}

static GLuint xgpu_texture_get(const DWORD *resource, const D3DCOLOR *palette, GLenum *target,
	struct xgpu_texture_description *description)
{
	struct game_texture *texture = &game_textures[((const D3DBaseTexture *)resource)->Data - 1];

	(void)palette;
	memset(description, 0, sizeof(*description));
	description->width = description->height = 64;
	description->levels = texture->levels;
	description->hires = texture->hires;
	*target = texture->target;
	if (!texture->name)
	{
		glGenTextures(1, &texture->name);
		texture->upload = TRUE;
	}
	if (texture->upload)
	{
		texture->upload = FALSE;
		glBindTexture(texture->target, texture->name);
		xgpu_gl_state_invalidate();
	}
	return texture->name;
}

#include "under_test.inc"

/* ---------- a repeatable sequence */

static uint32_t random_state = 0x2545f491u;

static unsigned long random_below(unsigned long limit)
{
	random_state ^= random_state << 13;
	random_state ^= random_state >> 17;
	random_state ^= random_state << 5;
	return random_state % limit;
}

static void textures_initialize(void)
{
	unsigned long index;

	for (index = 0; index < TEXTURES; index++)
	{
		game_textures[index].header.Data = index + 1;
		game_textures[index].target = index % 4 == 2 ? GL_TEXTURE_CUBE_MAP : index % 4 == 3 ? GL_TEXTURE_3D : GL_TEXTURE_2D;
		game_textures[index].levels = index % 3 ? 1 : 6;
		game_textures[index].hires = index == 5;
	}
	xgpu_gl_state_invalidate();
}

/* what stage holds for this draw: a texture, or none (NULL) */
static struct game_texture *wanted[D3DTSS_MAXSTAGES];

static void stage_set(int stage, struct game_texture *texture)
{
	wanted[stage] = texture;
	device.textures[stage] = texture ? &texture->header : NULL;
	D3D__RenderState[D3DRS_PSTEXTUREMODES] &= ~(0x1fu << (5 * stage));
	if (texture)
		D3D__RenderState[D3DRS_PSTEXTUREMODES] |= 1u << (5 * stage);
}

/* ---------- what Direct3D's sampler state means in OpenGL, stated apart from the renderer */

static GLint expected_wrap(DWORD address)
{
	switch (address)
	{
	case D3DTADDRESS_MIRROR: return GL_MIRRORED_REPEAT;
	case D3DTADDRESS_CLAMP: case D3DTADDRESS_CLAMPTOEDGE: return GL_CLAMP_TO_EDGE;
	case D3DTADDRESS_BORDER:
#ifdef HALO_ANDROID
		if (!xgpu_capabilities.border_clamp)
			return GL_CLAMP_TO_EDGE;
#endif
		return GL_CLAMP_TO_BORDER;
	default: return GL_REPEAT;
	}
}

/* the sampler bound to the stage's unit samples as the stage's state says */
static void sampler_check(const char *what, int stage, const struct game_texture *texture)
{
	static const GLint minification[2][3] =
	{
		{ GL_NEAREST, GL_NEAREST_MIPMAP_NEAREST, GL_NEAREST_MIPMAP_LINEAR },
		{ GL_LINEAR, GL_LINEAR_MIPMAP_NEAREST, GL_LINEAR_MIPMAP_LINEAR },
	};
	const DWORD *state = D3D__TextureState[stage];
	const struct sampler_object *sampler = sampler_object(gl.samplers[stage]);
	/* a high-res HUD texture is always filtered, from all of its levels, unbiased */
	DWORD minify = texture->hires ? D3DTEXF_LINEAR : state[D3DTSS_MINFILTER];
	DWORD mip = texture->hires ? D3DTEXF_LINEAR : texture->levels > 1 ? state[D3DTSS_MIPFILTER] : D3DTEXF_NONE;
	DWORD magnify = texture->hires ? D3DTEXF_LINEAR : state[D3DTSS_MAGFILTER];
	GLfloat anisotropy = minify == D3DTEXF_ANISOTROPIC && state[D3DTSS_MAXANISOTROPY] > 1 ?
		(GLfloat)state[D3DTSS_MAXANISOTROPY] : 1.0f;
	GLfloat border[4];
	BOOL has_anisotropy = TRUE, has_border = TRUE;

#ifdef HALO_ANDROID
	has_anisotropy = xgpu_capabilities.anisotropy;
	has_border = xgpu_capabilities.border_clamp;
#endif
	CHECK(sampler->integers[0] == minification[minify != D3DTEXF_POINT][mip == D3DTEXF_NONE ? 0 : mip == D3DTEXF_POINT ? 1 : 2],
		"%s: stage %d minification", what, stage);
	CHECK(sampler->integers[GL_TEXTURE_MAG_FILTER - GL_TEXTURE_MIN_FILTER] == (magnify == D3DTEXF_POINT ? GL_NEAREST : GL_LINEAR),
		"%s: stage %d magnification", what, stage);
	CHECK(sampler->integers[GL_TEXTURE_WRAP_S - GL_TEXTURE_MIN_FILTER] == expected_wrap(state[D3DTSS_ADDRESSU]) &&
		sampler->integers[GL_TEXTURE_WRAP_T - GL_TEXTURE_MIN_FILTER] == expected_wrap(state[D3DTSS_ADDRESSV]) &&
		sampler->integers[GL_TEXTURE_WRAP_R - GL_TEXTURE_MIN_FILTER] == expected_wrap(state[D3DTSS_ADDRESSW]),
		"%s: stage %d addressing", what, stage);
	CHECK(sampler->floats[GL_TEXTURE_MIN_LOD - GL_TEXTURE_LOD_BIAS] == (texture->hires ? 0.0f : (GLfloat)state[D3DTSS_MAXMIPLEVEL]),
		"%s: stage %d most detailed level", what, stage);
#ifndef HALO_ANDROID
	/* (ES has no sampler bias: the pixel shader applies it) */
	CHECK(sampler->floats[0] == (texture->hires ? 0.0f : dword_to_float(state[D3DTSS_MIPMAPLODBIAS])),
		"%s: stage %d level bias", what, stage);
#endif
	if (has_anisotropy)
		CHECK(sampler->floats[GL_TEXTURE_MAX_ANISOTROPY - GL_TEXTURE_LOD_BIAS] == anisotropy, "%s: stage %d anisotropy", what, stage);
	color_to_vec4(state[D3DTSS_BORDERCOLOR], border);
	if (has_border)
		CHECK(!memcmp(sampler->border, border, sizeof(border)), "%s: stage %d border colour", what, stage);
}

/* binds the draw's textures and checks every unit the draw's shader reads */
static void draw_textures(const char *what)
{
	struct nv2a_pixel_shader_key key;
	float texture_scale[4][4];
	DWORD texture_lod_bias[4];
	int stage;

	memset(&key, 0, sizeof(key));
	bind_textures(&key, texture_scale, texture_lod_bias);
	for (stage = 0; stage < D3DTSS_MAXSTAGES; stage++)
	{
		struct game_texture *texture = wanted[stage];

		if (!texture)
		{
			CHECK(key.sampler_type[stage] == _xgpu_sampler_none, "%s: stage %d has no texture", what, stage);
			CHECK(gl.textures[stage][0] == 0, "%s: unit %d still has texture %u", what, stage, gl.textures[stage][0]);
			continue;
		}
		CHECK(key.sampler_type[stage] == (texture->target == GL_TEXTURE_CUBE_MAP ? _xgpu_sampler_cube :
			texture->target == GL_TEXTURE_3D ? _xgpu_sampler_3d : _xgpu_sampler_2d), "%s: stage %d sampler type", what, stage);
		CHECK(gl.textures[stage][target_index(texture->target)] == texture->name,
			"%s: unit %d holds texture %u, the draw asked for %u", what, stage,
			gl.textures[stage][target_index(texture->target)], texture->name);
		sampler_check(what, stage, texture);
	}
}

/* A texture uploaded while a draw's textures are found is bound on the unit
   OpenGL has selected. That must not leave another stage of the same draw
   with it. */
static void case_textures(void)
{
	unsigned long draw;
	int stage;

	textures_initialize();
	glGenSamplers(D3DTSS_MAXSTAGES, device.samplers);
	/* a draw's stages are found in order, and one found later can be new or
	rewritten: its upload lands on whichever unit the draws before left selected */
	stage_set(0, &game_textures[0]);
	draw_textures("one stage");
	stage_set(1, &game_textures[1]);
	draw_textures("a second stage, uploaded");
	stage_set(2, &game_textures[4]);
	draw_textures("a third stage, uploaded");
	stage_set(1, &game_textures[8]);
	draw_textures("the second stage changed");
	game_textures[4].upload = TRUE;
	draw_textures("the third stage uploaded again");
	for (draw = 0; draw < 20000; draw++)
	{
		for (stage = 0; stage < D3DTSS_MAXSTAGES; stage++)
		{
			if (!random_below(3))
				stage_set(stage, random_below(4) ? &game_textures[random_below(TEXTURES)] : NULL);
		}
		if (!random_below(5))
			game_textures[random_below(TEXTURES)].upload = TRUE;
		if (!random_below(50))
			xgpu_gl_state_invalidate();
		draw_textures("sequence");
	}
}

enum { SAMPLER_PALETTE = 48 };
static DWORD sampler_palette[SAMPLER_PALETTE][D3DTSS_MAX];

/* any sampler state */
static void sampler_state_random(DWORD *state)
{
	static const DWORD filters[] = { D3DTEXF_POINT, D3DTEXF_LINEAR, D3DTEXF_ANISOTROPIC };
	static const DWORD mip_filters[] = { D3DTEXF_NONE, D3DTEXF_POINT, D3DTEXF_LINEAR };
	static const DWORD addresses[] =
		{ D3DTADDRESS_WRAP, D3DTADDRESS_MIRROR, D3DTADDRESS_CLAMP, D3DTADDRESS_BORDER, D3DTADDRESS_CLAMPTOEDGE };
	static const float biases[] = { 0.0f, -0.5f, 1.25f };
	float bias = biases[random_below(3)];

	state[D3DTSS_MINFILTER] = filters[random_below(3)];
	state[D3DTSS_MAGFILTER] = filters[random_below(2)];
	state[D3DTSS_MIPFILTER] = mip_filters[random_below(3)];
	state[D3DTSS_ADDRESSU] = addresses[random_below(5)];
	state[D3DTSS_ADDRESSV] = addresses[random_below(5)];
	state[D3DTSS_ADDRESSW] = addresses[random_below(5)];
	memcpy(&state[D3DTSS_MIPMAPLODBIAS], &bias, sizeof(bias));
	state[D3DTSS_MAXMIPLEVEL] = random_below(3);
	state[D3DTSS_MAXANISOTROPY] = 1 + random_below(4);
	state[D3DTSS_BORDERCOLOR] = random_below(4) ? 0xff000000u + random_below(100000) : 0;
}

/* a stage's sampler state: one of a fixed few dozen, or (palette 0) any */
static void sampler_state_set(int stage, unsigned long palette)
{
	if (palette)
		memcpy(D3D__TextureState[stage], sampler_palette[random_below(palette)], sizeof(sampler_palette[0]));
	else
		sampler_state_random(D3D__TextureState[stage]);
}

static void sampler_draws(unsigned long draws, unsigned long palette)
{
	unsigned long draw;
	int stage;

	for (draw = 0; draw < draws; draw++)
	{
		for (stage = 0; stage < D3DTSS_MAXSTAGES; stage++)
		{
			if (!random_below(2))
				sampler_state_set(stage, palette);
			if (!random_below(4))
				stage_set(stage, random_below(8) ? &game_textures[random_below(TEXTURES)] : NULL);
		}
		if (!random_below(40))
			xgpu_gl_state_invalidate();
		draw_textures("sampler sequence");
	}
}

/* Each stage's unit samples as the stage's state says, whatever states came
   before. A state seen before costs no parameter change: its sampler object
   is bound. */
static void case_samplers(BOOL optional_features)
{
	unsigned long parameters, generated, entry;
	int stage;

	textures_initialize();
#ifdef HALO_ANDROID
	/* (what the context has, found once: without them a border is an edge clamp) */
	xgpu_capabilities.anisotropy = xgpu_capabilities.border_clamp = optional_features;
#else
	(void)optional_features;
#endif
	glGenSamplers(D3DTSS_MAXSTAGES, device.samplers);
	for (entry = 0; entry < SAMPLER_PALETTE; entry++)
		sampler_state_random(sampler_palette[entry]);
	for (stage = 0; stage < D3DTSS_MAXSTAGES; stage++)
	{
		sampler_state_set(stage, 1);
		stage_set(stage, &game_textures[stage]);
	}
	/* the states a game uses: a few dozen, met over and over. Each makes at
	most a few sampler objects: a texture without levels below its first is
	not filtered between them, and a high-res HUD texture has its own filters. */
	sampler_draws(20000, SAMPLER_PALETTE);
	parameters = calls.sampler_parameter;
	generated = calls.generated_samplers;
	CHECK(generated >= SAMPLER_PALETTE && generated <= D3DTSS_MAXSTAGES + SAMPLER_PALETTE * 3,
		"%lu sampler objects for %d states", generated, SAMPLER_PALETTE);
	sampler_draws(20000, SAMPLER_PALETTE);
	CHECK(calls.sampler_parameter == parameters && calls.generated_samplers == generated,
		"states seen before changed %lu parameters and made %lu samplers",
		calls.sampler_parameter - parameters, calls.generated_samplers - generated);
	/* far more states than sampler objects are kept for: still right */
	sampler_draws(20000, 0);
	CHECK(calls.generated_samplers < 512, "%lu sampler objects", calls.generated_samplers);
	parameters = calls.sampler_parameter;
	sampler_draws(20000, SAMPLER_PALETTE);
	CHECK(calls.sampler_parameter == parameters, "states kept before the rest changed %lu parameters",
		calls.sampler_parameter - parameters);
}

int main(int argc, char **argv)
{
	CHECK(argc == 2, "usage: gl_state_cache <case>");
	if (!strcmp(argv[1], "textures"))
		case_textures();
	else if (!strcmp(argv[1], "samplers"))
		case_samplers(TRUE);
	else if (!strcmp(argv[1], "samplers-without-extensions"))
		case_samplers(FALSE);
	else
		CHECK(0, "unknown case %s", argv[1]);
	return 0;
}
