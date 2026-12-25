"""Profile preferences. The skill directory is read-only between upgrades."""
import json
import os
from pathlib import Path
import tempfile

MODES = ("adaptive", "balanced", "performance", "economy", "critical")
UPDATES = ("manual", "notify", "auto")
DEFAULTS = dict(mode="adaptive", updates="manual", statistics=False, show_report=False)


def location(home):
    root = Path(home).expanduser().resolve()
    directory = root / "skill-runtimes" / "task-orchestrator"
    path = directory / "settings.json"
    if directory.resolve() != directory or path.is_symlink() or path.resolve() != path:
        raise ValueError("Check linked Task Orchestrator settings manually.")
    return path


def validated(data):
    if (not isinstance(data, dict) or set(data).difference(DEFAULTS) or
            data.get("mode", "adaptive") not in MODES or
            data.get("updates", "manual") not in UPDATES or
            any(type(data.get(k, False)) is not bool for k in ("statistics", "show_report"))):
        raise ValueError("Invalid Task Orchestrator settings. Existing settings preserved.")
    return {**DEFAULTS, **data}


def load(home):
    path = location(home)
    if not path.exists():
        return DEFAULTS.copy()
    return validated(json.loads(path.read_text(encoding="utf-8-sig")))


def arguments(parser):
    parser.add_argument("--mode", choices=MODES)
    parser.add_argument("--updates", choices=UPDATES)
    parser.add_argument("--statistics", choices=("on", "off"))
    parser.add_argument("--show-report", choices=("on", "off"))


def options(home, args, installing=False):
    data = load(home)
    if installing and not location(home).exists():
        data["updates"] = "notify"
    for key in DEFAULTS:
        value = getattr(args, key, None)
        if value is not None:
            data[key] = value == "on" if key in ("statistics", "show_report") else value
    return validated(data)


def save(home, data):
    path = location(home)
    encoded = json.dumps(validated(data), indent=2, sort_keys=True) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == encoded:
        return
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False, prefix=".settings-") as out:
            tmp = Path(out.name)
            out.write(encoded)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()
