"""Focused regression and stress tests for Apple/Metal P0 stability and speed wins."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
