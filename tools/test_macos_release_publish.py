"""Publishing a Mac update must never replace an archive or advance the feed early."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.ed25519_verify import verify
from tools.macos_build import BUNDLE_ID, update_configuration
from tools.macos_release import (CONFIG, SIGNING_KEY_ENV, SPARKLE, appcast, feed_entry, object_key,
                                 require_newer_than_feed, require_signature, sign, upload)
from tools import publish_map_catalog as hosting

ORIGIN = "https://dl.oghalo.com/"
DMG, FEED = b"disk image bytes", b"<rss/>"
RECORD = {
    "url": ORIGIN + "updates/mac/200/Halo-OG-0.6.0.dmg",
    "feed_url": ORIGIN + "updates/mac/testing/appcast.xml",
    "sha256": hashlib.sha256(DMG).hexdigest(),
}


class Storage:
    """An R2 bucket and its public origin, recording each request in order."""

    def __init__(self, objects=None, failing=None):
        self.objects, self.failing, self.requests = dict(objects or {}), failing or {}, []

    def request(self, method, key, *, body=None, headers=None, limit=16384):
        self.requests.append((method, key, dict(headers or {})))
        if key in self.failing:
            return hosting.Response(self.failing[key], {}, b"")
        if headers.get("If-None-Match") == "*" and key in self.objects:
            return hosting.Response(412, {}, b"")
        self.objects[key] = body
        return hosting.Response(200, {}, b"")

    def fetch(self, url):
        return self.objects.get(url[len(ORIGIN):])

    def puts(self):
        return [key for method, key, _ in self.requests if method == "PUT"]


class PublishTests(unittest.TestCase):
    archive, feed = "updates/mac/200/Halo-OG-0.6.0.dmg", "updates/mac/testing/appcast.xml"

    def publish(self, storage):
        upload(RECORD, DMG, FEED, ORIGIN, storage, storage.fetch)

    def test_new_release_creates_the_archive_then_advances_the_feed(self):
        storage = Storage()
        self.publish(storage)
        self.assertEqual(storage.puts(), [self.archive, self.feed])
        self.assertEqual(storage.requests[0][2]["If-None-Match"], "*")
        self.assertNotIn("If-None-Match", storage.requests[1][2])
        self.assertEqual(storage.requests[1][2]["Cache-Control"], "no-cache")
        self.assertEqual((storage.objects[self.archive], storage.objects[self.feed]), (DMG, FEED))

    def test_retry_with_the_same_archive_only_advances_the_feed(self):
        storage = Storage({self.archive: DMG})
        self.publish(storage)
        self.assertEqual((storage.objects[self.archive], storage.objects[self.feed]), (DMG, FEED))

    def test_a_different_archive_at_the_versioned_url_is_never_replaced(self):
        storage = Storage({self.archive: b"another build", self.feed: b"previous feed"})
        with self.assertRaisesRegex(RuntimeError, "different disk image"):
            self.publish(storage)
        self.assertEqual(storage.objects, {self.archive: b"another build", self.feed: b"previous feed"})
        self.assertEqual(storage.puts(), [self.archive])

    def test_a_failed_archive_upload_leaves_the_feed_alone(self):
        storage = Storage({self.feed: b"previous feed"}, failing={self.archive: 403})
        with self.assertRaisesRegex(RuntimeError, "feed was not changed"):
            self.publish(storage)
        self.assertEqual(storage.objects, {self.feed: b"previous feed"})
        self.assertEqual(storage.puts(), [self.archive])

    def test_an_unverified_public_download_leaves_the_feed_alone(self):
        storage = Storage({self.feed: b"previous feed"})
        with self.assertRaisesRegex(RuntimeError, "feed was not changed"):
            upload(RECORD, DMG, FEED, ORIGIN, storage, lambda url: b"truncated")
        self.assertEqual(storage.objects[self.feed], b"previous feed")
        self.assertEqual(storage.puts(), [self.archive])

    def test_a_feed_that_did_not_go_live_is_reported(self):
        storage = Storage(failing={self.feed: 500})
        with self.assertRaisesRegex(RuntimeError, "Feed upload failed"):
            self.publish(storage)

    def test_update_objects_stay_beneath_the_mac_update_prefix(self):
        self.assertEqual(object_key(RECORD["url"], ORIGIN), self.archive)
        for url in (ORIGIN + "maps/sha256/abc/chillout.map", ORIGIN + "updates/mac/appcast.xml",
                    ORIGIN + "updates/mac/../../catalogs/testing/current.json",
                    ORIGIN + "updates/windows/1/setup.exe", "https://example.com/updates/mac/1/a.dmg"):
            with self.assertRaises(RuntimeError):
                object_key(url, ORIGIN)


class ReleaseAppTests(unittest.TestCase):
    settings = {"feed_url": ORIGIN + "updates/mac/testing/appcast.xml",
                "public_update_key": base64.b64encode(bytes(32)).decode(),
                "download_base_url": ORIGIN + "updates"}

    def info(self, **changes):
        return {"CFBundleIdentifier": BUNDLE_ID, "CFBundleShortVersionString": "0.6.0", "CFBundleVersion": "512.1",
                "LSMinimumSystemVersion": "26.0", "HaloSourceSHA": "a" * 40,
                **update_configuration(self.settings), **changes}

    def test_feed_entry_comes_from_the_release_app(self):
        self.assertEqual(feed_entry(self.info(), self.settings, "0.6.0"), {
            "version": "0.6.0", "build": "512.1", "minimum_macos": "26.0", "source_revision": "a" * 40})

    def test_a_build_that_could_not_update_again_is_not_published(self):
        # Installed copies read the feed and key from their own Info.plist.
        for changes in ({"SUFeedURL": None}, {"SUFeedURL": "https://example.com/appcast.xml"},
                        {"SUPublicEDKey": base64.b64encode(bytes([1]) * 32).decode()}):
            with self.subTest(changes=changes), self.assertRaisesRegex(RuntimeError, "update feed"):
                feed_entry(self.info(**changes), self.settings, "0.6.0")

    def test_the_app_must_be_the_tagged_version(self):
        with self.assertRaisesRegex(RuntimeError, "version 0.6.0, not 0.6.1"):
            feed_entry(self.info(), self.settings, "0.6.1")

    def test_the_feed_never_moves_back_to_an_older_build(self):
        live = appcast({"version": "0.6.0", "build": "512.1", "minimum_macos": "26.0", "size": 1,
                        "signature": "", "url": RECORD["url"]})
        for build in ("512.1", "512.2", "600.1"):
            require_newer_than_feed(build, live)
        require_newer_than_feed("1.1", None)
        for build in ("511.3", "99.1"):
            with self.subTest(build=build), self.assertRaisesRegex(RuntimeError, "is older"):
                require_newer_than_feed(build, live)


class SignatureTests(unittest.TestCase):
    # RFC 8032 section 7.1, test 3.
    key = bytes.fromhex("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025")
    message = bytes.fromhex("af82")
    signature = bytes.fromhex(
        "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
        "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a")

    def test_only_the_public_keys_signature_of_these_bytes_is_accepted(self):
        self.assertTrue(verify(self.key, self.message, self.signature))
        changed = bytes([self.signature[0] ^ 1]) + self.signature[1:]
        other_key = bytes.fromhex("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
        for key, message, signature in ((self.key, self.message + b"\0", self.signature),
                                        (self.key, self.message, changed),
                                        (other_key, self.message, self.signature),
                                        (self.key, self.message, self.signature[:63])):
            self.assertFalse(verify(key, message, signature))

    def test_a_release_whose_signature_installed_apps_would_refuse_is_stopped(self):
        public = base64.b64encode(self.key).decode()
        require_signature(self.message, base64.b64encode(self.signature).decode(), public)
        for signature in (base64.b64encode(bytes(64)).decode(), "not base64", ""):
            with self.subTest(signature=signature), self.assertRaisesRegex(RuntimeError, "does not verify"):
                require_signature(self.message, signature, public)


class CheckedInConfigurationTests(unittest.TestCase):
    def test_feed_and_download_urls_live_on_the_reviewed_storage_origin(self):
        settings = json.loads(Path(CONFIG).read_text())
        origin = hosting.load_config()["public_base_url"]
        self.assertTrue(settings["feed_url"].startswith(settings["download_base_url"] + "/"))
        object_key(settings["feed_url"], origin)
        object_key(settings["download_base_url"] + "/mac/1/Halo-OG-0.0.0.dmg", origin)
        self.assertEqual(update_configuration(settings)["SUFeedURL"], settings["feed_url"])


class EnvironmentSigningTests(unittest.TestCase):
    def test_env_key_pipes_secret_to_sparkle_stdin_without_op(self):
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            return subprocess.CompletedProcess(cmd, 0, stdout="c2lnbmF0dXJl\n", stderr="")

        with patch.dict(os.environ, {SIGNING_KEY_ENV: "  dGVzdC1wcml2YXRlLWtleQ==  "}, clear=False), \
                patch("tools.macos_release.subprocess.run", side_effect=fake_run), \
                patch("tools.macos_release.subprocess.Popen") as popen:
            result = sign(Path("Halo-OG.dmg"), env_key=True)
        self.assertEqual(result, "c2lnbmF0dXJl")
        popen.assert_not_called()
        self.assertEqual(captured["cmd"][-3:], ["--ed-key-file", "-", "Halo-OG.dmg"])
        self.assertEqual(captured["kwargs"]["input"], "dGVzdC1wcml2YXRlLWtleQ==\n")
        self.assertEqual(captured["kwargs"]["stderr"], subprocess.PIPE)

    def test_env_key_requires_secret_and_rejects_conflict_with_keychain(self):
        with patch.dict(os.environ, {SIGNING_KEY_ENV: ""}, clear=False):
            with self.assertRaisesRegex(RuntimeError, SIGNING_KEY_ENV):
                sign(Path("Halo-OG.dmg"), env_key=True)
        with self.assertRaisesRegex(RuntimeError, "not both"):
            sign(Path("Halo-OG.dmg"), keychain=True, env_key=True)

    def test_env_key_failure_does_not_leak_secret_or_stderr(self):
        secret = "SUPER_SECRET_KEY_MATERIAL"
        with patch.dict(os.environ, {SIGNING_KEY_ENV: secret}, clear=False), \
                patch("tools.macos_release.subprocess.run",
                      return_value=subprocess.CompletedProcess([], 1, stdout="", stderr=secret)):
            with self.assertRaises(RuntimeError) as raised:
                sign(Path("Halo-OG.dmg"), env_key=True)
        self.assertNotIn(secret, str(raised.exception))

    @unittest.skipUnless((SPARKLE / "bin/sign_update").is_file(), "Sparkle sign_update binary not present")
    def test_real_sparkle_env_key_round_trip(self):
        seed = bytes.fromhex("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7")
        pub = bytes.fromhex("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025")
        msg = bytes.fromhex("af82")
        with tempfile.TemporaryDirectory() as directory:
            payload = Path(directory) / "payload.bin"
            payload.write_bytes(msg)
            with patch.dict(os.environ, {SIGNING_KEY_ENV: base64.b64encode(seed).decode()}, clear=False):
                signature = sign(payload, env_key=True)
        require_signature(msg, signature, base64.b64encode(pub).decode())


class DirectoryDeployTokenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        deploy_path = Path(CONFIG).resolve().parents[2] / "services/game-directory/deploy.py"
        spec = importlib.util.spec_from_file_location("halo_game_directory_deploy", deploy_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cls.deploy = module

    def test_loads_token_from_environment_or_env_file(self):
        with patch.dict(os.environ, {"CLOUDFLARE_WORKERS_API_TOKEN": "tok-workers-123"}, clear=True):
            self.assertEqual(self.deploy.load_token(), "tok-workers-123")
        with patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "tok-cf-456"}, clear=True):
            self.assertEqual(self.deploy.load_token(), "tok-cf-456")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit):
                self.deploy.load_token()
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "creds.env"
            env_file.write_text("OTHER=1\nCLOUDFLARE_WORKERS_API_TOKEN='tok-file-789'\n")
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(self.deploy.load_token(str(env_file)), "tok-file-789")


if __name__ == "__main__":
    unittest.main()
