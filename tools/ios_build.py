#!/usr/bin/env python3
"""Build the signed-code iOS port and sideloadable .ipa; game and SDK inputs remain local."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.halo_og_version import read_version

BUILD = ROOT / 'build/ios'
IPA_FILENAME = 'Halo-OG-ios-arm64.ipa'
XCODE_FILENAME = 'Halo-OG-iOS-Xcode.zip'
APP_NAME = 'Halo OG'
EXTENDED_ADDRESSING = 'com.apple.developer.kernel.extended-virtual-addressing'
FORBIDDEN_SUFFIXES = {'.map', '.iso', '.xiso', '.xbe', '.p12', '.pfx', '.pem', '.mobileprovision'}
REQUIRED_LICENSE_FILES = (
    'Project.txt',
    'extract-xiso-LICENSE.txt',
    'Overpass-OFL.txt',
    'OpenCE-OFL.txt',
    'Newtown-LICENSE.txt',
    'README.md',
    'LICENSE',
)


def resolve_llvm_bin():
    explicit = os.environ.get('HALO_MACOS_LLVM_BIN')
    if explicit:
        return Path(explicit)
    for candidate in (Path('/opt/homebrew/opt/llvm/bin'), Path('/opt/homebrew/opt/llvm@22/bin')):
        if (candidate / 'llvm-config').is_file():
            return candidate
    return Path('/opt/homebrew/opt/llvm/bin')


def ensure_developer_dir():
    if sys.platform != 'darwin':
        return
    if 'DEVELOPER_DIR' not in os.environ and Path('/Applications/Xcode.app/Contents/Developer').is_dir():
        os.environ['DEVELOPER_DIR'] = '/Applications/Xcode.app/Contents/Developer'


def validate_build_number(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d+(?:\.\d+){0,2}', value):
        raise RuntimeError(f'Invalid iOS build number: {value!r} (expected 1-3 dot-separated integers)')
    return value


def run(*args, cwd=ROOT, **kwargs):
    subprocess.run([str(a) for a in args], cwd=cwd, check=True, **kwargs)


def build_plugin():
    llvm = resolve_llvm_bin()
    BUILD.mkdir(parents=True, exist_ok=True)
    flags = shlex.split(subprocess.check_output([llvm / 'llvm-config', '--cxxflags', '--ldflags', '--libs', 'core', 'passes'], text=True))
    run(llvm / 'clang++', '-shared', '-fPIC', 'port/macos/compiler/guest_rebase.cpp', '-o', BUILD / 'guest_rebase.dylib', *flags)


def git_source_revision(root=ROOT):
    try:
        revision = subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
        if subprocess.check_output(['git', 'status', '--porcelain'], cwd=root, text=True).strip():
            revision += ' (local changes)'
        return revision
    except (OSError, subprocess.CalledProcessError):
        return 'unknown'


def write_build_info(app, *, build_number='1', guest_path=None, version=None, revision=None):
    validate_build_number(build_number)
    version = version or read_version()
    revision = revision if revision is not None else git_source_revision()
    if guest_path is None:
        guest_path = BUILD / 'halo_guest.elf'
        if not guest_path.is_file():
            guest_path = BUILD / 'embed/guest.bin'
    guest_path = Path(guest_path)
    if not guest_path.is_file():
        raise RuntimeError(f'Missing compiled iOS guest image for BuildInfo.txt: {guest_path}')
    guest_hash = hashlib.sha256(guest_path.read_bytes()).hexdigest()
    text = (
        f'{APP_NAME} {version} (build {build_number})\n'
        f'Source: {revision}\n'
        f'Guest SHA-256: {guest_hash}\n'
        'Renderer: native Metal\n'
        'Platform: iOS arm64\n'
    )
    (Path(app) / 'BuildInfo.txt').write_text(text)
    return text


def stage_licenses(app, root=ROOT):
    # iOS uses a shallow bundle layout; a top-level Resources/ directory makes
    # codesign misclassify the app as a deep bundle. Xcode flattens
    # MACOSX_PACKAGE_LOCATION "Resources/Licenses" into Licenses/.
    licenses = Path(app) / 'Licenses'
    licenses.mkdir(parents=True, exist_ok=True)
    for source, name in (
        (root / 'LICENSE.md', 'Project.txt'),
        (root / 'port/third_party/extract-xiso/LICENSE.TXT', 'extract-xiso-LICENSE.txt'),
        (root / 'build/android/third_party/SDL3/LICENSE.txt', 'SDL3.txt'),
        (root / 'build/android/third_party/musl-1.2.5/COPYRIGHT', 'musl.txt'),
        (root / 'port/third_party/kcp/LICENSE', 'KCP.txt'),
        (root / 'port/third_party/miniupnpc/LICENSE', 'miniupnpc.txt'),
        (root / 'port/third_party/tomlc17/LICENSE', 'tomlc17.txt'),
        (root / 'port/third_party/mbedtls/LICENSE', 'mbedtls.txt'),
        (root / 'port/assets/fonts/Overpass-OFL.txt', 'Overpass-OFL.txt'),
        (root / 'port/assets/fonts/OpenCE-OFL.txt', 'OpenCE-OFL.txt'),
        (root / 'port/assets/fonts/Newtown-LICENSE.txt', 'Newtown-LICENSE.txt'),
        (root / 'port/assets/fonts/README.md', 'README.md'),
        (root / 'port/third_party/stb/LICENSE', 'LICENSE'),
    ):
        if source.is_file():
            shutil.copy2(source, licenses / name)


def _version_tuple(text):
    return tuple(int(part) for part in str(text).split('.'))


def audit_ios_app(app, *, adhoc=True, expected_sha=None, check_macho=True, expected_version=None):
    app = Path(app)
    if not app.is_dir():
        raise RuntimeError(f'Missing iOS app bundle: {app}')
    for required in ('Halo', 'Info.plist', 'Assets.car', 'BuildInfo.txt'):
        if not (app / required).is_file():
            raise RuntimeError(f'Incomplete iOS app bundle; missing {required}')
    licenses_dir = app / 'Licenses'
    for notice in REQUIRED_LICENSE_FILES:
        if not (licenses_dir / notice).is_file():
            raise RuntimeError(f'Missing required license notice in iOS bundle: Licenses/{notice}')
    app_resolved = app.resolve()
    forbidden = FORBIDDEN_SUFFIXES if adhoc else (FORBIDDEN_SUFFIXES - {'.mobileprovision'})
    for dirpath, dirnames, filenames in os.walk(app):
        current = Path(dirpath)
        for dirname in dirnames:
            if dirname == 'GameData':
                raise RuntimeError('Redistributable iOS bundle must not contain GameData')
            candidate = current / dirname
            if candidate.is_symlink():
                raise RuntimeError(f'Unexpected symlink inside iOS bundle: {candidate.relative_to(app)}')
        for filename in filenames:
            candidate = current / filename
            if candidate.is_symlink():
                raise RuntimeError(f'Unexpected symlink inside iOS bundle: {candidate.relative_to(app)}')
            if not candidate.resolve().is_relative_to(app_resolved):
                raise RuntimeError(f'Path escapes iOS bundle: {candidate.relative_to(app)}')
            if candidate.suffix.lower() in forbidden:
                raise RuntimeError(f'Forbidden file inside iOS bundle: {candidate.relative_to(app)}')

    info = plistlib.loads((app / 'Info.plist').read_bytes())
    expected_version = expected_version or read_version()
    if info.get('CFBundleExecutable') != 'Halo':
        raise RuntimeError(f"Unexpected CFBundleExecutable: {info.get('CFBundleExecutable')!r}")
    if info.get('CFBundleName') != APP_NAME or info.get('CFBundleDisplayName') != APP_NAME:
        raise RuntimeError(f"Unexpected iOS bundle display name: {info.get('CFBundleName')!r} / {info.get('CFBundleDisplayName')!r}")
    if info.get('CFBundleShortVersionString') != expected_version:
        raise RuntimeError(f"iOS bundle version {info.get('CFBundleShortVersionString')!r} != {expected_version!r}")
    validate_build_number(info.get('CFBundleVersion'))
    if info.get('LSRequiresIPhoneOS') is not True:
        raise RuntimeError('LSRequiresIPhoneOS must be true in iOS Info.plist')
    if info.get('UIDeviceFamily') not in ([1, 2], [2, 1]):
        raise RuntimeError('Halo OG must support both iPhone and iPad natively')
    if info.get('UIFileSharingEnabled') is not True or info.get('LSSupportsOpeningDocumentsInPlace') is not True:
        raise RuntimeError('iOS Info.plist must enable Files/Finder document sharing for GameData')
    minimum = _version_tuple(info.get('MinimumOSVersion', '99.0'))
    if minimum > (26, 0):
        raise RuntimeError(f"iOS app requires MinimumOSVersion {info.get('MinimumOSVersion')}; expected <= 26.0")
    schemes = {
        scheme
        for entry in info.get('CFBundleURLTypes', [])
        for scheme in entry.get('CFBundleURLSchemes', [])
    }
    if 'halo-og' not in schemes or 'halo' in schemes:
        raise RuntimeError(f'Unexpected iOS URL schemes: {sorted(schemes)}')

    build_info = (app / 'BuildInfo.txt').read_text()
    if 'Renderer: native Metal\n' not in build_info or 'Platform: iOS arm64\n' not in build_info:
        raise RuntimeError('iOS BuildInfo.txt is missing renderer or platform metadata')
    if not re.search(r'^Guest SHA-256: [0-9a-f]{64}$', build_info, re.MULTILINE):
        raise RuntimeError('iOS BuildInfo.txt is missing Guest SHA-256')
    if expected_sha is not None and f'Source: {expected_sha}\n' not in build_info:
        raise RuntimeError(f'iOS BuildInfo.txt source does not match expected SHA {expected_sha}')

    if check_macho:
        executable = app / 'Halo'
        run('lipo', executable, '-verify_arch', 'arm64')
        libraries = subprocess.check_output(['otool', '-L', str(executable)], text=True)
        if '/Metal.framework/' not in libraries or 'libEGL' in libraries or 'libGLES' in libraries:
            raise RuntimeError(f'Unexpected graphics linkage in iOS binary:\n{libraries}')
        linked = [line.split()[0] for line in libraries.splitlines()[1:] if line.strip()]
        if not linked or not all(name.startswith(('/System/Library/', '/usr/lib/')) for name in linked):
            raise RuntimeError(f'Non-system dynamic library linked in iOS binary:\n{libraries}')
        load_commands = subprocess.check_output(['otool', '-l', str(executable)], text=True)
        if 'sectname __halo\n' not in load_commands or 'segname __TEXT\n' not in load_commands:
            raise RuntimeError('iOS binary is missing embedded __TEXT,__halo code section')
        if not re.search(r'^\s*platform\s+(?:IOS|2)\s*$', load_commands, re.MULTILINE):
            raise RuntimeError('iOS binary is not built for the iphoneos platform')
        minos_match = re.search(r'^\s*minos\s+(\d+(?:\.\d+){1,2})\s*$', load_commands, re.MULTILINE)
        if not minos_match or _version_tuple(minos_match.group(1)) > (26, 0):
            raise RuntimeError(f'iOS binary minos exceeds 26.0: {minos_match.group(1) if minos_match else "missing"}')

        run('codesign', '--verify', '--deep', '--strict', app)
        entitlements_xml = subprocess.check_output(
            ['codesign', '-d', '--entitlements', ':-', str(app)],
            stderr=subprocess.DEVNULL,
        )
        entitlements = plistlib.loads(entitlements_xml) if entitlements_xml.strip() else {}
        if adhoc and EXTENDED_ADDRESSING in entitlements:
            raise RuntimeError('Redistributable iOS signature must omit Extended Virtual Addressing')
        if adhoc:
            details = subprocess.check_output(
                ['codesign', '-dvv', str(app)], stderr=subprocess.STDOUT, text=True
            )
            if 'Signature=adhoc' not in details or 'TeamIdentifier=not set' not in details:
                raise RuntimeError(f'Expected ad-hoc signature without Team ID:\n{details}')
            if re.search(r'^Authority=', details, re.MULTILINE):
                raise RuntimeError(f'Ad-hoc iOS bundle must not contain a certificate Authority:\n{details}')

    return info, build_info


def audit_ipa(ipa_path, *, adhoc=True, expected_sha=None, check_macho=True, expected_version=None,
              xcode_zip=None):
    ipa_path = Path(ipa_path)
    if xcode_zip and (not adhoc or ipa_path.resolve() == Path(xcode_zip).resolve()):
        raise RuntimeError('Use a separate output path and an ad-hoc IPA for --xcode-zip')
    if not ipa_path.is_file():
        raise RuntimeError(f'Missing IPA archive: {ipa_path}')
    forbidden = FORBIDDEN_SUFFIXES if adhoc else (FORBIDDEN_SUFFIXES - {'.mobileprovision'})
    with zipfile.ZipFile(ipa_path) as archive:
        if archive.testzip() is not None:
            raise RuntimeError(f'Corrupt IPA zip archive: {ipa_path}')
        seen = set()
        for item in archive.infolist():
            name = PurePosixPath(item.filename)
            mode = item.external_attr >> 16
            if (not item.filename or item.filename in seen or name.is_absolute()
                    or '..' in name.parts or '\\' in item.filename or ':' in item.filename
                    or stat.S_ISLNK(mode)):
                raise RuntimeError(f'Unsafe entry in IPA archive: {item.filename}')
            if 'GameData' in name.parts or name.suffix.lower() in forbidden:
                raise RuntimeError(f'Forbidden entry in IPA archive: {item.filename}')
            if not (name.parts == ('Payload',) or name.parts[:2] == ('Payload', 'Halo.app')):
                raise RuntimeError(f'Unexpected top-level entry in IPA archive: {item.filename}')
            seen.add(item.filename)
        if 'Payload/Halo.app/Halo' not in seen or 'Payload/Halo.app/Info.plist' not in seen:
            raise RuntimeError(f'IPA archive does not contain Payload/Halo.app: {ipa_path}')

        with tempfile.TemporaryDirectory(prefix='halo-ipa-audit-') as temporary:
            temp_root = Path(temporary)
            for item in archive.infolist():
                target = temp_root / item.filename
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(item) as src, target.open('wb') as dst:
                        shutil.copyfileobj(src, dst)
                    perm = (item.external_attr >> 16) & 0o777
                    if perm:
                        target.chmod(perm)
            app = temp_root / 'Payload/Halo.app'
            result = audit_ios_app(
                app,
                adhoc=adhoc,
                expected_sha=expected_sha,
                check_macho=check_macho,
                expected_version=expected_version,
            )
            if xcode_zip:
                _package_xcode(app, xcode_zip)
            return result


def _write_bundle_zip(payload, destination):
    with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        entries = [payload, *sorted(payload.rglob('*'))]
        for entry in entries:
            rel = entry.relative_to(payload.parent).as_posix()
            st = entry.lstat()
            if stat.S_ISLNK(st.st_mode):
                raise RuntimeError(f'Unexpected symlink while packaging: {rel}')
            if entry.is_dir():
                info = zipfile.ZipInfo(rel + '/')
                info.external_attr = (st.st_mode & 0xFFFF) << 16
                archive.writestr(info, b'')
            else:
                info = zipfile.ZipInfo.from_file(entry, rel)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (st.st_mode & 0xFFFF) << 16
                with entry.open('rb') as stream:
                    archive.writestr(info, stream.read(), compress_type=zipfile.ZIP_DEFLATED)


def package_ipa(app, output, *, build_number='1', adhoc=True, guest_path=None, check_macho=True):
    app = Path(app)
    output = Path(output).resolve()
    validate_build_number(build_number)
    if not app.is_dir():
        raise RuntimeError(f'Missing built iOS app bundle: {app}')
    for resource in ('MetalStartup.bin', 'map-downloads.json', 'Settings.bundle/Root.plist'):
        if not (app / resource).is_file():
            raise RuntimeError(f'Missing iOS app resource: {resource}')

    with tempfile.TemporaryDirectory(prefix='halo-ipa-stage-') as temporary:
        stage_root = Path(temporary)
        payload = stage_root / 'Payload'
        payload.mkdir()
        staged_app = payload / 'Halo.app'
        shutil.copytree(app, staged_app, symlinks=False)
        stale_game_data = staged_app / 'GameData'
        if stale_game_data.exists():
            shutil.rmtree(stale_game_data)
        if adhoc:
            provision = staged_app / 'embedded.mobileprovision'
            if provision.exists():
                provision.unlink()
            signature = staged_app / '_CodeSignature'
            if signature.exists():
                shutil.rmtree(signature)
        write_build_info(staged_app, build_number=build_number, guest_path=guest_path)
        stage_licenses(staged_app)
        if adhoc:
            frameworks_dir = staged_app / 'Frameworks'
            if frameworks_dir.is_dir():
                for framework in sorted(frameworks_dir.glob('*.framework')):
                    run('codesign', '--force', '--sign', '-', '--timestamp=none', framework)
            run('codesign', '--force', '--sign', '-', '--timestamp=none', staged_app)
        audit_ios_app(staged_app, adhoc=adhoc, check_macho=check_macho)

        output.parent.mkdir(parents=True, exist_ok=True)
        staged_ipa = output.parent / ('.' + output.name + '.tmp')
        if staged_ipa.exists():
            staged_ipa.unlink()
        try:
            _write_bundle_zip(payload, staged_ipa)
            audit_ipa(staged_ipa, adhoc=adhoc, check_macho=False)
            staged_ipa.replace(output)
        except Exception:
            if staged_ipa.exists():
                staged_ipa.unlink()
            raise
    print(f'Packaged {output}')
    return output


def _package_xcode(app, output):
    """Stage the exact audited game for the player's own Xcode signing."""
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp)
        # Finder presents the .xcodeproj bundle as a single document. Resolve
        # files via PROJECT_FILE_PATH so moving or renaming it still works.
        shutil.copyfile(ROOT / 'port/ios/personal-team.yml', root / 'project.yml')
        run('xcodegen', 'generate', cwd=root)
        project = root / 'Halo OG.xcodeproj'
        game = project / 'Game'
        shutil.copytree(app, game, ignore=shutil.ignore_patterns('_CodeSignature', 'PkgInfo'))
        (game / 'Info.plist').unlink()
        info = plistlib.loads((app / 'Info.plist').read_bytes())
        info['CFBundleIdentifier'] = '$(PRODUCT_BUNDLE_IDENTIFIER)'
        del info['UIDeviceFamily']  # Xcode derives this from the universal target.
        (project / 'Info.plist').write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
        paths = [item.relative_to(game).as_posix() for item in sorted(game.rglob('*'))]
        inputs = ''.join(f'$(PROJECT_FILE_PATH)/Game/{name}\n' for name in paths)
        outputs = ''.join(f'$(TARGET_BUILD_DIR)/$(WRAPPER_NAME)/{name}\n' for name in paths)
        (project / 'GameInputs.xcfilelist').write_text(inputs)
        (project / 'GameOutputs.xcfilelist').write_text(outputs)
        _write_bundle_zip(project, root / 'kit.zip')
        (root / 'kit.zip').replace(output)
    print(f'Packaged {output}')


def build_sdl(platform, args):
    sdk = 'iphonesimulator' if platform == 'simulator' else 'iphoneos'
    source = ROOT / 'build/android/third_party/SDL3'
    if not (source / 'CMakeLists.txt').is_file():
        raise RuntimeError(f'Missing SDL3 source at {source}; run without --host-only first')
    prefix = BUILD / f'sdl3-{sdk}'
    library = prefix / 'lib/libSDL3.a'
    stamp_path = prefix / 'halo-ios-sdl-build.json'
    compiler = subprocess.check_output(['xcrun', '--sdk', sdk, 'clang', '--version'], cwd=ROOT, text=True).strip()
    sdl_rev = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    options = [
        '-DCMAKE_SYSTEM_NAME=iOS',
        f'-DCMAKE_OSX_SYSROOT={sdk}',
        '-DCMAKE_OSX_ARCHITECTURES=arm64',
        '-DCMAKE_OSX_DEPLOYMENT_TARGET=26.0',
        '-DCMAKE_BUILD_TYPE=Release',
        '-DCMAKE_INSTALL_LIBDIR=lib',
        '-DSDL_SHARED=OFF',
        '-DSDL_STATIC=ON',
        '-DSDL_TEST_LIBRARY=OFF',
        '-DSDL_TESTS=OFF',
        '-DSDL_EXAMPLES=OFF',
        '-DSDL_OPENGLES=OFF',
    ]
    stamp = json.dumps({
        'sdk': sdk,
        'sdl_rev': sdl_rev,
        'compiler': compiler,
        'options': options,
    }, indent=2, sort_keys=True) + '\n'
    if library.is_file() and stamp_path.is_file() and stamp_path.read_text() == stamp:
        print(f'Using cached iOS SDL3 in {prefix.relative_to(ROOT)}', flush=True)
        return prefix
    cmake = shutil.which('cmake') or '/opt/homebrew/bin/cmake'
    ninja = shutil.which('ninja') or str(ROOT / 'build/macos/toolchain/venv/bin/ninja')
    if not Path(ninja).is_file():
        raise RuntimeError('Install Ninja and run tools/macos_setup.py --ios first; see docs/apple-build.md')
    build_dir = BUILD / f'sdl3-{sdk}-build'
    if build_dir.exists():
        shutil.rmtree(build_dir)
    prefix.mkdir(parents=True, exist_ok=True)
    for old in prefix.iterdir():
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old)
        else:
            old.unlink()
    run(cmake, '-S', source, '-B', build_dir, '-G', 'Ninja',
        f'-DCMAKE_MAKE_PROGRAM={ninja}', *options)
    run(cmake, '--build', build_dir, '--parallel', str(args.jobs))
    run(cmake, '--install', build_dir, '--prefix', prefix)
    shutil.rmtree(build_dir)
    stamp_path.write_text(stamp)
    print(f'Built iOS SDL3 in {prefix.relative_to(ROOT)}', flush=True)
    return prefix


def build_app(platform, args):
    directory = BUILD / platform
    sdk = 'iphonesimulator' if platform == 'simulator' else 'iphoneos'
    app = directory / f'Release-{sdk}' / 'Halo.app'
    # Xcode can re-sign an incremental bundle with obsolete embedded frameworks.
    # Keep the previous app and let Xcode assemble a fresh native Metal bundle.
    if any((app / 'Frameworks' / name).exists() for name in ('libEGL.framework', 'libGLESv2.framework')):
        previous = Path(tempfile.mkdtemp(prefix=f'previous-{platform}-angle-', dir=BUILD))
        app.rename(previous / app.name)
        print(f'Preserved previous app in {previous}', flush=True)
    if args.no_bundle_maps and (app / 'GameData').exists():
        shutil.rmtree(app / 'GameData')
    sdl_prefix = build_sdl(platform, args)
    cmake = shutil.which('cmake') or '/opt/homebrew/bin/cmake'
    run(cmake, '-S', 'port/ios', '-B', directory, '-G', 'Xcode',
        '-DCMAKE_SYSTEM_NAME=iOS', f'-DCMAKE_OSX_SYSROOT={sdk}',
        '-DCMAKE_OSX_ARCHITECTURES=arm64', '-DCMAKE_OSX_DEPLOYMENT_TARGET=26.0',
        f'-DHALO_IOS_SDL_PREFIX={sdl_prefix}',
        f'-DHALO_IOS_EXTENDED_VIRTUAL_ADDRESSING={"ON" if args.extended_virtual_addressing else "OFF"}',
        f'-DHALO_BUNDLE_MAPS={"OFF" if args.no_bundle_maps else "ON"}',
        f'-DHALO_BUNDLE_IDENTIFIER={args.bundle_id}',
        f'-DHALO_BUILD_NUMBER={args.build_number}',
        f'-DHALO_DEVELOPMENT_TEAM={args.team or ""}')
    settings = ['-jobs', str(args.jobs)]
    if not args.sign or platform == 'simulator':
        settings += ['CODE_SIGNING_ALLOWED=NO']
    else:
        settings += ['-allowProvisioningUpdates']
    run(cmake, '--build', directory, '--config', 'Release', '--target', 'Halo', '--', *settings)
    if platform == 'simulator':
        for framework in sorted((app / 'Frameworks').glob('*.framework')):
            run('codesign', '--force', '--sign', '-', framework)
        run('codesign', '--force', '--sign', '-', app)
        run('codesign', '--verify', '--deep', '--strict', app)
    print(f'Built {app}')
    if platform == 'device' and not args.sign and not args.ipa:
        print('Device app is unsigned. Open HaloIOS.xcodeproj, choose your development team, and run on the phone.')
    return app


def main():
    ensure_developer_dir()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plugin-only', action='store_true')
    p.add_argument('--guest-only', action='store_true')
    p.add_argument('--host-only', action='store_true', help='Reuse the compiled game image')
    p.add_argument('--platform', choices=['simulator', 'device', 'both'], default=None)
    p.add_argument('--no-bundle-maps', action='store_true', help='Install game files separately through Files/Finder')
    p.add_argument('--ipa', action='store_true',
                   help='Package a data-free sideloadable .ipa (implies --platform device --no-bundle-maps)')
    p.add_argument('--ipa-output', type=Path, metavar='PATH',
                   help=f'Destination .ipa path (implies --ipa; default: build/ios/{IPA_FILENAME})')
    p.add_argument('--audit-ipa', type=Path, metavar='PATH',
                   help='Audit an existing .ipa archive and exit')
    p.add_argument('--xcode-zip', type=Path, metavar='PATH',
                   help='Package the audited IPA for Personal Team signing (requires XcodeGen)')
    p.add_argument('--expected-sha', metavar='SHA',
                   help='Require BuildInfo.txt in --audit-ipa to match this source commit SHA')
    p.add_argument('--team', help='Apple development team ID for device signing')
    p.add_argument('--bundle-id', default='local.halo.og.ios',
                   help='Unique reverse-DNS app identifier registered to your development team')
    p.add_argument('--build-number', default='1',
                   help='iOS CFBundleVersion (1-3 dot-separated integers, default: 1)')
    p.add_argument('--sign', action='store_true', help='Use Xcode automatic device signing')
    p.add_argument('--extended-virtual-addressing', action='store_true',
                   help='Opt in to extra address space for signed development builds only')
    p.add_argument('--jobs', type=int, default=6)
    p.add_argument('--compiler-launcher', metavar='BINARY',
                   help='A program that runs each compile of the game, such as ccache; see configure.py')
    p.add_argument('--debug-guest', action='store_true',
                   help='Build the guest with checked assertions and the debug tracking heap instead of HALO_RELEASE')
    args = p.parse_args()
    validate_build_number(args.build_number)
    if args.audit_ipa:
        audit_ipa(args.audit_ipa, adhoc=not args.sign, expected_sha=args.expected_sha,
                  xcode_zip=args.xcode_zip)
        print(f'Audited {args.audit_ipa}')
        return
    if args.xcode_zip:
        p.error('--xcode-zip requires --audit-ipa PATH')
    if args.ipa_output:
        args.ipa = True
    if args.extended_virtual_addressing and (not args.sign or args.ipa or args.platform not in ('device', 'both')):
        p.error('--extended-virtual-addressing requires --sign --platform device or both, without --ipa')
    if args.ipa:
        if args.platform == 'simulator':
            p.error('--ipa builds an iphoneos device app and cannot be combined with --platform simulator')
        if args.platform is None:
            args.platform = 'device'
        args.no_bundle_maps = True
    elif args.platform is None:
        args.platform = 'simulator'
    if args.sign and args.platform != 'simulator' and not args.team:
        p.error('--sign requires --team YOUR_TEAM_ID for a device build')
    os.chdir(ROOT)
    if args.plugin_only:
        build_plugin()
        return
    if not args.host_only:
        run(sys.executable, 'configure.py', '--ios', '--android-guest-llvm-bin', 'build/macos/toolchain/bin',
            '--pgo', 'off', *([] if args.debug_guest else ['--release']),
            *(['--compiler-launcher', args.compiler_launcher] if args.compiler_launcher else []))
        ninja = shutil.which('ninja') or ROOT / 'build/macos/toolchain/venv/bin/ninja'
        if not Path(ninja).is_file():
            raise RuntimeError('Install Ninja and run tools/macos_setup.py first; see docs/apple-build.md')
        run(ninja, f'-j{args.jobs}', 'ios_guest')
        run(sys.executable, 'tools/ios_embed.py', BUILD / 'halo_guest.elf', BUILD / 'embed')
    if not args.guest_only:
        built = {}
        for platform in (['simulator', 'device'] if args.platform == 'both' else [args.platform]):
            built[platform] = build_app(platform, args)
        if args.ipa:
            ipa_output = args.ipa_output or (BUILD / IPA_FILENAME)
            package_ipa(
                built['device'],
                ipa_output,
                build_number=args.build_number,
                adhoc=not args.sign,
                guest_path=BUILD / 'halo_guest.elf',
            )


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f'iOS build failed: {error}', file=sys.stderr)
        sys.exit(1)
