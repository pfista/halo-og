#!/usr/bin/env python3
"""Build the Mac app's SDL3 from its pinned source, for the macOS the app promises.

The app can ask for no older a macOS than its libraries do, and Homebrew
gives a Mac the SDL3 built for that Mac's own macOS. An app made on macOS 27
with Homebrew's SDL3 therefore does not open on macOS 26. This builds the
release pinned in port/macos/dependencies.json with the deployment target
given there, into build/macos/sdl3, which tools/macos_build.py uses when
told to:

    python3 tools/macos_sdl.py
    export HALO_MACOS_SDL_PREFIX="$PWD/build/macos/sdl3"

Nothing is rebuilt while the pin, these options and the compiler stay the
same, so the folder can be kept from one build to the next.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/macos"
PREFIX = BUILD / "sdl3"
LIBRARY = PREFIX / "lib/libSDL3.0.dylib"
STAMP = PREFIX / "halo-sdl-build.json"
# As Homebrew builds its own: SDL's defaults, no optional library, optimised
# for size. What differs from that build is the deployment target.
RELEASE_FLAGS = "-Os -DNDEBUG"
OPTIONS = ["-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_OSX_ARCHITECTURES=arm64", "-DCMAKE_INSTALL_LIBDIR=lib",
           "-DCMAKE_FIND_FRAMEWORK=LAST", "-DCMAKE_C_FLAGS_RELEASE=" + RELEASE_FLAGS,
           "-DCMAKE_OBJC_FLAGS_RELEASE=" + RELEASE_FLAGS, "-DSDL_SHARED=ON", "-DSDL_STATIC=OFF",
           "-DSDL_HIDAPI_LIBUSB=OFF", "-DSDL_TEST_LIBRARY=OFF", "-DSDL_TESTS=OFF", "-DSDL_EXAMPLES=OFF"]


def run(*args):
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def output(*args):
    return subprocess.check_output([str(arg) for arg in args], cwd=ROOT, text=True).strip()


def minimum_macos(library):
    for command in output("otool", "-l", library).split("Load command")[1:]:
        if "cmd LC_BUILD_VERSION" in command:
            return next(line.split()[1] for line in command.splitlines() if line.strip().startswith("minos "))
    raise RuntimeError(f"{library} does not state the macOS it needs")


def fetch(entry):
    archive = BUILD / "downloads" / f"SDL3-{entry['version']}.tar.gz"
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != entry["sha256"]:
        print("Downloading SDL " + entry["version"], flush=True)
        with urllib.request.urlopen(entry["url"], timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise RuntimeError("SDL archive checksum mismatch")
        archive.write_bytes(data)
    return archive


def unpack(archive, entry):
    staging = BUILD / "sdl3-source"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    with tarfile.open(archive) as package:
        for member in package.getmembers():
            if Path(member.name).is_absolute() or ".." in Path(member.name).parts:
                raise RuntimeError("Unsafe path in the SDL archive")
        if hasattr(tarfile, "data_filter"):
            package.extractall(staging, filter="data")
        else:
            # The entire official archive is pinned by SHA-256 above.
            package.extractall(staging)
    source = staging / f"SDL3-{entry['version']}"
    if not (source / "CMakeLists.txt").is_file():
        raise RuntimeError("SDL source is missing from the pinned archive")
    return source


def main():
    entry = json.loads((ROOT / "port/macos/dependencies.json").read_text())["sdl"]
    cmake = shutil.which("cmake") or "/opt/homebrew/bin/cmake"
    options = [*OPTIONS, "-DCMAKE_OSX_DEPLOYMENT_TARGET=" + entry["macos"]]
    stamp = json.dumps({"version": entry["version"], "sha256": entry["sha256"], "options": options,
                        "compiler": output("clang", "--version"), "sdk": output("xcrun", "--show-sdk-version")},
                       indent=2, sort_keys=True) + "\n"
    if LIBRARY.is_file() and STAMP.is_file() and STAMP.read_text() == stamp:
        print(f"SDL {entry['version']} for macOS {entry['macos']} is ready in {PREFIX.relative_to(ROOT)}")
        return
    source = unpack(fetch(entry), entry)
    build = BUILD / "sdl3-build"
    if build.exists():
        shutil.rmtree(build)
    # Empty the folder and keep it: it may be a link to somewhere kept between builds.
    PREFIX.mkdir(parents=True, exist_ok=True)
    for old in PREFIX.iterdir():
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old)
        else:
            old.unlink()
    run(cmake, "-S", source, "-B", build, "-G", "Ninja", "-Wno-dev", *options)
    run(cmake, "--build", build)
    run(cmake, "--install", build, "--prefix", PREFIX)
    built = minimum_macos(LIBRARY)
    if built != entry["macos"]:
        raise RuntimeError(f"SDL was built for macOS {built}, not {entry['macos']}")
    STAMP.write_text(stamp)
    print(f"Built SDL {entry['version']} for macOS {entry['macos']} in {PREFIX.relative_to(ROOT)}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"SDL build failed: {error}", file=sys.stderr)
        sys.exit(1)
