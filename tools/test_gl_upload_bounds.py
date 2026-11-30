"""OpenGL uploads read only the caller's bytes, and a refused vertex shader is compiled once.

The three functions come from production `d3d8_gl.c`. OpenGL is a stub that
copies exactly the bytes it is told to, so a read past the caller's data is an
address sanitizer fault.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.test_performance_variants import block

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "port/linux/src/d3d8_gl.c"

PREFIX = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef unsigned int GLuint,GLenum;
typedef long GLintptr,GLsizeiptr;
typedef unsigned int DWORD;
#define GL_ARRAY_BUFFER 1
#define GL_ELEMENT_ARRAY_BUFFER 2
#define GL_STREAM_DRAW 3
#define GL_VERTEX_SHADER 4
#define INDEX_BUFFER_SIZE 4096
struct vertex_shader_object {
    unsigned long id,instruction_count,packed_mask; DWORD *instructions;
    GLuint shader[2]; unsigned char shaders_tried;
};
static struct {
    GLuint stream_buffer,index_buffer; unsigned long stream_offset,index_offset;
    struct vertex_shader_object *vertex_shader;
} device;
static struct { const char *dump_shaders; } debug_settings;
static unsigned char buffer[2][INDEX_BUFFER_SIZE];
static unsigned long written[2],orphaned,translated,compiled;
static GLuint compile_result;
static void stream_reserve(unsigned long size) { assert(device.stream_offset+size<=INDEX_BUFFER_SIZE); }
static void state_array_buffer(GLuint name) { (void)name; }
static void state_element_array_buffer(GLuint name) { (void)name; }
static void glBufferData(GLenum target,GLsizeiptr size,const void *data,GLenum usage) {
    (void)target;(void)size;(void)data;(void)usage;orphaned++;
}
static void glBufferSubData(GLenum target,GLintptr offset,GLsizeiptr size,const void *data) {
    assert(offset+size<=INDEX_BUFFER_SIZE);
    memcpy(buffer[target-1]+offset,data,(size_t)size);
    written[target-1]=(unsigned long)size;
}
static char *nv2a_vertex_shader_to_glsl(DWORD *instructions,unsigned long count,unsigned long packed) {
    (void)instructions;(void)count;(void)packed;translated++;
    return strdup("void main() {}");
}
static GLuint compile_shader(GLenum type,const char *source,const char *name) {
    (void)type;(void)source;(void)name;compiled++;
    return compile_result;
}
'''

HARNESS = r'''
int main(void) {
    struct vertex_shader_object declaration={0},program={0};

    /* Every size from one byte to three rounds of sixteen, from an allocation of exactly that size. */
    for (unsigned long size=1;size<=48;size++) {
        unsigned char *data=malloc(size);
        unsigned long offset,before;

        memset(data,(int)size,size);
        before=device.stream_offset;
        offset=stream_upload(data,size);
        assert(offset==before && written[0]==size && !memcmp(buffer[0]+offset,data,size));
        /* The room taken is still rounded up, so the next upload stays aligned. */
        assert(device.stream_offset==before+((size+15)&~15UL) && !(device.stream_offset&15));

        before=device.index_offset;
        offset=index_upload(data,size);
        assert(offset==before && written[1]==size && !memcmp(buffer[1]+offset,data,size));
        assert(device.index_offset==before+((size+15)&~15UL) && !(device.index_offset&15));
        free(data);
    }
    /* A full index buffer starts again from its beginning. */
    device.index_offset=INDEX_BUFFER_SIZE-16;orphaned=0;
    {
        unsigned char *data=malloc(20);

        memset(data,7,20);
        assert(index_upload(data,20)==0 && orphaned==1 && device.index_offset==32);
        free(data);
    }

    /* A vertex shader the driver refuses is translated and compiled once for each of its two forms. */
    device.vertex_shader=&declaration;compile_result=0;
    for (int draw=0;draw<100;draw++) {
        assert(vertex_shader_get(&program,0)==0);
        assert(vertex_shader_get(&program,1)==0);
    }
    assert(translated==2 && compiled==2);
    /* One that compiles is kept, as before. */
    memset(&program,0,sizeof(program));translated=compiled=0;compile_result=9;
    for (int draw=0;draw<100;draw++) {
        assert(vertex_shader_get(&program,0)==9);
        assert(vertex_shader_get(&program,1)==9);
    }
    assert(translated==2 && compiled==2);
    /* One form refused does not stop the other from being compiled. */
    memset(&program,0,sizeof(program));translated=compiled=0;compile_result=0;
    assert(vertex_shader_get(&program,1)==0);
    compile_result=5;
    assert(vertex_shader_get(&program,0)==5 && vertex_shader_get(&program,1)==0 && compiled==2);
    return 0;
}
'''


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class GlUploadBoundsTests(unittest.TestCase):
    def test_uploads_and_refused_shaders(self):
        source = SOURCE.read_text()
        production = "\n".join(block(source, signature) for signature in (
            "static unsigned long stream_upload(const void *data, unsigned long size)",
            "static unsigned long index_upload(const void *data, unsigned long size)",
            "static GLuint vertex_shader_get(struct vertex_shader_object *program, BOOL immediate)",
        ))
        compiler = shutil.which("clang") or shutil.which("cc")
        with tempfile.TemporaryDirectory(prefix="halo-gl-upload-") as folder:
            harness = Path(folder) / "harness.c"
            harness.write_text(PREFIX + production + HARNESS)
            executable = Path(folder) / "upload"
            compiled = subprocess.run([compiler, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                                       "-Wno-unused-function", "-fsanitize=address,undefined",
                                       "-fno-sanitize-recover=undefined", str(harness), "-o", str(executable)],
                                      capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
