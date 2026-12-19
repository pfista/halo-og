#!/usr/bin/env python3
"""Publish a release to Halo's updaters, and package Mac DMGs.

`publish-release` takes what CI built for a GitHub release. It signs the
ad-hoc signed Mac DMG with Halo's update key and advances the Mac feed, and
signs the install records that let Windows and Linux builds install their
packages (tools/desktop_update_records.py). `build` and `publish` are the
separate Developer ID and notarization route.

Hosting and the public update key are non-secret checked-in configuration. The
private update key comes from 1Password, the login Keychain, or the
`HALO_SPARKLE_PRIVATE_KEY` environment variable (in GitHub Actions), and is
handed straight to Sparkle's signer on standard input. Publishing uses the map
publisher's R2 account, bucket and credential route: a Cloudflare token from
the environment, a 1Password-mounted credential file, or a hidden prompt. The
token stays in memory and is never written or logged.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlparse
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.macos_build import APP_NAME, APP_VERSION, BUNDLE_ID, update_configuration
from tools.macos_sparkle import setup_sparkle, DIRECTORY as SPARKLE
from tools.macos_dmg import create_dmg
from tools.macos_content_tools import audit_content_tools
from tools.halo_og_version import require_version
from tools.ed25519_verify import verify
from tools import desktop_update_records as desktop
from tools import publish_map_catalog as hosting

CONFIG = ROOT / "port/macos/release-config.json"
APP = ROOT / "build/macos" / (APP_NAME + ".app")
REPOSITORY = "pfista/halo-og"
RELEASE_DMG = "Halo-OG-macos-arm64.dmg"
# The 1Password document holding the private update key, found by its title.
KEY_DOCUMENT = "Halo OG Sparkle update signing key (private)"
SIGNING_KEY_ENV = "HALO_SPARKLE_PRIVATE_KEY"
ACCOUNT = "local.halo.ce-universal"
# Keep the established Sparkle signing-key account when the app's bundle ID
# changes, so existing feed signatures and public update keys remain valid.
NAMESPACE = "http://www.andymatuschak.org/xml-namespaces/sparkle"
ET.register_namespace("sparkle", NAMESPACE)


def run(*command, capture=False):
    return subprocess.run([str(part) for part in command], cwd=ROOT, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def config():
    return json.loads(CONFIG.read_text())


def https_url(value):
    url = urlparse(value or "")
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise RuntimeError("Release URLs must be public HTTPS URLs without credentials, queries or fragments")
    return value.rstrip("/")


def audit_bundle(app):
    """An explicit package boundary, not a license clearance for compiled code."""
    allowed = {"Info.plist", "MacOS", "Frameworks", "Resources", "_CodeSignature", "Helpers"}
    contents = app / "Contents"
    if {path.name for path in contents.iterdir()} - allowed:
        raise RuntimeError("Unexpected top-level content in the app")
    resources = contents / "Resources"
    if {path.name for path in resources.iterdir()} - {"AppIcon.icns", "Helmet.pdf", "halo_guest.elf", "BuildInfo.txt", "Licenses", "map-downloads.json", "ContentTools.json"}:
        raise RuntimeError("Release resources must contain only the compiled engine, icons, build record and licenses")
    helpers = contents / "Helpers"
    provenance = resources / "ContentTools.json"
    if helpers.exists() != provenance.exists():
        raise RuntimeError("Community package helpers require their bundled provenance record")
    if helpers.exists() and (helpers.is_symlink() or not helpers.is_dir() or
                            {path.name for path in helpers.iterdir()} != {"invader-extract", "invader-build"} or
                            any(path.is_symlink() or not path.is_file() for path in helpers.iterdir())):
        raise RuntimeError("Unexpected community package helper")
    if helpers.exists():
        audit_content_tools(app)
    hosts = contents / "MacOS"
    if {path.name for path in hosts.iterdir()} != {"halo"}:
        raise RuntimeError("Release executable must be Contents/MacOS/halo")
    for path in (hosts / "halo", resources / "halo_guest.elf"):
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("Native Metal host and guest must be regular bundled files")
    if {path.name for path in (contents / "Frameworks").iterdir()} != {"Sparkle.framework", "libSDL3.0.dylib"}:
        raise RuntimeError("Unexpected bundled runtime dependency")
    for path in app.rglob("*"):
        if path.suffix.lower() in {".iso", ".xiso", ".map", ".xbe", ".pdb", ".p12", ".mobileprovision"}:
            raise RuntimeError("Restricted or private input in app: " + str(path.relative_to(app)))
        if path.is_symlink() and not path.resolve().is_relative_to(app.resolve()):
            raise RuntimeError("External symlink in the signed app")
    return True


def audit_adhoc_signing(app):
    """Check all bundled code without exposing unexpected signing metadata."""
    with (app / "Contents/Info.plist").open("rb") as stream:
        if plistlib.load(stream)["CFBundleIdentifier"] != BUNDLE_ID:
            raise RuntimeError("Unexpected app bundle identifier")
    # Inspect every real Mach-O, including nested Sparkle helpers. Vendor
    # capability entitlements remain intact; no signing certificate or team
    # identity is allowed, even on a secondary architecture in a fat binary.
    magic = {bytes.fromhex(value) for value in (
        "feedface", "cefaedfe", "feedfacf", "cffaedfe",
        "cafebabe", "bebafeca", "cafebabf", "bfbafeca",
    )}
    checked = 0
    for path in app.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            if stream.read(4) not in magic:
                continue
        architectures = subprocess.check_output(["lipo", "-archs", str(path)], text=True).split()
        if not architectures:
            raise RuntimeError("No Mach-O architectures found: " + str(path.relative_to(app)))
        for architecture in architectures:
            result = subprocess.run(
                ["codesign", "-d", "--verbose=4", "--arch", architecture, str(path)],
                capture_output=True, text=True, check=True)
            fields = result.stderr.splitlines()
            if ("Signature=adhoc" not in fields or "TeamIdentifier=not set" not in fields
                    or any(field.startswith("Authority=") for field in fields)):
                raise RuntimeError("Expected ad-hoc signing without a certificate or team: "
                                   + str(path.relative_to(app)) + " (" + architecture + ")")
        checked += 1
    if not checked:
        raise RuntimeError("No signed Mach-O code found in app")
    print(f"Verified {checked} code objects: ad-hoc signing, no certificate authorities or team identifiers")
    return checked


def appcast(record):
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = APP_NAME + " Updates"
    entry = ET.SubElement(channel, "item")
    ET.SubElement(entry, "title").text = APP_NAME + " " + record["version"]
    ET.SubElement(entry, "{" + NAMESPACE + "}minimumSystemVersion").text = record["minimum_macos"]
    ET.SubElement(entry, "enclosure", {"url": record["url"], "length": str(record["size"]),
        "type": "application/octet-stream", "{" + NAMESPACE + "}version": record["build"],
        "{" + NAMESPACE + "}shortVersionString": record["version"],
        "{" + NAMESPACE + "}edSignature": record["signature"]})
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def notarize(path, profile):
    result = json.loads(run("xcrun", "notarytool", "submit", path, "--keychain-profile", profile,
                            "--wait", "--output-format", "json", capture=True))
    if result.get("status") != "Accepted":
        raise RuntimeError("Apple did not accept notarization; submission " + str(result.get("id")))
    return result["id"]


def local_dmg(args):
    app = args.app.resolve()
    audit_bundle(app)
    run("codesign", "--verify", "--deep", "--strict", app)
    with (app / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    destination = args.output or ROOT / "build/macos" / ("Halo-OG-" + info["CFBundleShortVersionString"] + "-local.dmg")
    create_dmg(app, destination.resolve())
    print("Local test DMG (not notarized or approved for public distribution): " + str(destination))


def build_release(args):
    require_version(args.version)
    settings = config()
    if not update_configuration(settings):
        raise RuntimeError("Choose release hosting and configure Halo's public update key first")
    base = https_url(settings.get("download_base_url"))
    if not re.fullmatch(r"\d+(?:\.\d+){0,2}", args.version) or not re.fullmatch(r"\d+(?:\.\d+)*", args.build_number):
        raise RuntimeError("Use numeric version and build numbers")
    if not args.sign_identity.startswith("Developer ID Application:"):
        raise RuntimeError("Select an explicit Developer ID Application identity")
    if run("git", "status", "--porcelain", capture=True).strip():
        raise RuntimeError("Build public releases from a clean, committed tree")
    destination = ROOT / "build/macos/releases" / args.build_number
    if destination.exists():
        raise RuntimeError("Release output already exists; use a new build number")
    setup_sparkle()
    key = run(SPARKLE / "bin/generate_keys", "--account", ACCOUNT, "-p", capture=True).strip()
    if key != settings["public_update_key"]:
        raise RuntimeError("Halo's Keychain update key does not match the committed public key")
    destination.mkdir(parents=True)
    run(sys.executable, "tools/macos_build.py", "--release", "--no-data-path", "--sign-identity", args.sign_identity,
        "--version", args.version, "--build-number", args.build_number)
    audit_bundle(APP)
    run("codesign", "--verify", "--deep", "--strict", APP)
    with (APP / "Contents/Info.plist").open("rb") as stream:
        minimum_macos = plistlib.load(stream)["LSMinimumSystemVersion"]
    app_zip = destination / "notarize-app.zip"
    run("ditto", "-c", "-k", "--keepParent", APP, app_zip)
    app_notary = notarize(app_zip, args.notary_profile)
    run("xcrun", "stapler", "staple", APP)
    run("spctl", "--assess", "--type", "execute", APP)
    dmg = destination / ("Halo-OG-" + args.version + ".dmg")
    create_dmg(APP, dmg)
    run("codesign", "--sign", args.sign_identity, "--timestamp", dmg)
    dmg_notary = notarize(dmg, args.notary_profile)
    run("xcrun", "stapler", "staple", dmg)
    signature = run(SPARKLE / "bin/sign_update", "--account", ACCOUNT, "-p", dmg, capture=True).strip()
    run(SPARKLE / "bin/sign_update", "--account", ACCOUNT, "--verify", dmg, signature)
    record = {"version": args.version, "build": args.build_number, "filename": dmg.name,
              "size": dmg.stat().st_size, "sha256": hashlib.sha256(dmg.read_bytes()).hexdigest(),
              "signature": signature, "public_update_key": key,
              "url": base + "/mac/" + args.build_number + "/" + dmg.name,
              "feed_url": settings["feed_url"], "source_revision": run("git", "rev-parse", "HEAD", capture=True).strip(),
              "minimum_macos": minimum_macos,
              "notarization": {"app": app_notary, "dmg": dmg_notary}, "distributable": True}
    (destination / "release.json").write_text(json.dumps(record, indent=2) + "\n")
    (destination / "appcast.xml").write_bytes(appcast(record))
    print("Prepared release: " + str(destination))


def feed_entry(info, settings, version):
    """What the feed needs from a release app's Info.plist."""
    if info.get("CFBundleIdentifier") != BUNDLE_ID:
        raise RuntimeError("Unexpected app bundle identifier")
    if info.get("CFBundleShortVersionString") != version:
        raise RuntimeError(f"The release app is version {info.get('CFBundleShortVersionString')}, not {version}")
    # Installed copies of this build read the feed and key from their own
    # Info.plist. Without the configured values they could never update again.
    if any(info.get(key) != value for key, value in update_configuration(settings).items()):
        raise RuntimeError("This release was built without Halo's update feed and public key")
    build = info.get("CFBundleVersion", "")
    if not re.fullmatch(r"\d+(?:\.\d+)*", build):
        raise RuntimeError("The release app needs a numeric build number")
    return {"version": version, "build": build, "minimum_macos": info["LSMinimumSystemVersion"],
            "source_revision": info.get("HaloSourceSHA")}


def release_app(dmg, settings, version):
    """Audit the app inside a release DMG and return its feed entry."""
    with tempfile.TemporaryDirectory(prefix="halo-release-") as mount:
        run("hdiutil", "attach", dmg, "-mountpoint", mount, "-nobrowse", "-readonly", capture=True)
        try:
            app = Path(mount) / (APP_NAME + ".app")
            audit_bundle(app)
            run("codesign", "--verify", "--deep", "--strict", app)
            audit_adhoc_signing(app)
            with (app / "Contents/Info.plist").open("rb") as stream:
                return feed_entry(plistlib.load(stream), settings, version)
        finally:
            run("hdiutil", "detach", mount, capture=True)


def sign(dmg, keychain=False, env_key=False):
    """Sparkle's Ed25519 signature of a file, made with Halo's private update key."""
    if keychain and env_key:
        raise RuntimeError("Choose either the Keychain update key or the environment update key, not both")
    signer = [str(SPARKLE / "bin/sign_update"), "-p"]
    if keychain:
        return subprocess.run([*signer, "--account", ACCOUNT, str(dmg)], check=True, text=True,
                              stdout=subprocess.PIPE).stdout.strip()
    if env_key:
        secret = os.environ.get(SIGNING_KEY_ENV, "").strip()
        if not secret:
            raise RuntimeError(f"Set {SIGNING_KEY_ENV} to Halo's private Sparkle update key")
        signed = subprocess.run([*signer, "--ed-key-file", "-", str(dmg)], input=secret + "\n", text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        del secret
        if signed.returncode:
            raise RuntimeError(f"Sparkle could not sign with the key from {SIGNING_KEY_ENV}")
        return signed.stdout.strip()
    # 1Password writes the key to the signer's standard input. This tool never
    # holds it, and nothing writes it to disk.
    key = subprocess.Popen(["op", "document", "get", KEY_DOCUMENT], stdout=subprocess.PIPE)
    try:
        signed = subprocess.run([*signer, "--ed-key-file", "-", str(dmg)], stdin=key.stdout, text=True,
                                stdout=subprocess.PIPE)
    finally:
        key.stdout.close()
        unavailable = key.wait()
    if unavailable:
        raise RuntimeError("1Password did not provide the document \"" + KEY_DOCUMENT + "\". Sign in to its "
                           "command-line tool, and set OP_ACCOUNT when more than one account is signed in")
    if signed.returncode:
        raise RuntimeError("Sparkle could not sign with the key from 1Password")
    return signed.stdout.strip()


def require_signature(data, signature, public_key):
    """Installed apps accept an update only when this check passes."""
    try:
        raw = base64.b64decode(signature, validate=True)
    except ValueError:
        raw = b""
    if not verify(base64.b64decode(public_key), data, raw):
        raise RuntimeError("The update signature does not verify with Halo's committed public key")


def build_order(build):
    return tuple(int(part) for part in build.split("."))


def require_newer_than_feed(build, live_feed):
    """Sparkle offers only a higher build number, so the feed never moves back."""
    if live_feed is None:
        return
    enclosure = ET.fromstring(live_feed).find("./channel/item/enclosure")
    offered = enclosure.get("{" + NAMESPACE + "}version") if enclosure is not None else None
    if offered and build_order(build) < build_order(offered):
        raise RuntimeError(f"The feed already offers build {offered}; build {build} is older")


def object_key(url, origin):
    """The bucket key of a public update URL: its path beneath the storage origin."""
    key = url[len(origin):] if url.startswith(origin) else ""
    if not re.fullmatch(r"updates/mac/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+", key) or ".." in key:
        raise RuntimeError("Update objects must be public URLs beneath " + origin + "updates/mac/")
    return key


def fetch_public(url):
    """The public bytes at an HTTPS URL, or None when nothing is published there."""
    # The download host answers Python's default client name with HTTP 403.
    request = urllib.request.Request(url, headers={"User-Agent": "Halo-OG-release-publisher/1"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        return None


def upload(record, dmg, feed, origin, r2, fetch=fetch_public):
    """Create the immutable disk image, verify its public bytes, then advance the feed."""
    key, feed_key = object_key(record["url"], origin), object_key(record["feed_url"], origin)
    # A versioned archive is immutable. The conditional create never replaces an
    # existing object; an archive already there must be this exact release.
    created = r2.request("PUT", key, body=dmg, headers={
        "If-None-Match": "*", "Content-Type": "application/x-apple-diskimage"})
    if created.status not in (200, 201, 412):
        raise RuntimeError(f"Disk image upload failed (HTTP {created.status}); feed was not changed")
    public = fetch(record["url"])
    if public is None or hashlib.sha256(public).hexdigest() != record["sha256"]:
        if created.status == 412:
            raise RuntimeError("A different disk image already exists at this versioned URL; feed was not changed")
        raise RuntimeError("Public download verification failed; feed was not changed")
    # The feed is the only mutable object, and it moves last.
    advanced = r2.request("PUT", feed_key, body=feed, headers={
        "Content-Type": "application/xml", "Cache-Control": "no-cache"})
    if advanced.status not in (200, 201):
        raise RuntimeError(f"Feed upload failed (HTTP {advanced.status}); the disk image is published")
    if fetch(record["feed_url"]) != feed:
        raise RuntimeError("The live feed does not yet match this release")


def publish(args):
    settings = config()
    storage = hosting.load_config()
    origin = storage["public_base_url"]
    release = args.directory.resolve()
    record = json.loads((release / "release.json").read_text())
    if not record.get("distributable") or not record.get("notarization", {}).get("dmg"):
        raise RuntimeError("Only verified notarized releases can be published")
    base = https_url(settings.get("download_base_url"))
    feed = https_url(settings.get("feed_url"))
    if not feed.startswith(base + "/"):
        raise RuntimeError("The configured feed must live beneath the download base URL")
    if (record["url"] != base + "/mac/" + record["build"] + "/" + record["filename"]
            or record["feed_url"] != settings["feed_url"]):
        raise RuntimeError("Release hosting changed; prepare a matching release")
    if record["public_update_key"] != settings["public_update_key"]:
        raise RuntimeError("Release update key no longer matches the app configuration")
    object_key(record["url"], origin)
    object_key(record["feed_url"], origin)
    dmg = release / record["filename"]
    data = dmg.read_bytes() if dmg.parent == release else b""
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise RuntimeError("The release disk image has changed")
    if len(data) != record["size"]:
        raise RuntimeError("The release disk image length has changed")
    setup_sparkle()
    key_in_keychain = run(SPARKLE / "bin/generate_keys", "--account", ACCOUNT, "-p", capture=True).strip()
    if key_in_keychain != settings["public_update_key"]:
        raise RuntimeError("Halo's Keychain update key no longer matches the release")
    run("codesign", "--verify", "--strict", dmg)
    run("xcrun", "stapler", "validate", dmg)
    run(SPARKLE / "bin/sign_update", "--account", ACCOUNT, "--verify", dmg, record["signature"])
    feed_bytes = appcast(record)
    (release / "appcast.xml").write_bytes(feed_bytes)
    token = hosting.load_token(args.credential_file)
    http = hosting.HTTPS()
    access, secret = hosting.derive_s3_credentials(token, storage, http)
    del token
    upload(record, data, feed_bytes, origin, hosting.R2(storage, access, secret, http))
    print("Published and verified " + record["url"])


def desktop_records(release, tag, settings, keychain, env_key=False):
    """Sign an install record for each desktop package of a downloaded release."""
    provenance = json.loads((release / "provenance.json").read_text())
    published = json.loads(run("gh", "api", f"repos/{REPOSITORY}/releases/tags/{tag}", capture=True))
    sums = (release / "SHA256SUMS").read_text().splitlines()
    prepared = {}
    for platform, name in desktop.PLATFORMS.items():
        data = (release / name).read_bytes()
        checksum = desktop.sha256(data)
        if f"{checksum}  {name}" not in sums:
            raise RuntimeError(f"The downloaded {name} does not match the release's SHA256SUMS")
        desktop.audit_package(platform, data)
        # The game compares the release's GitHub creation time, so that is the date signed.
        record = desktop.record(platform, tag, provenance["sha"], published["created_at"], len(data), checksum)
        path = release / (platform + "-install-record.txt")
        path.write_bytes(record)
        signature = sign(path, keychain, env_key)
        require_signature(record, signature, settings["public_update_key"])
        prepared[platform] = (record, base64.b64decode(signature))
        (release / (platform + "-install-record.sig")).write_bytes(prepared[platform][1])
    return prepared


def publish_release(args):
    """Sign what CI built for a GitHub release and publish it to Halo's updaters."""
    if not re.fullmatch(r"v\d+\.\d+\.\d+", args.tag):
        raise RuntimeError("Use a vMAJOR.MINOR.PATCH release tag")
    if args.keychain_key and args.env_key:
        raise RuntimeError("Choose either --keychain-key or --env-key, not both")
    settings = config()
    storage = hosting.load_config()
    origin = storage["public_base_url"]
    base = https_url(settings.get("download_base_url"))
    if not update_configuration(settings) or not https_url(settings.get("feed_url")).startswith(base + "/"):
        raise RuntimeError("Configure the update feed beneath the download base URL first")
    if json.loads(run("gh", "release", "view", args.tag, "--repo", REPOSITORY, "--json", "isDraft",
                      capture=True))["isDraft"]:
        raise RuntimeError("Publish the GitHub release before its update feed")
    release = ROOT / "build/macos/releases" / args.tag
    release.mkdir(parents=True, exist_ok=True)
    run("gh", "release", "download", args.tag, "--repo", REPOSITORY, "--dir", release, "--clobber",
        "--pattern", RELEASE_DMG, "--pattern", "SHA256SUMS", "--pattern", "provenance.json",
        *(part for name in desktop.PLATFORMS.values() for part in ("--pattern", name)))
    dmg = release / RELEASE_DMG
    data = dmg.read_bytes()
    checksum = hashlib.sha256(data).hexdigest()
    if f"{checksum}  {RELEASE_DMG}" not in (release / "SHA256SUMS").read_text().splitlines():
        raise RuntimeError("The downloaded DMG does not match the release's SHA256SUMS")
    entry = release_app(dmg, settings, args.tag[1:])
    require_newer_than_feed(entry["build"], fetch_public(settings["feed_url"]))
    setup_sparkle()
    signature = sign(dmg, args.keychain_key, args.env_key)
    require_signature(data, signature, settings["public_update_key"])
    filename = "Halo-OG-" + entry["version"] + ".dmg"
    record = {**entry, "tag": args.tag, "filename": filename, "size": len(data), "sha256": checksum,
              "signature": signature, "public_update_key": settings["public_update_key"],
              "url": base + "/mac/" + entry["build"] + "/" + filename, "feed_url": settings["feed_url"],
              "signing": "ad-hoc", "distributable": True}
    object_key(record["url"], origin)
    object_key(record["feed_url"], origin)
    feed_bytes = appcast(record)
    (release / "release.json").write_text(json.dumps(record, indent=2) + "\n")
    (release / "appcast.xml").write_bytes(feed_bytes)
    # Everything is signed and verified before anything is uploaded.
    records = desktop_records(release, args.tag, settings, args.keychain_key, args.env_key)
    if args.dry_run:
        print("Signed and verified; nothing was uploaded. Prepared in " + str(release))
        return
    token = hosting.load_token(args.credential_file)
    http = hosting.HTTPS()
    access, secret = hosting.derive_s3_credentials(token, storage, http)
    del token
    r2 = hosting.R2(storage, access, secret, http)
    for platform, (body, signature) in records.items():
        desktop.upload(platform, args.tag, body, signature, origin, r2, fetch_public)
        print(f"Published the {platform} install record for {args.tag}")
    upload(record, data, feed_bytes, origin, r2)
    print(f"Published Halo OG {record['version']} (build {record['build']}) to {record['feed_url']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup-updates", help="Create Halo's separate Sparkle key in the login Keychain")
    local = commands.add_parser("local-dmg", help="Package a verified asset-free local app without hosting or Developer ID")
    local.add_argument("--app", type=Path, default=APP, help="Existing signed Halo OG.app to package")
    local.add_argument("--output", type=Path)
    build = commands.add_parser("build")
    build.add_argument("--version", default=APP_VERSION,
                       help="Must match HALO_OG_VERSION in port/linux/include/halo_og_version.h")
    build.add_argument("--build-number", required=True)
    build.add_argument("--sign-identity", required=True)
    build.add_argument("--notary-profile", required=True)
    publisher = commands.add_parser("publish", help="Upload a notarized release prepared by build")
    publisher.add_argument("directory", type=Path)
    released = commands.add_parser("publish-release",
                                   help="Sign a GitHub release's CI-built packages and publish them to the updaters")
    released.add_argument("tag", help="Published release tag, such as v0.6.0")
    released.add_argument("--keychain-key", action="store_true",
                          help="Sign with the login Keychain's copy of the update key instead of 1Password's")
    released.add_argument("--env-key", action="store_true",
                          help=f"Sign with Halo's private update key from {SIGNING_KEY_ENV} instead of 1Password's")
    released.add_argument("--dry-run", action="store_true", help="Sign and verify without uploading anything")
    for command in (publisher, released):
        command.add_argument("--credential-file", type=Path,
                             help="Existing 1Password-mounted file containing a literal CLOUDFLARE_API_TOKEN assignment")
    args = parser.parse_args()
    if args.command == "setup-updates":
        setup_sparkle()
        run(SPARKLE / "bin/generate_keys", "--account", ACCOUNT)
        print("Commit only the public key to port/macos/release-config.json. Store the private key in 1Password "
              "as the document \"" + KEY_DOCUMENT + "\".")
    elif args.command == "local-dmg":
        local_dmg(args)
    elif args.command == "build":
        build_release(args)
    elif args.command == "publish-release":
        publish_release(args)
    else:
        publish(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, hosting.PublishError) as error:
        print("Release failed: " + str(error), file=sys.stderr)
        sys.exit(1)
