#!/usr/bin/env python3
"""Build the native Apple Silicon host, rebased game, and local .app bundle."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import base64
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from urllib.parse import urlparse
from xml.parsers.expat import ExpatError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.linux_build import MINIUPNPC_DEFINES, MINIUPNPC_DIR, miniupnpc_sources
from tools.macos_menu_icon import render as render_menu_icon
from tools.macos_sparkle import setup_sparkle, DIRECTORY as SPARKLE_DIRECTORY
from tools.macos_content_tools import stage_content_tools
from tools.release_discovery import ci_source_identity
from tools.halo_og_version import read_version, require_version
DEFAULT_BUILD = ROOT / "build/macos"
BUILD = DEFAULT_BUILD
LLVM = Path(os.environ.get("HALO_MACOS_LLVM_BIN", "/opt/homebrew/opt/llvm/bin"))
SDL = Path(os.environ.get("HALO_MACOS_SDL_PREFIX", "/opt/homebrew/opt/sdl3"))
APP_ICON = "AppIcon.icns"
APP_VERSION = read_version()
APP_BUILD = "11"
APP_NAME = "Halo OG"
BUNDLE_ID = "local.halo.og"
LEGACY_BUNDLE_ID = "local.halo.ce-universal"
LEGACY_APP_NAMES = ("Halo CE Universal.app",)


def run(*args):
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def require(path):
    if not path.exists():
        raise RuntimeError(f"Missing build dependency: {path}. See port/macos/README.md.")
    return path


def build_plugin():
    BUILD.mkdir(parents=True, exist_ok=True)
    require(LLVM / "llvm-config")
    flags = shlex.split(subprocess.check_output(
        [LLVM / "llvm-config", "--cxxflags", "--ldflags", "--libs", "core", "passes"], text=True))
    run(LLVM / "clang++", "-shared", "-fPIC", "port/macos/compiler/guest_rebase.cpp",
        "-o", BUILD / "guest_rebase.dylib", *flags)


def host_sources():
    sources = [source for source in sorted((ROOT / "port/macos/host").glob("*.c"))
               if source.name not in ("host_gl.c", "host_gl_bridge.c", "host_perf.c")]
    sources += sorted((ROOT / "port/macos/host").glob("*.mm"))
    sources += sorted((ROOT / "port/macos/native").glob("*.m"))
    sources += [ROOT / "port/linux/src/xiso.c", ROOT / "port/linux/src/release_discovery.c"]
    sources += miniupnpc_sources()
    sources += [BUILD / "host/host_import_table.c", ROOT / "port/macos/host/entry.s"]
    return sources


def build_host(jobs=1):
    sparkle = setup_sparkle()
    obj_dir = BUILD / "host-obj"
    obj_dir.mkdir(parents=True, exist_ok=True)
    flags = ["-arch", "arm64", "-mmacosx-version-min=14.0", "-O2", "-g", "-DHALO_MACOS=1", "-D_DARWIN_C_SOURCE",
             "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-unused-parameter",
             "-I.", "-Iport/macos/host", "-Iport/macos/native", "-Iport/android/include", "-Iport/linux/src",
             f"-I{SDL / 'include'}", "-DHALO_MACOS_NATIVE_METAL=1",
             f"-I{MINIUPNPC_DIR / 'include'}", f"-I{MINIUPNPC_DIR / 'src'}", *MINIUPNPC_DEFINES]
    objects = []
    compiles = []
    for source in host_sources():
        obj = obj_dir / (source.name + ".o")
        native_flags = ["-fobjc-arc", "-fblocks", f"-F{sparkle.parent}"] if source.suffix in (".m", ".mm") else []
        if source.suffix == ".mm": native_flags += ["-std=c++17"]
        compiles.append(("clang++" if source.suffix == ".mm" else "clang", *flags, *native_flags, "-c", source, "-o", obj))
        objects.append(obj)
    # Each source file is its own compile, so they can run side by side.
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for _ in pool.map(lambda command: run(*command), compiles):
            pass
    # The search path for SDL is for an SDL3 that names itself by @rpath, as
    # one built by tools/macos_sdl.py does; packaging takes the path out.
    run("clang++", "-arch", "arm64", "-mmacosx-version-min=14.0", *objects, f"-L{SDL / 'lib'}", "-lSDL3",
        f"-F{sparkle.parent}", "-framework", "Sparkle", "-framework", "Cocoa", "-framework", "Metal", "-framework", "QuartzCore",
        f"-Wl,-rpath,{sparkle.parent}", f"-Wl,-rpath,{SDL / 'lib'}",
        "-o", BUILD / "halo")


def package_icon(resources):
    source = require(ROOT / "port/ios/Assets.xcassets/AppIcon.appiconset/AppIcon.png")
    with tempfile.TemporaryDirectory(prefix="halo-macos-icon-") as temporary:
        iconset = Path(temporary) / "AppIcon.iconset"
        iconset.mkdir()
        images = {}
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                pixels = size * scale
                suffix = "@2x" if scale == 2 else ""
                target = iconset / f"icon_{size}x{size}{suffix}.png"
                subprocess.run(["/usr/bin/sips", "-z", str(pixels), str(pixels),
                                str(source), "--out", str(target)],
                               check=True, stdout=subprocess.DEVNULL)
                images[(size, scale)] = target.read_bytes()
        # PNG-backed ICNS representations avoid iconutil's rejection of valid
        # RGB-only iconsets on some macOS SDKs; keep the existing icon artwork.
        types = {(16, 1): b"icp4", (16, 2): b"ic11", (32, 1): b"icp5", (32, 2): b"ic12",
                 (128, 1): b"ic07", (128, 2): b"ic13", (256, 1): b"ic08", (256, 2): b"ic14",
                 (512, 1): b"ic09", (512, 2): b"ic10"}
        chunks = b"".join(types[size] + struct.pack(">I", len(png) + 8) + png for size, png in images.items())
        (resources / APP_ICON).write_bytes(b"icns" + struct.pack(">I", len(chunks) + 8) + chunks)


def minimum_macos_version(binaries):
    output = subprocess.check_output(["otool", "-l", *map(str, binaries)], text=True)
    versions = []
    for command in re.split(r"Load command \d+", output):
        field = "minos" if "cmd LC_BUILD_VERSION" in command else "version" if "cmd LC_VERSION_MIN_MACOSX" in command else None
        if field:
            match = re.search(r"^\s+" + field + r" (\d+(?:\.\d+){1,2})\s*$", command, re.MULTILINE)
            if match:
                versions.append(match[1])
    return max(["14.0", *versions], key=lambda value: tuple(map(int, value.split("."))))


def update_configuration(config):
    feed, key = config.get("feed_url"), config.get("public_update_key")
    if not feed and not key:
        return {}
    url = urlparse(feed or "")
    try:
        valid_key = len(base64.b64decode(key or "", validate=True)) == 32
    except (ValueError, TypeError):
        valid_key = False
    if url.scheme != "https" or not url.hostname or url.username or url.password or not valid_key:
        raise RuntimeError("Configure an HTTPS feed and its matching 32-byte public Ed25519 key together")
    return {"SUFeedURL": feed, "SUPublicEDKey": key, "SUEnableAutomaticChecks": True,
            "SUScheduledCheckInterval": 86400}


def package(data_root, *, sign_identity="-", release=False, update_feed=False, version=APP_VERSION, build=APP_BUILD, content_tools=None):
    require_version(version)
    configuration = json.loads((ROOT / "port/macos/release-config.json").read_text())
    if (release or update_feed) and not update_configuration(configuration):
        raise RuntimeError("Set Halo's update feed and public key before embedding them")
    if release and not sign_identity.startswith("Developer ID Application:"):
        raise RuntimeError("A release needs an explicit Developer ID Application signing identity")
    destination = BUILD / (APP_NAME + ".app")
    with tempfile.TemporaryDirectory(prefix=".halo-package-", dir=BUILD) as temporary:
        staged = Path(temporary) / destination.name
        package_into(staged, data_root, sign_identity=sign_identity, release=release, update_feed=update_feed,
                     version=version, build=build, content_tools=content_tools)
        # A fresh bundle prevents old development resources entering a release.
        # Preserve the previous build, including a running executable's inode.
        backup = None
        if destination.exists():
            backup = BUILD / "app-backups.noindex" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
            backup.mkdir(parents=True)
            destination.rename(backup / (destination.name + ".backup"))
        try:
            staged.rename(destination)
        except OSError:
            if backup:
                (backup / (destination.name + ".backup")).rename(destination)
            raise
    print(f"Built {destination}")


def package_into(app, data_root, *, sign_identity, release, version, build, update_feed=False, content_tools=None):
    require_version(version)
    contents = app / "Contents"
    macos = contents / "MacOS"
    frameworks = contents / "Frameworks"
    resources = contents / "Resources"
    for directory in (macos, frameworks, resources):
        directory.mkdir(parents=True, exist_ok=True)
    executable = macos / "halo"
    # Keep a running copy's executable inode intact during a local rebuild.
    if executable.exists():
        executable.unlink()
    shutil.copy2(BUILD / "halo", executable)
    shutil.copy2(BUILD / "halo_guest.elf", resources / "halo_guest.elf")
    shutil.copy2(ROOT / "port/macos/map-downloads.json", resources / "map-downloads.json")
    sdl = frameworks / "libSDL3.0.dylib"
    if sdl.exists():
        sdl.unlink()
    shutil.copy2(require(SDL / "lib/libSDL3.0.dylib"), sdl)
    run("install_name_tool", "-change", str(SDL / "lib/libSDL3.0.dylib"),
        "@rpath/libSDL3.0.dylib", executable)
    run("install_name_tool", "-id", "@rpath/libSDL3.0.dylib", sdl)
    run("install_name_tool", "-add_rpath", "@executable_path/../Frameworks", executable)
    sparkle_source = setup_sparkle()
    sparkle = frameworks / "Sparkle.framework"
    if sparkle.exists():
        shutil.rmtree(sparkle)
    shutil.copytree(sparkle_source, sparkle, symlinks=True)
    run("install_name_tool", "-delete_rpath", str(sparkle_source.parent), executable)
    run("install_name_tool", "-delete_rpath", str(SDL / "lib"), executable)
    # Store the independently supplied data location as a configuration file;
    # external symlinks would invalidate a strictly signed app bundle.
    data_link = resources / "GameData"
    if data_link.is_symlink():
        data_link.unlink()
    legacy_path = resources / "GameDataPath.txt"
    if data_root is not None and not release:
        legacy_path.write_text(str(require(data_root.resolve())) + "\n")
    elif legacy_path.exists():
        legacy_path.unlink()
    render_menu_icon(ROOT / "port/macos/Helmet.svg", resources / "Helmet.pdf")
    package_icon(resources)
    content_binaries = stage_content_tools(app, content_tools, sign_identity=sign_identity, release=release) if content_tools else []
    info = {
        "CFBundleExecutable": "halo", "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleName": APP_NAME, "CFBundleDisplayName": APP_NAME,
        "CFBundleIconFile": APP_ICON,
        "CFBundlePackageType": "APPL", "CFBundleShortVersionString": version,
        "CFBundleVersion": build, "LSMinimumSystemVersion": minimum_macos_version([
            executable, sdl, sparkle / "Sparkle", *content_binaries]),
        "CFBundleURLTypes": [{"CFBundleURLName": "Halo multiplayer invite",
                              # Match the shared discord.application_id default.
                              "CFBundleURLSchemes": ["halo-og", "discord-1556496882329460736"],
                              "CFBundleTypeRole": "Viewer"}],
        "NSLocalNetworkUsageDescription": "Connect to players hosting Halo multiplayer games.",
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "Local experimental Apple Silicon port",
    }
    # Only clean, matching main CI builds can compare immutable source dates.
    # A development bundle stays a manual link to this fork's release page.
    source = ci_source_identity()
    if source:
        info["HaloSourceSHA"] = source["source_sha"]
        info["HaloSourceDate"] = source["source_date"]
    configuration = json.loads((ROOT / "port/macos/release-config.json").read_text())
    if release or update_feed:
        # The feed and public key are public configuration. An ad-hoc build that
        # embeds them installs published updates without any developer identity.
        updates = update_configuration(configuration)
        if not updates:
            raise RuntimeError("Set Halo's update feed and public key before embedding them")
        if release and sign_identity == "-":
            raise RuntimeError("A release needs an explicit Developer ID Application signing identity")
        info.update(updates)
    with (contents / "Info.plist").open("wb") as stream:
        plistlib.dump(info, stream)
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                           text=True, stderr=subprocess.DEVNULL).strip()
        if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip():
            revision += " (local changes)"
    except (OSError, subprocess.CalledProcessError):
        revision = "unknown"
    guest_hash = hashlib.sha256((resources / "halo_guest.elf").read_bytes()).hexdigest()
    (resources / "BuildInfo.txt").write_text(
        f"{APP_NAME} {version} (build {build})\n"
        f"Source: {revision}\nGuest SHA-256: {guest_hash}\nRenderer: native Metal\n")
    licenses = resources / "Licenses"
    licenses.mkdir(exist_ok=True)
    for source, name in (
        (ROOT / "LICENSE.md", "Project.txt"),
        (ROOT / "libs/d3d8/LICENSE.GPL-3.0", "D3D8-GPL-3.0.txt"),
        (SDL / "share/licenses/SDL3/LICENSE.txt", "SDL3.txt"),
        (ROOT / "build/android/third_party/musl-1.2.5/COPYRIGHT", "musl.txt"),
        (ROOT / "port/third_party/kcp/LICENSE", "KCP.txt"),
        (ROOT / "port/third_party/miniupnpc/LICENSE", "miniupnpc.txt"),
        (ROOT / "port/third_party/extract-xiso/LICENSE.TXT", "extract-xiso.txt"),
        (ROOT / "port/third_party/tomlc17/LICENSE", "tomlc17.txt"),
        (ROOT / "port/third_party/mbedtls/LICENSE", "mbedtls.txt"),
        (ROOT / "port/assets/fonts/Overpass-OFL.txt", "Overpass-OFL.txt"),
        (ROOT / "port/assets/fonts/OpenCE-OFL.txt", "OpenCE-OFL.txt"),
        (ROOT / "port/assets/fonts/Newtown-LICENSE.txt", "Newtown-LICENSE.txt"),
        (ROOT / "port/assets/fonts/README.md", "fonts-README.md"),
        (ROOT / "port/third_party/stb/LICENSE", "stb-LICENSE.txt"),
        (SPARKLE_DIRECTORY / "LICENSE", "Sparkle.txt"),
    ):
        if source.exists():
            shutil.copy2(source, licenses / name)
    # Sign nested helpers before the framework and app. Development stays ad-hoc.
    signing = ["--force", "--sign", sign_identity]
    if release:
        signing += ["--options", "runtime", "--timestamp"]
    sparkle_version = sparkle / "Versions/B"
    for helper in ("XPCServices/Installer.xpc", "XPCServices/Downloader.xpc", "Autoupdate", "Updater.app"):
        run("codesign", *signing, "--preserve-metadata=entitlements", sparkle_version / helper)
    run("codesign", *signing, sparkle)
    run("codesign", *signing, sdl)
    app_signing = [*signing]
    if release:
        app_signing += ["--entitlements", ROOT / "port/macos/host.entitlements"]
    run("codesign", *app_signing, app)
    run("codesign", "--verify", "--deep", "--strict", app)


def development_app_bundles(build_root):
    """Find generated app packages without entering packages or old archives."""
    for directory, subdirectories, _ in os.walk(build_root):
        descend = []
        for name in sorted(subdirectories):
            candidate = Path(directory) / name
            if (candidate.is_symlink() or name == "app-backups.noindex" or
                    name.endswith(".app.backup")):
                continue
            if name.endswith(".app"):
                yield candidate
            else:
                descend.append(name)
        subdirectories[:] = descend


def is_halo_og_bundle(bundle, info):
    """Identify this fork, including its bundles from before the ID split."""
    if not isinstance(info, dict):
        return False
    identifier = info.get("CFBundleIdentifier")
    if identifier == BUNDLE_ID:
        return True
    if identifier != LEGACY_BUNDLE_ID:
        return False
    # Halo OG used the upstream ID before adopting its own URI. Its current
    # display name permits upgrades in place; older display names and renamed
    # development bundles need this fork's build record to establish ownership.
    if bundle.name == APP_NAME + ".app":
        return True
    try:
        with (bundle / "Contents/Resources/BuildInfo.txt").open() as stream:
            first_line = stream.readline(256)
    except (OSError, UnicodeError):
        return False
    return first_line.startswith(APP_NAME + " ")


def install_app(app, applications):
    """Stage and verify a complete app before replacing an installed copy."""
    app = require(app.resolve())
    applications = applications.expanduser().resolve()
    applications.mkdir(parents=True, exist_ok=True)
    destination = applications / app.name
    register = Path("/System/Library/Frameworks/CoreServices.framework/Frameworks/"
                    "LaunchServices.framework/Support/lsregister")

    def unregister(bundle):
        # An already-unregistered bundle returns an error. Archive it anyway;
        # the installed app's final registration below must succeed.
        subprocess.run([str(register), "-u", str(bundle)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    with tempfile.TemporaryDirectory(prefix=".halo-install-", dir=applications) as temporary:
        staged = Path(temporary) / app.name
        shutil.copytree(app, staged, symlinks=True)
        run("codesign", "--verify", "--deep", "--strict", staged)
        previous = None
        if destination.exists():
            with (destination / "Contents/Info.plist").open("rb") as stream:
                installed = plistlib.load(stream)
            if not is_halo_og_bundle(destination, installed):
                raise RuntimeError(f"Another application already exists at {destination}")
            previous = Path(tempfile.mkdtemp(prefix=".halo-previous-", dir=applications))
            unregister(destination)
            destination.rename(previous / (app.name + ".backup"))
        try:
            staged.rename(destination)
        except OSError:
            if previous:
                (previous / (app.name + ".backup")).rename(destination)
                previous.rmdir()
                run(register, "-f", destination)
            raise
    # Archive this fork's previous display name after the new app is verified
    # and installed. Preserve the old bundle and all independent user data.
    if app.name == APP_NAME + ".app":
        for legacy_name in LEGACY_APP_NAMES:
            legacy = applications / legacy_name
            info_path = legacy / "Contents/Info.plist"
            if not info_path.is_file():
                continue
            try:
                with info_path.open("rb") as stream:
                    info = plistlib.load(stream)
            except (OSError, plistlib.InvalidFileException, ValueError, ExpatError):
                continue
            if is_halo_og_bundle(legacy, info):
                archive = Path(tempfile.mkdtemp(prefix=".halo-previous-", dir=applications))
                unregister(legacy)
                legacy.rename(archive / (legacy.name + ".backup"))
    # Older installers kept launchable apps in these folders. macOS follows
    # their file identities when the installed copy is renamed to a backup.
    for prior in (path for name in dict.fromkeys((app.name, *LEGACY_APP_NAMES))
                  for path in applications.glob(".halo-previous-*/" + name)):
        try:
            with (prior / "Contents/Info.plist").open("rb") as stream:
                info = plistlib.load(stream)
        except (OSError, plistlib.InvalidFileException, ValueError, ExpatError):
            continue
        if is_halo_og_bundle(prior, info):
            unregister(prior)
            prior.rename(prior.with_name(prior.name + ".backup"))
    # Spotlight can rediscover unregistered development bundles, and launching
    # by name can then choose one of them instead of the installed version.
    # Include renamed pilots outside build/macos, and preserve unrelated app
    # packages (including their nested helpers) by checking the bundle ID.
    # Preserve generated copies outside its index with a non-app extension.
    development_root = ROOT / "build"
    development_apps = list(development_app_bundles(development_root))
    backup_root = BUILD / "app-backups.noindex" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    for development_app in development_apps:
        if development_app.resolve() == destination:
            continue
        info_path = development_app / "Contents/Info.plist"
        if not info_path.is_file():
            continue
        try:
            with info_path.open("rb") as stream:
                info = plistlib.load(stream)
        except (OSError, plistlib.InvalidFileException, ValueError, ExpatError):
            continue
        if not is_halo_og_bundle(development_app, info):
            continue
        unregister(development_app)
        backup = backup_root / development_app.relative_to(development_root)
        backup = backup.with_name(backup.name + ".backup")
        backup.parent.mkdir(parents=True, exist_ok=True)
        development_app.rename(backup)
    os.utime(destination, None)
    run(register, "-f", destination)
    run("mdimport", "-i", destination)
    print(f"Installed {destination}")
    return destination


def build_game(args):
    if not args.host_only:
        llvm_bin = DEFAULT_BUILD / "toolchain/bin"
        require(llvm_bin / "llvm-ar")
        require(llvm_bin / "ld.lld")
        configure_args = ["--macos", "--android-guest-llvm-bin", llvm_bin, "--pgo", "off"]
        if not getattr(args, "debug_guest", False):
            configure_args.append("--release")
        if args.renderer:
            configure_args += ["--macos-renderer", args.renderer]
        if args.compiler_launcher:
            configure_args += ["--compiler-launcher", args.compiler_launcher]
        run(sys.executable, "configure.py", *configure_args)
        ninja = shutil.which("ninja") or str(DEFAULT_BUILD / "toolchain/venv/bin/ninja")
        run(ninja, "-j", args.jobs, "macos_guest")
    build_host(args.jobs)


LOCAL_SIGN_IDENTITY = "Halo OG Local Dev"


def resolve_sign_identity(explicit, *, release=False):
    """Choose a local signing identity without ever touching Apple Developer certs automatically."""
    if explicit is not None:
        return explicit
    if release:
        return "-"
    env_identity = os.environ.get("HALO_MACOS_SIGN_IDENTITY", "").strip()
    if env_identity:
        return env_identity
    if shutil.which("security"):
        try:
            probe = subprocess.run(
                ["security", "find-identity", "-p", "codesigning"],
                capture_output=True, text=True, timeout=5,
            )
            if probe.returncode == 0:
                needle = f'"{LOCAL_SIGN_IDENTITY}"'
                for line in probe.stdout.splitlines():
                    if needle in line and "REVOKED" not in line and "EXPIRED" not in line:
                        print(f"Using local signing identity: {LOCAL_SIGN_IDENTITY}", flush=True)
                        return LOCAL_SIGN_IDENTITY
        except (OSError, subprocess.SubprocessError):
            pass
    return "-"


def main():
    global BUILD
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugin-only", action="store_true")
    parser.add_argument("--host-only", action="store_true")
    parser.add_argument("--renderer", choices=("metal",),
                        help="Use the isolated build/macos-metal diagnostic directory")
    parser.add_argument("--build-only", action="store_true", help="Compile without packaging or installing an app")
    parser.add_argument("--data-root", type=Path, default=ROOT / "assets")
    parser.add_argument("--no-data-path", action="store_true", help="First launch asks for independently supplied game data")
    parser.add_argument("--release", action="store_true", help="Developer ID signed, hardened runtime build; does not notarize or publish")
    parser.add_argument("--debug-guest", action="store_true",
                        help="Build the guest with checked assertions and the debug tracking heap instead of HALO_RELEASE")
    parser.add_argument("--update-feed", action="store_true",
                        help="Embed Halo's update feed and public key so this build installs published updates; --release implies it")
    parser.add_argument("--sign-identity", default=None,
                        help="Codesign identity (defaults to HALO_MACOS_SIGN_IDENTITY, "
                             f"'{LOCAL_SIGN_IDENTITY}' if present in Keychain, else ad-hoc '-')")
    parser.add_argument("--version", default=APP_VERSION,
                        help="Must match HALO_OG_VERSION in port/linux/include/halo_og_version.h")
    parser.add_argument("--build-number", default=APP_BUILD)
    parser.add_argument("--content-tools", type=Path, metavar="TOOLCHAIN_DIRECTORY",
                        help="Opt in to reviewed Invader helpers for local community package import")
    parser.add_argument("--install", nargs="?", const=Path("/Applications"), type=Path,
                        metavar="DIRECTORY", help="Install in /Applications, or the given directory, for Spotlight")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 4, 6))
    parser.add_argument("--compiler-launcher", metavar="BINARY",
                        help="A program that runs each compile of the game, such as ccache; see configure.py")
    args = parser.parse_args()
    if args.build_only and args.install:
        parser.error("--build-only cannot be combined with --install")
    BUILD = ROOT / "build/macos-metal" if args.renderer else DEFAULT_BUILD
    require_version(args.version)
    os.chdir(ROOT)
    if args.release or args.update_feed:
        if not update_configuration(json.loads((ROOT / "port/macos/release-config.json").read_text())):
            raise RuntimeError("Choose release hosting and configure the public update key first")
    sign_identity = resolve_sign_identity(args.sign_identity, release=args.release)
    if args.release and not sign_identity.startswith("Developer ID Application:"):
        raise RuntimeError("A release needs an explicit Developer ID Application signing identity")
    if args.plugin_only:
        build_plugin()
        return
    build_game(args)
    if args.build_only:
        return
    package(None if args.no_data_path or args.release else args.data_root,
            sign_identity=sign_identity, release=args.release, update_feed=args.update_feed,
            version=args.version, build=args.build_number, content_tools=args.content_tools)
    if args.install:
        install_app(BUILD / (APP_NAME + ".app"), args.install)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print(f"macOS build failed: {error}", file=sys.stderr)
        sys.exit(1)
