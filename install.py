"""Install Task Orchestrator and its global rule for one local Codex profile."""
import argparse
import datetime as dt
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

NAME = "task-orchestrator"
SOURCE = Path(__file__).resolve().parent / NAME
FILES = (
    "SKILL.md", "VERSION", "agents/openai.yaml", "references/checks.md",
    "references/tools.md", "references/stats.md", "references/adaptive.md",
    "references/harness.md", "references/measurement.md", "references/forecast.md",
    "scripts/experience.py", "scripts/forecast.py", "scripts/harness.py",
    "scripts/packing.py", "scripts/fast.py", "scripts/local_ops.py", "scripts/contract.py", "scripts/host.py", "references/fast.md",
    "scripts/session.py", "scripts/team.py", "references/team.md",
    "scripts/logprobe.py", "scripts/measure.py",
    "scripts/activate.py", "scripts/aggregate.py", "scripts/bridge.py",
    "scripts/compact.py", "scripts/compare.py", "scripts/context.py",
    "scripts/orchestrate.py", "scripts/policy.json", "scripts/pricing.py",
    "scripts/requirements.txt", "scripts/route.py", "scripts/settings.py",
    "scripts/standard.json", "scripts/stats.py", "scripts/update.py",
)


def run(exe, *args):
    subprocess.run([str(exe), "-I", "-B", *map(str, args)], check=True)


def runtime(home):
    env = home / "skill-runtimes" / NAME / "venv"
    exe = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not exe.is_file():
        print("Creating an isolated Python environment...", flush=True)
        run(sys.executable, "-m", "venv", env)
    elif not (env / "pyvenv.cfg").is_file():
        raise ValueError(f"Unexpected environment at {env}")
    print("Installing local document readers and compressed-log support...", flush=True)
    run(exe, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary=:all:",
        "-q", "-r", SOURCE / "scripts/requirements.txt")
    run(exe, "-m", "pip", "check")
    run(exe, "-c", "import markitdown,openpyxl,zstandard,sqlite3; "
        "sqlite3.connect(':memory:').execute('create virtual table t using fts5(body)')")
    return exe


def main():
    if sys.version_info < (3, 11):
        raise ValueError("Python 3.11 or newer is required. Python 3.13 is recommended.")
    if not all((SOURCE/f).is_file() and not (SOURCE/f).is_symlink() for f in FILES):
        raise ValueError("Extract the entire ZIP before starting the installer.")
    settings = runpy.run_path(str(SOURCE / "scripts/settings.py"))
    updater = runpy.run_path(str(SOURCE / "scripts/update.py"))
    parser = argparse.ArgumentParser(description=__doc__)
    settings["arguments"](parser)
    parser.add_argument("--codex-home", type=Path, help="Override the destination Codex profile directory.")
    parser.add_argument("--core-only", action="store_true", help="Do not install optional packages or access the network.")
    parser.add_argument("--update", action="store_true", help="Back up and replace an existing, different local version.")
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument("--no-global-rule", action="store_true", help="Leave global instructions untouched.")
    policy.add_argument("--remove-rule", action="store_true", help="Remove only the managed rule and exit.")
    args = parser.parse_args()
    home = (args.codex_home or Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")).expanduser().resolve()
    target = home / "skills" / NAME
    with updater["installation_lock"](home):
        updater["recover_install"](home, locked=True)
        install(args, home, target, settings, updater)


def install(args, home, target, settings, updater):
    enable = runpy.run_path(str(SOURCE / "scripts/activate.py"))
    if args.remove_rule:
        enable["commit"](home,enable["prepare"](home,remove=True))
        print("Skill kept. Start a new Codex chat.")
        return
    preferences = settings["options"](home, args, installing=True)
    if not args.no_global_rule:
        print("Configuring the direct-work rule for Task Orchestrator in this profile.")
        print("Existing global instructions are backed up before changes. Opt out with --no-global-rule.")
        edits = enable["prepare"](home)
    if target.is_symlink() or target.resolve() != (home/"skills").resolve()/NAME:
        raise ValueError(f"Check the linked destination manually: {target}")
    if target.exists() and not target.is_dir():
        raise ValueError(f"Cannot install over a file at {target}")
    same = target.is_dir() and all((target/f).is_file() and
                                   (target/f).read_bytes() == (SOURCE/f).read_bytes() for f in FILES)
    helper = target / "scripts/activate.py"
    # Complete a copy missing only the activation helper.
    extend = (target.is_dir() and not helper.exists() and not helper.is_symlink()
              and not helper.parent.is_symlink() and helper.parent.resolve() == target.resolve() / "scripts"
              and all((target/f).is_file() and (target/f).read_bytes() == (SOURCE/f).read_bytes()
                      for f in FILES if f != "scripts/activate.py"))
    if target.exists() and not same and not extend and not args.update:
        raise ValueError(f"Different skill already at {target}. Review first, then use --update to keep a backup.")
    if target.exists() and not same and not (target/"SKILL.md").is_file():
        raise ValueError(f"Unrecognized folder at {target}; left intact.")
    exe = Path(sys.executable) if args.core_only else runtime(home)
    if extend:
        with helper.open("xb") as f:
            f.write((SOURCE/"scripts/activate.py").read_bytes())
    elif not same:
        (home/"skills").mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="task-orchestrator-",dir=home) as tmp:
            new = Path(tmp)/NAME
            for rel in FILES:
                dst = new/rel
                dst.parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(SOURCE/rel,dst)
            run(exe,new/"scripts/route.py","--offline","--work","1000","0","100",
                "--eligible","gpt-6.2-sol")
            backup = None
            if target.exists():
                stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                backup = home/"skill-backups"/(NAME+"-"+stamp)
                backup.parent.mkdir(exist_ok=True,parents=True)
                target.rename(backup)
                print("Backup:",backup)
            try:
                new.rename(target)
            except Exception:
                if backup and not target.exists():
                    backup.rename(target)
                raise
    print("Already installed:" if same else "Installed:", target)
    if not args.no_global_rule:
        enable["commit"](home,edits)
    updater["record_install"](home, target, args.core_only, not args.no_global_rule,
                              files=FILES, locked=True)
    settings["save"](home, preferences)
    print("Profile preferences:", preferences)
    if args.core_only:
        print("Skipped dependency setup. Existing Python environments are unchanged.")
    print("Open a new Codex chat and type $task-orchestrator. Restart Codex if needed.")


if __name__ == "__main__":
    try:
        main()
    except (OSError,ValueError,subprocess.CalledProcessError) as error:
        print("Installation stopped:",error,file=sys.stderr)
        sys.exit(1)
