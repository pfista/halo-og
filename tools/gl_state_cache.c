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
#define CONST const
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
	GL_DEPTH24_STENCIL8, GL_DEPTH_STENCIL, GL_UNSIGNED_INT_24_8,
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
static struct { BOOL copy_image, border_clamp, anisotropy, base_vertex; } xgpu_capabilities;
#endif

/* small, so that a sequence fills and orphans them many times */
enum { STREAM_BUFFER_SIZE = 8192, INDEX_BUFFER_SIZE = 1024 };

static struct
{
	D3DBaseTexture *textures[D3DTSS_MAXSTAGES];
	D3DPalette *palettes[D3DTSS_MAXSTAGES];
	GLuint samplers[D3DTSS_MAXSTAGES];
	struct vertex_shader_object *vertex_shader;
	struct { DWORD data; UINT stride; } streams[16];
	UINT base_vertex_index;
	float attributes[XGPU_VERTEX_ATTRIBUTE_COUNT][4];
	BOOL immediate_active;
	D3DPRIMITIVETYPE immediate_type;
	float *immediate_vertices;
	unsigned long immediate_count;
	GLuint stream_buffer, index_buffer;
	unsigned long stream_offset, index_offset;
	D3DSurface *render_target, *depth_stencil;
	unsigned long frame;
} device;

/* the screen, for the render targets that are its size (none here) */
enum { SCREEN_HEIGHT = 480, SECONDARY_TARGET_WIDTH = 320, SECONDARY_TARGET_HEIGHT = 240 };
static float screen_scale[2] = { 1.0f, 1.0f }, target_scale[2] = { 1.0f, 1.0f };
static long halo_screen_width(void) { return 640; }

static struct { unsigned long mirrored_bytes, streamed_bytes; } stats;

/* the Xbox's memory, which vertex streams are addresses in */
enum { PHYSICAL_MEMORY_SIZE = 1 << 16 };
static unsigned char physical_memory[PHYSICAL_MEMORY_SIZE];
#undef PLATFORM_PHYSICAL_TO_VIRTUAL
#define PLATFORM_PHYSICAL_TO_VIRTUAL(address) ((void *)(physical_memory + (address)))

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
	/* copies of a level into another texture, and mipmap generations */
	unsigned long level_copies, mipmaps;
	/* calls that describe a vertex layout, and calls that point one at buffers */
	unsigned long vertex_layout, vertex_buffer, vertex_arrays;
	unsigned long total;
} calls;

static struct
{
	GLuint active_unit;
	/* per unit: what is bound to GL_TEXTURE_2D, GL_TEXTURE_CUBE_MAP and GL_TEXTURE_3D */
	GLuint textures[UNITS][3];
	GLuint samplers[UNITS];
	/* the target a texture was made for */
	GLenum texture_target[NAMES];
	/* what each level of a texture holds: a number that every draw into it,
	copy and mipmap generation changes, standing for its pixels */
	unsigned long texture_contents[NAMES][16];
	GLint texture_base_level[NAMES];
	/* framebuffers: the texture level each one draws into or is read from */
	struct { GLuint texture; GLint level; } framebuffers[NAMES];
	GLuint read_framebuffer, draw_framebuffer;
	/* each sampler object's parameters, by GL_TEXTURE_MIN_FILTER and so on */
	struct sampler_object
	{
		BOOL made;
		GLint integers[GL_TEXTURE_WRAP_R - GL_TEXTURE_MIN_FILTER + 1];
		GLfloat floats[GL_TEXTURE_MAX_ANISOTROPY - GL_TEXTURE_LOD_BIAS + 1];
		GLfloat border[4];
	} sampler_objects[NAMES];
	/* buffer objects' storage */
	struct buffer_object
	{
		unsigned char *bytes;
		size_t size;
	} buffers[NAMES];
	GLuint array_buffer;
	/* vertex array objects: which attributes read arrays, how, and from where.
	Desktop GL gives each attribute a format and a binding, and each binding
	a buffer; glVertexAttribPointer gives an attribute a binding of its own. */
	struct vertex_array_object
	{
		BOOL made;
		unsigned long enabled;
		struct
		{
			GLint size;
			GLenum type;
			GLboolean normalized, integer;
			GLuint relative_offset, binding;
		} attributes[XGPU_VERTEX_ATTRIBUTE_COUNT];
		struct
		{
			GLuint buffer;
			size_t offset;
			GLsizei stride;
		} bindings[XGPU_VERTEX_ATTRIBUTE_COUNT];
		GLuint element_buffer;
	} vertex_arrays[NAMES];
	GLuint vertex_array;
	/* what an attribute reads when no array feeds it */
	struct
	{
		BOOL integer;
		GLfloat value[4];
	} generic[XGPU_VERTEX_ATTRIBUTE_COUNT];
	GLuint next_name;
} gl = { .next_name = 1 };

/* called by each draw the renderer makes, with the offset of its indices or -1 */
static void (*draw_check)(GLenum mode, GLsizei count, intptr_t index_offset);
/* what the latest indexed draw adds to each index */
static GLint draw_base_vertex;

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
static void glBindFramebuffer(GLenum target, GLuint framebuffer)
{
	CHECK(framebuffer < NAMES, "framebuffer %u", framebuffer);
	if (target != GL_DRAW_FRAMEBUFFER)
		gl.read_framebuffer = framebuffer;
	if (target != GL_READ_FRAMEBUFFER)
		gl.draw_framebuffer = framebuffer;
}

static struct vertex_array_object *bound_vertex_array(void)
{
	CHECK(gl.vertex_array && gl.vertex_arrays[gl.vertex_array].made, "no vertex array is bound");
	return &gl.vertex_arrays[gl.vertex_array];
}

static void glGenVertexArrays(GLsizei count, GLuint *arrays)
{
	while (count--)
	{
		unsigned long index;

		*arrays = new_name();
		gl.vertex_arrays[*arrays].made = TRUE;
		/* (each attribute starts on the binding of its own number) */
		for (index = 0; index < XGPU_VERTEX_ATTRIBUTE_COUNT; index++)
			gl.vertex_arrays[*arrays].attributes[index].binding = (GLuint)index;
		arrays++;
		calls.vertex_arrays++;
		calls.total++;
	}
}

static void glBindVertexArray(GLuint array)
{
	CHECK(array < NAMES && gl.vertex_arrays[array].made, "vertex array %u was never made", array);
	gl.vertex_array = array;
	calls.total++;
}

static void glGenBuffers(GLsizei count, GLuint *buffers)
{
	while (count--)
		*buffers++ = new_name();
}

static void glBindBuffer(GLenum target, GLuint buffer)
{
	CHECK(buffer < NAMES, "buffer %u", buffer);
	if (target == GL_ARRAY_BUFFER)
		gl.array_buffer = buffer;
	else if (target == GL_ELEMENT_ARRAY_BUFFER)
		/* (the index buffer's binding belongs to the vertex array) */
		bound_vertex_array()->element_buffer = buffer;
	else
		CHECK(0, "buffer target %x", target);
	calls.total++;
}

static struct buffer_object *bound_buffer(GLenum target)
{
	GLuint buffer = target == GL_ARRAY_BUFFER ? gl.array_buffer : bound_vertex_array()->element_buffer;

	CHECK(target == GL_ARRAY_BUFFER || target == GL_ELEMENT_ARRAY_BUFFER, "buffer target %x", target);
	CHECK(buffer, "no buffer is bound to %x", target);
	return &gl.buffers[buffer];
}

/* new storage: what was there is gone */
static void glBufferData(GLenum target, GLsizeiptr size, const void *data, GLenum usage)
{
	struct buffer_object *buffer = bound_buffer(target);

	(void)usage;
	CHECK(!data, "the renderer only allocates with glBufferData");
	free(buffer->bytes);
	buffer->bytes = calloc(1, (size_t)size);
	buffer->size = (size_t)size;
	calls.total++;
}

static void glBufferSubData(GLenum target, GLintptr offset, GLsizeiptr size, const void *data)
{
	struct buffer_object *buffer = bound_buffer(target);

	CHECK(offset >= 0 && size >= 0 && (size_t)offset + (size_t)size <= buffer->size, "a write past a buffer's end");
	memcpy(buffer->bytes + offset, data, (size_t)size);
	calls.total++;
}

#ifdef HALO_ANDROID
static void host_gl_buffer_write(unsigned int target, unsigned int offset, unsigned int size, const void *data)
{
	glBufferSubData(target, (GLintptr)offset, (GLsizeiptr)size, data);
}
#endif

static void glEnableVertexAttribArray(GLuint index)
{
	bound_vertex_array()->enabled |= 1UL << index;
	calls.vertex_layout++;
	calls.total++;
}

static void glDisableVertexAttribArray(GLuint index)
{
	bound_vertex_array()->enabled &= ~(1UL << index);
	calls.vertex_layout++;
	calls.total++;
}

static void vertex_attribute_format(GLuint index, GLint size, GLenum type, GLboolean normalized, GLboolean integer,
	GLuint relative_offset)
{
	struct vertex_array_object *array = bound_vertex_array();

	CHECK(index < XGPU_VERTEX_ATTRIBUTE_COUNT, "attribute %u", index);
	array->attributes[index].size = size;
	array->attributes[index].type = type;
	array->attributes[index].normalized = normalized;
	array->attributes[index].integer = integer;
	array->attributes[index].relative_offset = relative_offset;
	calls.vertex_layout++;
	calls.total++;
}

static void glVertexAttribFormat(GLuint index, GLint size, GLenum type, GLboolean normalized, GLuint relative_offset)
{
	vertex_attribute_format(index, size, type, normalized, GL_FALSE, relative_offset);
}

static void glVertexAttribIFormat(GLuint index, GLint size, GLenum type, GLuint relative_offset)
{
	vertex_attribute_format(index, size, type, GL_FALSE, GL_TRUE, relative_offset);
}

static void glVertexAttribBinding(GLuint index, GLuint binding)
{
	CHECK(index < XGPU_VERTEX_ATTRIBUTE_COUNT && binding < XGPU_VERTEX_ATTRIBUTE_COUNT, "attribute %u binding %u", index, binding);
	bound_vertex_array()->attributes[index].binding = binding;
	calls.vertex_layout++;
	calls.total++;
}

static void glBindVertexBuffer(GLuint binding, GLuint buffer, GLintptr offset, GLsizei stride)
{
	struct vertex_array_object *array = bound_vertex_array();

	CHECK(binding < XGPU_VERTEX_ATTRIBUTE_COUNT && buffer < NAMES && offset >= 0, "binding %u buffer %u", binding, buffer);
	array->bindings[binding].buffer = buffer;
	array->bindings[binding].offset = (size_t)offset;
	array->bindings[binding].stride = stride;
	calls.vertex_buffer++;
	calls.total++;
}

/* (an attribute pointed the older way reads the array buffer through a binding of its own) */
static void vertex_attribute_pointer(GLuint index, GLint size, GLenum type, GLboolean normalized, GLboolean integer,
	GLsizei stride, const void *offset)
{
	struct vertex_array_object *array = bound_vertex_array();

	vertex_attribute_format(index, size, type, normalized, integer, 0);
	array->attributes[index].binding = index;
	array->bindings[index].buffer = gl.array_buffer;
	array->bindings[index].offset = (size_t)offset;
	array->bindings[index].stride = stride;
}

static void glVertexAttribPointer(GLuint index, GLint size, GLenum type, GLboolean normalized, GLsizei stride,
	const void *offset)
{
	vertex_attribute_pointer(index, size, type, normalized, GL_FALSE, stride, offset);
}

static void glVertexAttribIPointer(GLuint index, GLint size, GLenum type, GLsizei stride, const void *offset)
{
	vertex_attribute_pointer(index, size, type, GL_FALSE, GL_TRUE, stride, offset);
}

static void glVertexAttrib4fv(GLuint index, const GLfloat *value)
{
	gl.generic[index].integer = FALSE;
	memcpy(gl.generic[index].value, value, sizeof(gl.generic[index].value));
	calls.total++;
}

static void glVertexAttribI4ui(GLuint index, GLuint x, GLuint y, GLuint z, GLuint w)
{
	CHECK(!x && !y && !z && !w, "the renderer only sets the integer zero");
	gl.generic[index].integer = TRUE;
	calls.total++;
}

static void glDrawArrays(GLenum mode, GLint first, GLsizei count)
{
	CHECK(first == 0, "the renderer draws arrays from their start");
	if (draw_check)
		draw_check(mode, count, -1);
}

static void glDrawElements(GLenum mode, GLsizei count, GLenum type, const void *offset)
{
	CHECK(type == GL_UNSIGNED_SHORT, "index type %x", type);
	draw_base_vertex = 0;
	if (draw_check)
		draw_check(mode, count, (intptr_t)offset);
}

static void draw_elements_base_vertex(GLenum mode, GLsizei count, GLenum type, const void *offset, GLint base_vertex)
{
	CHECK(type == GL_UNSIGNED_SHORT, "index type %x", type);
	draw_base_vertex = base_vertex;
	if (draw_check)
		draw_check(mode, count, (intptr_t)offset);
}

#ifdef HALO_ANDROID
/* OpenGL ES 3.2's entry point and the two extensions' that stand in for it:
the renderer calls through one pointer (gl.h), here as there */
static const char *draw_entry_point;
static void core_draw_elements_base_vertex(GLenum mode, GLsizei count, GLenum type, const void *offset, GLint base_vertex)
{
	draw_entry_point = "core";
	draw_elements_base_vertex(mode, count, type, offset, base_vertex);
}
static void ext_draw_elements_base_vertex(GLenum mode, GLsizei count, GLenum type, const void *offset, GLint base_vertex)
{
	draw_entry_point = "EXT";
	draw_elements_base_vertex(mode, count, type, offset, base_vertex);
}
static void oes_draw_elements_base_vertex(GLenum mode, GLsizei count, GLenum type, const void *offset, GLint base_vertex)
{
	draw_entry_point = "OES";
	draw_elements_base_vertex(mode, count, type, offset, base_vertex);
}
typedef void (*draw_elements_base_vertex_function)(GLenum, GLsizei, GLenum, const void *, GLint);
static draw_elements_base_vertex_function halo_glDrawElementsBaseVertex, halo_glDrawElementsBaseVertexEXT,
	halo_glDrawElementsBaseVertexOES;
#define glDrawElementsBaseVertex halo_glDrawElementsBaseVertex
/* the extensions the context lists, separated by spaces */
static const char *context_extensions = "";
static int host_gl_has_extension(const char *name)
{
	const char *found = strstr(context_extensions, name);

	return found && (found[strlen(name)] == ' ' || !found[strlen(name)]);
}
#else
#define glDrawElementsBaseVertex draw_elements_base_vertex
#endif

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

/* the units from first on, each given its texture on the target the texture
was made for; no texture unbinds every target of the unit */
static struct { GLuint first; GLsizei count; } last_bind_textures;

static void glBindTextures(GLuint first, GLsizei count, const GLuint *textures)
{
	GLsizei index;

	CHECK(textures && count > 0 && first + (GLuint)count <= UNITS, "units %u to %u", first, first + (GLuint)count);
	for (index = 0; index < count; index++)
	{
		GLuint texture = textures[index];

		CHECK(texture < NAMES, "texture %u", texture);
		if (!texture)
		{
			memset(gl.textures[first + (GLuint)index], 0, sizeof(gl.textures[0]));
			continue;
		}
		/* (a name that was never bound to a target is not yet a texture: GL_INVALID_OPERATION) */
		CHECK(gl.texture_target[texture], "texture %u was never bound to a target", texture);
		gl.textures[first + (GLuint)index][target_index(gl.texture_target[texture])] = texture;
	}
	last_bind_textures.first = first;
	last_bind_textures.count = count;
	calls.bind_textures++;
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

/* what one level's contents become when a smaller level is made from them */
static unsigned long contents_reduced(unsigned long contents, unsigned long levels_down)
{
	return contents * 31 + levels_down;
}

static void glTexParameteri(GLenum target, GLenum name, GLint value)
{
	if (name == GL_TEXTURE_BASE_LEVEL)
		gl.texture_base_level[gl.textures[gl.active_unit][target_index(target)]] = value;
}

static void glTexImage2D(GLenum target, GLint level, GLint format, GLsizei width, GLsizei height, GLint border,
	GLenum source_format, GLenum type, const void *pixels)
{
	(void)format; (void)width; (void)height; (void)border; (void)source_format; (void)type; (void)pixels;
	CHECK(level >= 0 && level < 16, "level %d", level);
	/* (new storage, holding nothing) */
	gl.texture_contents[gl.textures[gl.active_unit][target_index(target)]][level] = 0;
}

/* every level below the base level, from the base level */
static void glGenerateMipmap(GLenum target)
{
	GLuint texture = gl.textures[gl.active_unit][target_index(target)];
	GLint level, base = gl.texture_base_level[texture];

	CHECK(texture, "no texture to make mipmaps of");
	for (level = base + 1; level < 16; level++)
		gl.texture_contents[texture][level] = contents_reduced(gl.texture_contents[texture][base], (unsigned long)(level - base));
	calls.mipmaps++;
}

static void glCopyImageSubData(GLuint source, GLenum source_target, GLint source_level, GLint source_x, GLint source_y,
	GLint source_z, GLuint destination, GLenum destination_target, GLint destination_level, GLint x, GLint y, GLint z,
	GLsizei width, GLsizei height, GLsizei depth)
{
	(void)source_target; (void)source_x; (void)source_y; (void)source_z; (void)destination_target; (void)x; (void)y;
	(void)z; (void)width; (void)height; (void)depth;
	CHECK(source && source < NAMES && destination && destination < NAMES && source_level >= 0 && source_level < 16 &&
		destination_level >= 0 && destination_level < 16, "a copy between textures %u and %u", source, destination);
	gl.texture_contents[destination][destination_level] = gl.texture_contents[source][source_level];
	calls.level_copies++;
}

/* (a framebuffer for a color texture is known by the texture's name here) */
static GLuint framebuffer_get(GLuint color, GLuint depth)
{
	(void)depth;
	if (color)
	{
		gl.framebuffers[color].texture = color;
		gl.framebuffers[color].level = 0;
	}
	return color;
}

#ifdef HALO_ANDROID
static void glGetIntegerv(GLenum name, GLint *value)
{
	*value = name == GL_READ_FRAMEBUFFER_BINDING ? (GLint)gl.read_framebuffer :
		name == GL_DRAW_FRAMEBUFFER_BINDING ? (GLint)gl.draw_framebuffer : 0;
}

static void glGenFramebuffers(GLsizei count, GLuint *framebuffers)
{
	while (count--)
		*framebuffers++ = new_name();
}

static void glFramebufferTexture2D(GLenum target, GLenum attachment, GLenum texture_target, GLuint texture, GLint level)
{
	GLuint framebuffer = target == GL_READ_FRAMEBUFFER ? gl.read_framebuffer : gl.draw_framebuffer;

	(void)attachment; (void)texture_target;
	gl.framebuffers[framebuffer].texture = texture;
	gl.framebuffers[framebuffer].level = level;
}

static void glBlitFramebuffer(GLint x0, GLint y0, GLint x1, GLint y1, GLint destination_x0, GLint destination_y0,
	GLint destination_x1, GLint destination_y1, GLbitfield mask, GLenum filter)
{
	(void)x0; (void)y0; (void)x1; (void)y1; (void)destination_x0; (void)destination_y0; (void)destination_x1;
	(void)destination_y1; (void)mask; (void)filter;
	CHECK(gl.framebuffers[gl.read_framebuffer].texture && gl.framebuffers[gl.draw_framebuffer].texture, "a blit without textures");
	gl.texture_contents[gl.framebuffers[gl.draw_framebuffer].texture][gl.framebuffers[gl.draw_framebuffer].level] =
		gl.texture_contents[gl.framebuffers[gl.read_framebuffer].texture][gl.framebuffers[gl.read_framebuffer].level];
	calls.level_copies++;
}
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
	/* its memory is outside what the texture cache reads: never uploaded, an empty texture */
	BOOL unreadable;
} game_textures[TEXTURES];

static void xgpu_gl_state_invalidate(void);

/* a texture the game renders, each of its levels a surface of its own (the
water's ripple map): the texture's and its largest level's address are the
same, and the smaller levels follow */
enum { RENDERED_TEXTURE_FORMAT = 0x7700, RENDERED_SIZE = 64, RENDERED_LEVELS = 5, RENDERED_ADDRESS = 0x8000, RENDERED_LEVEL_BYTES = 0x1000 };
static D3DBaseTexture rendered_texture = { .Data = RENDERED_ADDRESS, .Format = RENDERED_TEXTURE_FORMAT };
static D3DSurface rendered_levels[RENDERED_LEVELS];

static unsigned long xgpu_texture_level_offset(const struct xgpu_texture_description *description, unsigned long level)
{
	(void)description;
	return level * RENDERED_LEVEL_BYTES;
}

static void xgpu_texture_describe(DWORD format, DWORD size, struct xgpu_texture_description *description)
{
	(void)size;
	memset(description, 0, sizeof(*description));
	if (format == RENDERED_TEXTURE_FORMAT)
	{
		description->width = description->height = RENDERED_SIZE;
		description->levels = RENDERED_LEVELS;
	}
}

/* (a surface's Size is its width, and it is square) */
static void surface_dimensions(const D3DSurface *surface, unsigned long *width, unsigned long *height, BOOL *depth)
{
	*width = *height = surface->Size;
	*depth = FALSE;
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
		unsigned long counted = calls.bind_texture;

		glGenTextures(1, &texture->name);
#ifndef HALO_ANDROID
		/* (the desktop texture cache binds a texture as it makes it: xbox_textures.c) */
		glBindTexture(texture->target, texture->name);
		xgpu_gl_state_invalidate();
#endif
		calls.bind_texture = counted;
		texture->upload = TRUE;
	}
	if (texture->unreadable)
		texture->upload = FALSE;
	if (texture->upload)
	{
		/* (the texture cache's own bind, not counted as the draw's) */
		unsigned long counted = calls.bind_texture;

		texture->upload = FALSE;
		glBindTexture(texture->target, texture->name);
		calls.bind_texture = counted;
		xgpu_gl_state_invalidate();
	}
	return texture->name;
}

/* ---------- what a draw needs besides its streams */

struct program_entry;
static struct program_entry *prepare_draw(BOOL immediate) { (void)immediate; return (struct program_entry *)&device; }
static void trace_draw(const char *kind, D3DPRIMITIVETYPE type, unsigned long count, const float *first_vertex)
{
	(void)kind; (void)type; (void)count; (void)first_vertex;
}
#define gl_check_errors(where) ((void)0)

/* how many times the renderer has looked a layout's vertex array up (counted by a line the test adds) */
static unsigned long vertex_array_lookups;

/* the vertex memory the renderer keeps a copy of in a buffer of its own
(the mirror): here a buffer that holds all of it, for the streams a case says */
enum { STREAM_REGION = 2048 };
static GLuint mirror_buffer;
static BOOL stream_mirrored[16];
/* changes whenever a case writes the game's memory, as the mirror's generation of a range does */
static unsigned long memory_generation = 1;

static BOOL mirror_range(unsigned long address, unsigned long size, GLuint *buffer, unsigned long *offset,
	unsigned long *generation)
{
	unsigned long start = address - (unsigned long)(uintptr_t)physical_memory;

	CHECK(start < PHYSICAL_MEMORY_SIZE && size <= PHYSICAL_MEMORY_SIZE - start, "a stream outside memory");
	if (!stream_mirrored[start / STREAM_REGION])
		return FALSE;
	*buffer = mirror_buffer;
	*offset = start;
	if (generation)
		*generation = memory_generation;
	return TRUE;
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
		game_textures[index].unreadable = index == 9 || index == 10;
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
		unsigned long binds = calls.bind_textures;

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
#ifndef HALO_ANDROID
		CHECK(calls.bind_textures <= binds + 1, "a draw bound its textures in %lu calls", calls.bind_textures - binds);
#endif
	}
#ifndef HALO_ANDROID
	{
		/* the desktop renderer binds a draw's changed units in one call, without
		selecting a unit; a draw with the textures of the one before binds nothing */
		unsigned long binds;

		CHECK(!calls.active_texture && !calls.bind_texture, "%lu units selected and %lu textures bound one at a time",
			calls.active_texture, calls.bind_texture);
		for (stage = 0; stage < D3DTSS_MAXSTAGES; stage++)
			stage_set(stage, &game_textures[stage]);
		draw_textures("four stages");
		binds = calls.bind_textures;
		draw_textures("the same four");
		CHECK(calls.bind_textures == binds, "a draw with the same textures bound them again");
		stage_set(2, &game_textures[6]);
		draw_textures("the third changed");
		CHECK(calls.bind_textures == binds + 1 && last_bind_textures.first == 2 && last_bind_textures.count == 1,
			"one changed stage bound units %u to %u", last_bind_textures.first,
			last_bind_textures.first + (GLuint)last_bind_textures.count);
		stage_set(0, NULL);
		stage_set(3, &game_textures[7]);
		draw_textures("the first and last changed");
		CHECK(calls.bind_textures == binds + 2 && last_bind_textures.first == 0 && last_bind_textures.count == 4,
			"two changed stages bound units %u to %u", last_bind_textures.first,
			last_bind_textures.first + (GLuint)last_bind_textures.count);
	}
#endif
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

/* ---------- vertex streams

Each attribute a draw's declaration feeds from a stream must read, vertex by
vertex, the bytes the game has at that stream's vertices; the others read
their constant. This reads through OpenGL as a draw would: the vertex
array's attribute, its binding, the buffer's storage. */

static struct vertex_shader_object declarations[6];

static void element_add(struct vertex_shader_object *declaration, unsigned char reg, unsigned char stream,
	unsigned char type, unsigned char bytes, unsigned short offset)
{
	struct vertex_element *element = &declaration->elements[declaration->element_count++];

	element->reg = reg;
	element->stream = stream;
	element->type = type;
	element->bytes = bytes;
	element->offset = offset;
	if (type == D3DVSDT_NORMPACKED3)
		declaration->packed_mask |= 1UL << reg;
}

static void streams_initialize(void)
{
	GLuint array;
	unsigned long index;

	for (index = 0; index < PHYSICAL_MEMORY_SIZE; index++)
		physical_memory[index] = (unsigned char)(index * 2654435761u >> 13);
	glGenVertexArrays(1, &array);
	glBindVertexArray(array);
	glGenBuffers(1, &device.stream_buffer);
	glGenBuffers(1, &device.index_buffer);
	glGenBuffers(1, &mirror_buffer);
	glBindBuffer(GL_ARRAY_BUFFER, mirror_buffer);
	glBufferData(GL_ARRAY_BUFFER, PHYSICAL_MEMORY_SIZE, NULL, GL_STREAM_DRAW);
	glBufferSubData(GL_ARRAY_BUFFER, 0, PHYSICAL_MEMORY_SIZE, physical_memory);
	glBindBuffer(GL_ARRAY_BUFFER, device.stream_buffer);
	glBufferData(GL_ARRAY_BUFFER, STREAM_BUFFER_SIZE, NULL, GL_STREAM_DRAW);
	glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, device.index_buffer);
	glBufferData(GL_ELEMENT_ARRAY_BUFFER, INDEX_BUFFER_SIZE, NULL, GL_STREAM_DRAW);
	xgpu_gl_state_invalidate();

	/* a model's vertex: position, packed normal, colour, texture coordinates, node indices */
	element_add(&declarations[0], 0, 0, D3DVSDT_FLOAT3, 12, 0);
	element_add(&declarations[0], 1, 0, D3DVSDT_NORMPACKED3, 4, 12);
	element_add(&declarations[0], 2, 0, D3DVSDT_D3DCOLOR, 4, 16);
	element_add(&declarations[0], 3, 0, D3DVSDT_FLOAT2, 8, 20);
	element_add(&declarations[0], 4, 0, D3DVSDT_SHORT2, 4, 28);
	/* two streams: the second holds only texture coordinates */
	element_add(&declarations[1], 0, 0, D3DVSDT_FLOAT3, 12, 0);
	element_add(&declarations[1], 2, 0, D3DVSDT_D3DCOLOR, 4, 12);
	element_add(&declarations[1], 3, 0, D3DVSDT_FLOAT2, 8, 16);
	element_add(&declarations[1], 5, 1, D3DVSDT_FLOAT2, 8, 0);
	element_add(&declarations[2], 0, 0, D3DVSDT_FLOAT4, 16, 0);
	/* another declaration with the first one's layout */
	declarations[3] = declarations[0];
	element_add(&declarations[4], 0, 2, D3DVSDT_NORMSHORT3, 6, 0);
	element_add(&declarations[4], 7, 2, D3DVSDT_PBYTE4, 4, 8);
	element_add(&declarations[4], 9, 3, D3DVSDT_FLOAT1, 4, 0);
	/* the first one's elements at other offsets: the same attributes, another layout */
	element_add(&declarations[5], 0, 0, D3DVSDT_FLOAT3, 12, 4);
	element_add(&declarations[5], 1, 0, D3DVSDT_NORMPACKED3, 4, 0);
	element_add(&declarations[5], 2, 0, D3DVSDT_D3DCOLOR, 4, 28);
	element_add(&declarations[5], 3, 0, D3DVSDT_FLOAT2, 8, 16);
	element_add(&declarations[5], 4, 0, D3DVSDT_SHORT2, 4, 24);
	for (index = 0; index < XGPU_VERTEX_ATTRIBUTE_COUNT; index++)
		device.attributes[index][3] = 1.0f;
}

/* what an element's type is to OpenGL, stated apart from the renderer */
static void expected_format(unsigned char type, GLint *size, GLenum *gl_type, GLboolean *normalized, GLboolean *integer,
	unsigned long *bytes)
{
	*normalized = GL_FALSE;
	*integer = GL_FALSE;
	switch (type)
	{
	case D3DVSDT_FLOAT1: case D3DVSDT_FLOAT2: case D3DVSDT_FLOAT3: case D3DVSDT_FLOAT4:
		*size = type - D3DVSDT_FLOAT1 + 1; *gl_type = GL_FLOAT; *bytes = 4 * (unsigned long)*size; break;
	case D3DVSDT_D3DCOLOR:
		/* desktop GL reads the colour's bytes in place as BGRA; ES reads RGBA, so the upload swaps red and blue */
#ifdef HALO_ANDROID
		*size = 4;
#else
		*size = GL_BGRA;
#endif
		*gl_type = GL_UNSIGNED_BYTE; *normalized = GL_TRUE; *bytes = 4; break;
	case D3DVSDT_SHORT2: *size = 2; *gl_type = GL_SHORT; *bytes = 4; break;
	case D3DVSDT_NORMSHORT3: *size = 3; *gl_type = GL_SHORT; *normalized = GL_TRUE; *bytes = 6; break;
	case D3DVSDT_NORMPACKED3: *size = 1; *gl_type = GL_UNSIGNED_INT; *integer = GL_TRUE; *bytes = 4; break;
	case D3DVSDT_PBYTE4: *size = 4; *gl_type = GL_UNSIGNED_BYTE; *normalized = GL_TRUE; *bytes = 4; break;
	default: CHECK(0, "element type %u", type);
	}
}

/* the bytes OpenGL would read for a vertex of an attribute */
static const unsigned char *attribute_bytes(const char *what, unsigned long attribute, unsigned long vertex, unsigned long bytes)
{
	const struct vertex_array_object *array = bound_vertex_array();
	GLuint binding = array->attributes[attribute].binding;
	const struct buffer_object *buffer = &gl.buffers[array->bindings[binding].buffer];
	size_t offset = array->bindings[binding].offset + array->attributes[attribute].relative_offset +
		vertex * (size_t)array->bindings[binding].stride;

	CHECK(array->bindings[binding].buffer && buffer->bytes, "%s: attribute %lu reads no buffer", what, attribute);
	CHECK(offset + bytes <= buffer->size, "%s: attribute %lu reads past its buffer", what, attribute);
	return buffer->bytes + offset;
}

/* the bytes the game has for an element of one of its vertices, as OpenGL is to read them */
static void element_bytes(const struct vertex_element *element, unsigned long vertex, unsigned long bytes, unsigned char *wanted)
{
	memcpy(wanted, physical_memory + device.streams[element->stream].data +
		vertex * device.streams[element->stream].stride + element->offset, bytes);
#ifdef HALO_ANDROID
	if (element->type == D3DVSDT_D3DCOLOR)
	{
		unsigned char blue = wanted[0];

		wanted[0] = wanted[2];
		wanted[2] = blue;
	}
#endif
}

static void check_streams(const char *what, unsigned long first, unsigned long count)
{
	const struct vertex_shader_object *declaration = device.vertex_shader;
	const struct vertex_array_object *array = bound_vertex_array();
	unsigned long attribute, index, vertex;

	for (attribute = 0; attribute < XGPU_VERTEX_ATTRIBUTE_COUNT; attribute++)
	{
		const struct vertex_element *element = NULL;
		GLint size;
		GLenum type;
		GLboolean normalized, integer;
		unsigned long bytes;

		for (index = 0; index < declaration->element_count; index++)
		{
			if (declaration->elements[index].reg == attribute && device.streams[declaration->elements[index].stream].data)
				element = &declaration->elements[index];
		}
		if (!element)
		{
			CHECK(!(array->enabled & (1UL << attribute)), "%s: attribute %lu reads an array no stream feeds", what, attribute);
			if (declaration->packed_mask & (1UL << attribute))
				CHECK(gl.generic[attribute].integer, "%s: attribute %lu is not the integer zero", what, attribute);
			else
				CHECK(!gl.generic[attribute].integer && !memcmp(gl.generic[attribute].value, device.attributes[attribute],
					sizeof(device.attributes[attribute])), "%s: attribute %lu constant", what, attribute);
			continue;
		}
		expected_format(element->type, &size, &type, &normalized, &integer, &bytes);
		CHECK(array->enabled & (1UL << attribute), "%s: attribute %lu reads no array", what, attribute);
		CHECK(array->attributes[attribute].size == size && array->attributes[attribute].type == type &&
			array->attributes[attribute].normalized == normalized && array->attributes[attribute].integer == integer,
			"%s: attribute %lu format", what, attribute);
		for (vertex = 0; vertex < count; vertex++)
		{
			const unsigned char *read = attribute_bytes(what, attribute, vertex, bytes);
			unsigned char wanted[16];

			element_bytes(element, first + vertex, bytes, wanted);
			CHECK(!memcmp(read, wanted, bytes), "%s: attribute %lu reads other bytes at vertex %lu", what, attribute, vertex);
		}
	}
}

static void stream_draw(const char *what, unsigned long declaration, unsigned long first, unsigned long count)
{
	device.vertex_shader = &declarations[declaration];
	setup_streams(first, count);
	check_streams(what, first, count);
}

/* an indexed draw's indices, uploaded: the bound vertex array must have them */
static void index_draw(const char *what)
{
	WORD indices[12];
	unsigned long index, count = 3 + random_below(10), offset;
	const struct buffer_object *buffer;

	for (index = 0; index < count; index++)
		indices[index] = (WORD)random_below(65536);
	offset = index_upload(indices, count * sizeof(WORD));
	CHECK(bound_vertex_array()->element_buffer == device.index_buffer, "%s: the vertex array has index buffer %u", what,
		bound_vertex_array()->element_buffer);
	buffer = &gl.buffers[device.index_buffer];
	CHECK(offset + count * sizeof(WORD) <= buffer->size && !memcmp(buffer->bytes + offset, indices, count * sizeof(WORD)),
		"%s: indices", what);
}

static unsigned long immediate_draws;

/* an immediate draw: every attribute is four floats of each vertex */
static void immediate_check(GLenum mode, GLsizei count, intptr_t index_offset)
{
	unsigned long attribute, vertex;

	(void)mode;
	immediate_draws++;
	for (attribute = 0; attribute < XGPU_VERTEX_ATTRIBUTE_COUNT; attribute++)
	{
		const struct vertex_array_object *array = bound_vertex_array();

		CHECK(array->enabled & (1UL << attribute), "immediate: attribute %lu reads no array", attribute);
		CHECK(array->attributes[attribute].size == 4 && array->attributes[attribute].type == GL_FLOAT &&
			!array->attributes[attribute].integer, "immediate: attribute %lu format", attribute);
		for (vertex = 0; vertex < device.immediate_count; vertex++)
		{
			CHECK(!memcmp(attribute_bytes("immediate", attribute, vertex, 16),
				device.immediate_vertices + (vertex * XGPU_VERTEX_ATTRIBUTE_COUNT + attribute) * 4, 16),
				"immediate: attribute %lu reads other bytes at vertex %lu", attribute, vertex);
		}
	}
	if (index_offset >= 0)
	{
		/* quads, as two triangles each */
		const struct buffer_object *buffer = &gl.buffers[bound_vertex_array()->element_buffer];
		WORD first[6];

		CHECK(bound_vertex_array()->element_buffer == device.index_buffer && count == (GLsizei)(device.immediate_count / 4 * 6),
			"immediate: quad indices");
		memcpy(first, buffer->bytes + index_offset, sizeof(first));
		CHECK(first[0] == 0 && first[1] == 1 && first[2] == 2 && first[3] == 0 && first[4] == 2 && first[5] == 3,
			"immediate: the first quad's triangles");
	}
}

static void immediate_draw(void)
{
	static float vertices[8 * XGPU_VERTEX_ATTRIBUTE_COUNT * 4];
	unsigned long index, drawn = immediate_draws;

	device.immediate_count = 4 * (1 + random_below(2));
	for (index = 0; index < device.immediate_count * XGPU_VERTEX_ATTRIBUTE_COUNT * 4; index++)
		vertices[index] = (float)random_below(1000);
	device.immediate_vertices = vertices;
	device.immediate_type = random_below(2) ? D3DPT_QUADLIST : D3DPT_TRIANGLEFAN;
	draw_check = immediate_check;
	D3DDevice_End();
	draw_check = NULL;
	CHECK(immediate_draws == drawn + 1, "the immediate draw drew %lu times", immediate_draws - drawn);
}

static void streams_place(void)
{
	unsigned long stream;

	for (stream = 0; stream < 4; stream++)
	{
		device.streams[stream].data = (DWORD)(stream * STREAM_REGION + 4 * random_below(4));
		device.streams[stream].stride = stream == 0 ? 32 : stream == 1 ? 8 : stream == 2 ? 12 : 4;
		stream_mirrored[stream] = random_below(2);
	}
	/* (a declaration drawn without one of its streams reads that attribute's constant) */
	if (!random_below(5))
		device.streams[1].data = 0;
	if (!random_below(7))
		device.streams[3].data = 0;
}

static void stream_sequence(unsigned long draws)
{
	unsigned long draw;

	for (draw = 0; draw < draws; draw++)
	{
		if (!random_below(3))
			streams_place();
		if (!random_below(4))
			device.attributes[random_below(XGPU_VERTEX_ATTRIBUTE_COUNT)][random_below(4)] = (float)random_below(8);
		if (!random_below(60))
			xgpu_gl_state_invalidate();
		stream_draw("sequence", random_below(6), random_below(8), 1 + random_below(12));
		if (!random_below(2))
			index_draw("sequence");
		if (!random_below(6))
			immediate_draw();
	}
}

static void case_vertex_streams(void)
{
	streams_initialize();
	streams_place();
	stream_sequence(40000);
#ifndef HALO_ANDROID
	{
		/* every layout has been drawn: none is described to OpenGL again */
		unsigned long layout = calls.vertex_layout, arrays = calls.vertex_arrays, total, stream;

		CHECK(arrays > 4 && arrays < 32, "%lu vertex arrays", arrays);
		stream_sequence(40000);
		CHECK(calls.vertex_layout == layout && calls.vertex_arrays == arrays,
			"layouts drawn before made %lu layout calls and %lu vertex arrays", calls.vertex_layout - layout,
			calls.vertex_arrays - arrays);
		/* a draw like the one before it changes nothing; one whose stream
		starts elsewhere moves that stream's binding and no more */
		for (stream = 0; stream < 4; stream++)
		{
			device.streams[stream].data = (DWORD)(stream * STREAM_REGION);
			stream_mirrored[stream] = TRUE;
		}
		stream_draw("first of three", 1, 3, 5);
		total = calls.total;
		stream_draw("the same again", 1, 3, 5);
		CHECK(calls.total == total, "a repeated draw made %lu calls", calls.total - total);
		device.streams[1].data += 8;
		stream_draw("one stream moved", 1, 3, 5);
		CHECK(calls.total == total + 1 && calls.vertex_layout == layout, "a moved stream made %lu calls", calls.total - total);
	}
	{
		/* a declaration keeps the vertex array of its layout: drawn again
		with the same streams set, in any order with others, it is not looked
		up; with a stream taken away or given back it is, once */
		unsigned long round, lookups = 0;

		for (round = 0; round < 100; round++)
		{
			if (round == 1)
				lookups = vertex_array_lookups;
			stream_draw("declarations in turn", 1, round % 8, 5);
			stream_draw("declarations in turn", 0, round % 4, 7);
			stream_draw("declarations in turn", 4, 0, 1 + round % 9);
			stream_draw("declarations in turn", 3, 2, 3);
		}
		CHECK(vertex_array_lookups == lookups, "%lu lookups for declarations drawn before", vertex_array_lookups - lookups);
		device.streams[1].data = 0;
		stream_draw("a stream taken away", 1, 3, 5);
		stream_draw("a stream taken away", 1, 4, 5);
		CHECK(vertex_array_lookups == lookups + 1, "%lu lookups for a stream taken away", vertex_array_lookups - lookups);
		device.streams[1].data = STREAM_REGION;
		stream_draw("a stream given back", 1, 3, 5);
		stream_draw("a stream given back", 1, 4, 5);
		CHECK(vertex_array_lookups == lookups + 2, "%lu lookups for a stream given back", vertex_array_lookups - lookups);
	}
#endif
}

/* ---------- indexed draws

The game's index i is vertex SetIndices' base + i of each stream. The renderer
uploads only the vertices a draw uses, so it either tells OpenGL to add a base
vertex to each index, or (OpenGL ES without that) rewrites the indices. Either
way each index must read the bytes of the game's vertex: this follows every
index of every draw through the index buffer, the base vertex and the vertex
arrays. */

enum { INDEX_REGION = 6, INDEX_LIMIT = 24 };
static struct
{
	D3DPRIMITIVETYPE type;
	unsigned long count;
	WORD indices[INDEX_LIMIT];
	unsigned long drawn;
} indexed;

static void indexed_check(GLenum mode, GLsizei count, intptr_t index_offset)
{
	const struct vertex_shader_object *declaration = device.vertex_shader;
	const struct vertex_array_object *array = bound_vertex_array();
	const struct buffer_object *buffer = &gl.buffers[array->element_buffer];
	unsigned long wanted_count = indexed.type == D3DPT_QUADLIST ? indexed.count / 4 * 6 : indexed.count, position, index;
	static const int quad_corner[6] = { 0, 1, 2, 0, 2, 3 };

	indexed.drawn++;
	CHECK(mode == (indexed.type == D3DPT_TRIANGLESTRIP ? GL_TRIANGLE_STRIP : GL_TRIANGLES), "indexed: mode %x", mode);
	CHECK(count == (GLsizei)wanted_count, "indexed: %d indices drawn for %lu", count, wanted_count);
	CHECK(array->element_buffer && index_offset >= 0 && (size_t)index_offset + wanted_count * sizeof(WORD) <= buffer->size,
		"indexed: the indices are not in the bound index buffer");
	for (position = 0; position < wanted_count; position++)
	{
		/* (a quad is drawn as two triangles of its corners) */
		unsigned long game_index = indexed.type == D3DPT_QUADLIST ?
			indexed.indices[position / 6 * 4 + quad_corner[position % 6]] : indexed.indices[position];
		WORD drawn;
		long vertex;

		memcpy(&drawn, buffer->bytes + index_offset + position * sizeof(WORD), sizeof(drawn));
		vertex = (long)drawn + draw_base_vertex;
		CHECK(vertex >= 0, "indexed: index %lu is vertex %ld", position, vertex);
		for (index = 0; index < declaration->element_count; index++)
		{
			const struct vertex_element *element = &declaration->elements[index];
			unsigned char wanted[16];
			GLint size;
			GLenum type;
			GLboolean normalized, integer;
			unsigned long bytes;

			if (!device.streams[element->stream].data)
				continue;
			expected_format(element->type, &size, &type, &normalized, &integer, &bytes);
			element_bytes(element, device.base_vertex_index + game_index, bytes, wanted);
			CHECK(!memcmp(attribute_bytes("indexed", element->reg, (unsigned long)vertex, bytes), wanted, bytes),
				"indexed: index %lu (the game's vertex %lu) reads another vertex's attribute %u", position,
				device.base_vertex_index + game_index, element->reg);
		}
	}
}

static void indexed_draws(unsigned long draws)
{
	WORD *index_memory = (WORD *)(void *)(physical_memory + INDEX_REGION * STREAM_REGION);
	unsigned long draw, index;

	for (draw = 0; draw < draws; draw++)
	{
		unsigned long lowest = random_below(12), range = 1 + random_below(12), drawn = indexed.drawn;
		WORD *source = index_memory + random_below(64);

		if (!random_below(3))
			streams_place();
		/* (every stream set: the declarations here are drawn whole) */
		device.streams[1].data = device.streams[1].data ? device.streams[1].data : STREAM_REGION;
		device.streams[3].data = device.streams[3].data ? device.streams[3].data : 3 * STREAM_REGION;
		stream_mirrored[INDEX_REGION] = random_below(2);
		if (!random_below(40))
			xgpu_gl_state_invalidate();
		device.vertex_shader = &declarations[random_below(2)];
		device.base_vertex_index = (UINT)random_below(9);
		indexed.type = random_below(3) == 0 ? D3DPT_QUADLIST : random_below(2) ? D3DPT_TRIANGLESTRIP : D3DPT_TRIANGLELIST;
		indexed.count = indexed.type == D3DPT_QUADLIST ? 4 * (1 + random_below(5)) : 3 + random_below(INDEX_LIMIT - 3);
		for (index = 0; index < indexed.count; index++)
			indexed.indices[index] = (WORD)(lowest + random_below(range));
		memcpy(source, indexed.indices, indexed.count * sizeof(WORD));
		/* (the mirror holds the game's memory as it is) */
		memcpy(gl.buffers[mirror_buffer].bytes, physical_memory, PHYSICAL_MEMORY_SIZE);
		memory_generation++;
		draw_check = indexed_check;
		D3DDevice_DrawIndexedVertices(indexed.type, (UINT)indexed.count, source);
		draw_check = NULL;
		CHECK(indexed.drawn == drawn + 1, "an indexed draw drew %lu times", indexed.drawn - drawn);
	}
}

#ifdef HALO_ANDROID
/* which entry point indexed draws are given, for a context of a version with these extensions */
static const char *base_vertex_chosen(BOOL es32, const char *extensions, BOOL has_core, BOOL has_ext, BOOL has_oes)
{
	context_extensions = extensions;
	halo_glDrawElementsBaseVertex = has_core ? core_draw_elements_base_vertex : NULL;
	halo_glDrawElementsBaseVertexEXT = has_ext ? ext_draw_elements_base_vertex : NULL;
	halo_glDrawElementsBaseVertexOES = has_oes ? oes_draw_elements_base_vertex : NULL;
	return base_vertex_select(es32);
}

static void base_vertex_expect(const char *what, const char *source, const char *wanted_source, BOOL wanted,
	draw_elements_base_vertex_function entry_point)
{
	CHECK(!strcmp(source, wanted_source) && xgpu_capabilities.base_vertex == wanted &&
		(!wanted || halo_glDrawElementsBaseVertex == entry_point), "%s: %s, base vertex %d", what, source,
		xgpu_capabilities.base_vertex);
}
#endif

static void case_indexed_draws(BOOL base_vertex)
{
	streams_initialize();
	streams_place();
#ifdef HALO_ANDROID
	/* OpenGL ES 3.2 has the function; 3.0 and 3.1 have it where the context
	lists either extension and the driver gives its entry point; else none */
	base_vertex_expect("OpenGL ES 3.2", base_vertex_chosen(TRUE, "GL_EXT_draw_elements_base_vertex", TRUE, TRUE, TRUE),
		"core", TRUE, core_draw_elements_base_vertex);
	base_vertex_expect("the OES extension only", base_vertex_chosen(FALSE, "GL_OES_copy_image GL_OES_draw_elements_base_vertex",
		TRUE, TRUE, TRUE), "GL_OES_draw_elements_base_vertex", TRUE, oes_draw_elements_base_vertex);
	base_vertex_expect("neither extension", base_vertex_chosen(FALSE, "GL_EXT_copy_image", TRUE, TRUE, TRUE), "none", FALSE, NULL);
	base_vertex_expect("an extension listed without its entry point",
		base_vertex_chosen(FALSE, "GL_EXT_draw_elements_base_vertex", TRUE, FALSE, TRUE), "none", FALSE, NULL);
	base_vertex_expect("an extension whose name only begins another's",
		base_vertex_chosen(FALSE, "GL_EXT_draw_elements_base_vertex_more", TRUE, TRUE, TRUE), "none", FALSE, NULL);
	base_vertex_expect("both extensions", base_vertex_chosen(FALSE,
		"GL_OES_draw_elements_base_vertex GL_EXT_draw_elements_base_vertex", TRUE, TRUE, TRUE),
		"GL_EXT_draw_elements_base_vertex", TRUE, ext_draw_elements_base_vertex);
	if (!base_vertex)
		base_vertex_expect("neither extension", base_vertex_chosen(FALSE, "", TRUE, TRUE, TRUE), "none", FALSE, NULL);
	indexed_draws(20000);
	/* with the extension every indexed draw goes through its entry point; without, none has a base vertex */
	CHECK(base_vertex ? draw_entry_point && !strcmp(draw_entry_point, "EXT") : !draw_entry_point,
		"indexed draws went through %s", draw_entry_point ? draw_entry_point : "no base vertex entry point");
#else
	(void)base_vertex;
	indexed_draws(20000);
#endif
}

/* ---------- a texture rendered a level at a time

Bound as a texture, it must hold what its levels' surfaces hold at that
moment, and below the last level the game renders, what mipmaps of that
level would be: whether or not it was put together again for this bind. */

static unsigned long draw_serial;

/* a draw or a clear into one of the levels: the renderer binds its targets, then OpenGL writes */
static void rendered_level_draw(unsigned long level)
{
	BOOL has_depth;

	device.render_target = &rendered_levels[level];
	device.depth_stencil = NULL;
	CHECK(bind_targets(&has_depth), "no target for level %lu", level);
	CHECK(gl.framebuffers[gl.draw_framebuffer].texture, "nothing to draw into");
	gl.texture_contents[gl.framebuffers[gl.draw_framebuffer].texture][0] = ++draw_serial;
}

static void rendered_texture_bind(const char *what, unsigned long rendered)
{
	struct nv2a_pixel_shader_key key;
	float texture_scale[4][4];
	DWORD texture_lod_bias[4];
	unsigned long level;
	GLuint bound;

	memset(&key, 0, sizeof(key));
	device.textures[1] = &rendered_texture;
	D3D__RenderState[D3DRS_PSTEXTUREMODES] = 1u << 5;
	bind_textures(&key, texture_scale, texture_lod_bias);
	bound = gl.textures[1][0];
	CHECK(bound && key.sampler_type[1] == _xgpu_sampler_2d, "%s: nothing bound", what);
	for (level = 0; level < RENDERED_LEVELS; level++)
	{
		/* (a level the game does not render comes from the smallest one it does) */
		unsigned long source = level < rendered ? level : rendered - 1;
		unsigned long wanted = gl.texture_contents[xgpu_render_target_find(rendered_levels[source].Data)->texture][0];

		if (level >= rendered)
			wanted = contents_reduced(wanted, level - source);
		CHECK(gl.texture_contents[bound][level] == wanted, "%s: level %lu holds %lu, its surface %lu", what, level,
			gl.texture_contents[bound][level], wanted);
	}
}

static void case_rendered_levels(BOOL copy_image)
{
	unsigned long level, rendered = 3, draw, copies, mipmaps, binds_unchanged = 0, binds = 0;
	BOOL drawn = TRUE;

	textures_initialize();
	glGenSamplers(D3DTSS_MAXSTAGES, device.samplers);
#ifdef HALO_ANDROID
	/* (OpenGL ES 3.0 and 3.1 without the extension copy a level by a blit) */
	xgpu_capabilities.copy_image = copy_image;
#else
	(void)copy_image;
#endif
	for (level = 0; level < RENDERED_LEVELS; level++)
	{
		rendered_levels[level].Data = RENDERED_ADDRESS + level * RENDERED_LEVEL_BYTES;
		rendered_levels[level].Size = RENDERED_SIZE >> level;
	}
	/* the game renders the three largest levels at first */
	for (level = 0; level < rendered; level++)
		rendered_level_draw(level);
	for (draw = 0; draw < 20000; draw++)
	{
		switch (random_below(8))
		{
		case 0: case 1:
			rendered_level_draw(random_below(rendered));
			drawn = TRUE;
			break;
		case 2:
			/* a level rendered for the first time (then all of them) */
			if (rendered < RENDERED_LEVELS && !random_below(200))
			{
				rendered_level_draw(rendered++);
				drawn = TRUE;
			}
			break;
		case 3:
			if (!random_below(20))
				xgpu_gl_state_invalidate();
			break;
		default:
			copies = calls.level_copies;
			mipmaps = calls.mipmaps;
			rendered_texture_bind("sequence", rendered);
			binds++;
			if (!drawn)
			{
				/* nothing drawn into a level since the last bind: nothing to put together */
				CHECK(calls.level_copies == copies && calls.mipmaps == mipmaps,
					"an unchanged texture was put together again (%lu copies)", calls.level_copies - copies);
				binds_unchanged++;
			}
			else
				CHECK(calls.level_copies == copies + rendered, "%lu copies for %lu levels", calls.level_copies - copies, rendered);
			drawn = FALSE;
			break;
		}
	}
	CHECK(rendered == RENDERED_LEVELS && binds_unchanged > binds / 4, "%lu levels, %lu of %lu binds unchanged", rendered,
		binds_unchanged, binds);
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
	else if (!strcmp(argv[1], "vertex-streams"))
		case_vertex_streams();
	else if (!strcmp(argv[1], "indexed-draws"))
		case_indexed_draws(TRUE);
	else if (!strcmp(argv[1], "indexed-draws-rebased"))
		case_indexed_draws(FALSE);
	else if (!strcmp(argv[1], "rendered-levels"))
		case_rendered_levels(TRUE);
	else if (!strcmp(argv[1], "rendered-levels-by-blit"))
		case_rendered_levels(FALSE);
	else
		CHECK(0, "unknown case %s", argv[1]);
	return 0;
}
