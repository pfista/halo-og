/* The OpenGL renderers read a lens flare's visibility count some frames after
   its test, once the GPU has finished it, so that the CPU never waits. */
#ifndef HALO_FLARE_VISIBILITY_H
#define HALO_FLARE_VISIBILITY_H

#if defined(HALO_PORT_MAXIMUM_NETWORK_PLAYERS) && (defined(__linux__) || defined(_WIN32)) && \
    !defined(HALO_MACOS) && !defined(HALO_MACOS_NATIVE_METAL)
/* Windows, Linux and Android. A count that comes late must still be its own
   flare's: the game keeps a test slot for each flare (rasterizer_lights.c),
   where the Xbox's slot is the flare's place in the frame's list, and the
   renderer says which of a slot's tests its count is from. Mac and iPhone
   read exact counts from Metal and keep the Xbox's scheme. */
#define HALO_GL_FLARE_OWNERSHIP 1
#ifndef HALO_ANDROID
/* Windows and Linux: the counts come through a query buffer (d3d8_gl.c). */
#define HALO_DESKTOP_GL_FLARE_QUERIES 1
#endif
/* Slots above these remain available for the transparent-geometry counter. */
enum { LENS_FLARE_OCCLUSION_SLOT_COUNT = 2048 };
unsigned long long xgpu_visibility_tests_ended(unsigned long index);
unsigned long long xgpu_visibility_test_counted(unsigned long index);
#endif
#endif
