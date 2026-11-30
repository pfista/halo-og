/* A query buffer can contain the new pixels before its fence is signaled.
   The CPU must publish only completed counts and their matching generations.
   A frame's flare counts are copied into the buffer together at its present,
   each from a query no later test has begun on. */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* (a failed check ends the run with a message, on Windows too, where abort() can wait on a dialog:
   the test also runs broken variants of the production code and expects them to stop here) */
#define assert(condition) \
    do { if (!(condition)) { fprintf(stderr, "%s:%d: check failed: %s\n", __FILE__, __LINE__, #condition); exit(1); } } while (0)

typedef unsigned GLuint, GLenum, DWORD, UINT;
typedef intptr_t GLintptr;
typedef uint64_t ULONGLONG;
typedef int HRESULT;
typedef unsigned *GLsync;
#define WINAPI
enum { FALSE, TRUE, S_OK=0, D3DERR_TESTINCOMPLETE=1 };
enum { VISIBILITY_QUERY, GL_QUERY_RESULT, GL_QUERY_RESULT_AVAILABLE,
    GL_SYNC_GPU_COMMANDS_COMPLETE, GL_TIMEOUT_EXPIRED, GL_WAIT_FAILED, GL_CONDITION_SATISFIED };
enum { VISIBILITY_TEST_SLOTS=4096 };
#include "config.inc"

enum { RESULTS_BUFFER=1, QUERY_NAMES=VISIBILITY_TEST_SLOTS+2+FLARE_BATCH_COUNT*FLARE_BATCH_CAPACITY };
static struct {
    GLuint queries[VISIBILITY_TEST_SLOTS+1], visibility_results_buffer, active_query;
    int query_pending[VISIBILITY_TEST_SLOTS], gl_ready, visibility_test_active;
    float query_area[VISIBILITY_TEST_SLOTS];
    volatile GLuint *visibility_results;
    struct flare_query_batch flare_batches[FLARE_BATCH_COUNT];
    unsigned flare_read_bank, flare_write_bank, flare_sealed_banks;
    unsigned long long flare_tests_ended[LENS_FLARE_OCCLUSION_SLOT_COUNT];
    unsigned long long flare_tests_counted[LENS_FLARE_OCCLUSION_SLOT_COUNT];
    GLuint flare_pixels[LENS_FLARE_OCCLUSION_SLOT_COUNT];
} device;
static float target_scale[2]={1,1};
static GLuint words[VISIBILITY_TEST_SLOTS+FLARE_BATCH_COUNT*FLARE_BATCH_CAPACITY];
/* each query's count, and whether a copy of it into the buffer has been asked for since its test */
static GLuint active, samples[QUERY_NAMES], next_samples, ready;
static unsigned char copied[QUERY_NAMES];
static unsigned fences[16], fences_used, copies;
static void glBeginQuery(GLenum type,GLuint query) {
    assert(type==VISIBILITY_QUERY && query && query<QUERY_NAMES && !active);
    active=query;
}
static void glEndQuery(GLenum type) {
    assert(type==VISIBILITY_QUERY && active);
    samples[active]=next_samples;
    copied[active]=0;
    active=0;
}
/* The GPU writes the query's count into the buffer. Commands run in order, so it is the count of the
   test that last ended on the query: one a later test has begun on would give that test's. */
static void glGetQueryBufferObjectuiv(GLuint query,GLuint buffer,GLenum type,GLintptr offset) {
    size_t word=(size_t)offset/sizeof(GLuint);
    assert(buffer==RESULTS_BUFFER && type==GL_QUERY_RESULT && query && query<QUERY_NAMES && query!=active);
    assert(word<sizeof(words)/sizeof(*words));
    words[word]=samples[query];
    copied[query]=1;
    copies++;
}
static void glGetQueryObjectuiv(GLuint query,GLenum type,GLuint *result) {
    if (type==GL_QUERY_RESULT_AVAILABLE) {
        *result=ready;
    } else {
        assert(type==GL_QUERY_RESULT && ready);
        *result=samples[query];
    }
}
static GLsync glFenceSync(GLenum condition,unsigned flags) {
    assert(condition==GL_SYNC_GPU_COMMANDS_COMPLETE && !flags && fences_used<16);
    return &fences[fences_used++];
}
static GLenum glClientWaitSync(GLsync fence,unsigned flags,uint64_t timeout) {
    assert(!flags && !timeout);
    return *fence ? GL_CONDITION_SATISFIED : GL_TIMEOUT_EXPIRED;
}
static void glDeleteSync(GLsync fence) { assert(*fence); }
static void glFinish(void) { assert(0 && "the normal readback path must not stall"); }
#include "under_test.inc"

static void submit_slot(unsigned slot,unsigned samples_to_draw) {
    next_samples=samples_to_draw;
    D3DDevice_BeginVisibilityTest();
    assert(D3DDevice_EndVisibilityTest(slot)==S_OK);
}
static void submit(unsigned samples_to_draw) { submit_slot(0,samples_to_draw); }
static void check_slot(unsigned slot,unsigned count,unsigned generation) {
    UINT value=1234;
    assert(D3DDevice_GetVisibilityTestResult(slot,&value,NULL)==S_OK && value==count);
    assert(xgpu_visibility_test_counted(slot)==generation);
}
static void check(unsigned count,unsigned generation) { check_slot(0,count,generation); }
int main(int argc,char **argv) {
    assert(argc==2); device.gl_ready=1; device.visibility_results_buffer=RESULTS_BUFFER;
    for(unsigned i=0;i<=VISIBILITY_TEST_SLOTS;i++) device.queries[i]=i+1;
    for(unsigned bank=0;bank<FLARE_BATCH_COUNT;bank++)
        for(unsigned i=0;i<FLARE_BATCH_CAPACITY;i++)
            device.flare_batches[bank].queries[i]=VISIBILITY_TEST_SLOTS+2+bank*FLARE_BATCH_CAPACITY+i;
    if (!strcmp(argv[1],"direct")) {
        UINT value;
        target_scale[0]=2; submit(20);
        assert(D3DDevice_GetVisibilityTestResult(0,&value,NULL)==D3DERR_TESTINCOMPLETE);
        assert(xgpu_visibility_test_counted(0)==0);
        ready=1; check(10,1); submit(0); check(0,2);
        assert(!copies);
        return 0;
    }
    device.visibility_results=words;
    if (!strcmp(argv[1],"frame")) {
        /* A frame's flares, two views' tests of one flare among them, and a test that is no flare's.
           Nothing is copied as a flare's test ends: the GPU would wait for that test. */
        submit_slot(5,50); submit_slot(9,90); submit_slot(5,51);
        assert(!copies);
        /* (the transparent geometry's debug count has a word of its own, written at once) */
        submit_slot(VISIBILITY_TEST_SLOTS-1,77);
        assert(copies==1 && words[VISIBILITY_TEST_SLOTS-1]==77);
        submit_slot(9,91);
        assert(copies==1);
        flare_query_buffer_seal();
        /* at the present: one copy for each flare test, each from a query of its own */
        assert(copies==5 && fences_used==1);
        /* the next frame's tests of the same flares, before the GPU has finished the first frame */
        submit_slot(5,60); submit_slot(9,0);
        flare_query_buffer_seal();
        assert(copies==7);
        check_slot(5,0,0); check_slot(9,0,0);
        fences[0]=1; flare_query_buffer_collect();
        /* the first frame's counts, the later test of each flare last */
        check_slot(5,51,2); check_slot(9,91,2);
        fences[1]=1; flare_query_buffer_collect();
        check_slot(5,60,3); check_slot(9,0,3);
        {
            UINT value=0;
            assert(D3DDevice_GetVisibilityTestResult(VISIBILITY_TEST_SLOTS-1,&value,NULL)==S_OK && value==77);
        }
        /* a bank the GPU has finished is used again: its queries' counts were copied */
        for(unsigned frame=0;frame<9;frame++) {
            submit_slot(5,100+frame); flare_query_buffer_seal();
            fences[2+frame]=1; flare_query_buffer_collect();
            check_slot(5,100+frame,4+frame);
        }
        for(unsigned query=0;query<QUERY_NAMES;query++)
            assert(!samples[query] || copied[query] || query<=VISIBILITY_TEST_SLOTS+1);
        return 0;
    }
    assert(!strcmp(argv[1],"buffer"));
    target_scale[0]=2; target_scale[1]=3;
    submit(120); flare_query_buffer_seal();
    target_scale[0]=1; target_scale[1]=1;
    submit(33); flare_query_buffer_seal();
    submit(0); flare_query_buffer_seal();
    /* Dependent submissions while the ring is full still advance ownership. */
    for(unsigned i=0;i<20;i++) { submit(99); flare_query_buffer_seal(); }
    assert(xgpu_visibility_tests_ended(0)==23 && fences_used==3 && copies==3);
    fences[1]=1; flare_query_buffer_collect(); check(0,0);
    fences[0]=1; flare_query_buffer_collect(); check(33,2);
    fences[2]=1; flare_query_buffer_collect(); check(0,3);
    target_scale[0]=3; target_scale[1]=4; submit(240); flare_query_buffer_seal();
    target_scale[0]=target_scale[1]=1; check(0,3);
    fences[3]=1; flare_query_buffer_collect(); check(20,24);
    return 0;
}
