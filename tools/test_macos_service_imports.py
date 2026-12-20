"""Execute low-heap guest service calls through the Mac import ABI.

No game assets, graphics, HTTP, installation or personal preferences are used.
"""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LLVM = Path(os.environ.get("HALO_MACOS_LLVM_BIN", "/opt/homebrew/opt/llvm@22/bin"))


@unittest.skipUnless(sys.platform == "darwin" and platform.machine() == "arm64",
                     "Apple Silicon guest execution required")
class MacServiceImportTests(unittest.TestCase):
    def test_low_guest_heap_pointers_nulls_scalars_and_returns(self):
        self.assertTrue((ROOT / "build/macos/guest_rebase.dylib").is_file(),
                        "Build the existing Mac rebase plugin before this ABI probe")
        with tempfile.TemporaryDirectory(prefix="halo-service-imports-") as temporary:
            out = Path(temporary)
            env = dict(os.environ, HALO_MACOS_LLVM_BIN=str(LLVM))

            def run(*args):
                result = subprocess.run([str(arg) for arg in args], cwd=ROOT, env=env,
                                        capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            sdl_source = (ROOT / "port/android/guest/runtime/guest_sdl.c").read_text()
            wrapper = "SDL_WindowFlags SDL_GetWindowFlags(" + sdl_source.split(
                "SDL_WindowFlags SDL_GetWindowFlags(", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
            window_source = out / "window_bridge.c"
            window_source.write_text(
                '#include "guest_host.h"\n'
                "typedef unsigned long long SDL_WindowFlags;\n"
                "typedef struct SDL_Window SDL_Window;\n" + wrapper)
            for name, source in (("guest", ROOT / "port/macos/tests/guest_services.c"),
                                 ("window_bridge", window_source)):
                run(sys.executable, "tools/macos_guest_cc.py", "--target=arm64_32-apple-watchos",
                    "-mcpu=cortex-a53", "-O2", "-fno-stack-protector", "-fno-unwind-tables",
                    "-fno-asynchronous-unwind-tables", "-Iport/android/guest/runtime",
                    "-S", source, "-o", out / (name + ".darwin.s"))
                run(sys.executable, "tools/android_asm_convert.py", out / (name + ".darwin.s"),
                    out / (name + ".s"))
            shared_imports = (ROOT / "port/android/host_imports.list").read_text().splitlines()
            self.assertIn("host_sdl_window_flags", shared_imports)
            window_import = out / "window_import.list"
            window_import.write_text("host_sdl_window_flags\n")
            run(sys.executable, "tools/android_imports.py", "--host-table", out / "imports.c",
                out / "imports.s", "port/macos/host_imports.list", window_import)
            for name in ("guest", "window_bridge", "imports"):
                run(LLVM / "clang", "--target=aarch64-linux-android", "-c", out / (name + ".s"),
                    "-o", out / (name + ".o"))
            run(ROOT / "build/macos/toolchain/bin/ld.lld", "-m", "aarch64linux", "-static", "-nostdlib",
                "-Ttext=0x88000000", "-e", "guest_test", out / "guest.o", out / "window_bridge.o",
                out / "imports.o",
                "-o", out / "guest.elf")
            symbols = {}
            for line in run(LLVM / "llvm-nm", out / "guest.elf").splitlines():
                fields = line.split()
                if len(fields) == 3:
                    symbols[fields[2]] = fields[0]
            run("clang", "-arch", "arm64", "-O2", "-Wall", "-Wextra", "-Wno-unused-parameter",
                "-DHALO_MACOS=1", "port/macos/tests/service_host.c",
                "port/macos/host/host_services.c", out / "imports.c", "-o", out / "service_host")
            output = run(out / "service_host", out / "guest.elf", symbols["__host_import_names"],
                         symbols["__host_import_table"], symbols["__host_import_count"])
            self.assertIn("guest service result=93 expected=93; native calls=11 expected=11", output)


@unittest.skipUnless(shutil.which("clang"), "clang required")
class IOSServiceStubTests(unittest.TestCase):
    def test_ios_host_forwards_maps_and_directory_but_refuses_arsenal(self):
        fixture = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
int host_halo_map_download_directory(char *, size_t);
int host_halo_map_download_request(const char *);
int host_halo_arsenal_download_request(const char *, const char *, const char *);
int host_halo_directory_http(const char *, const char *, const char *, const char *, char *, int, int *, int *);
static int directory_calls;
int halo_map_download_directory(char *out, size_t capacity) {
    if (!out || capacity < sizeof("test/maps")) return 0;
    strcpy(out, "test/maps");
    return 1;
}
int halo_map_download_request(const char *map) {
    return map && !strcmp(map, "downrush") ? 2 : 0;
}
/* Stands in for the NSURLSession client the iPhone app links. */
int halo_directory_http(const char *method, const char *url, const char *lease, const char *body,
                        char *response, int capacity, int *status, int *retry_after_seconds) {
    directory_calls++;
    assert(!strcmp(method, "PUT") && !strcmp(url, "https://fixture.invalid/v1/games/id"));
    assert(!strcmp(lease, "lease") && !strcmp(body, "{}") && capacity == 32);
    memcpy(response, "listed", 7);
    *status = 200;
    *retry_after_seconds = 7;
    return 6;
}
int main(void) {
    char output[32] = "unchanged";
    int status = 201, retry_after_seconds = 30;
    assert(host_halo_map_download_directory(output, sizeof(output)) == 1);
    assert(!strcmp(output, "test/maps"));
    assert(host_halo_map_download_directory(NULL, 0) == 0);
    assert(host_halo_map_download_request("downrush") == 2);
    assert(host_halo_map_download_request(NULL) == 0);
    assert(host_halo_arsenal_download_request("prisoner", "base", "cache") == 0);
    assert(host_halo_arsenal_download_request(NULL, NULL, NULL) == 0);
    assert(host_halo_directory_http("PUT", "https://fixture.invalid/v1/games/id", "lease", "{}",
                                   output, sizeof(output), &status, &retry_after_seconds) == 6);
    assert(directory_calls == 1 && status == 200 && retry_after_seconds == 7 && !strcmp(output, "listed"));
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="halo-ios-service-stubs-") as temporary:
            out = Path(temporary)
            source = out / "stubs.c"
            source.write_text(fixture)
            executable = out / ("stubs.exe" if sys.platform == "win32" else "stubs")
            result = subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                                     "-Wno-unused-parameter", "-DHALO_MACOS=1", "-DHALO_IOS=1",
                                     str(source), str(ROOT / "port/macos/host/host_services.c"),
                                     "-o", str(executable)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
