"""Exercise release handling with offline, synthetic repositories and Codex profiles."""
from contextlib import contextmanager
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
UPDATER = ROOT / "task-orchestrator/scripts/update.py"
UPDATE = runpy.run_path(str(UPDATER))["check"].__globals__
PACKAGE = runpy.run_path(str(ROOT / "tools/package.py"))["package"]
NAME = UPDATE["NAME"]
FILES = tuple(sorted(UPDATE["ESSENTIAL_FILES"] | {"scripts/route.py"}))
CURRENT = "2.0.0"
RELEASE = "2.0.1"


@contextmanager
def working_directory(directory):
    previous = Path.cwd()
    os.chdir(directory)
    try:
        yield
    finally:
        os.chdir(previous)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Match install.py even if TEMP uses a short alias or a linked parent.
        self.root = Path(temp.name).resolve()
        self.home = self.root / "profile path"
        self.runtime = UPDATE["runtime"](self.home)
        self.target = UPDATE["target_path"](self.home)
        self.script = self.target / "scripts/update.py"
        self.baseline = self.runtime / "update-state.json"
        self.original = self.skill_files(CURRENT)
        for name, contents in self.original.items():
            dest = self.target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(contents)
        UPDATE["record_install"](self.home, self.target, True, False, files=FILES)
        self.settings = self.runtime / "settings.json"
        self.settings.write_text('{"updates":"notify"}\n', encoding="utf-8")
        self.rule = self.home / "AGENTS.md"
        self.rule.write_text("# Personal instructions\n", encoding="utf-8")
        self.venv = self.runtime / "venv/pyvenv.cfg"
        self.venv.parent.mkdir()
        self.venv.write_text("test runtime", encoding="utf-8")

    def skill_files(self, version):
        return {
            "VERSION": f"{version}\n".encode(),
            "SKILL.md": f"# Release {version}\n".encode(),
            "scripts/requirements.txt": b"synthetic==1\n",
            "scripts/update.py": UPDATER.read_bytes(),
            "scripts/route.py": b"print('offline')\n",
        }

    def zip(self, overrides=None, *, extra=(), version=RELEASE):
        names = {f"{NAME}/{k}": value for k, value in self.skill_files(version).items()}
        names["install.py"] = b"raise AssertionError('The updater must never run the installer')\n"
        names.update(overrides or {})
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as writer:
            for name, data in (*names.items(), *extra):
                writer.writestr(name, data)
        return archive.getvalue()

    def mocked_release(self, *, version=RELEASE, contents=None, changes=None, release_changes=None, allow_download=True):
        data = contents if contents is not None else self.zip(version=version)
        name = f"{NAME}-{version}.zip"
        tag = f"v{version}"
        url = f"{UPDATE['DOWNLOAD']}/{tag}/{name}"
        asset = {
            "name": name, "size": len(data), "browser_download_url": url,
            "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        }
        asset.update(changes or {})
        release = {"draft": False, "prerelease": False, "tag_name": tag, "assets": [asset]}
        release.update(release_changes or {})

        def fetch(requested, limit, *, binary=False):
            if binary:
                self.assertTrue(allow_download, "Updater downloaded in notification-only mode")
                self.assertEqual(requested, url)
                self.assertEqual(limit, len(data))
                return data
            self.assertEqual(requested, UPDATE["LATEST"])
            self.assertEqual(limit, UPDATE["STATE_LIMIT"])
            return json.dumps(release).encode()

        return patch.dict(UPDATE, fetch=fetch)

    def check(self, mode="auto", *, force=False):
        return UPDATE["check"](self.home, mode, force)

    def assert_profile_unchanged(self, version=CURRENT):
        for name, contents in self.skill_files(version).items():
            self.assertEqual((self.target / name).read_bytes(), contents, name)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), '{"updates":"notify"}\n')
        self.assertEqual(self.rule.read_text(encoding="utf-8"), "# Personal instructions\n")
        self.assertEqual(self.venv.read_text(encoding="utf-8"), "test runtime")

    def test_auto_update_and_windows_cli_rollback(self):
        with self.mocked_release():
            result = self.check()
        self.assertEqual(result["status"], "updated", result)
        self.assertEqual(result["version"], RELEASE)
        self.assert_profile_unchanged(RELEASE)
        script = subprocess.run(
            [sys.executable, "-I", "-B", str(self.script), "--codex-home", str(self.home), "--rollback"],
            cwd=self.root, capture_output=True, timeout=30, check=True,
        )
        self.assertEqual(json.loads(script.stdout), {"status": "rolled_back", "version": CURRENT})
        self.assert_profile_unchanged()
        self.assertEqual(UPDATE["rollback"](self.home)["status"], "blocked")
        with self.mocked_release():
            self.assertEqual(self.check(force=True)["status"], "blocked")
        with self.mocked_release(version="2.0.2"):
            self.assertEqual(self.check(force=True)["status"], "updated")

    def test_notify_manual_and_daily_limit(self):
        with patch.dict(UPDATE, fetch=lambda *a, **k: self.fail("Unexpected network access")):
            self.assertEqual(self.check("manual")["status"], "manual")
        self.assertEqual(UPDATE["read_mode"](self.home), "notify")
        with self.mocked_release(changes={"digest": None}, allow_download=False):
            self.assertEqual(self.check("notify")["status"], "error")
        with self.mocked_release(allow_download=False):
            self.assertEqual(self.check("notify", force=True)["status"], "available")
        with patch.dict(UPDATE, fetch=lambda *a, **k: self.fail("Fetched twice in the same day")):
            self.assertEqual(self.check()["status"], "skipped")
        with self.mocked_release(allow_download=False):
            self.assertEqual(self.check("manual", force=True)["status"], "available")
        self.assert_profile_unchanged()

    def test_integrity_blocks_changes_and_unregistered_files(self):
        for rel in ("SKILL.md", "notes.txt", "scripts/user files"):
            with self.subTest(path=rel):
                path = self.target / rel
                original = self.original.get(rel)
                path.write_bytes(b"Local data")
                if original is None:
                    # Re-running the installer may register its own files only.
                    UPDATE["record_install"](self.home, self.target, True, False, files=FILES)
                with patch.dict(UPDATE, fetch=lambda *a, **k: self.fail("Downloaded with local modifications")):
                    result = self.check(force=True)
                self.assertEqual(result["status"], "blocked", result)
                self.assertEqual(path.read_bytes(), b"Local data")
                if original is None:
                    path.unlink()
                else:
                    path.write_bytes(original)

    def test_unknown_baseline_and_busy_lock(self):
        with patch.dict(UPDATE, fetch=lambda *a, **k: self.fail("Unexpected download")):
            with UPDATE["installation_lock"](self.home):
                self.assertEqual(self.check()["status"], "busy")
            self.baseline.unlink()
            self.assertEqual(self.check()["status"], "blocked")

    def test_asset_metadata_and_integrity(self):
        for changes in (
            {"digest": None},
            {"digest": "sha256:" + "0" * 64},
            {"browser_download_url": "https://example.test/asset.zip"},
            {"size": UPDATE["ASSET_LIMIT"] + 1},
        ):
            with self.subTest(changes=changes):
                with self.mocked_release(changes=changes):
                    result = self.check(force=True)
                self.assertEqual(result["status"], "error", result)
                self.assert_profile_unchanged()

    def test_release_archive_validation(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            duplicate = self.zip(extra=(("install.py", b"duplicate entry"),))
        unexpected = (
            duplicate,
            self.zip(extra=(("../AGENTS.md", b"hostile"),)),
            self.zip(extra=((f"{NAME}/scripts/user.py", b"hostile"),)),
            self.zip(overrides={f"{NAME}/VERSION": b"9.1.0\n"}),
            self.zip(overrides={f"{NAME}/scripts/requirements.txt": b"synthetic==2\n"}),
            b"invalid ZIP",
        )
        for archive in unexpected:
            with self.subTest(archive=archive[-28:]):
                with self.mocked_release(contents=archive):
                    result = self.check(force=True)
                self.assertIn(result["status"], {"blocked", "error"}, result)
                self.assert_profile_unchanged()

    def test_rejects_symlink_entry_in_place_of_regular_file(self):
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as writer:
            for name, data in self.skill_files(RELEASE).items():
                writer.writestr(f"{NAME}/{name}", data)
            link = zipfile.ZipInfo("install.py")
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            writer.writestr(link, b"../AGENTS.md")
        with self.mocked_release(contents=archive.getvalue()):
            result = self.check()
        self.assertEqual(result["status"], "error", result)
        self.assert_profile_unchanged()

    def test_rollback_refuses_local_edits_to_either_version(self):
        with self.mocked_release():
            self.assertEqual(self.check()["status"], "updated")
        state = json.loads(self.baseline.read_text())
        previous = UPDATE["backup_path"](self.home, state["previous"]["slot"])
        for path in (self.target / "SKILL.md", previous / "SKILL.md"):
            original = path.read_bytes()
            path.write_bytes(b"Local edits to preserve")
            self.assertEqual(UPDATE["rollback"](self.home)["status"], "blocked")
            self.assertEqual(path.read_bytes(), b"Local edits to preserve")
            path.write_bytes(original)
        self.assert_profile_unchanged(RELEASE)

    def test_api_errors_and_major_version(self):
        with patch.dict(UPDATE, fetch=lambda *a, **k: b"<html>not GitHub JSON</html>"):
            self.assertEqual(self.check()["status"], "error")
        with self.mocked_release(release_changes={"prerelease": True}):
            self.assertEqual(self.check(force=True)["status"], "error")
        with self.mocked_release(version="3.0.0"):
            self.assertEqual(self.check(force=True)["status"], "blocked")
        self.assert_profile_unchanged()

    def test_cwd_inside_active_skill(self):
        with working_directory(self.target), self.mocked_release():
            result = self.check()
        self.assertEqual(result["status"], "blocked", result)
        self.assert_profile_unchanged()

    def test_failed_rename_restores_previous_version(self):
        rename = Path.rename

        def fail_incoming(source, target):
            if target == self.target and (source / "VERSION").read_text().strip() == RELEASE:
                raise PermissionError("Test failure replacing skill")
            return rename(source, target)

        with patch.object(Path, "rename", new=fail_incoming), self.mocked_release():
            result = self.check()
        self.assertEqual(result["status"], "error", result)
        self.assertNotIn("pending", json.loads(self.baseline.read_text()))
        self.assert_profile_unchanged()

    def test_recovery_after_first_rename_interruption(self):
        state = json.loads(self.baseline.read_text())
        old = "a" * 32
        incoming = "b" * 32
        staged = UPDATE["extract_skill"](self.zip(), UPDATE["backup_path"](self.home, incoming), state["installed"], RELEASE)
        state["pending"] = {"outgoing": old, "incoming": incoming, "installed": staged, "operation": "update"}
        UPDATE["write_state"](self.home, state)
        self.target.rename(UPDATE["backup_path"](self.home, old))
        with UPDATE["installation_lock"](self.home):
            UPDATE["recover_install"](self.home, locked=True)
        self.assert_profile_unchanged()
        self.assertNotIn("pending", json.loads(self.baseline.read_text()))

    def test_package_uses_only_curated_source_and_is_reproducible(self):
        source = self.root / "synthetic release source"
        for name in UPDATE["RELEASE_FILES"]:
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("synthetic release document\n", encoding="utf-8")
        (source / "install.py").write_text(f"FILES = {FILES!r}\n", encoding="utf-8")
        for name, data in self.skill_files(RELEASE).items():
            path = source / NAME / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (source / ".env").write_text("private", encoding="utf-8")
        (source / NAME / "session.json").write_text("private", encoding="utf-8")
        (source / ".git").mkdir()
        (source / ".git/config").write_text("private", encoding="utf-8")
        zip_path = PACKAGE(source, self.root / "release out")
        original = zip_path.read_bytes()
        self.assertEqual(zip_path.name, f"{NAME}-{RELEASE}.zip")
        with zipfile.ZipFile(zip_path) as archive:
            expected = UPDATE["RELEASE_FILES"] | {f"{NAME}/{path}" for path in FILES}
            self.assertEqual(set(archive.namelist()), expected)
        self.assertEqual(PACKAGE(source, zip_path.parent).read_bytes(), original)
        with self.mocked_release(contents=original):
            self.assertEqual(self.check()["status"], "updated")


if __name__ == "__main__":
    unittest.main()
