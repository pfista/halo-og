"""Focused regression and stress tests for Apple/Metal P0 stability and speed wins."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

from tools.test_metal_backbuffer_history import function as extract_c_function

ROOT = Path(__file__).resolve().parents[1]


HOST_MEMORY_STRESS_C = r'''
#include "host.h"
#include <assert.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

void host_logf(int priority, const char *format, ...) {
    (void)priority;
    va_list args;
    va_start(args, format);
    vfprintf(stderr, format, args);
    va_end(args);
    fputc('\n', stderr);
}
void host_exit(int code) { exit(code); }
int host_linux_errno(int value) { return value; }

enum { WRITER_THREADS = 8, ROUNDS = 1500 };

static uint32_t target_guest_addr;
static volatile int stop_flag;
static volatile uint64_t total_writes;
static pthread_mutex_t start_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t start_cond = PTHREAD_COND_INITIALIZER;
static int ready_count;
static int round_seq;

static void *writer_thread(void *arg) {
    unsigned id = (unsigned)(uintptr_t)arg;
    /* All writers target distinct 64-byte cache lines inside the SAME 16 KB page
     * so concurrent stores trigger simultaneous SIGBUS faults on one page index. */
    volatile uint32_t *cell = (volatile uint32_t *)((unsigned char *)guest_pointer(target_guest_addr) + id * 64u);
    int seen_round = 0;
    for (;;) {
        pthread_mutex_lock(&start_lock);
        while (!stop_flag && round_seq == seen_round)
            pthread_cond_wait(&start_cond, &start_lock);
        int stopping = stop_flag;
        seen_round = round_seq;
        pthread_mutex_unlock(&start_lock);
        if (stopping)
            break;
        /* Burst several stores into the shared 16 KB page right after protect. */
        for (unsigned k = 0; k < 16; k++) {
            uint32_t value = (uint32_t)(seen_round * 100u + id * 16u + k);
            *cell = value;
            __atomic_fetch_add(&total_writes, 1, __ATOMIC_RELAXED);
        }
        pthread_mutex_lock(&start_lock);
        ready_count++;
        pthread_cond_broadcast(&start_cond);
        pthread_mutex_unlock(&start_lock);
    }
    return NULL;
}

int main(int argc, char **argv) {
    assert(host_memory_initialize(HALO_GUEST_IMAGE_BASE, 0x40000) == 0);
    host_install_signal_handlers();

    if (argc > 1 && !strcmp(argv[1], "guard-crash")) {
        /* Genuine unwatched PROT_NONE fault must still terminate with 128 + signal. */
        unsigned char *page = host_low_map(HALO_MACOS_PAGE, PROT_NONE);
        assert(page != NULL);
        *(volatile uint32_t *)page = 0xdeadbeef;
        return 0;
    }

    if (argc > 1 && !strcmp(argv[1], "unmapped-after-watch")) {
        /* A page that was previously watch-writable and then unmapped must still crash. */
        unsigned char *page = host_low_map(HALO_MACOS_PAGE, PROT_READ | PROT_WRITE);
        assert(page != NULL);
        uint32_t guest_addr = (uint32_t)(uintptr_t)page;
        host_memory_watch_protect(guest_addr, HALO_MACOS_PAGE);
        *(volatile uint32_t *)page = 0x12345678;
        host_low_unmap(page, HALO_MACOS_PAGE);
        *(volatile uint32_t *)page = 0x87654321;
        return 0;
    }

    unsigned char *page = host_low_map(HALO_MACOS_PAGE, PROT_READ | PROT_WRITE);
    assert(page != NULL);
    target_guest_addr = (uint32_t)(uintptr_t)page;

    pthread_t threads[WRITER_THREADS];
    for (unsigned i = 0; i < WRITER_THREADS; i++)
        assert(pthread_create(&threads[i], NULL, writer_thread, (void *)(uintptr_t)i) == 0);

    uint32_t prev_gen = host_memory_watch_generation(target_guest_addr, HALO_MACOS_PAGE);
    for (int r = 1; r <= ROUNDS; r++) {
        host_memory_watch_protect(target_guest_addr, HALO_MACOS_PAGE);
        pthread_mutex_lock(&start_lock);
        ready_count = 0;
        round_seq = r;
        pthread_cond_broadcast(&start_cond);
        pthread_mutex_unlock(&start_lock);

        /* Also race watch_protect and prepare_write on alternating rounds. */
        if ((r & 3) == 0)
            host_memory_watch_protect(target_guest_addr, HALO_MACOS_PAGE);
        else if ((r & 7) == 5)
            host_memory_watch_prepare_write(target_guest_addr, HALO_MACOS_PAGE);

        pthread_mutex_lock(&start_lock);
        while (ready_count < WRITER_THREADS)
            pthread_cond_wait(&start_cond, &start_lock);
        pthread_mutex_unlock(&start_lock);

        uint32_t gen = host_memory_watch_generation(target_guest_addr, HALO_MACOS_PAGE);
        assert(gen > prev_gen);
        prev_gen = gen;
    }

    pthread_mutex_lock(&start_lock);
    stop_flag = 1;
    pthread_cond_broadcast(&start_cond);
    pthread_mutex_unlock(&start_lock);
    for (unsigned i = 0; i < WRITER_THREADS; i++)
        pthread_join(threads[i], NULL);

    assert(total_writes == (uint64_t)WRITER_THREADS * ROUNDS * 16u);
    printf("stress-ok writes=%llu gen=%u\n", (unsigned long long)total_writes, prev_gen);
    return 0;
}
'''


METAL_HOST_GPU_MM = r'''
#include "host_metal.mm"
#include <atomic>
#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <thread>

@interface TestMetalLayer : CAMetalLayer
@property(nonatomic) BOOL forceNilDrawable;
@property(nonatomic) BOOL forceZeroDrawableSize;
@property(nonatomic) NSUInteger nextDrawableCalls;
@end

@implementation TestMetalLayer
- (CGSize)drawableSize {
    if (self.forceZeroDrawableSize) return CGSizeZero;
    return [super drawableSize];
}
- (id<CAMetalDrawable>)nextDrawable {
    self.nextDrawableCalls++;
    if (self.forceNilDrawable) return nil;
    return [super nextDrawable];
}
@end

static TestMetalLayer *test_layer;

extern "C" {
struct host_guest_image host_image;
void *host_sdl_native_metal_layer(uint32_t window) {
    return window == 1 ? (__bridge void *)test_layer : nullptr;
}
void host_sdl_native_metal_release(void) {}
int host_linux_errno(int value) { return value; }
void host_logf(int priority, const char *format, ...) {
    (void)priority;
    va_list args;
    va_start(args, format);
    vfprintf(stderr, format, args);
    va_end(args);
    fputc('\n', stderr);
}
}

static void require(bool ok, const char *msg) {
    if (!ok) throw std::runtime_error(msg);
}

static constexpr uint32_t base_addr = 0x88000000u;
static constexpr uint32_t reply_addr = base_addr;
static constexpr uint32_t readback_addr = base_addr + 0x10000u;
static constexpr uint32_t packet_addr = base_addr + 0x40000u;

struct PacketBuilder {
    std::vector<uint8_t> bytes = std::vector<uint8_t>(sizeof(halo_metal_packet), 0);
    uint64_t sequence;
    uint32_t count = 0;
    explicit PacketBuilder(uint64_t seq) : sequence(seq) {}
    template<class T> void append(T cmd) {
        cmd.command.byte_size = sizeof(cmd);
        size_t pos = bytes.size();
        bytes.resize(pos + sizeof(cmd), 0);
        memcpy(bytes.data() + pos, &cmd, sizeof(cmd));
        count++;
    }
    void append_raw(halo_metal_command cmd) {
        cmd.byte_size = sizeof(cmd);
        size_t pos = bytes.size();
        bytes.resize(pos + sizeof(cmd), 0);
        memcpy(bytes.data() + pos, &cmd, sizeof(cmd));
        count++;
    }
    uint32_t payload(const void *data, size_t size) {
        bytes.resize((bytes.size() + 15u) & ~size_t(15u), 0);
        uint32_t offset = (uint32_t)bytes.size();
        bytes.resize(offset + size, 0);
        if (data) memcpy(bytes.data() + offset, data, size);
        return offset;
    }
    void append_sample_program(halo_metal_ref ref) {
        static const std::string msl = R"MSL(#include <metal_stdlib>
using namespace metal;
struct V { float4 position [[position]]; float2 uv; };
vertex V xgpu_vertex(uint id [[vertex_id]]) {
    const float2 p[3] = {float2(-1,-1), float2(3,-1), float2(-1,3)};
    const float2 uv[3] = {float2(0,1), float2(2,1), float2(0,-1)};
    return {float4(p[id], 0, 1), uv[id]};
}
fragment float4 xgpu_fragment(V in [[stage_in]], texture2d<float> t0 [[texture(0)]], sampler s0 [[sampler(0)]]) {
    float4 c = t0.sample(s0, in.uv, level(0));
    return float4(c.b, c.g, c.r, 1.0);
}
)MSL";
        halo_metal_program cmd{};
        cmd.command.opcode = HALO_METAL_CREATE_PROGRAM;
        cmd.resource = ref;
        size_t start = bytes.size();
        bytes.resize(start + sizeof(cmd), 0);
        cmd.vertex_source_offset = payload(msl.data(), msl.size());
        cmd.vertex_source_size = (uint32_t)msl.size();
        cmd.fragment_source_offset = payload(msl.data(), msl.size());
        cmd.fragment_source_size = (uint32_t)msl.size();
        bytes.resize((bytes.size() + 7u) & ~size_t(7u), 0);
        cmd.command.byte_size = (uint32_t)(bytes.size() - start);
        memcpy(bytes.data() + start, &cmd, sizeof(cmd));
        count++;
    }
    void append_sample_draw(halo_metal_ref prog, halo_metal_ref color, halo_metal_ref tex0,
                            uint32_t w, uint32_t h, uint32_t sc_x, uint32_t sc_y, uint32_t sc_w, uint32_t sc_h) {
        halo_metal_draw cmd{};
        cmd.command.opcode = HALO_METAL_DRAW;
        cmd.program = prog;
        cmd.color = color;
        cmd.textures[0] = tex0;
        cmd.samplers[0].address_u = cmd.samplers[0].address_v = cmd.samplers[0].address_w = 2;
        cmd.samplers[0].max_anisotropy = 1;
        cmd.vertex_count = cmd.index_count = 3;
        cmd.primitive = MTLPrimitiveTypeTriangle;
        auto &s = cmd.state;
        s.color_write_mask = 15;
        s.blend_source = 2; s.blend_destination = 1; s.blend_operation = 1;
        s.depth_compare = s.stencil_compare = 8;
        s.stencil_fail = s.stencil_depth_fail = s.stencil_pass = 1;
        s.viewport[2] = (float)w; s.viewport[3] = (float)h; s.viewport[5] = 1.0f;
        s.scissor[0] = sc_x; s.scissor[1] = sc_y; s.scissor[2] = sc_w; s.scissor[3] = sc_h;
        size_t start = bytes.size();
        bytes.resize(start + sizeof(cmd), 0);
        cmd.vertices_offset = payload(nullptr, 3 * HaloMetalVertexStride);
        const uint32_t indices[] = {0, 1, 2};
        cmd.indices_offset = payload(indices, sizeof(indices));
        cmd.vertex_uniforms_offset = payload(nullptr, HaloMetalVertexUniformSize);
        cmd.pixel_uniforms_offset = payload(nullptr, HaloMetalPixelUniformSize);
        bytes.resize((bytes.size() + 7u) & ~size_t(7u), 0);
        cmd.command.byte_size = (uint32_t)(bytes.size() - start);
        memcpy(bytes.data() + start, &cmd, sizeof(cmd));
        count++;
    }
    int submit() {
        halo_metal_packet h{HALO_METAL_MAGIC, HALO_METAL_ABI_VERSION, (uint32_t)bytes.size(), count, sequence};
        memcpy(bytes.data(), &h, sizeof(h));
        memcpy(guest_pointer(packet_addr), bytes.data(), bytes.size());
        return host_metal_submit(packet_addr, (uint32_t)bytes.size(), reply_addr, sizeof(halo_metal_reply));
    }
};

static std::vector<uint8_t> readback_rgba(uint32_t id, uint32_t gen, uint32_t w, uint32_t h) {
    uint32_t size = w * h * 4;
    int st = host_metal_readback(id, gen, HALO_METAL_COLOR, readback_addr, size, reply_addr, sizeof(halo_metal_reply));
    require(st == HALO_METAL_OK, "readback failed");
    std::vector<uint8_t> out(size);
    memcpy(out.data(), guest_pointer(readback_addr), size);
    return out;
}

static bool pixel_is_bgra(const std::vector<uint8_t> &buf, uint32_t w, uint32_t x, uint32_t y,
                          uint8_t b, uint8_t g, uint8_t r, uint8_t a) {
    size_t off = (size_t(y) * w + x) * 4;
    return buf[off] == b && buf[off + 1] == g && buf[off + 2] == r && buf[off + 3] == a;
}

static halo_metal_clear make_clear(halo_metal_ref color, halo_metal_ref depth, uint32_t planes,
                                   uint32_t x, uint32_t y, uint32_t w, uint32_t h,
                                   float r, float g, float b, float a, float d = 1.0f, uint32_t stencil = 0) {
    halo_metal_clear c{};
    c.command.opcode = HALO_METAL_CLEAR;
    c.color = color;
    c.depth_stencil = depth;
    c.planes = planes;
    c.x = x; c.y = y; c.width = w; c.height = h;
    c.rgba[0] = r; c.rgba[1] = g; c.rgba[2] = b; c.rgba[3] = a;
    c.depth = d;
    c.stencil = stencil;
    return c;
}

int main() {
    @autoreleasepool {
        try {
            require(host_memory_initialize(base_addr, 0x200000) == 0, "memory init");

            // 1. Windowed init: sRGB colorspace + framebufferOnly = YES + transient drawable skips
            test_layer = [TestMetalLayer layer];
            test_layer.drawableSize = CGSizeMake(64, 48);
            require(host_metal_initialize(1, 0, reply_addr, sizeof(halo_metal_reply)) == HALO_METAL_OK, "windowed init");
            context.metrics.enabled = true;

            require(test_layer.framebufferOnly == YES, "layer.framebufferOnly must be YES");
            require(test_layer.colorspace != NULL, "layer.colorspace must be set");
            CFStringRef cs_name = CGColorSpaceCopyName(test_layer.colorspace);
            require(cs_name && CFEqual(cs_name, kCGColorSpaceSRGB), "layer.colorspace must be sRGB");

            uint64_t seq = 1;
            {
                PacketBuilder p(seq++);
                halo_metal_create c{{HALO_METAL_CREATE_TEXTURE, 0}, {1, 1}, HALO_METAL_BGRA8, 64, 48, 0};
                p.append(c);
                p.append(make_clear({1, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 64, 48, 1.0f, 0.0f, 0.0f, 1.0f));
                require(p.submit() == HALO_METAL_OK, "seed texture 1");
            }

            // Minimized (0x0 drawableSize) with PRESENT_SCALED -> skips cleanly without poisoning
            test_layer.forceZeroDrawableSize = YES;
            test_layer.nextDrawableCalls = 0;
            {
                PacketBuilder p(seq++);
                p.append(make_clear({1, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 64, 48, 0.0f, 1.0f, 0.0f, 1.0f));
                halo_metal_present_scaled ps{{HALO_METAL_PRESENT_SCALED, 0}, {1, 1}, 0, 0};
                p.append(ps);
                require(p.submit() == HALO_METAL_OK, "0x0 present_scaled must succeed");
                require(!context.poisoned, "0x0 present_scaled must not poison");
                require(test_layer.nextDrawableCalls == 0, "0x0 should skip before nextDrawable");
            }
            // Earlier clear in same packet still committed cleanly
            auto px = readback_rgba(1, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 0, 0, 0, 255, 0, 255), "prior clear committed despite skipped present");

            // Minimized (0x0) with HALO_METAL_PRESENT -> skips cleanly without poisoning
            {
                PacketBuilder p(seq++);
                halo_metal_present pr{{HALO_METAL_PRESENT, 0}, {1, 1}};
                p.append(pr);
                require(p.submit() == HALO_METAL_OK, "0x0 present must succeed");
                require(!context.poisoned, "0x0 present must not poison");
            }

            // nil nextDrawable (screen lock / Mission Control) -> skips cleanly
            test_layer.forceZeroDrawableSize = NO;
            test_layer.drawableSize = CGSizeMake(64, 48);
            test_layer.forceNilDrawable = YES;
            {
                PacketBuilder p(seq++);
                halo_metal_present_scaled ps{{HALO_METAL_PRESENT_SCALED, 0}, {1, 1}, 0, 0};
                p.append(ps);
                require(p.submit() == HALO_METAL_OK, "nil drawable must succeed");
                require(!context.poisoned, "nil drawable must not poison");
                require(context.presentation_skipped_logged, "skip logged once");
            }

            // Narrow degenerate aspect (1x1000 with 64x48 -> height = 1*48/64 = 0) -> skips cleanly
            test_layer.forceNilDrawable = NO;
            test_layer.drawableSize = CGSizeMake(1, 1000);
            {
                PacketBuilder p(seq++);
                halo_metal_present_scaled ps{{HALO_METAL_PRESENT_SCALED, 0}, {1, 1}, 0, 0};
                p.append(ps);
                require(p.submit() == HALO_METAL_OK, "narrow aspect must succeed");
                require(!context.poisoned, "narrow aspect must not poison");
            }

            // Full-drawable (MTLLoadActionDontCare), letterboxed (MTLLoadActionClear), and exact PRESENT
            // all pass under framebufferOnly = YES + MTL_DEBUG_LAYER=1
            test_layer.drawableSize = CGSizeMake(64, 48);
            {
                PacketBuilder p(seq++);
                halo_metal_present_scaled ps{{HALO_METAL_PRESENT_SCALED, 0}, {1, 1}, 0, 0};
                p.append(ps);
                require(p.submit() == HALO_METAL_OK, "full aspect present_scaled");
                require(!context.poisoned && !context.presentation_skipped_logged, "skip flag cleared on recovery");
            }
            test_layer.drawableSize = CGSizeMake(96, 48);
            {
                PacketBuilder p(seq++);
                halo_metal_present_scaled ps{{HALO_METAL_PRESENT_SCALED, 0}, {1, 1}, 0, 0};
                p.append(ps);
                require(p.submit() == HALO_METAL_OK, "letterboxed present_scaled");
            }
            test_layer.drawableSize = CGSizeMake(64, 48);
            {
                PacketBuilder p(seq++);
                halo_metal_present pr{{HALO_METAL_PRESENT, 0}, {1, 1}};
                p.append(pr);
                require(p.submit() == HALO_METAL_OK, "exact HALO_METAL_PRESENT with framebufferOnly=YES");
            }

            // 2. CoW full COPY_SUBRESOURCE aliasing + exact readback + partial detach + delete + rejection
            {
                PacketBuilder p(seq++);
                halo_metal_create c2{{HALO_METAL_CREATE_TEXTURE, 0}, {2, 1}, HALO_METAL_BGRA8, 64, 48, 0};
                p.append(c2);
                p.append(make_clear({1, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 64, 48, 1.0f, 0.0f, 0.0f, 1.0f));
                halo_metal_copy_subresource cp{{HALO_METAL_COPY_SUBRESOURCE, 0}, {1, 1}, {2, 1},
                                               0, 0, 0, 0, 0, 0, 0, 0, 64, 48, HALO_METAL_COLOR, 0};
                p.append(cp);
                require(p.submit() == HALO_METAL_OK, "CoW alias copy_subresource");
            }
            require(context.textures.at(1).object == context.textures.at(2).object, "CoW must alias object");
            require(context.textures.at(1).cow_peer == 2 && context.textures.at(2).cow_peer == 1, "CoW peers");
            require(context.textures.at(1).cow_spare != nil, "CoW spare saved");
            require(context.metrics.subresource_copies == 0, "CoW alias must perform 0 GPU blits");
            px = readback_rgba(2, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 10, 10, 0, 0, 255, 255), "history reads exact RED");

            // Full clear of back detaches onto cow_spare with 0 blits, leaving history RED
            {
                PacketBuilder p(seq++);
                p.append(make_clear({1, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 64, 48, 0.0f, 1.0f, 0.0f, 1.0f));
                require(p.submit() == HALO_METAL_OK, "CoW full clear detach");
            }
            require(context.textures.at(1).cow_peer == 0 && context.textures.at(2).cow_peer == 0, "detached");
            require(context.textures.at(1).object != context.textures.at(2).object, "distinct objects after detach");
            require(context.metrics.subresource_copies == 0, "full clear detach must perform 0 GPU blits");
            px = readback_rgba(1, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 10, 10, 0, 255, 0, 255), "back is GREEN");
            px = readback_rgba(2, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 10, 10, 0, 0, 255, 255), "history stayed RED");

            // Re-pair (both GREEN), then partial clear of back materializes 1 blit and preserves outside pixels
            {
                PacketBuilder p(seq++);
                halo_metal_copy_subresource cp{{HALO_METAL_COPY_SUBRESOURCE, 0}, {1, 1}, {2, 1},
                                               0, 0, 0, 0, 0, 0, 0, 0, 64, 48, HALO_METAL_COLOR, 0};
                p.append(cp);
                p.append(make_clear({1, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 32, 24, 0.0f, 0.0f, 1.0f, 1.0f));
                require(p.submit() == HALO_METAL_OK, "CoW partial clear materialize");
            }
            require(context.metrics.subresource_copies == 1, "partial clear must materialize exactly 1 blit");
            px = readback_rgba(2, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 5, 5, 0, 255, 0, 255), "history stayed GREEN at (5,5)");
            px = readback_rgba(1, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 5, 5, 255, 0, 0, 255), "back top-left is BLUE");
            require(pixel_is_bgra(px, 64, 40, 30, 0, 255, 0, 255), "back bottom-right preserved GREEN");

            // 3. Cached clear MTLDepthStencilState reuse across all 4 (depth, stencil) plane combinations
            {
                PacketBuilder p(seq++);
                halo_metal_create_ex d{{HALO_METAL_CREATE_TEXTURE_EX, 0}, {3, 1}, HALO_METAL_DEPTH32_STENCIL8,
                                       64, 48, 1, HALO_METAL_TEXTURE_2D, 1, HALO_METAL_RENDER_TARGET, 0};
                p.append(d);
                p.append(make_clear({0, 0}, {3, 1}, HALO_METAL_DEPTH | HALO_METAL_STENCIL, 0, 0, 64, 48,
                                    0, 0, 0, 0, 1.0f, 0));
                // Partial clears covering all 4 depth/stencil combinations: 0 (color), 1 (depth), 2 (stencil), 3 (both)
                uint32_t plane_sets[] = {HALO_METAL_COLOR, HALO_METAL_DEPTH, HALO_METAL_STENCIL,
                                         HALO_METAL_DEPTH | HALO_METAL_STENCIL};
                for (int round = 0; round < 2; round++) {
                    for (uint32_t planes : plane_sets) {
                        p.append(make_clear((planes & HALO_METAL_COLOR) ? halo_metal_ref{1, 1} : halo_metal_ref{0, 0},
                                            (planes & 6) ? halo_metal_ref{3, 1} : halo_metal_ref{0, 0},
                                            planes, 0, 0, 16, 16, 0.5f, 0.5f, 0.5f, 1.0f, 0.5f, 7));
                    }
                }
                require(p.submit() == HALO_METAL_OK, "partial clears for depth/stencil state cache");
            }
            id<MTLDepthStencilState> saved_states[4];
            for (int k = 0; k < 4; k++) {
                require(context.clear_depth_states[k] != nil, "clear depth state cached");
                saved_states[k] = context.clear_depth_states[k];
            }
            // One more partial clear verifies pointer identity (reused, never recreated)
            {
                PacketBuilder p(seq++);
                p.append(make_clear({0, 0}, {3, 1}, HALO_METAL_DEPTH | HALO_METAL_STENCIL, 0, 0, 8, 8,
                                    0, 0, 0, 0, 0.25f, 3));
                require(p.submit() == HALO_METAL_OK, "repeat partial clear");
            }
            for (int k = 0; k < 4; k++)
                require(context.clear_depth_states[k] == saved_states[k], "cached depth state reused");

            // 4. ResourceOverlay atomic rejection (including CoW pairing + create/delete/recreate same ID)
            {
                PacketBuilder p(seq++);
                halo_metal_copy_subresource cp{{HALO_METAL_COPY_SUBRESOURCE, 0}, {1, 1}, {2, 1},
                                               0, 0, 0, 0, 0, 0, 0, 0, 64, 48, HALO_METAL_COLOR, 0};
                p.append(cp);
                require(p.submit() == HALO_METAL_OK, "pair 1 and 2 before rejection test");
            }
            id<MTLTexture> paired_obj = context.textures.at(1).object;
            {
                PacketBuilder p(seq); // Intentionally failing packet (do not advance seq)
                halo_metal_create c50{{HALO_METAL_CREATE_TEXTURE, 0}, {50, 1}, HALO_METAL_BGRA8, 8, 8, 0};
                p.append(c50);
                p.append(make_clear({1, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 64, 48, 1, 1, 1, 1));
                halo_metal_delete del2{{HALO_METAL_DELETE_TEXTURE, 0}, {2, 1}};
                p.append(del2);
                halo_metal_create rec2{{HALO_METAL_CREATE_TEXTURE, 0}, {2, 2}, HALO_METAL_BGRA8, 8, 8, 0};
                p.append(rec2);
                halo_metal_command bad{UINT32_MAX, sizeof(halo_metal_command)};
                p.append_raw(bad);
                require(p.submit() == HALO_METAL_UNSUPPORTED, "invalid late command must reject");
            }
            require(!context.poisoned, "rejected packet must not poison");
            require(!context.textures.count(50) && !context.generations.count(50), "overlay create rolled back");
            require(context.textures.at(2).generation == 1, "overlay delete+recreate rolled back");
            require(context.textures.at(1).object == paired_obj && context.textures.at(1).cow_peer == 2 &&
                    context.textures.at(2).cow_peer == 1, "overlay CoW detach rolled back");

            // 4b. CoW + HALO_METAL_DRAW sampling paired history:
            // (a) Full CLEAR + fused DRAW into back while sampling history -> 0 GPU blits!
            // (b) Direct partial DRAW into paired back (no clear) sampling history -> 1 blit + zero Metal hazard!
            const uint64_t copies_before_draw = context.metrics.subresource_copies;
            {
                PacketBuilder p(seq++);
                p.append_sample_program({1, 1});
                // Texture 1 & 2 are currently paired (holding BLUE at (20,20) and GREEN at (40,30))
                p.append(make_clear({1, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 64, 48, 0, 0, 0, 1));
                p.append_sample_draw({1, 1}, {1, 1}, {2, 1}, 64, 48, 0, 0, 64, 48);
                require(p.submit() == HALO_METAL_OK, "CoW fused clear + draw sampling history");
            }
            require(context.metrics.subresource_copies == copies_before_draw,
                    "fused clear + draw must detach onto cow_spare with 0 blits");
            // Shader swaps R <-> B, so BLUE at (20,20) in history becomes RED in back!
            px = readback_rgba(1, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 20, 20, 0, 0, 255, 255), "back sampled history BLUE -> RED");
            px = readback_rgba(2, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 20, 20, 255, 0, 0, 255), "history stayed BLUE");

            // Re-pair (both now RED at (20,20)), then draw WITHOUT clear directly into paired back sampling history
            {
                PacketBuilder p(seq++);
                halo_metal_copy_subresource cp{{HALO_METAL_COPY_SUBRESOURCE, 0}, {1, 1}, {2, 1},
                                               0, 0, 0, 0, 0, 0, 0, 0, 64, 48, HALO_METAL_COLOR, 0};
                p.append(cp);
                p.append_sample_draw({1, 1}, {1, 1}, {2, 1}, 64, 48, 0, 0, 32, 32);
                require(p.submit() == HALO_METAL_OK, "CoW direct partial draw sampling paired history");
            }
            require(context.metrics.subresource_copies == copies_before_draw + 1,
                    "direct draw on paired back must materialize exactly 1 blit");
            px = readback_rgba(1, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 20, 20, 255, 0, 0, 255), "back (20,20) swapped RED -> BLUE");
            require(pixel_is_bgra(px, 64, 40, 30, 0, 255, 0, 255), "back outside scissor preserved GREEN");
            px = readback_rgba(2, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 20, 20, 0, 0, 255, 255), "history stayed RED at (20,20)");

            // Re-pair (both BLUE at (20,20)) and delete texture 1 while paired with 2: history (2) must stay intact
            {
                PacketBuilder p(seq++);
                halo_metal_copy_subresource cp{{HALO_METAL_COPY_SUBRESOURCE, 0}, {1, 1}, {2, 1},
                                               0, 0, 0, 0, 0, 0, 0, 0, 64, 48, HALO_METAL_COLOR, 0};
                p.append(cp);
                halo_metal_delete del1{{HALO_METAL_DELETE_TEXTURE, 0}, {1, 1}};
                p.append(del1);
                require(p.submit() == HALO_METAL_OK, "delete paired back texture");
            }
            require(!context.textures.count(1) && context.textures.at(2).cow_peer == 0 &&
                    context.textures.at(2).cow_spare == nil, "delete unlinks peer");
            px = readback_rgba(2, 1, 64, 48);
            require(pixel_is_bgra(px, 64, 20, 20, 255, 0, 0, 255), "history preserved BLUE at (20,20) after deleting back");
            require(pixel_is_bgra(px, 64, 40, 30, 0, 255, 0, 255), "history preserved GREEN at (40,30) after deleting back");

            host_metal_shutdown();

            // 5. Async submit + background pause/drain (both worker thread and main-thread CFRunLoop wakeup)
            test_layer = [TestMetalLayer layer];
            test_layer.drawableSize = CGSizeMake(32, 32);
            require(host_metal_initialize(1, HALO_METAL_ENABLE_ASYNC_SUBMIT, reply_addr, sizeof(halo_metal_reply)) == HALO_METAL_OK,
                    "async init");
            seq = 1;
            {
                PacketBuilder p(seq++);
                halo_metal_create c{{HALO_METAL_CREATE_TEXTURE, 0}, {10, 1}, HALO_METAL_BGRA8, 32, 32, 0};
                p.append(c);
                p.append(make_clear({10, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 32, 32, 0.0f, 0.0f, 1.0f, 1.0f));
                require(p.submit() == HALO_METAL_OK, "async seed packet");
            }
            host_metal_set_backgrounded(1);
            require(host_metal_is_backgrounded() == 1, "background flag set");
            require(context.pending.empty(), "background pause must drain pending GPU command buffers");

            // Worker thread blocks while backgrounded, then completes cleanly on resume
            std::atomic<bool> worker_finished{false};
            int worker_status = -999;
            std::thread worker([&] {
                PacketBuilder p(seq++);
                p.append(make_clear({10, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 32, 32, 1.0f, 1.0f, 0.0f, 1.0f));
                worker_status = p.submit();
                worker_finished.store(true, std::memory_order_release);
            });
            std::this_thread::sleep_for(std::chrono::milliseconds(60));
            require(!worker_finished.load(std::memory_order_acquire), "worker submit must pause while backgrounded");
            host_metal_set_backgrounded(0);
            worker.join();
            require(worker_status == HALO_METAL_OK, "worker submit succeeded after resume");
            px = readback_rgba(10, 1, 32, 32);
            require(pixel_is_bgra(px, 32, 0, 0, 0, 255, 255, 255), "worker yellow clear verified");

            // Main thread submit while backgrounded wakes via CFRunLoopWakeUp without deadlocking
            host_metal_set_backgrounded(1);
            std::thread resumer([&] {
                std::this_thread::sleep_for(std::chrono::milliseconds(50));
                host_metal_set_backgrounded(0);
            });
            {
                PacketBuilder p(seq++);
                p.append(make_clear({10, 1}, {0, 0}, HALO_METAL_COLOR, 0, 0, 32, 32, 0.0f, 1.0f, 1.0f, 1.0f));
                require(p.submit() == HALO_METAL_OK, "main thread submit resumed without deadlock");
            }
            resumer.join();
            px = readback_rgba(10, 1, 32, 32);
            require(pixel_is_bgra(px, 32, 0, 0, 255, 255, 0, 255), "main thread cyan clear verified");

            host_metal_shutdown();

            printf("{\"transient_drawable\":true,\"srgb_framebuffer_only\":true,\"cow_aliasing\":true,"
                   "\"clear_depth_state_cache\":true,\"overlay_atomic_rejection\":true,\"background_pause_drain\":true}\n");
            return 0;
        } catch (const std::exception &e) {
            fprintf(stderr, "GPU test failed: %s\n", e.what());
            return 1;
        }
    }
}
'''


FRONTEND_LEAK_QUERY_PACING_HARNESS = r'''
#include <assert.h>
#include <limits.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "port/macos/include/halo_metal_abi.h"
#include "port/linux/src/xgpu_shader_standalone.h"
#include "port/linux/src/metal_mip_composite.h"
#include "port/linux/src/metal_render_scale.h"
#include "port/linux/src/text_hires.h"

typedef uint32_t DWORD;
typedef unsigned int UINT;
typedef unsigned long long ULONGLONG;
typedef int BOOL;
typedef int HRESULT;
#define TRUE 1
#define FALSE 0
#define S_OK 0
#define WINAPI
#define VISIBILITY_TEST_SLOTS 4096u
#define VISIBILITY_ALL_SAMPLES 1000u
#define VERTICAL_BLANK_NANOSECONDS (1000000000L / 60)

struct xgpu_texture_description {
    unsigned long format, width, height, depth, levels;
    BOOL cube_map, linear, compressed, hires, hires_coverage;
};
struct xgpu_texture_mip_layout { uint32_t unused; };
struct xgpu_texture_volume_mip_layout { uint32_t unused; };
struct vertex_shader_object { uint32_t id; };
typedef struct { DWORD Common, Data, Lock, Format, Size; } D3DSurface;
enum native_flush_reason {
    NATIVE_FLUSH_VISIBILITY_COLLECT = 0,
    NATIVE_FLUSH_VISIBILITY_READY = 1,
};

/* STRUCTS */

static struct {
    BOOL ready;
    BOOL visibility_test_active;
    struct halo_metal_ref query_scratch, query_slots[VISIBILITY_TEST_SLOTS];
    BOOL query_pending[VISIBILITY_TEST_SLOTS];
    UINT query_results[VISIBILITY_TEST_SLOTS];
    double query_logical_pixels_per_sample[VISIBILITY_TEST_SLOTS];
    D3DSurface *render_target;
} device;

static struct {
    BOOL recording;
    struct { uint32_t capabilities; } reply;
} transport;

static struct {
    uint64_t visibility_reads;
    uint64_t visibility_readback_ns;
} draw_profile;

static struct native_resource *resources, *history_sample_override, *text_atlas_resource;
static struct native_program *programs;
static BOOL texture_cache_enabled = TRUE, draw_diagnostics = FALSE, async_submit = TRUE, visibility_checkpoint_pending = FALSE;
static int interpolation_on = 1;
static uint32_t next_resource_id = 1, next_program_id = 1, next_query_id = 1;
static uint32_t resource_deletes, program_deletes, query_creates, visibility_flushes, checkpoint_flushes;
static uint64_t fake_now_ns = 1000000000ULL;
static uint64_t fake_query_result = 1;
static uint32_t last_deleted_program_id;
static unsigned char pending_cmd[256];
static uint32_t pending_bytes;

/* CACHE GLOBALS */
/* PROGRAM GLOBALS */

static uint64_t monotonic_ns(void) { return fake_now_ns; }
static int halo_interpolation_enabled(void) { return interpolation_on; }
static _Noreturn void native_fail(const char *where, int status) {
    fprintf(stderr, "native_fail(%s, %d)\n", where, status);
    abort();
}
static void require_status(const char *where, int status) { if (status) native_fail(where, status); }
static void packet_flush(enum native_flush_reason reason) {
    if (reason == NATIVE_FLUSH_VISIBILITY_COLLECT) visibility_flushes++;
    if (reason == NATIVE_FLUSH_VISIBILITY_READY) checkpoint_flushes++;
}
static void packet_begin(uint32_t bytes, const uint32_t *payloads, unsigned count) {
    (void)payloads; (void)count;
    assert(bytes <= sizeof(pending_cmd));
    pending_bytes = bytes;
}
static uint32_t command_append(const void *cmd, uint32_t bytes) {
    assert(bytes == pending_bytes);
    memcpy(pending_cmd, cmd, bytes);
    return 0;
}
static void packet_finish(void) {
    const struct halo_metal_command *c = (const void *)pending_cmd;
    if (c->opcode == HALO_METAL_DELETE_TEXTURE) resource_deletes++;
    else if (c->opcode == HALO_METAL_DELETE_PROGRAM) {
        const struct halo_metal_delete *d = (const void *)pending_cmd;
        program_deletes++;
        last_deleted_program_id = d->resource.id;
    } else if (c->opcode == HALO_METAL_CREATE_VISIBILITY) {
        query_creates++;
        assert(query_creates <= VISIBILITY_TEST_SLOTS);
    }
}
static int halo_metal_guest_readback(void *t, struct halo_metal_ref ref, uint32_t plane, void *dst, uint32_t size) {
    (void)t; (void)ref; (void)plane;
    assert(size == sizeof(uint64_t));
    memcpy(dst, &fake_query_result, sizeof(uint64_t));
    return HALO_METAL_OK;
}
static struct native_resource *target_get(D3DSurface *s) { (void)s; return NULL; }
static struct halo_metal_render_dimensions resource_dimensions(const struct native_resource *r) {
    (void)r;
    return (struct halo_metal_render_dimensions){640, 480, 640, 480, HALO_METAL_RENDER_SCALE_UNIFORM};
}

/* PRODUCTION */

static struct native_resource *add_resource(uint32_t data, uint32_t usage, BOOL hires, BOOL text_atlas, BOOL mip_comp, uint64_t used_frame) {
    struct native_resource *e = calloc(1, sizeof(*e));
    assert(e);
    e->data = data;
    e->usage = usage;
    e->description.hires = hires;
    e->text_atlas = text_atlas;
    e->mip_composite = mip_comp;
    e->hud_asset = hires && !text_atlas ? (long)data : -1;
    e->ref = (struct halo_metal_ref){next_resource_id++, 1};
    e->last_used_frame = used_frame;
    resource_insert(e);
    return e;
}

static uint32_t count_live_resources(void) {
    uint32_t n = 0;
    for (struct native_resource *e = resources; e; e = e->next)
        if (e->ref.id) n++;
    return n;
}

static void cleanup_all(void) {
    while (resources) {
        struct native_resource *next = resources->next;
        free(resources->mip_copy_cache);
        free(resources);
        resources = next;
    }
    text_atlas_resource = NULL;
    resource_cache_reset();
    while (programs) {
        struct native_program *next = programs->next;
        free(programs);
        programs = next;
    }
    memset(program_buckets, 0, sizeof(program_buckets));
    last_program = NULL;
    live_program_count = 0;
    program_use_clock = 0;
}

int main(void) {
    device.ready = TRUE;

    /* 1. Idle 30s sweep + superseded text atlas cleanup + capacity eviction under 4,096 */
    resource_cache_reset();
    struct native_resource *rt = add_resource(0x100, HALO_METAL_RENDER_TARGET, FALSE, FALSE, FALSE, 1);
    struct native_resource *hud = add_resource(0x200, HALO_METAL_SHADER_READ, TRUE, FALSE, FALSE, 1);
    struct native_resource *old_atlas = add_resource(0, HALO_METAL_SHADER_READ, TRUE, TRUE, FALSE, 1);
    struct native_resource *cur_atlas = add_resource(0, HALO_METAL_SHADER_READ, TRUE, TRUE, FALSE, 1);
    text_atlas_resource = cur_atlas;
    struct native_resource *idle_tex = add_resource(0x300, HALO_METAL_SHADER_READ, FALSE, FALSE, FALSE, 1);
    struct native_resource *idle_mip = add_resource(0x400, HALO_METAL_SHADER_READ, FALSE, FALSE, TRUE, 1);
    struct native_resource *active_tex = add_resource(0x500, HALO_METAL_SHADER_READ, FALSE, FALSE, FALSE, 1);
    (void)old_atlas; (void)idle_tex; (void)idle_mip;

    /* First sweep retires superseded old_atlas immediately and arms the 10s timer. */
    uint64_t t = 10ULL * 1000000000ULL;
    resource_cache_sweep_at(t);
    assert(resource_deletes == 1); /* old_atlas deleted */

    /* 3 more 10s intervals (30s total): keep active_tex fresh, let idle_tex & idle_mip expire. */
    for (int step = 1; step <= 4; step++) {
        active_tex->last_used_frame = texture_cache_frame;
        t += NATIVE_TEXTURE_SWEEP_NS;
        resource_cache_sweep_at(t);
    }
    assert(resource_deletes == 3); /* old_atlas + idle_tex + idle_mip */
    assert(count_live_resources() == 4); /* rt, hud, cur_atlas, active_tex */

    /* text_atlas_dispose deletes current text atlas cleanly */
    text_atlas_dispose();
    assert(text_atlas_resource == NULL && resource_deletes == 4);
    assert(count_live_resources() == 3); /* rt, hud, active_tex */

    /* Capacity-pressure eviction across 5,000 rapid textures never reaches 4,096 */
    for (uint32_t i = 0; i < 5000; i++) {
        if ((i % 250) == 0) texture_cache_frame++;
        resource_evict_if_needed();
        add_resource(0x10000u + i, HALO_METAL_SHADER_READ, FALSE, FALSE, FALSE, texture_cache_frame);
        assert(count_live_resources() < 4096u);
    }
    /* Render target and hires HUD sheet must never be evicted */
    BOOL found_rt = FALSE, found_hud = FALSE;
    for (struct native_resource *e = resources; e; e = e->next) {
        if (e == rt) found_rt = TRUE;
        if (e == hud) found_hud = TRUE;
    }
    assert(found_rt && found_hud);

    /* 2. Program cache LRU eviction at 4,096 cap */
    struct vertex_shader_object vs = {1};
    struct native_program *first_prog = NULL, *second_prog = NULL;
    for (uint32_t i = 0; i < NATIVE_PROGRAM_LIMIT; i++) {
        struct native_program *p = calloc(1, sizeof(*p));
        assert(p);
        p->vertex = &vs;
        p->ref = (struct halo_metal_ref){next_program_id++, 1};
        p->key.combiner_state[0] = i + 1;
        program_cache_insert(p);
        if (i == 0) first_prog = p;
        if (i == 1) second_prog = p;
    }
    assert(live_program_count == NATIVE_PROGRAM_LIMIT);
    /* Touch first_prog so second_prog becomes the LRU victim */
    assert(program_cache_find(first_prog->vertex, first_prog->packed_mask, &first_prog->key,
        first_prog->alpha_border_mask, first_prog->volume_border_mask, first_prog->depth_contract,
        first_prog->compact_vertices) == first_prog);
    uint32_t second_id = second_prog->ref.id;
    program_evict_oldest_if_full();
    assert(live_program_count == NATIVE_PROGRAM_LIMIT - 1);
    assert(program_deletes == 1 && last_deleted_program_id == second_id);
    assert(program_cache_find(first_prog->vertex, first_prog->packed_mask, &first_prog->key,
        first_prog->alpha_border_mask, first_prog->volume_border_mask, first_prog->depth_contract,
        first_prog->compact_vertices) == first_prog);

    /* 3. Visibility query 4,097 consecutive slots without overflow beyond 4,096 cap */
    memset(&device, 0, sizeof(device));
    device.ready = TRUE;
    query_creates = 0;
    visibility_flushes = 0;
    fake_query_result = 1;
    for (uint32_t i = 0; i < VISIBILITY_TEST_SLOTS; i++) {
        D3DDevice_BeginVisibilityTest();
        assert(D3DDevice_EndVisibilityTest(i) == S_OK);
    }
    assert(query_creates == VISIBILITY_TEST_SLOTS);
    assert(device.query_scratch.id == 0 && device.query_pending[0] == TRUE);
    /* 4,097th BeginVisibilityTest must collect slot 0 and recycle its query rather than creating #4097 */
    D3DDevice_BeginVisibilityTest();
    assert(query_creates == VISIBILITY_TEST_SLOTS);
    assert(device.query_pending[0] == FALSE && device.query_results[0] == VISIBILITY_ALL_SAMPLES);
    assert(device.query_scratch.id != 0 && device.query_slots[0].id == 0);
    assert(D3DDevice_EndVisibilityTest(1) == S_OK);
    UINT slot0_result = 0;
    assert(D3DDevice_GetVisibilityTestResult(0, &slot0_result, NULL) == S_OK);
    assert(slot0_result == VISIBILITY_ALL_SAMPLES);

    /* 4. Live interpolation toggle controls visibility checkpoint flushes */
    transport.recording = TRUE;
    async_submit = TRUE;
    visibility_checkpoint_pending = TRUE;
    interpolation_on = 0;
    checkpoint_flushes = 0;
    halo_metal_visibility_checkpoint();
    assert(checkpoint_flushes == 0 && !visibility_checkpoint_pending);
    visibility_checkpoint_pending = TRUE;
    interpolation_on = 1;
    halo_metal_visibility_checkpoint();
    assert(checkpoint_flushes == 1 && !visibility_checkpoint_pending);

    /* 5. vertical_blank_advance_deadline preserves exact 60 Hz and clamps after sleep */
    struct timespec next = {100, 0};
    struct timespec now = {100, 2000000}; /* 2ms jitter: next + 16.666ms is still > now */
    vertical_blank_advance_deadline(&next, &now);
    assert(next.tv_sec == 100 && next.tv_nsec == VERTICAL_BLANK_NANOSECONDS);
    /* Simulate a 10-minute system sleep / iOS background suspension */
    now.tv_sec = 700;
    now.tv_nsec = 500000000L;
    vertical_blank_advance_deadline(&next, &now);
    assert(next.tv_sec == 700 && next.tv_nsec == 500000000L + VERTICAL_BLANK_NANOSECONDS);

    cleanup_all();
    printf("frontend-checks-ok\n");
    return 0;
}
'''


SPARKLE_QUIT_TEST_M = r'''
#include "port/macos/native/host_menu.m"
#include <assert.h>
#include <stdio.h>

/* Stubs for non-Sparkle host dependencies of host_menu.m */
void host_sdl_release_mouse(void) {}
void host_sdl_show_game(void) {}
int host_sdl_is_fullscreen(void) { return 0; }
int host_sdl_set_fullscreen(int enabled) { (void)enabled; return 1; }
void host_sdl_request_quit(void) {}
SDL_PropertiesID SDL_GetWindowProperties(SDL_Window *window) { (void)window; return 0; }
void *SDL_GetPointerProperty(SDL_PropertiesID props, const char *name, void *default_value) { (void)props; (void)name; return default_value; }
int SDL_setenv_unsafe(const char *name, const char *value, int overwrite) { (void)name; (void)value; (void)overwrite; return 0; }

@implementation HaloPreferences
- (instancetype)initWithSupportDirectory:(NSURL *)directory { (void)directory; return [super init]; }
- (BOOL)setWindowed:(BOOL)windowed error:(NSError **)error { (void)windowed; (void)error; return YES; }
- (BOOL)selectDataRoot:(NSURL *)root iso:(NSURL *)iso error:(NSError **)error { (void)root; (void)iso; (void)error; return YES; }
- (BOOL)setCommunityDownloadsEnabled:(BOOL)enabled error:(NSError **)error { (void)enabled; (void)error; return YES; }
- (BOOL)setTimerAudioDownloadsEnabled:(BOOL)enabled error:(NSError **)error { (void)enabled; (void)error; return YES; }
- (BOOL)setReleaseChecksEnabled:(BOOL)enabled error:(NSError **)error { (void)enabled; (void)error; return YES; }
@end
@implementation HaloMapDownloads
- (instancetype)initWithSupportDirectory:(NSURL *)supportDirectory configuration:(NSDictionary *)configuration sessionConfiguration:(NSURLSessionConfiguration *)sessionConfiguration {
    (void)supportDirectory; (void)configuration; (void)sessionConfiguration; return [super init];
}
- (void)setGameDataRoot:(NSURL *)root { (void)root; }
- (void)activateForHost {}
- (void)startEnabled:(BOOL)enabled { (void)enabled; }
- (void)cancelDownloads {}
@end
@implementation HaloTimerAudio
- (instancetype)initWithSupportDirectory:(NSURL *)supportDirectory sessionConfiguration:(NSURLSessionConfiguration *)sessionConfiguration {
    (void)supportDirectory; (void)sessionConfiguration; return [super init];
}
- (void)downloadRecordings {}
- (void)cancelDownloads {}
@end
@implementation HaloReleaseUpdates
- (instancetype)initWithSourceSHA:(NSString *)sha sourceDate:(NSString *)date { (void)sha; (void)date; return [super init]; }
- (void)checkForUpdates {}
@end
BOOL HaloSupportDirectoryNeedsMigration(NSURL *support) { (void)support; return NO; }
BOOL HaloMigrateLegacySupportDirectory(NSURL *legacy, NSURL *support, void (*progress)(void *, const char *, unsigned long long, unsigned long long), void *ctx, NSError **error) {
    (void)legacy; (void)support; (void)progress; (void)ctx; (void)error; return YES;
}
BOOL HaloUpdateConfigurationIsValid(NSDictionary *info) { (void)info; return NO; }
NSURL *HaloValidateGameData(NSURL *url, NSError **error) { (void)url; (void)error; return nil; }
NSURL *HaloFindAdjacentDiscImage(NSURL *dir, NSError **error) { (void)dir; (void)error; return nil; }
NSURL *HaloImportDiscImage(NSURL *image, NSURL *supportDirectory, void (*progress)(void *, const char *, unsigned long long, unsigned long long), void *ctx, NSError **error) {
    (void)image; (void)supportDirectory; (void)progress; (void)ctx; (void)error; return nil;
}
unsigned long long HaloGameDataCopySize(NSURL *root, NSError **error) { (void)root; (void)error; return 0; }
NSURL *HaloCopyGameData(NSURL *root, NSURL *supportDirectory, void (*progress)(void *, const char *, unsigned long long, unsigned long long), void *ctx, NSError **error) {
    (void)root; (void)supportDirectory; (void)progress; (void)ctx; (void)error; return nil;
}
@implementation SPUUpdater
- (BOOL)canCheckForUpdates { return NO; }
@end
@implementation SPUStandardUpdaterController
- (instancetype)initWithStartingUpdater:(BOOL)start updaterDelegate:(id)ud userDriverDelegate:(id)udd {
    (void)start; (void)ud; (void)udd; return [super init];
}
- (void)checkForUpdates:(id)sender { (void)sender; }
@end
@implementation SUAppcastItem
@end
@implementation SPUUserUpdateState
@end

int main(void) {
    @autoreleasepool {
        menu = [[HaloMenu alloc] init];
        assert([menu respondsToSelector:@selector(updater:didFinishUpdateCycleForUpdateCheck:error:)]);
        assert([menu respondsToSelector:@selector(updater:didAbortWithError:)]);

        /* 1. Finishing an update cycle with error == nil while NOT quitting must preserve pendingInstall. */
        __block BOOL installInvoked = NO;
        menu.pendingInstall = ^{ installInvoked = YES; };
        menu.waitingForUpdate = NO;
        [menu updater:nil didFinishUpdateCycleForUpdateCheck:SPUUpdateCheckUpdates error:nil];
        assert(menu.pendingInstall != nil && !menu.waitingForUpdate);

        /* 2. Finishing with a non-nil error clears both pendingInstall and waitingForUpdate. */
        menu.waitingForUpdate = YES;
        [menu updater:nil didFinishUpdateCycleForUpdateCheck:SPUUpdateCheckUpdates
                error:[NSError errorWithDomain:@"SUSparkleErrorDomain" code:1 userInfo:nil]];
        assert(menu.pendingInstall == nil && !menu.waitingForUpdate);

        /* 3. host_menu_finish_game(0) exits its wait loop when Sparkle finishes without aborting. */
        menu.gameRunning = YES;
        menu.pendingInstall = ^{
            installInvoked = YES;
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(20 * NSEC_PER_MSEC)),
                           dispatch_get_main_queue(), ^{
                [menu updater:nil didFinishUpdateCycleForUpdateCheck:SPUUpdateCheckUpdates error:nil];
            });
        };
        host_menu_finish_game(0);
        assert(installInvoked && !menu.waitingForUpdate && menu.pendingInstall == nil);
        printf("sparkle-quit-ok\n");
    }
    return 0;
}
'''


SPARKLE_STUB_H = r'''
#import <Foundation/Foundation.h>
typedef NS_ENUM(NSInteger, SPUUpdateCheck) {
    SPUUpdateCheckUpdates = 0,
    SPUUpdateCheckUpdatesInBackground = 1,
    SPUUpdateCheckUpdateInformation = 2,
};
@interface SUAppcastItem : NSObject
@property(nonatomic, readonly, copy) NSString *displayVersionString;
@end
@interface SPUUserUpdateState : NSObject
@end
@interface SPUUpdater : NSObject
@property(nonatomic, readonly) BOOL canCheckForUpdates;
@property(nonatomic) BOOL automaticallyChecksForUpdates;
@end
@protocol SPUUpdaterDelegate <NSObject>
@optional
- (BOOL)updater:(SPUUpdater *)updater shouldPostponeRelaunchForUpdate:(SUAppcastItem *)update untilInvokingBlock:(void (^)(void))install;
- (BOOL)updater:(SPUUpdater *)updater willInstallUpdateOnQuit:(SUAppcastItem *)update immediateInstallationBlock:(void (^)(void))install;
- (void)updater:(SPUUpdater *)updater didAbortWithError:(NSError *)error;
- (void)updater:(SPUUpdater *)updater didFinishUpdateCycleForUpdateCheck:(SPUUpdateCheck)updateCheck error:(NSError *)error;
@end
@protocol SPUStandardUserDriverDelegate <NSObject>
@optional
- (BOOL)supportsGentleScheduledUpdateReminders;
- (BOOL)standardUserDriverShouldHandleShowingScheduledUpdate:(SUAppcastItem *)update andInImmediateFocus:(BOOL)focus;
- (void)standardUserDriverWillHandleShowingUpdate:(BOOL)handle forUpdate:(SUAppcastItem *)update state:(SPUUserUpdateState *)state;
@end
@interface SPUStandardUpdaterController : NSObject
@property(nonatomic, readonly) SPUUpdater *updater;
- (instancetype)initWithStartingUpdater:(BOOL)start updaterDelegate:(id)ud userDriverDelegate:(id)udd;
- (void)checkForUpdates:(id)sender;
@end
'''


@unittest.skipUnless(sys.platform == "darwin", "Requires macOS/Darwin arm64 host")
class HostMemoryConcurrentFaultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which("clang")
        if not compiler:
            raise unittest.SkipTest("clang required")
        cls.temp = tempfile.TemporaryDirectory(prefix="halo-host-memory-stress-")
        cls.addClassCleanup(cls.temp.cleanup)
        folder = Path(cls.temp.name)
        harness = folder / "stress.c"
        harness.write_text(HOST_MEMORY_STRESS_C)
        cls.binary = folder / "stress"
        built = subprocess.run(
            [compiler, "-arch", "arm64", "-mmacosx-version-min=14.0", "-O2",
             "-Wall", "-Wextra", "-Werror", "-DHALO_MACOS=1", "-D_DARWIN_C_SOURCE",
             "-I", str(ROOT / "port/macos/host"),
             "-I", str(ROOT / "port/android/include"),
             str(harness), str(ROOT / "port/macos/host/host_memory.c"),
             "-pthread", "-o", str(cls.binary)],
            capture_output=True, text=True, timeout=60)
        if built.returncode != 0:
            raise AssertionError(built.stdout + built.stderr)

    def test_concurrent_16kb_watched_page_faults_never_spurious_exit(self):
        result = subprocess.run([str(self.binary)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("stress-ok", result.stdout)

    def test_genuine_unwatched_and_unmapped_faults_still_exit_128_plus_signal(self):
        for mode in ("guard-crash", "unmapped-after-watch"):
            with self.subTest(mode=mode):
                result = subprocess.run([str(self.binary), mode], capture_output=True, text=True, timeout=20)
                self.assertIn(result.returncode, (128 + signal.SIGBUS, 128 + signal.SIGSEGV),
                              f"Expected 128+SIGBUS/SIGSEGV, got {result.returncode}: {result.stderr}")
                self.assertIn("Halo fault", result.stderr)


@unittest.skipUnless(sys.platform == "darwin", "Requires macOS Metal GPU")
class MetalHostStabilityPerfGpuTests(unittest.TestCase):
    def test_drawable_skips_srgb_cow_overlay_cache_and_background_pause(self):
        compiler = shutil.which("clang++")
        c_compiler = shutil.which("clang")
        if not compiler or not c_compiler:
            self.skipTest("clang/clang++ required")
        with tempfile.TemporaryDirectory(prefix="halo-metal-stability-gpu-") as tmp:
            folder = Path(tmp)
            memory = folder / "memory.o"
            src = folder / "gpu_probe.mm"
            binary = folder / "gpu_probe"
            src.write_text(METAL_HOST_GPU_MM)
            built = subprocess.run(
                [c_compiler, "-O2", "-DHALO_MACOS=1", "-D_DARWIN_C_SOURCE",
                 "-I", str(ROOT / "port/android/include"), "-c",
                 str(ROOT / "port/macos/host/host_memory.c"), "-o", str(memory)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            built = subprocess.run(
                [compiler, "-std=c++17", "-fobjc-arc", "-fblocks", "-O2",
                 "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-parameter",
                 "-DHALO_MACOS=1", "-D_DARWIN_C_SOURCE", "-DHALO_MACOS_NATIVE_METAL=1",
                 "-I", str(ROOT / "port/macos/host"),
                 "-I", str(ROOT / "port/android/include"),
                 str(src), str(ROOT / "port/macos/host/metal_draw_encoder.mm"), str(memory),
                 "-framework", "Foundation", "-framework", "CoreGraphics",
                 "-framework", "Metal", "-framework", "QuartzCore",
                 "-o", str(binary)],
                capture_output=True, text=True, timeout=90)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            env = os.environ.copy()
            env["MTL_DEBUG_LAYER"] = "1"
            run = subprocess.run([str(binary)], env=env, capture_output=True, text=True, timeout=90)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("Metal API Validation Enabled", run.stderr)
            self.assertNotIn("Validation Error", run.stderr)
            report = json.loads(run.stdout)
            self.assertTrue(all(report.values()), report)


class MetalFrontendLeakQueryPacingTests(unittest.TestCase):
    def test_idle_eviction_program_lru_query_4096_cap_and_vblank_clamp(self):
        compiler = shutil.which("clang")
        if not compiler:
            self.skipTest("clang required")
        source = (ROOT / "port/linux/src/d3d8_metal.c").read_text()
        res_start = source.index("struct native_resource {")
        res_struct = source[res_start:source.index("};", res_start) + 2]
        prog_start = source.index("struct native_program {")
        prog_struct = source[prog_start:source.index("};", prog_start) + 2]
        cache_start = source.index("#define NATIVE_RESOURCE_BUCKETS")
        cache_globals = source[cache_start:source.index("/* Keep the last completed", cache_start)]
        prog_g_start = source.index("#define NATIVE_PROGRAM_BUCKETS")
        prog_globals = source[prog_g_start:source.index("#define NATIVE_GEOMETRY_SLOTS", prog_g_start)]
        names = (
            "vertical_blank_advance_deadline",
            "resource_delete",
            "resource_cache_bucket",
            "hud_resource_bucket",
            "resource_cache_reset",
            "resource_cache_rebuild",
            "resource_insert",
            "resource_cache_remove",
            "resource_is_evictable",
            "resource_evict_if_needed",
            "resource_cache_sweep_at",
            "text_atlas_dispose",
            "program_matches",
            "program_hash",
            "program_cache_find",
            "program_cache_insert",
            "program_evict_oldest_if_full",
            "query_create",
            "query_collect",
            "D3DDevice_BeginVisibilityTest",
            "D3DDevice_EndVisibilityTest",
            "halo_metal_visibility_checkpoint",
            "D3DDevice_GetVisibilityTestResult",
        )
        extracted = []
        for name in names:
            slice_src = source[source.index("static void resource_cache_reset(void) {"):] if name == "resource_cache_reset" else source
            extracted.append(extract_c_function(slice_src, name))
        code = (FRONTEND_LEAK_QUERY_PACING_HARNESS
                .replace("/* STRUCTS */", res_struct + "\n" + prog_struct)
                .replace("/* CACHE GLOBALS */", cache_globals)
                .replace("/* PROGRAM GLOBALS */", prog_globals)
                .replace("/* PRODUCTION */", "\n\n".join(extracted)))
        with tempfile.TemporaryDirectory(prefix="halo-metal-frontend-checks-") as tmp:
            folder = Path(tmp)
            probe = folder / "frontend.c"
            binary = folder / "frontend"
            probe.write_text(code)
            built = subprocess.run(
                [compiler, "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                 "-Wno-unused-variable", "-Wno-unused-function",
                 "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                 "-DHALO_MACOS_NATIVE_METAL=1",
                 "-I", str(ROOT), str(probe), "-o", str(binary)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("frontend-checks-ok", run.stdout)

    def test_ios_background_observers_and_live_async_submit_contracts(self):
        ios_main = (ROOT / "port/ios/host/host_main.m").read_text()
        for notification in ("UIApplicationWillResignActiveNotification",
                             "UIApplicationDidEnterBackgroundNotification",
                             "UIApplicationDidBecomeActiveNotification"):
            self.assertIn(notification, ios_main)
        self.assertIn("host_metal_set_backgrounded(1)", ios_main)
        self.assertIn("host_metal_set_backgrounded(0)", ios_main)

        d3d8 = (ROOT / "port/linux/src/d3d8_metal.c").read_text()
        init_fn = extract_c_function(d3d8, "native_initialize")
        self.assertIn('async_submit=config_boolean("debug.metal_async_submit");', init_fn)
        self.assertNotIn('config_boolean("debug.metal_async_submit") && config_boolean("display.interpolation")', init_fn)


@unittest.skipUnless(sys.platform == "darwin", "Requires macOS Cocoa/AppKit")
class MacosSparkleQuitWaitTests(unittest.TestCase):
    def test_updater_did_finish_update_cycle_clears_waiting_for_update_without_hang(self):
        compiler = shutil.which("clang")
        if not compiler:
            self.skipTest("clang required")
        sdl_include = Path(os.environ.get("HALO_MACOS_SDL_PREFIX", "/opt/homebrew/opt/sdl3")) / "include"
        if not (sdl_include / "SDL3/SDL.h").exists():
            self.skipTest(f"SDL3 headers not found at {sdl_include}")
        with tempfile.TemporaryDirectory(prefix="halo-sparkle-quit-") as tmp:
            folder = Path(tmp)
            sparkle_dir = folder / "Sparkle"
            sparkle_dir.mkdir()
            (sparkle_dir / "Sparkle.h").write_text(SPARKLE_STUB_H)
            src = folder / "sparkle_quit.m"
            binary = folder / "sparkle_quit"
            src.write_text(SPARKLE_QUIT_TEST_M)
            built = subprocess.run(
                [compiler, "-arch", "arm64", "-mmacosx-version-min=14.0", "-O2",
                 "-fobjc-arc", "-fblocks", "-Wall", "-Wextra", "-Werror",
                 "-Wno-unused-function", "-Wno-unused-parameter",
                 "-Wno-nullability-completeness", "-Wno-incomplete-implementation",
                 "-DHALO_MACOS=1", "-D_DARWIN_C_SOURCE",
                 "-isystem", str(folder),
                 "-I", str(ROOT),
                 "-I", str(ROOT / "port/macos/host"),
                 "-I", str(ROOT / "port/macos/native"),
                 "-I", str(sdl_include),
                 str(src), "-framework", "Cocoa", "-o", str(binary)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("sparkle-quit-ok", run.stdout)


if __name__ == "__main__":
    unittest.main()
