"""Check and apply compatible Task Orchestrator GitHub releases."""
import argparse
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import hashlib
import http.client
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import stat
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4
import zipfile
import zlib

NAME = "task-orchestrator"
REPO = f"RTDF8/{NAME}"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
CDN_HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
RELEASE_FILES = frozenset({
    "install.py", "Install-Windows.cmd", "LICENSE", "README.md", "README.es.md",
    "README.ja.md", "README.ru.md", "README.zh-CN.md", "INSTALL.md", "INSTALL.ru.md",
    "INSTALL_FOR_AGENTS.md", "EXAMPLES.md", "BENCHMARKS.md", "assets/flow.svg",
    "tools/benchmark.py", "tools/arena.py", "tools/workloads.py",
    "tools/blind/build.py", "tools/blind/judge.py",
})
ESSENTIAL_FILES = {"SKILL.md", "VERSION", "scripts/requirements.txt", "scripts/update.py"}
MODES = {"manual", "notify", "auto"}
STATE_LIMIT = 1024 * 1024
ASSET_LIMIT = 8 * 1024 * 1024
TREE_LIMIT = 16 * 1024 * 1024
MEMBER_LIMIT = 128
VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")
HASH_PATTERN = re.compile(r"[0-9a-f]{64}")
SLOT_PATTERN = re.compile(r"[0-9a-f]{32}")
FILE_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*(/[A-Za-z0-9_][A-Za-z0-9._-]*)*")


class Blocked(ValueError):
    """The local profile or release requires an explicit installation."""


class Busy(OSError):
    """The profile's install lock is held by another process."""


def home_path(home):
    return Path(home).expanduser().resolve()


def runtime(home):
    return home / "skill-runtimes" / NAME


def target_path(home):
    return home / "skills" / NAME


def path_type(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise Blocked(f"Linked path requires review: {path}")
    if stat.S_ISDIR(info.st_mode):
        return "directory"
    if stat.S_ISREG(info.st_mode):
        return "file"
    raise Blocked(f"Unsupported path requires review: {path}")


def directory(path, *, create=False):
    if create:
        path.mkdir(exist_ok=True)
    if path_type(path) != "directory":
        raise Blocked(f"Expected a directory at {path}")


def runtime_directories(home, *, create=False):
    if create:
        home.mkdir(parents=True, exist_ok=True)
    directory(home / "skill-runtimes", create=create)
    directory(runtime(home), create=create)


@contextmanager
def installation_lock(home):
    home = home_path(home)
    runtime_directories(home, create=True)
    lock = runtime(home) / "update.lock"
    if path_type(lock) not in (None, "file"):
        raise Blocked(f"Expected an updater lock file at {lock}")
    with lock.open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise Busy("Another Task Orchestrator installation or check is running.") from error
        yield


def version_tuple(version):
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        raise ValueError("Expected a stable version in MAJOR.MINOR.PATCH form.")
    return tuple(map(int, version.split(".")))


def known_files(paths):
    files = set(paths)
    if (not ESSENTIAL_FILES <= files or len(files) > MEMBER_LIMIT
            or len(files) != len(paths)
            or any(not isinstance(path, str) or not FILE_PATTERN.fullmatch(path)
                   or any(part.endswith(".") for part in path.split("/")) for path in files)
            or len({path.casefold() for path in files}) != len(files)):
        raise ValueError("Invalid managed skill file list.")
    return files


def installer_files(repo):
    """Read the explicit allowlist from the local, user-selected installer."""
    return runpy.run_path(str(repo / "install.py"))["FILES"]


def managed_directories(files):
    return {parent.as_posix() for name in files for parent in PurePosixPath(name).parents
            if parent != PurePosixPath(".")}


def read_limited(path, limit):
    if path_type(path) != "file":
        raise Blocked(f"Expected a regular file at {path}")
    with path.open("rb") as handle:
        contents = handle.read(limit + 1)
    if len(contents) > limit:
        raise ValueError(f"{path.name} exceeds the supported size.")
    return contents


def hashes(root, files, *, reject_extra=True):
    directory(root)
    expected_dirs = managed_directories(files)
    for name in sorted(expected_dirs):
        directory(root / name)
    if reject_extra:
        for folder in (".", *sorted(expected_dirs)):
            for child in (root / folder).iterdir():
                name = child.relative_to(root).as_posix()
                if name not in files and name not in expected_dirs:
                    raise Blocked(f"Unregistered skill path {name}. Local files were preserved.")
    remaining = TREE_LIMIT
    entries = {}
    for name in sorted(files):
        content = read_limited(root / name, remaining)
        entries[name] = hashlib.sha256(content).hexdigest()
        remaining -= len(content)
    return entries


def snapshot(root, files, core_only, global_rule, *, reject_extra=True):
    directory(root)
    version = read_limited(root / "VERSION", 128).decode("ascii").strip()
    version_tuple(version)
    return {
        "version": version,
        "files": hashes(root, files, reject_extra=reject_extra),
        "core_only": core_only,
        "global_rule": global_rule,
    }


def installed_matches(root, install):
    if hashes(root, install["files"].keys()) != install["files"]:
        raise Blocked("Installed skill files were modified. Local files were preserved.")


def read_json(path):
    if path_type(path) is None:
        return {}
    data = json.loads(read_limited(path, STATE_LIMIT))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path.name}.")
    return data


def write_state(home, state):
    path = runtime(home) / "update-state.json"
    if path_type(path) not in (None, "file"):
        raise Blocked(f"Expected a regular file at {path}")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(state, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def validate_install(install):
    if not isinstance(install, dict) or set(install) != {"version", "files", "core_only", "global_rule"}:
        raise ValueError("Invalid updater integrity baseline.")
    version_tuple(install["version"])
    files = install["files"]
    if (not isinstance(files, dict) or
            any(not isinstance(value, str) or not HASH_PATTERN.fullmatch(value) for value in files.values())
            or type(install["core_only"]) is not bool or type(install["global_rule"]) is not bool):
        raise ValueError("Invalid updater integrity baseline.")
    known_files(files.keys())


def backup_path(home, slot):
    if not isinstance(slot, str) or not SLOT_PATTERN.fullmatch(slot):
        raise ValueError("Invalid updater backup identifier.")
    root = runtime(home) / "update-backups"
    directory(root, create=True)
    return root / slot


def record_install(home, target, core_only, global_rule, *, files=None, locked=False):
    """Register installer-managed files without including pre-existing local additions."""
    home = home_path(home)
    target = Path(target)
    if target.absolute() != target_path(home):
        raise Blocked("Unexpected updater installation destination.")
    if files is None:
        files = installer_files(Path(__file__).resolve().parents[2])
    with nullcontext() if locked else installation_lock(home):
        directory(target.parent)
        baseline = snapshot(target, known_files(files), core_only, global_rule, reject_extra=False)
        validate_install(baseline)
        state = read_json(runtime(home) / "update-state.json")
        if state.get("pending") is not None:
            raise Blocked("Finish the pending update recovery before registering an installation.")
        if state.get("installed") != baseline:
            write_state(home, {"installed": baseline})


def read_mode(home):
    parent = home / "skill-runtimes"
    if path_type(parent) is None:
        return "manual"
    directory(parent)
    managed = runtime(home)
    if path_type(managed) is None:
        return "manual"
    directory(managed)
    mode = read_json(managed / "settings.json").get("updates", "manual")
    if not isinstance(mode, str) or mode not in MODES:
        raise ValueError("Invalid updater mode in settings.json.")
    return mode


class DownloadRedirect(HTTPRedirectHandler):
    def __init__(self, cdn):
        self.cdn = cdn

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if not self.cdn or url.scheme != "https" or url.netloc not in CDN_HOSTS:
            raise ValueError("Unexpected GitHub release redirect.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit, *, binary=False):
    accept = "application/octet-stream" if binary else "application/vnd.github+json"
    request = Request(url, headers={"Accept": accept, "User-Agent": f"{NAME}-updater"})
    client = build_opener(DownloadRedirect(binary))
    with client.open(request, timeout=15) as response:
        length = response.headers.get("Content-Length")
        if length is not None and not 0 <= int(length) <= limit:
            raise ValueError("GitHub release response exceeds the supported size.")
        contents = response.read(limit + 1)
    if len(contents) > limit:
        raise ValueError("GitHub release response exceeds the supported size.")
    return contents


def latest_release():
    release = json.loads(fetch(LATEST, STATE_LIMIT))
    if (not isinstance(release, dict) or release.get("draft") is not False
            or release.get("prerelease") is not False or not isinstance(release.get("tag_name"), str)):
        raise ValueError("Expected a stable release from GitHub.")
    tag = release["tag_name"]
    version = tag.removeprefix("v")
    version_tuple(version)
    return version, tag, release.get("assets")


def asset_details(version, tag, assets):
    name = f"{NAME}-{version}.zip"
    if not isinstance(assets, list):
        raise ValueError("GitHub release metadata has no valid asset list.")
    matching = [asset for asset in assets if isinstance(asset, dict) and asset.get("name") == name]
    if len(matching) != 1:
        raise ValueError(f"GitHub release must contain one {name} asset.")
    asset = matching[0]
    expected_url = f"{DOWNLOAD}/{tag}/{name}"
    digest, size = asset.get("digest"), asset.get("size")
    if not isinstance(digest, str) or not digest.startswith("sha256:") or not HASH_PATTERN.fullmatch(digest[7:]):
        raise ValueError("GitHub did not provide a valid SHA-256 asset digest.")
    if type(size) is not int or not 0 < size <= ASSET_LIMIT:
        raise ValueError("GitHub release archive has an unsupported size.")
    if asset.get("browser_download_url") != expected_url:
        raise ValueError("GitHub release archive has an unexpected download URL.")
    return expected_url, size, digest[7:]


def verified_asset(url, size, digest):
    contents = fetch(url, size, binary=True)
    if len(contents) != size or hashlib.sha256(contents).hexdigest() != digest:
        raise ValueError("GitHub release archive did not match its published size and digest.")
    return contents


def extract_skill(contents, stage, install, version):
    files = known_files(install["files"].keys())
    expected = {f"{NAME}/{file}" for file in files}
    permitted = RELEASE_FILES | expected
    with zipfile.ZipFile(BytesIO(contents)) as archive:
        members = archive.infolist()
        names = {member.orig_filename for member in members}
        if (len(members) > MEMBER_LIMIT or len(names) != len(members) or not expected <= names
                or not names <= permitted or "install.py" not in names):
            raise Blocked("The release has unexpected, duplicate, or changed paths. Install manually.")
        if sum(member.file_size for member in members) > TREE_LIMIT:
            raise ValueError("Expanded GitHub release exceeds the supported size.")
        for member in members:
            mode = stat.S_IFMT(member.external_attr >> 16)
            if (mode not in (0, stat.S_IFREG) or member.external_attr & 0x10
                    or member.flag_bits & 1 or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise ValueError("GitHub release contains an unsupported ZIP entry.")
        requirements = f"{NAME}/scripts/requirements.txt"
        if hashlib.sha256(archive.read(requirements)).hexdigest() != install["files"]["scripts/requirements.txt"]:
            raise Blocked("Release dependencies changed. Install manually to update the environment.")
        expected_version = archive.read(f"{NAME}/VERSION").decode("ascii").strip()
        if expected_version != version:
            raise ValueError("The release ZIP and GitHub version do not match.")
        stage.mkdir()
        for name in sorted(files):
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.read(f"{NAME}/{name}"))
    return snapshot(stage, files, install["core_only"], install["global_rule"])


def guard_working_directory(target):
    if Path.cwd().resolve().is_relative_to(target.resolve()):
        raise Blocked("Run the updater from outside the installed skill directory.")


def recover(home, state):
    """Recover a directory swap whose journal was written before either rename."""
    pending = state.get("pending")
    if pending is None:
        return
    if not isinstance(pending, dict) or set(pending) != {"outgoing", "incoming", "installed", "operation"}:
        raise ValueError("Invalid pending update.")
    validate_install(pending["installed"])
    if pending["operation"] not in ("update", "rollback") or pending["incoming"] == pending["outgoing"]:
        raise ValueError("Invalid pending update operation.")
    outgoing = backup_path(home, pending["outgoing"])
    incoming = backup_path(home, pending["incoming"])
    target = target_path(home)
    current_type = path_type(target)
    outgoing_type = path_type(outgoing)
    if current_type is None and outgoing_type == "directory":
        outgoing.rename(target)
    elif current_type == "directory" and outgoing_type == "directory" and path_type(incoming) is None:
        installed_matches(target, pending["installed"])
        installed_matches(outgoing, state["installed"])
        if pending["operation"] == "update":
            state["previous"] = {"slot": pending["outgoing"], "installed": state["installed"]}
            state.pop("hold_version", None)
        else:
            state["hold_version"] = state["installed"]["version"]
            state.pop("previous", None)
        state["installed"] = pending["installed"]
    elif current_type != "directory" or outgoing_type is not None:
        raise Blocked("Update recovery needs review. The live directory and backups were preserved.")
    state.pop("pending")
    write_state(home, state)


def recover_install(home, *, locked=False):
    """Allow the explicit installer to recover before inspecting the skill tree."""
    home = home_path(home)
    with nullcontext() if locked else installation_lock(home):
        state = read_json(runtime(home) / "update-state.json")
        if state.get("pending") is not None:
            directory(home / "skills")
            validate_install(state.get("installed"))
            recover(home, state)


def load_state(home):
    directory(home / "skills")
    state = read_json(runtime(home) / "update-state.json")
    if "installed" not in state:
        raise Blocked("No integrity baseline. Install Task Orchestrator manually first.")
    validate_install(state["installed"])
    recover(home, state)
    return state


def swap(home, state, incoming_slot, install, *, operation):
    target = target_path(home)
    guard_working_directory(target)
    installed_matches(target, state["installed"])
    incoming = backup_path(home, incoming_slot)
    installed_matches(incoming, install)
    outgoing_slot = uuid4().hex
    outgoing = backup_path(home, outgoing_slot)
    if path_type(outgoing) is not None:
        raise Blocked("Backup destination is occupied.")
    state["pending"] = {
        "outgoing": outgoing_slot, "incoming": incoming_slot,
        "installed": install, "operation": operation,
    }
    write_state(home, state)
    try:
        target.rename(outgoing)
        # Recheck the directory that was moved before replacing it.
        installed_matches(outgoing, state["installed"])
        incoming.rename(target)
    finally:
        recover(home, state)


def error_result(error):
    status = "busy" if isinstance(error, Busy) else "blocked" if isinstance(error, Blocked) else "error"
    return {"status": status, "message": str(error)}


EXPECTED_ERRORS = (OSError, ValueError, RuntimeError, http.client.HTTPException, zipfile.BadZipFile, zlib.error, EOFError)


def check(home, mode, force=False):
    """Return a structured result and limit normal checks to once per UTC day."""
    result = {}
    try:
        if not isinstance(mode, str) or mode not in MODES:
            raise ValueError("Set the updater mode to manual, notify, or auto.")
        result["mode"] = mode
        if mode == "manual" and not force:
            return dict(result, status="manual")
        home = home_path(home)
        if path_type(home / "skill-runtimes") is None:
            raise Blocked("No integrity baseline. Install Task Orchestrator manually first.")
        with installation_lock(home):
            state = load_state(home)
            install = state["installed"]
            target = target_path(home)
            result["version"] = install["version"]
            installed_matches(target, install)
            today = datetime.now(timezone.utc).date().isoformat()
            if state.get("last_day") == today and not force:
                return dict(result, status="skipped")
            state["last_day"] = today
            write_state(home, state)
            version, tag, assets = latest_release()
            result["latest"] = version
            current = version_tuple(install["version"])
            advertised = version_tuple(version)
            if advertised <= current:
                return dict(result, status="current")
            if mode != "auto":
                asset_details(version, tag, assets)
                return dict(result, status="available")
            if advertised[0] != current[0]:
                raise Blocked("The release changes the major version. Install manually.")
            held = state.get("hold_version")
            if held is not None and advertised <= version_tuple(held):
                raise Blocked("This release was rolled back. Install manually or wait for a newer release.")
            guard_working_directory(target)
            contents = verified_asset(*asset_details(version, tag, assets))
            incoming = uuid4().hex
            updated = extract_skill(contents, backup_path(home, incoming), install, version)
            swap(home, state, incoming, updated, operation="update")
            return dict(result, status="updated", version=version)
    except EXPECTED_ERRORS as error:
        return dict(result, **error_result(error))


def rollback(home):
    """Restore the last auto-updated installation if both versions are intact."""
    try:
        home = home_path(home)
        if path_type(home / "skill-runtimes") is None:
            raise Blocked("No integrity baseline. Install Task Orchestrator manually first.")
        with installation_lock(home):
            state = load_state(home)
            previous = state.get("previous")
            if not isinstance(previous, dict) or set(previous) != {"slot", "installed"}:
                raise Blocked("No automatic update is available to roll back.")
            validate_install(previous["installed"])
            swap(home, state, previous["slot"], previous["installed"], operation="rollback")
            return {"status": "rolled_back", "version": state["installed"]["version"]}
    except EXPECTED_ERRORS as error:
        return error_result(error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", type=Path)
    parser.add_argument("--mode", choices=sorted(MODES), help="Override the saved update mode for this run.")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="Check once per UTC day in auto or notify mode.")
    action.add_argument("--rollback", action="store_true", help="Restore the previous automatic update.")
    parser.add_argument("--force", action="store_true", help="Check again today, including in manual mode.")
    args = parser.parse_args()
    if args.rollback and (args.mode or args.force):
        parser.error("--rollback cannot be combined with --mode or --force")
    home = args.codex_home or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        result = rollback(home) if args.rollback else check(home, args.mode or read_mode(home_path(home)), args.force)
    except EXPECTED_ERRORS as error:
        result = error_result(error)
    print(json.dumps(result, ensure_ascii=True))
    return 1 if result["status"] in {"blocked", "busy", "error"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
