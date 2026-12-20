"""Tests for iOS .ipa packaging, bundle audits, and CI workflow invariants."""

import hashlib
from pathlib import Path
import plistlib
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import ios_build, testing_release
from tools.halo_og_version import read_version

ROOT = Path(__file__).resolve().parents[1]


def make_synthetic_ios_app(root, *, build_number="1", version=None):
    app = root / "Halo.app"
    app.mkdir(parents=True, exist_ok=True)
    (app / "Halo").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 64)
    (app / "Halo").chmod(0o755)
    (app / "Assets.car").write_bytes(b"synthetic asset catalog")
    shutil.copyfile(ROOT / "port/macos/map-downloads.json", app / "map-downloads.json")
    shutil.copyfile(ROOT / "port/ios/MetalStartup.bin", app / "MetalStartup.bin")
    shutil.copytree(ROOT / "port/ios/Settings.bundle", app / "Settings.bundle")
    raw_plist = (ROOT / "port/ios/Info.plist.in").read_text()
    rendered = (
        raw_plist.replace("@HALO_BUNDLE_IDENTIFIER@", "local.halo.og.ios")
        .replace("@HALO_OG_VERSION@", version or read_version())
        .replace("@HALO_BUILD_NUMBER@", build_number)
    )
    info = plistlib.loads(rendered.encode())
    # Xcode adds this key from TARGETED_DEVICE_FAMILY at build time.
    info["UIDeviceFamily"] = [1, 2]
    (app / "Info.plist").write_bytes(plistlib.dumps(info))
    return app


class IosIpaPackagingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.guest = self.root / "halo_guest.elf"
        self.guest.write_bytes(b"\x7fELFsynthetic-ios-guest")

    def test_packaging_requires_app_resources(self):
        for resource in ("MetalStartup.bin", "map-downloads.json", "Settings.bundle/Root.plist"):
            with self.subTest(resource=resource):
                app = make_synthetic_ios_app(self.root / Path(resource).stem)
                (app / resource).unlink()
                with self.assertRaisesRegex(RuntimeError, "Missing iOS app resource"):
                    ios_build.package_ipa(app, self.root / ios_build.IPA_FILENAME)

    def test_validate_build_number(self):
        for valid in ("1", "42", "12.3", "1.2.3"):
            self.assertEqual(ios_build.validate_build_number(valid), valid)
        for invalid in ("", "1.", ".1", "1.2.3.4", "1.a", "v1", None):
            with self.subTest(invalid=invalid), self.assertRaises(RuntimeError):
                ios_build.validate_build_number(invalid)

    def test_package_ipa_strips_gamedata_and_mobileprovision_and_audits_cleanly(self):
        app = make_synthetic_ios_app(self.root / "src", build_number="42.1")
        (app / "GameData/maps").mkdir(parents=True)
        (app / "GameData/maps/ui.map").write_bytes(b"must not ship")
        (app / "embedded.mobileprovision").write_bytes(b"must not ship")
        ipa = self.root / "out" / ios_build.IPA_FILENAME

        signed_calls = []
        real_run = ios_build.run

        def fake_run(*args, **kwargs):
            if args and str(args[0]) == "codesign":
                signed_calls.append([str(a) for a in args])
                return
            return real_run(*args, **kwargs)

        with patch.object(ios_build, "run", side_effect=fake_run), \
                patch.object(ios_build, "git_source_revision", return_value="a" * 40):
            ios_build.package_ipa(
                app,
                ipa,
                build_number="42.1",
                adhoc=True,
                guest_path=self.guest,
                check_macho=False,
            )

        self.assertTrue(ipa.is_file())
        self.assertEqual(len(signed_calls), 1)
        self.assertNotIn("--entitlements", signed_calls[0])

        info, build_info = ios_build.audit_ipa(
            ipa, adhoc=True, expected_sha="a" * 40, check_macho=False
        )
        self.assertEqual(info["CFBundleVersion"], "42.1")
        self.assertEqual(info["CFBundleShortVersionString"], read_version())
        self.assertIn("Source: " + "a" * 40 + "\n", build_info)
        self.assertIn(f"Guest SHA-256: {hashlib.sha256(self.guest.read_bytes()).hexdigest()}\n", build_info)
        self.assertIn("Renderer: native Metal\n", build_info)
        self.assertIn("Platform: iOS arm64\n", build_info)

        with zipfile.ZipFile(ipa) as archive:
            names = set(archive.namelist())
        self.assertNotIn("Payload/Halo.app/GameData/maps/ui.map", names)
        self.assertNotIn("Payload/Halo.app/embedded.mobileprovision", names)
        for notice in ios_build.REQUIRED_LICENSE_FILES:
            self.assertIn(f"Payload/Halo.app/Licenses/{notice}", names)

    @unittest.skipUnless(shutil.which("xcodegen"), "XcodeGen needed to generate the Personal Team project")
    def test_xcode_kit_uses_the_audited_game_and_leaves_signing_to_the_player(self):
        app = make_synthetic_ios_app(self.root / "src")
        ios_build.write_build_info(app, build_number="1", guest_path=self.guest, revision="b" * 40)
        ios_build.stage_licenses(app)
        (app / "_CodeSignature").mkdir()
        (app / "_CodeSignature/CodeResources").touch()
        ipa = self.root / "game.ipa"
        with zipfile.ZipFile(ipa, "w") as archive:
            for path in app.rglob("*"):
                if path.is_file():
                    archive.write(path, Path("Payload/Halo.app") / path.relative_to(app))
        output = self.root / "kit.zip"
        with self.assertRaisesRegex(RuntimeError, "expected SHA"):
            ios_build.audit_ipa(ipa, check_macho=False, expected_sha="a" * 40, xcode_zip=output)
        self.assertFalse(output.exists())
        ios_build.audit_ipa(ipa, check_macho=False, xcode_zip=output)
        with zipfile.ZipFile(output) as archive:
            folder = "Halo OG.xcodeproj/"
            self.assertTrue(all(name.startswith(folder) for name in archive.namelist()))
            project = archive.read(folder + "project.pbxproj").decode()
            self.assertIn('TARGETED_DEVICE_FAMILY = "1,2";', project)
            self.assertIn("CODE_SIGN_STYLE = Automatic;", project)
            self.assertNotIn("DEVELOPMENT_TEAM =", project)
            self.assertFalse(any("_CodeSignature" in name for name in archive.namelist()))
            game = folder + "Game/"
            self.assertEqual(archive.read(game + "Halo"), (app / "Halo").read_bytes())
            self.assertTrue(archive.getinfo(game + "Halo").external_attr >> 16 & 0o100)
            info = plistlib.loads(archive.read(folder + "Info.plist"))
            self.assertEqual(info["CFBundleIdentifier"], "$(PRODUCT_BUNDLE_IDENTIFIER)")
            self.assertNotIn("UIDeviceFamily", info)

    def test_audit_ipa_rejects_forbidden_files_and_bad_metadata(self):
        app = make_synthetic_ios_app(self.root / "src")
        ios_build.write_build_info(app, build_number="1", guest_path=self.guest, revision="b" * 40)
        ios_build.stage_licenses(app)

        # Baseline valid zip passes check_macho=False
        good = self.root / "good.ipa"
        with zipfile.ZipFile(good, "w") as archive:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    archive.write(path, Path("Payload/Halo.app") / path.relative_to(app))
        ios_build.audit_ipa(good, adhoc=True, expected_sha="b" * 40, check_macho=False)

        # Wrong expected SHA is rejected.
        with self.assertRaisesRegex(RuntimeError, "expected SHA"):
            ios_build.audit_ipa(good, adhoc=True, expected_sha="c" * 40, check_macho=False)

        # Forbidden entries are rejected.
        for bad_entry in (
            "Payload/Halo.app/GameData/maps/ui.map",
            "Payload/Halo.app/ui.map",
            "Payload/Halo.app/embedded.mobileprovision",
            "Payload/Halo.app/cert.p12",
            "Unexpected/file.txt",
            "../escape.txt",
        ):
            with self.subTest(bad_entry=bad_entry):
                bad = self.root / (bad_entry.replace("/", "_").replace("..", "up") + ".ipa")
                with zipfile.ZipFile(good) as src, zipfile.ZipFile(bad, "w") as dst:
                    for item in src.infolist():
                        dst.writestr(item, src.read(item.filename))
                    dst.writestr(bad_entry, b"bad")
                with self.assertRaises(RuntimeError):
                    ios_build.audit_ipa(bad, adhoc=True, check_macho=False)

        # An iPhone-only build would put iPad back into phone compatibility mode.
        for mutation in (
            lambda info: info.pop("UIDeviceFamily"),
            lambda info: info.__setitem__("UIDeviceFamily", [1]),
            lambda info: info.__setitem__("UIDeviceFamily", [2]),
            lambda info: info.__setitem__("UIFileSharingEnabled", False),
            lambda info: info.__setitem__("LSSupportsOpeningDocumentsInPlace", False),
            lambda info: info.__setitem__("MinimumOSVersion", "27.0"),
            lambda info: info.__setitem__("CFBundleDisplayName", "Other App"),
            lambda info: info["CFBundleURLTypes"][0]["CFBundleURLSchemes"].append("halo"),
        ):
            mutated = self.root / f"mutated-{id(mutation)}.ipa"
            info = plistlib.loads((app / "Info.plist").read_bytes())
            mutation(info)
            with zipfile.ZipFile(good) as src, zipfile.ZipFile(mutated, "w") as dst:
                for item in src.infolist():
                    data = plistlib.dumps(info) if item.filename == "Payload/Halo.app/Info.plist" else src.read(item.filename)
                    dst.writestr(item, data)
            with self.assertRaises(RuntimeError):
                ios_build.audit_ipa(mutated, adhoc=True, check_macho=False)

    def test_workflow_and_entitlements_contract(self):
        workflow = (ROOT / ".github/workflows/ios-ipa.yml").read_text()
        self.assertIn("runs-on: namespace-profile-macos", workflow)
        self.assertIn("github.actor == github.repository_owner", workflow)
        self.assertIn("github.triggering_actor == github.repository_owner", workflow)
        self.assertIn("tools/ios_build.py --ipa", workflow)
        self.assertIn("name: halo-ios-arm64-ipa", workflow)
        self.assertEqual(testing_release.WORKFLOWS["ios-ipa.yml"], {"halo-ios-arm64-ipa": ios_build.IPA_FILENAME})

        entitlements = plistlib.loads((ROOT / "port/ios/Halo.entitlements").read_bytes())
        self.assertIs(entitlements.get(ios_build.EXTENDED_ADDRESSING), True)
        self.assertNotIn("--extended-virtual-addressing", workflow)


if __name__ == "__main__":
    unittest.main()
