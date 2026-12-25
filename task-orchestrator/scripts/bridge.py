"""Read the Codex model catalog and quota windows over App Server stdio."""

import argparse
import json
import math
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time


MAX_MESSAGE_BYTES = 2 * 1024 * 1024
MAX_MODEL_PAGES = 100
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
EFFORT = re.compile(r"[a-z][a-z0-9_-]{0,31}")
CONVERSATION_ENV = frozenset({
    "CODEX_APP_TOOLS_PIPE_PATH", "CODEX_MCP_PARENT_BINDING", "CODEX_MCP_PARENT_PID",
    "CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "CODEX_SESSION_ID", "CODEX_THREAD_ID", "CODEX_TOOL_CALL_ID",
})
# The App Server's PlanType enum. Unknown and future values stay unavailable.
PLAN_TYPES = frozenset({
    "free", "go", "plus", "pro", "prolite", "promax", "team", "business", "ent26",
    "self_serve_business_prolite", "self_serve_business_usage_based", "hc_consumption",
    "law", "finserv", "enterprise_cbp_automation", "enterprise_cbp_usage_based",
    "enterprise", "edu", "edu_plus", "edu_pro", "sci", "sci_plus",
})


def _object(value):
    return value if isinstance(value, dict) else {}


def _limits_payload(raw):
    payload = _object(raw)
    if payload.get("isError") is True or payload.get("error") is not None:
        return {}
    # The host tool may wrap the same response in a single MCP text block.
    if isinstance(payload.get("structuredContent"), dict):
        payload = payload["structuredContent"]
    elif isinstance(payload.get("content"), list):
        blocks = payload["content"]
        block = _object(blocks[0]) if len(blocks) == 1 else {}
        value = block.get("text")
        if block.get("type") != "text" or not isinstance(value, str) or len(value) > MAX_MESSAGE_BYTES:
            return {}
        try:
            payload = _object(json.loads(value))
        except (ValueError, RecursionError):
            return {}
    if "result" in payload:
        payload = _object(payload["result"])
    return payload


def normalize_limits(raw):
    """Normalize an App Server response or a host get_usage_limits result."""
    payload = _limits_payload(raw)
    per_bucket = _object(payload.get("rateLimitsByLimitId"))
    if "codex" in per_bucket:
        # An explicitly unavailable Codex bucket must not be replaced by legacy data.
        snapshot = _object(per_bucket["codex"])
    else:
        snapshot = _object(payload.get("rateLimits"))
    if snapshot.get("limitId") not in (None, "codex"):
        snapshot = {}

    windows = []
    for window in (snapshot.get("primary"), snapshot.get("secondary")):
        window = _object(window)
        used = window.get("usedPercent")
        if type(used) not in (int, float) or not 0 <= used < math.inf:
            continue
        minutes = window.get("windowDurationMins")
        resets_at = window.get("resetsAt")
        windows.append({
            "used_percent": used,
            "minutes": minutes if type(minutes) is int and minutes > 0 else None,
            "resets_at": resets_at if type(resets_at) is int and resets_at >= 0 else None,
            "bucket": "codex",
        })
    plan = snapshot.get("planType")
    return {"windows": windows, "plan": plan if isinstance(plan, str) and plan in PLAN_TYPES else None}


def _public_models(rows):
    for row in rows:
        row = _object(row)
        model_id = row.get("id")
        if row.get("hidden") is True or not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id):
            continue
        options = row.get("supportedReasoningEfforts")
        efforts = []
        if isinstance(options, list):
            for entry in options:
                effort = _object(entry).get("reasoningEffort")
                if isinstance(effort, str) and EFFORT.fullmatch(effort) and effort not in efforts:
                    efforts.append(effort)
        default = row.get("defaultReasoningEffort")
        if not isinstance(default, str) or not EFFORT.fullmatch(default):
            default = None
        yield {"id": model_id, "efforts": efforts, "default_effort": default}


def _empty_result():
    return {"models": [], "windows": [], "plan": None, "warnings": []}


def _finish(result):
    if not result["models"]:
        result["warnings"].append("Codex model availability is unknown.")
    if not result["windows"]:
        result["warnings"].append("Codex quota windows are unavailable.")
    return result


def _codex_executable():
    # Resolve a native executable explicitly. Windows can otherwise inject the
    # current directory into executable searches or dispatch a .cmd via a shell.
    name = "codex.exe" if os.name == "nt" else "codex"
    for directory in os.get_exec_path():
        directory = directory.strip('"') if os.name == "nt" else directory
        if os.path.isabs(directory):
            candidate = os.path.join(directory, name)
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
    return None


def _launch(executable, directory):
    quoted_dir = json.dumps(directory, ensure_ascii=False)
    settings = (
        "features.apps=false", "features.plugins=false", "features.hooks=false", "mcp_servers={}",
        "check_for_update_on_startup=false", 'history.persistence="none"',
        "analytics.enabled=false", 'otel.exporter="none"', 'otel.metrics_exporter="none"',
        'otel.trace_exporter="none"', f"log_dir={quoted_dir}", f"sqlite_home={quoted_dir}",
    )
    args = [executable, "app-server"]
    for setting in settings:
        args.extend(("-c", setting))
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    # Keep the existing account environment, without carrying the calling
    # conversation's identifiers or connector bindings into the isolated probe.
    env = {name: value for name, value in os.environ.items() if name not in CONVERSATION_ENV}
    env["RUST_LOG"] = "off"
    return subprocess.Popen(
        args, cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, env=env, **options,
    )


class _ProtocolError(Exception):
    pass


def _exchange(process, result):
    """Drive only the initialization, catalog and quota methods."""
    # App Server requests and responses are newline-delimited objects. No
    # response is sent for unsolicited server requests, including approvals.
    def send(method, request_id=None, params=None):
        message = {"method": method}
        if request_id is not None:
            message["id"] = request_id
        if params is not None:
            message["params"] = params
        process.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        process.stdin.flush()

    def read_response(pending):
        while True:
            line = process.stdout.readline(MAX_MESSAGE_BYTES + 1)
            if not line or len(line) > MAX_MESSAGE_BYTES or not line.endswith(b"\n"):
                raise _ProtocolError
            data = _object(json.loads(line))
            request_id = data.get("id")
            if "method" not in data and type(request_id) is int and request_id in pending:
                pending.remove(request_id)
                response = data.get("result") if data.get("error") is None else None
                return request_id, response if isinstance(response, dict) else None

    try:
        with process.stdin, process.stdout:
            send("initialize", 0, {"clientInfo": {"name": "task_orchestrator", "version": "4.0.0"}})
            _, initialized = read_response({0})
            if initialized is None:
                result["warnings"].append("Codex App Server could not initialize.")
                return
            send("initialized", params={})
            pending = {1, 2}
            send("account/rateLimits/read", 1)
            send("model/list", 2, {"limit": 50, "includeHidden": False})
            model_ids = set()
            cursors = set()
            while pending:
                request_id, response = read_response(pending)
                if request_id == 1:
                    if response is None:
                        result["warnings"].append("Codex quota request failed.")
                    else:
                        result.update(normalize_limits(response))
                    continue

                page = response.get("data") if response is not None else None
                if not isinstance(page, list):
                    result["warnings"].append("Codex model catalog request failed.")
                    continue
                for model in _public_models(page):
                    if model["id"] not in model_ids:
                        model_ids.add(model["id"])
                        result["models"].append(model)
                cursor = response.get("nextCursor")
                if cursor is None:
                    continue
                if (not isinstance(cursor, str) or not cursor or len(cursor) > 1024
                        or cursor in cursors or len(cursors) >= MAX_MODEL_PAGES - 1):
                    result["warnings"].append("Codex model catalog pagination did not complete.")
                    continue
                cursors.add(cursor)
                next_id = request_id + 1
                pending.add(next_id)
                send("model/list", next_id, {"limit": 50, "includeHidden": False, "cursor": cursor})
    except (OSError, ValueError, RecursionError, _ProtocolError):
        result["warnings"].append("Codex App Server connection ended before the probe completed.")


def _stop(process, force):
    if not force:
        try:
            process.wait(timeout=0.25)
            return
        except subprocess.TimeoutExpired:
            pass
    if os.name == "nt":
        process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=1)


def probe(timeout=12):
    """Return the picker-visible models, Codex quota windows, plan and safe warnings."""
    result = _empty_result()
    if type(timeout) not in (int, float) or not 0 < timeout <= threading.TIMEOUT_MAX:
        result["warnings"].append("Codex App Server probe timeout is invalid.")
        return _finish(result)
    executable = _codex_executable()
    if executable is None:
        result["warnings"].append("Codex executable could not be located on PATH.")
        return _finish(result)

    deadline = time.monotonic() + timeout
    try:
        with tempfile.TemporaryDirectory(prefix="task-orchestrator-probe-") as directory:
            process = _launch(executable, directory)
            # Windows pipe reads cannot be timed out with select(). One bounded
            # wait controls the exchange on both Windows and POSIX.
            worker = threading.Thread(target=_exchange, args=(process, result), daemon=True)
            try:
                worker.start()
                worker.join(max(0, deadline - time.monotonic()))
            finally:
                timed_out = worker.is_alive()
                _stop(process, force=timed_out)
            if timed_out:
                worker.join(0.25)
                # The connection warning after terminating the process is redundant.
                terminated = "Codex App Server connection ended before the probe completed."
                result["warnings"] = [warning for warning in result["warnings"] if warning != terminated]
                result["warnings"].append("Codex App Server probe timed out.")
    except (OSError, subprocess.SubprocessError):
        result["warnings"].append("Codex App Server could not be started or cleaned up.")
    return _finish(result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdin", action="store_true", help="normalize a rate-limit JSON response from stdin")
    parser.add_argument("--timeout", type=float, default=12, help="live probe deadline in seconds (default: 12)")
    args = parser.parse_args(argv)
    if args.stdin:
        result = _empty_result()
        try:
            data = sys.stdin.buffer.read(MAX_MESSAGE_BYTES + 1)
            if len(data) > MAX_MESSAGE_BYTES:
                raise ValueError
            result.update(normalize_limits(json.loads(data)))
        except (OSError, ValueError, RecursionError):
            result["warnings"].append("Stdin did not contain a valid rate-limit JSON response.")
        if not result["windows"]:
            result["warnings"].append("Codex quota windows are unavailable.")
    else:
        result = probe(args.timeout)
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
