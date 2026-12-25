"""Build the Task Orchestrator distribution ZIP from the release source tree."""
import argparse
from pathlib import Path
import runpy
import stat
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
UPDATER = runpy.run_path(str(ROOT / "task-orchestrator/scripts/update.py"))


def package(repo, output):
    name = UPDATER["NAME"]
    repo = repo.resolve()
    source = repo / name
    files = UPDATER["known_files"](UPDATER["installer_files"](repo))
    directories = UPDATER["managed_directories"]
    read = UPDATER["read_limited"]
    UPDATER["directory"](source)
    version = read(source / "VERSION", 128).decode("ascii").strip()
    UPDATER["version_tuple"](version)
    release_files = UPDATER["RELEASE_FILES"]
    payload = {f"{name}/{path}" for path in files}
    for path in sorted(directories(payload | release_files)):
        UPDATER["directory"](repo / path)
    members = sorted(payload | release_files)
    if len(members) > UPDATER["MEMBER_LIMIT"]:
        raise ValueError("Too many release files.")
    remaining = UPDATER["TREE_LIMIT"]
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    artifact = output / f"{name}-{version}.zip"
    with tempfile.NamedTemporaryFile(dir=output, delete=False) as handle:
        temp = Path(handle.name)
    try:
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in members:
                contents = read(repo / path, remaining)
                remaining -= len(contents)
                info = zipfile.ZipInfo(path)
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                info.create_system = 3
                archive.writestr(info, contents, compress_type=zipfile.ZIP_DEFLATED)
        if temp.stat().st_size > UPDATER["ASSET_LIMIT"]:
            raise ValueError("The release ZIP exceeds the updater's maximum size.")
        temp.replace(artifact)
    finally:
        temp.unlink(missing_ok=True)
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    print(package(ROOT, args.output_dir))


if __name__ == "__main__":
    main()
