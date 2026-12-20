"""Synthetic CI fixtures exercise selection, integrity and publication guards."""

import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import ci_build, release_changelog, testing_release as release


SHA = "a" * 40
TAG = "v0.3.0"
DATE = "2026-10-03T00:00:00Z"
CHANGELOG = {"previous_tag": "test-v0.3.0-net11-setup2", "previous_sha": "b" * 40,
             "commits": [{"sha": "c" * 40, "subject": "Fix first launch setup"},
                         {"sha": SHA, "subject": "Show version on the home menu"}]}
OVERVIEW = {"summary": "This release improves combat feedback and player controls.",
            "highlights": ["Add an optional hardcore camo mode.",
                           "Correct the Overshield drain sound.",
                           "Improve control settings."]}
DESKTOP_BINARY = ("synthetic executable\0" + SHA + "\0" + DATE + "\0"
                  "https://api.github.com/repos/pfista/halo-og/releases?per_page=5\0"
                  "Halo OG update available\0Open download\0Stop checking\0Install update\0").encode()


class FixtureAPI:
    def __init__(self, root):
        self.sha = SHA
        self.claimed = False
        self.version = "0.3.0"
        self.overview = copy.deepcopy(OVERVIEW)
        self.overview_content = None
        self.get_calls, self.downloads = [], []
        self.posts = []
        self.runs, self.artifacts, self.archives = {}, {}, {}
        for run_id, (workflow, outputs) in enumerate(release.WORKFLOWS.items(), 1):
            run = {"id": run_id, "head_sha": SHA, "head_branch": "main", "status": "completed",
                   "conclusion": "success", "event": "push", "path": ".github/workflows/" + workflow,
                   "repository": {"id": 42, "full_name": release.REPOSITORY},
                   "head_repository": {"id": 42, "full_name": release.REPOSITORY},
                   "created_at": "2026-10-03T00:00:00Z"}
            self.runs[workflow] = run
            for name in outputs:
                artifact_id = len(self.artifacts) + 10
                path = root / f"{artifact_id}.zip"
                if workflow == "macos-dmg.yml":
                    data = b"synthetic disk image"
                    files = {release.DMG: data, "README.txt": "Apple Silicon, macOS 26",
                             "BuildInfo.txt": "Source: " + SHA + "\n",
                             "SHA256SUMS": hashlib.sha256(data).hexdigest() + "  " + release.DMG + "\n"}
                elif workflow == "ios-ipa.yml":
                    ipa_path = root / f"{artifact_id}.ipa"
                    with zipfile.ZipFile(ipa_path, "w") as ipa_archive:
                        ipa_archive.writestr("Payload/Halo.app/Halo", b"synthetic ios binary")
                        ipa_archive.writestr("Payload/Halo.app/Info.plist", b"synthetic plist")
                        ipa_archive.writestr("Payload/Halo.app/BuildInfo.txt", "Source: " + SHA + "\n")
                    data = ipa_path.read_bytes()
                    project_path = root / f"{artifact_id}.xcode.zip"
                    with zipfile.ZipFile(project_path, "w") as project:
                        prefix = "Halo OG.xcodeproj/"
                        project.writestr(prefix + "project.pbxproj", "CODE_SIGN_STYLE = Automatic;")
                        for entry in ("Info.plist", "GameInputs.xcfilelist", "GameOutputs.xcfilelist",
                                     "xcshareddata/xcschemes/Halo OG.xcscheme"):
                            project.writestr(prefix + entry, b"fixture")
                        project.writestr(prefix + "Game/Halo", b"synthetic ios binary")
                        project.writestr(prefix + "Game/BuildInfo.txt", "Source: " + SHA + "\n")
                    kit = project_path.read_bytes()
                    files = {release.IPA: data, release.XCODE: kit, "README.txt": "Apple Silicon, iOS 26",
                             "BuildInfo.txt": "Source: " + SHA + "\n",
                             "SHA256SUMS": f"{hashlib.sha256(data).hexdigest()}  {release.IPA}\n"
                                           f"{hashlib.sha256(kit).hexdigest()}  {release.XCODE}\n"}
                elif "windows" in name:
                    files = {"halo.exe": DESKTOP_BINARY + name.encode() + b".zip", "SDL3.dll": b"synthetic dll"}
                elif "linux" in name:
                    files = {"halo": DESKTOP_BINARY + name.encode() + b".zip"}
                else:
                    files = {"app-release.apk": b"synthetic apk"}
                with zipfile.ZipFile(path, "w") as archive:
                    for filename, data in files.items():
                        archive.writestr(filename, data)
                artifact = {"id": artifact_id, "name": name, "expired": False,
                            "expires_at": "2099-01-01T00:00:00Z", "size_in_bytes": path.stat().st_size,
                            "digest": "sha256:" + release.digest(path),
                            "workflow_run": {"id": run_id, "head_sha": SHA, "head_branch": "main",
                                             "repository_id": 42, "head_repository_id": 42}}
                self.artifacts[name] = artifact
                self.archives[artifact_id] = path

    def get(self, path, *, missing_ok=False):
        self.get_calls.append((path, missing_ok))
        if path == "git/ref/heads/main":
            return {"object": {"sha": self.sha}}
        if path == "git/commits/" + SHA:
            return {"sha": SHA, "committer": {"date": DATE}}
        if path.startswith(("git/ref/tags/", "releases/tags/")):
            return {"id": 1} if self.claimed else None
        if path.startswith("contents/"):
            if path.startswith("contents/docs/releases/"):
                if self.overview is None:
                    return None
                if self.overview_content is not None:
                    return copy.deepcopy(self.overview_content)
                return {"encoding": "base64",
                        "content": base64.b64encode(json.dumps(self.overview).encode()).decode()}
            if "halo_og_version.h" in path:
                return {"content": base64.b64encode(f'#define HALO_OG_VERSION "{self.version}"\n'.encode()).decode()}
            return {"content": base64.b64encode(b"#define HALO_PORT_NETWORK_VERSION 11\n").decode()}
        if path.startswith("actions/workflows/"):
            run = self.runs.get(path.split("/")[2])
            return {"workflow_runs": [copy.deepcopy(run)] if run else []}
        if path.startswith("actions/runs/"):
            if "/artifacts?" in path:
                name = path.split("name=")[1].split("&")[0]
                return {"artifacts": [copy.deepcopy(self.artifacts[name])] if name in self.artifacts else []}
            return copy.deepcopy(next(run for run in self.runs.values() if run["id"] == int(path.split("/")[2])))
        if path.startswith("actions/artifacts/"):
            return copy.deepcopy(next(a for a in self.artifacts.values() if a["id"] == int(path.split("/")[2])))
        raise AssertionError("Unexpected API request: " + path)

    def download(self, artifact_id, destination):
        self.downloads.append(artifact_id)
        shutil.copyfile(self.archives[artifact_id], destination)

    def post(self, path, payload):
        self.posts.append((path, payload))
        if path == "git/tags":
            return {"tag": payload["tag"], "sha": "d" * 40, "message": payload["message"],
                    "object": {"type": payload["type"], "sha": payload["object"]}}
        if path == "git/refs":
            self.claimed = True
            return {"ref": payload["ref"], "object": {"type": "tag", "sha": payload["sha"]}}
        raise AssertionError("Unexpected write: " + path)


class TestingReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.api = FixtureAPI(self.root)
        self.directory = self.root / "candidate"
        changelog = patch.object(release, "generate_changelog", side_effect=lambda *args: copy.deepcopy(CHANGELOG))
        self.changelog = changelog.start()
        self.addCleanup(changelog.stop)

    def prepare(self):
        return release.prepare(self.api, release.REPOSITORY, SHA, TAG, self.directory)

    def test_same_source_candidate_has_protocol_and_verifies(self):
        record = self.prepare()
        self.assertEqual(record["overview"], OVERVIEW)
        self.assertEqual(record["network_protocol"], 11)
        self.assertEqual(record["source_date"], DATE)
        self.assertEqual(len(record["artifacts"]), 5)
        self.assertEqual(release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory), record)
        self.assertEqual({p.name for p in self.directory.iterdir()}, release.ASSETS | {"release-notes.md"})

    def test_overview_reads_use_the_exact_selected_source_and_version(self):
        record = self.prepare()
        self.assertEqual(record["overview"], OVERVIEW)
        path = f"contents/docs/releases/{TAG}.json?ref={SHA}"
        self.assertEqual([call for call in self.api.get_calls if "docs/releases/" in call[0]],
                         [(path, True)])
        release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual([call for call in self.api.get_calls if "docs/releases/" in call[0]],
                         [(path, True), (path, True)])
        self.api.get_calls.clear()
        alternate_sha, alternate_tag = "e" * 40, "v0.3.1"
        self.assertEqual(release.source_overview(self.api, alternate_sha, alternate_tag), OVERVIEW)
        self.assertEqual(self.api.get_calls,
                         [(f"contents/docs/releases/{alternate_tag}.json?ref={alternate_sha}", True)])

    def test_missing_or_invalid_overview_fails_before_candidate_directory_or_downloads(self):
        invalid = [None, {}, {"summary": "Summary", "highlights": []},
                   {**OVERVIEW, "summary": "First paragraph\nSecond paragraph"},
                   {**OVERVIEW, "highlights": ["Duplicate", "Duplicate"]},
                   {**OVERVIEW, "extra": "Unexpected"}]
        for overview in invalid:
            self.api.overview = copy.deepcopy(overview)
            with self.subTest(overview=overview), self.assertRaisesRegex(RuntimeError, "overview"):
                self.prepare()
            self.assertFalse(self.directory.exists())
            self.assertEqual(self.api.downloads, [])

    def test_malformed_source_overview_content_fails_before_downloads(self):
        invalid = [[], {}, {"content": 1}, {"content": "!!!"},
                   {"content": base64.b64encode(b"{invalid json").decode()},
                   {"content": base64.b64encode(b"\xff").decode()}]
        for payload in invalid:
            self.api.overview_content = payload
            with self.subTest(payload=payload), self.assertRaisesRegex(RuntimeError, "release overview"):
                self.prepare()
            self.assertFalse(self.directory.exists())
            self.assertEqual(self.api.downloads, [])

    def test_release_download_table_and_setup_match_selected_source_and_tag(self):
        self.prepare()
        notes = (self.directory / "release-notes.md").read_text()
        source = f"https://github.com/{release.REPOSITORY}/blob/{SHA}"
        for path in ("README.md", "docs/playtesting.md", "docs/setup-ios.md", "port/linux/README.md#requirements"):
            self.assertIn(f"({source}/{path})", notes)
        self.assertIn("| Platform | Download |", notes)
        for asset in (release.DMG, release.XCODE, release.IPA, "halo-windows-release.zip", "halo-linux-release.zip", "halo-android-release.zip"):
            self.assertIn(f"[{asset}](https://github.com/{release.REPOSITORY}/releases/download/{TAG}/{asset})", notes)
        self.assertIn("automatically download approved complete community maps", notes)
        self.assertNotIn("all 40", notes)
        self.assertNotIn("863 MiB", notes)
        self.assertIn("Android map setup remains manual", notes)
        self.assertIn("ad-hoc signed and unnotarized", notes)
        self.assertIn("Physical cross-platform and Internet/NAT play still need testing", notes)
        self.assertNotIn("Downloads default off", notes)
        self.assertNotIn(".hogpkg", notes)
        self.assertNotIn(".mapog", notes)
        self.assertNotIn("/blob/main/", notes)
        (self.directory / "release-notes.md").write_text(notes.replace(SHA, "b" * 40))
        with self.assertRaisesRegex(RuntimeError, "notes changed"):
            release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)

    def test_release_links_and_protocol_follow_the_selected_candidate(self):
        record = self.prepare()
        record["tag"] = "v0.3.1"
        record["network_protocol"] = 12
        notes = release.release_notes(record)
        self.assertIn("/releases/download/v0.3.1/" + release.DMG, notes)
        self.assertIn("network protocol **12**", notes)
        self.assertNotIn("/releases/download/" + TAG + "/", notes)
        self.assertNotIn("network protocol **11**", notes)

    def test_version_only_tags_and_compiled_version_must_agree(self):
        release.validate_inputs(release.REPOSITORY, SHA, TAG)
        for tag in ("test-v0.3.0-net11", "v0.3", "0.3.0", "v0.3.0-beta", "v00.3.0", "v0.3.0+build1"):
            with self.subTest(tag=tag), self.assertRaises(RuntimeError):
                release.validate_inputs(release.REPOSITORY, SHA, tag)
        self.api.version = "0.3.1"
        with self.assertRaisesRegex(RuntimeError, "must match HALO_OG_VERSION"):
            self.prepare()
        self.assertFalse(self.directory.exists())

    def test_tag_and_release_share_the_complete_commit_changelog(self):
        record = self.prepare()
        notes = (self.directory / "release-notes.md").read_text()
        annotation = release.tag_message(record)
        self.assertEqual(release.release_title(record), "Halo OG v0.3.0")
        for text in (notes, annotation):
            self.assertIn("Overview\n\n", text)
            self.assertIn(OVERVIEW["summary"].rstrip("."), text)
            for highlight in OVERVIEW["highlights"]:
                self.assertIn(highlight.rstrip("."), text)
        for commit in CHANGELOG["commits"]:
            self.assertIn(commit["sha"][:7], notes)
            self.assertIn(commit["sha"][:7], annotation)
            self.assertIn(commit["subject"], notes)
            self.assertIn(commit["subject"], annotation)
        self.assertIn(CHANGELOG["previous_tag"], notes)
        self.assertIn(CHANGELOG["previous_tag"], annotation)
        self.assertIn(f'/compare/{CHANGELOG["previous_sha"]}...{SHA}', notes)
        self.assertEqual(notes.count("https://github.com/pfista/halo-og/commit/"), 1)

    def test_first_release_baseline_is_honest_and_rechecked_before_publication(self):
        first = {**CHANGELOG, "previous_tag": None,
                 "previous_sha": release_changelog.FIRST_RELEASE_BASELINE}
        self.changelog.side_effect = lambda *args: copy.deepcopy(first)
        record = self.prepare()
        self.assertIsNone(record["changelog"]["previous_tag"])
        self.assertEqual(release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory), record)
        for text in (release.release_notes(record), release.tag_message(record)):
            self.assertIn("All commits since baseline commit " + first["previous_sha"][:12], text)
            self.assertIn(f'/compare/{first["previous_sha"]}...{SHA}', text)
            self.assertNotIn(CHANGELOG["previous_tag"], text)
        # Another published release must replace the fallback, invalidating this candidate.
        self.changelog.side_effect = lambda *args: copy.deepcopy(CHANGELOG)
        with patch.object(release.subprocess, "run") as publish, self.assertRaisesRegex(RuntimeError, "previous release"):
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual(self.api.posts, [])
        publish.assert_not_called()

    def test_tampered_overview_cannot_publish_even_with_regenerated_notes_and_checksums(self):
        self.prepare()
        provenance = self.directory / "provenance.json"
        record = json.loads(provenance.read_text())
        record["overview"]["highlights"] = ["Claim a feature absent from the selected source"]
        provenance.write_text(json.dumps(record, indent=2) + "\n")
        (self.directory / "release-notes.md").write_text(release.release_notes(record))
        (self.directory / "SHA256SUMS").write_text("".join(
            f"{release.digest(self.directory / name)}  {name}\n"
            for name in sorted(release.ASSETS - {"SHA256SUMS"})))
        with patch.object(release.subprocess, "run") as publish, \
                self.assertRaisesRegex(RuntimeError, "Prepared release overview does not match selected source"):
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual(self.api.posts, [])
        publish.assert_not_called()

    def test_source_overview_is_rechecked_before_any_publication(self):
        self.prepare()
        self.api.overview["summary"] = "Different overview returned for the pinned source"
        with patch.object(release.subprocess, "run") as publish, \
                self.assertRaisesRegex(RuntimeError, "Prepared release overview does not match selected source"):
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual(self.api.posts, [])
        publish.assert_not_called()

    def test_publication_creates_annotation_then_ref_and_versioned_release(self):
        record = self.prepare()
        with patch.object(release.subprocess, "run") as publish:
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual(self.api.posts, [
            ("git/tags", {"tag": TAG, "message": release.tag_message(record), "object": SHA, "type": "commit"}),
            ("git/refs", {"ref": "refs/tags/" + TAG, "sha": "d" * 40})])
        command = publish.call_args.args[0]
        self.assertEqual(command[command.index("--title") + 1], "Halo OG v0.3.0")
        self.assertIn("--verify-tag", command)
        self.assertIn("--prerelease", command)
        self.assertIn("--latest=false", command)
        self.assertEqual(set(command[-len(release.ASSETS):]), {str(self.directory / name) for name in release.ASSETS})

    def test_changed_changelog_is_rejected_before_any_publication(self):
        self.prepare()
        record = json.loads((self.directory / "provenance.json").read_text())
        record["changelog"]["commits"].pop()
        (self.directory / "provenance.json").write_text(json.dumps(record))
        with patch.object(release.subprocess, "run") as publish, self.assertRaisesRegex(RuntimeError, "changelog"):
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual(self.api.posts, [])
        publish.assert_not_called()

    def test_new_baseline_is_rejected_before_any_publication(self):
        self.prepare()
        self.changelog.side_effect = lambda *args: {**CHANGELOG, "previous_tag": "v0.2.9"}
        with patch.object(release.subprocess, "run") as publish, self.assertRaisesRegex(RuntimeError, "previous release"):
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual(self.api.posts, [])
        publish.assert_not_called()

    def test_annotation_for_wrong_commit_cannot_be_referenced_or_released(self):
        record = self.prepare()
        response = {"tag": TAG, "sha": "d" * 40, "message": release.tag_message(record),
                    "object": {"type": "commit", "sha": "e" * 40}}
        with patch.object(self.api, "post", return_value=response) as write, \
                patch.object(release.subprocess, "run") as publish, self.assertRaisesRegex(RuntimeError, "annotated tag"):
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        write.assert_called_once()
        publish.assert_not_called()

    def test_main_advancement_during_verification_is_rechecked_before_writing(self):
        self.prepare()
        get = self.api.get
        reads = 0
        def advance(path, **kwargs):
            nonlocal reads
            if path == "git/ref/heads/main":
                reads += 1
                if reads == 2:
                    self.api.sha = "e" * 40
            return get(path, **kwargs)
        with patch.object(self.api, "get", side_effect=advance), patch.object(release.subprocess, "run") as publish, \
                self.assertRaisesRegex(RuntimeError, "latest main"):
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual(self.api.posts, [])
        publish.assert_not_called()

    def long_history(self, *subjects, count=100):
        """A release of `count` commits, their subjects taken in turn from `subjects`."""
        commits = [{"sha": f"{index:012x}".ljust(40, "0"),
                    "subject": subjects[index % len(subjects)] + f" {index} " + "x" * 150}
                   for index in range(1, count)] + [{"sha": SHA, "subject": "build: Halo OG " + TAG[1:]}]
        self.changelog.side_effect = lambda *args: copy.deepcopy({**CHANGELOG, "commits": commits})
        return commits

    def test_notes_too_long_for_installed_games_list_what_players_notice_and_attach_the_rest(self):
        commits = self.long_history("fix(render): a fix", "docs: a note", "feat(hud): a feature",
                                    "Merge pull request", "perf(opengl): a speed-up", "test: a check")
        record = self.prepare()
        notes = (self.directory / "release-notes.md").read_text()
        complete = (self.directory / release.COMPLETE_NOTES).read_text()
        self.assertEqual(notes, release.release_notes(record))
        self.assertEqual(complete, release.complete_release_notes(record))
        self.assertLess(len(notes.encode()), release.NOTES_LIMIT)
        self.assertGreaterEqual(len(complete.encode()), release.NOTES_LIMIT)
        noticed = [commit for commit in commits if commit["subject"].startswith(("fix", "feat", "perf"))]
        self.assertEqual(len(noticed), 49)
        for commit in commits:
            line = f"- {commit['sha'][:12]} "
            self.assertEqual(line in notes, commit in noticed)
            self.assertIn(line, complete)
            self.assertIn(line, release.tag_message(record))
        self.assertIn("The other 51 of this release's 100 commits", notes)
        self.assertIn(f"(https://github.com/{release.REPOSITORY}/releases/download/{TAG}/{release.COMPLETE_NOTES})", notes)
        # Everything else the notes carry is the same, and so is what the games look for.
        head, tail = complete.split("### All commits since", 1)
        self.assertTrue(notes.startswith(head))
        self.assertTrue(notes.endswith(tail.split("[Full comparison]", 1)[1]))
        for text in (notes, complete):
            self.assertEqual(text.count("https://github.com/pfista/halo-og/commit/"), 1)
            self.assertIn(f"https://github.com/pfista/halo-og/commit/{SHA})", text)
        # The checksums and the provenance record are of the builds, as before.
        self.assertNotIn(release.COMPLETE_NOTES, (self.directory / "SHA256SUMS").read_text())
        self.assertEqual(set(record["files"]), release.ASSETS - {"provenance.json", "SHA256SUMS"})
        self.assertEqual({path.name for path in self.directory.iterdir()},
                         release.ASSETS | {"release-notes.md", release.COMPLETE_NOTES})
        self.assertEqual(release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory), record)

        with patch.object(release.subprocess, "run") as publish:
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        command = publish.call_args.args[0]
        self.assertEqual(command[command.index("--notes-file") + 1], str(self.directory / "release-notes.md"))
        uploaded = command[command.index("--notes-file") + 2:]
        self.assertEqual(set(uploaded), {str(self.directory / name) for name in release.ASSETS | {release.COMPLETE_NOTES}})
        self.assertEqual(len(uploaded), len(release.ASSETS) + 1)
        self.assertNotIn(str(self.directory / "release-notes.md"), uploaded)

    def test_changed_or_missing_complete_notes_cannot_publish(self):
        self.long_history("fix(render): a fix", "docs: a note")
        self.prepare()
        attached = self.directory / release.COMPLETE_NOTES
        original = attached.read_text()
        for change, message in ((lambda: attached.write_text(original.replace("a note 1 ", "another note 1 ")),
                                 "complete release notes changed"),
                                (attached.unlink, "asset list changed")):
            change()
            with self.subTest(message=message), patch.object(release.subprocess, "run") as publish, \
                    self.assertRaisesRegex(RuntimeError, message):
                release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
            self.assertEqual(self.api.posts, [])
            publish.assert_not_called()
            attached.write_text(original)
        # Notes that fit have nothing attached, and a candidate that claims otherwise is refused.
        self.changelog.side_effect = lambda *args: copy.deepcopy(CHANGELOG)
        other = self.directory.parent / "fits"
        record = release.prepare(self.api, release.REPOSITORY, SHA, TAG, other)
        self.assertEqual(release.release_notes(record), release.complete_release_notes(record))
        self.assertFalse((other / release.COMPLETE_NOTES).exists())
        (other / release.COMPLETE_NOTES).write_text(release.complete_release_notes(record))
        with self.assertRaisesRegex(RuntimeError, "asset list changed"):
            release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, other)

    def test_notes_drop_the_commit_list_only_when_what_players_notice_does_not_fit(self):
        # Nothing here is a feature, a fix or a speed-up, so there is no shorter list to give.
        commits = self.long_history("Map work")
        record = self.prepare()
        notes = (self.directory / "release-notes.md").read_text()
        self.assertLess(len(notes.encode()), release.NOTES_LIMIT)
        self.assertIn("This release's 100 commits are left out here", notes)
        self.assertNotIn("commits since", notes)
        self.assertFalse(any(f"- {commit['sha'][:12]} " in notes for commit in commits))
        self.assertTrue(all(f"- {commit['sha'][:12]} " in (self.directory / release.COMPLETE_NOTES).read_text()
                            for commit in commits))
        self.assertEqual(release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory), record)
        # Every commit is one players notice, and they do not fit either.
        shutil.rmtree(self.directory)
        commits = self.long_history("fix(render): a fix")
        record = self.prepare()
        notes = (self.directory / "release-notes.md").read_text()
        self.assertIn("This release's 100 commits are left out here", notes)
        self.assertFalse(any(f"- {commit['sha'][:12]} " in notes for commit in commits))
        # A list of what players notice that fits is kept whole, never cut off.
        shutil.rmtree(self.directory)
        commits = self.long_history("docs: a note", "docs: another", "docs: a third", "fix(render): a fix")
        self.prepare()
        notes = (self.directory / "release-notes.md").read_text()
        self.assertEqual(sum(f"- {commit['sha'][:12]} " in notes for commit in commits), 25)

    def test_an_overview_too_long_for_installed_games_is_refused(self):
        self.long_history("fix(render): a fix")
        self.api.overview["summary"] = " ".join(["A summary no installed game could read."] * 500)
        with self.assertRaisesRegex(RuntimeError, "16 KiB limit even without their commit list"):
            self.prepare()
        self.assertFalse(self.directory.exists())

    def test_runs_from_other_source_branch_repository_or_event_are_rejected(self):
        run = self.api.runs["build.yml"]
        for field, value in (("head_sha", "b" * 40), ("head_branch", "other"), ("conclusion", "failure"),
                             ("event", "pull_request"), ("head_repository", {"full_name": "someone/fork"})):
            with self.subTest(field=field):
                changed = dict(run, **{field: value})
                with self.assertRaises(RuntimeError):
                    release.validate_run(changed, "build.yml", SHA)

    # The Mac job and build.yml's checks jobs hold every test CI keeps, so
    # each workflow's run must have succeeded as a whole, not only uploaded.
    def test_missing_failed_or_wrong_source_workflow_runs_fail_before_downloads(self):
        for workflow in release.WORKFLOWS:
            original = copy.deepcopy(self.api.runs[workflow])
            for changes in (None, {"conclusion": "failure"}, {"head_sha": "b" * 40}):
                with self.subTest(workflow=workflow, changes=changes):
                    if changes is None:
                        self.api.runs.pop(workflow, None)
                    else:
                        self.api.runs[workflow] = {**original, **changes}
                    with self.assertRaisesRegex(RuntimeError, f"No successful {workflow} run"):
                        self.prepare()
                    self.assertFalse(self.directory.exists())
                    self.assertEqual(self.api.downloads, [])
            self.api.runs[workflow] = original

    def test_workflow_results_are_rechecked_before_any_publication(self):
        self.prepare()
        for workflow in release.WORKFLOWS:
            original = copy.deepcopy(self.api.runs[workflow])
            for changes in ({"conclusion": "failure"}, {"head_sha": "b" * 40},
                            {"path": ".github/workflows/other.yml"}):
                with self.subTest(workflow=workflow, changes=changes):
                    self.api.runs[workflow] = {**original, **changes}
                    with patch.object(release.subprocess, "run") as publish, \
                            self.assertRaisesRegex(RuntimeError, f"{workflow} run"):
                        release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
                    self.assertEqual(self.api.posts, [])
                    publish.assert_not_called()
            self.api.runs[workflow] = original

    def test_prepared_candidate_without_a_build_provenance_cannot_publish(self):
        self.prepare()
        provenance = self.directory / "provenance.json"
        record = json.loads(provenance.read_text())
        record["artifacts"] = [item for item in record["artifacts"] if item["workflow"] != "macos-dmg.yml"]
        provenance.write_text(json.dumps(record, indent=2) + "\n")
        (self.directory / "SHA256SUMS").write_text("".join(
            f"{release.digest(self.directory / name)}  {name}\n"
            for name in sorted(release.ASSETS - {"SHA256SUMS"})))
        with patch.object(release.subprocess, "run") as publish, \
                self.assertRaisesRegex(RuntimeError, "artifact provenance is incomplete"):
            release.publish_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.assertEqual(self.api.posts, [])
        publish.assert_not_called()

    def test_missing_expired_and_wrong_source_artifacts_fail(self):
        del self.api.artifacts["halo-linux-release"]
        with self.assertRaisesRegex(RuntimeError, "Expected one"):
            self.prepare()
        artifact = self.api.artifacts["halo-windows-release"]
        for changes in ({"expired": True}, {"expires_at": "2000-01-01T00:00:00Z"},
                        {"workflow_run": {"id": 999}}, {"digest": ""}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                release.validate_artifact(dict(artifact, **changes), artifact["name"], self.api.runs["build.yml"], SHA)

    def test_downloaded_archive_hash_is_checked(self):
        self.api.artifacts["halo-macos-arm64-dmg"]["digest"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            self.prepare()

    def test_desktop_binaries_without_matching_notice_identity_cannot_be_published(self):
        for platform, executable in (("windows", "halo.exe"), ("linux", "halo")):
            for missing in (SHA, DATE, "Open download", "Stop checking", "Install update",
                            "https://api.github.com/repos/pfista/halo-og/releases?per_page=5",
                            f"halo-{platform}-release.zip"):
                with self.subTest(platform=platform, missing=missing):
                    path = self.root / f"{platform}-missing.zip"
                    with zipfile.ZipFile(path, "w") as archive:
                        binary = DESKTOP_BINARY + f"halo-{platform}-release.zip".encode()
                        archive.writestr(executable, binary.replace(missing.encode(), b"disabled"))
                        if platform == "windows":
                            archive.writestr("SDL3.dll", b"fixture")
                    with self.assertRaisesRegex(RuntimeError, "discovery or source identity missing"):
                        release.check_platform_archive(path, f"halo-{platform}-release",
                                                       source_sha=SHA, source_stamp=DATE)

    def test_mac_buildinfo_and_disk_image_hash_are_checked(self):
        for filename, value, expected in (("BuildInfo.txt", "Source: wrong\n", "BuildInfo"),
                                          ("SHA256SUMS", "wrong\n", "checksum")):
            with self.subTest(filename=filename):
                archive_path = self.root / (filename + ".zip")
                with zipfile.ZipFile(self.api.archives[10]) as original, zipfile.ZipFile(archive_path, "w") as output:
                    for name in original.namelist():
                        output.writestr(name, value if name == filename else original.read(name))
                destination = self.root / filename
                destination.mkdir()
                with self.assertRaisesRegex(RuntimeError, expected):
                    release.collect_mac(archive_path, destination, SHA)

    def test_ios_buildinfo_checksum_and_bundle_contents_are_checked(self):
        ios_archive = self.api.archives[self.api.artifacts["halo-ios-arm64-ipa"]["id"]]
        for filename, value, expected in (("BuildInfo.txt", "Source: wrong\n", "BuildInfo"),
                                          ("SHA256SUMS", "wrong\n", "checksum")):
            with self.subTest(filename=filename):
                archive_path = self.root / ("ios-" + filename + ".zip")
                with zipfile.ZipFile(ios_archive) as original, zipfile.ZipFile(archive_path, "w") as output:
                    for name in original.namelist():
                        output.writestr(name, value if name == filename else original.read(name))
                destination = self.root / ("ios-" + filename)
                destination.mkdir()
                with self.assertRaisesRegex(RuntimeError, expected):
                    release.collect_ios(archive_path, destination, SHA)
        for bad_entry in ("Payload/Halo.app/GameData/maps/ui.map", "Payload/Halo.app/embedded.mobileprovision"):
            with self.subTest(bad_entry=bad_entry):
                bad_ipa = self.root / ("bad-" + Path(bad_entry).name + ".ipa")
                with zipfile.ZipFile(bad_ipa, "w") as archive:
                    archive.writestr("Payload/Halo.app/Halo", b"bin")
                    archive.writestr("Payload/Halo.app/Info.plist", b"plist")
                    archive.writestr(bad_entry, b"forbidden")
                with self.assertRaises(RuntimeError):
                    release.check_ios_ipa(bad_ipa)

    def test_ios_project_rejects_extra_files_mismatched_game_and_saved_team(self):
        self.prepare()
        path = self.directory / release.XCODE
        with zipfile.ZipFile(path) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        for name, data in (("Game/Halo", b"loose binary"),
                           ("Other.xcodeproj/project.pbxproj", b"other project"),
                           ("Halo OG.xcodeproj/Game/Halo", b"different binary"),
                           ("Halo OG.xcodeproj/project.pbxproj", b"CODE_SIGN_STYLE = Automatic; DEVELOPMENT_TEAM = example;")):
            with self.subTest(name=name), zipfile.ZipFile(path, "w") as archive:
                for entry, content in {**files, name: data}.items():
                    archive.writestr(entry, content)
            with self.assertRaises(RuntimeError):
                release.check_xcode_project(self.directory)

    def test_legacy_mac_filename_cannot_be_published_as_the_renamed_app(self):
        legacy = "Halo-CE-Universal-macos-arm64.dmg"
        archive_path = self.root / "legacy-mac.zip"
        with zipfile.ZipFile(self.api.archives[10]) as original, zipfile.ZipFile(archive_path, "w") as output:
            for name in original.namelist():
                data = original.read(name)
                if name == "SHA256SUMS":
                    data = data.replace(release.DMG.encode(), legacy.encode())
                output.writestr(legacy if name == release.DMG else name, data)
        self.directory.mkdir()
        with self.assertRaisesRegex(RuntimeError, "Unexpected files"):
            release.collect_mac(archive_path, self.directory, SHA)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_restricted_and_escaping_archive_entries_are_rejected(self):
        for name in ("../escape", "/absolute", "maps/ui.map", "disc.ISO", "signing.p12", "embedded.mobileprovision"):
            with self.subTest(name=name):
                path = self.root / "unsafe.zip"
                with zipfile.ZipFile(path, "w") as archive:
                    archive.writestr(name, "synthetic")
                with self.assertRaises(RuntimeError):
                    release.validate_zip(path)

    def test_publication_recheck_refuses_advanced_main_claimed_tag_or_changed_asset(self):
        self.prepare()
        self.api.sha = "b" * 40
        with self.assertRaisesRegex(RuntimeError, "latest main"):
            release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.api.sha, self.api.claimed = SHA, True
        with self.assertRaisesRegex(RuntimeError, "already exists"):
            release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)
        self.api.claimed = False
        (self.directory / release.DMG).write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "asset changed"):
            release.verify_candidate(self.api, release.REPOSITORY, SHA, TAG, self.directory)

    def test_fork_ci_cannot_offer_upstream_updates(self):
        environment = {"GITHUB_REPOSITORY": release.REPOSITORY, "GITHUB_REF": "refs/heads/main",
                       "GITHUB_RUN_NUMBER": "70", "HALO_BUILD_NUMBER": "999"}
        self.assertEqual(ci_build.update_build_number(environment), "0")
        environment["GITHUB_REPOSITORY"] = "cybersecurity/halo-ce-universal"
        self.assertEqual(ci_build.update_build_number(environment), "70")
        environment["GITHUB_REF"] = "refs/heads/feature"
        self.assertEqual(ci_build.update_build_number(environment), "0")

    def test_fork_android_apks_increment_install_code_without_enabling_updater(self):
        (self.root / ci_build.APKS["release"]).parent.mkdir(parents=True)
        (self.root / ci_build.APKS["release"]).write_bytes(b"fixture APK")
        for dependency in ("extract-xiso", "miniupnpc"):
            license = self.root / "port/third_party" / dependency / "LICENSE.TXT"
            if dependency == "miniupnpc":
                license = license.with_name("LICENSE")
            license.parent.mkdir(parents=True)
            license.write_text("fixture license")
        notices = {
            "port/assets/fonts/Overpass-OFL.txt": "Overpass-OFL.txt",
            "port/assets/fonts/OpenCE-OFL.txt": "OpenCE-OFL.txt",
            "port/assets/fonts/Newtown-LICENSE.txt": "Newtown-LICENSE.txt",
            "port/assets/fonts/README.md": "fonts-README.md",
            "port/third_party/stb/LICENSE": "stb-LICENSE.txt",
        }
        for source, name in notices.items():
            notice = self.root / source
            notice.parent.mkdir(parents=True, exist_ok=True)
            notice.write_text("fixture notice: " + name)
        for number in ("70", "71"):
            commands = []
            def capture(command, cwd=None):
                commands.append((command, os.environ["HALO_BUILD_NUMBER"]))
            environment = {"GITHUB_REPOSITORY": release.REPOSITORY, "GITHUB_REF": "refs/heads/main",
                           "GITHUB_RUN_NUMBER": number, "HALO_BUILD_NUMBER": "999"}
            with self.subTest(number=number), patch.dict(os.environ, environment, clear=True), \
                    patch.object(ci_build, "ROOT", self.root), patch.object(ci_build, "run", capture), \
                    patch("sys.argv", ["ci_build.py", "android", "release"]):
                self.assertEqual(ci_build.main(), 0)
            gradle, updater_number = commands[-1]
            self.assertIn("-PhaloInstallBuildNumber=" + number, gradle)
            self.assertIn("assembleRelease", gradle)
            self.assertTrue(all(update == "0" for _, update in commands))
            self.assertEqual(updater_number, "0")
            for name in notices.values():
                self.assertEqual((self.root / "dist/halo-android-release" / name).read_text(),
                                 "fixture notice: " + name)
        for invalid in ("", "-1", "abc", "2100000001", "²"):
            with self.subTest(invalid=invalid):
                self.assertEqual(ci_build.android_install_build_number({"GITHUB_RUN_NUMBER": invalid}), "0")


if __name__ == "__main__":
    unittest.main()
