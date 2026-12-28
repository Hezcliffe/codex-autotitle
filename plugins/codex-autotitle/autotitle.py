"""AutoTitle entry point. A Stop invocation never writes to stdout or stderr."""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from bridge import Problem, Server, summarize
from timeline import MASK, clean, first_line_title, human, read_meta, timeline, validate_path

HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
DATA = HOME / "autotitle"
DEFAULTS = json.loads((ROOT / "defaults.json").read_text(encoding="utf-8-sig"))
ACTIONS = ("hook", "update", "lock", "unlock", "history", "restore", "status", "config", "doctor")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load(path):
    if not path.exists():
        return {}
    result = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(result, dict):
        raise Problem("invalid_file")
    return result


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2).encode())
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


@contextmanager
def locked(path):
    # OS locks are released if Codex terminates an async handler.
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.with_suffix(".lock").open("a+b") as f:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        yield


def settings(changes=None):
    path = DATA / "config.json"
    with locked(path):
        cfg = DEFAULTS | load(path) | (changes or {})
        if (type(cfg["interval"]) is not int or not 1 <= cfg["interval"] <= 50
                or type(cfg["max_length"]) is not int or not 6 <= cfg["max_length"] <= 80
                or type(cfg["enabled"]) is not bool
                or not re.fullmatch(r"[\w -]{1,24}", cfg["language"])):
            raise Problem("invalid_config")
        if changes:
            save(path, cfg)
        return cfg


def describe(state, cfg):
    return {"locked": state.get("locked", False), "reason": state.get("reason"),
            "remaining": max(0, cfg["interval"] - state.get("count", 0)),
            "last_check": state.get("checked"), "last_error": state.get("error"),
            "enabled": cfg["enabled"], "interval": cfg["interval"]}


def fingerprint(title):
    return hashlib.sha256(title.encode("utf-8")).hexdigest() if title else ""


def reset(state, title, reason=None):
    state.update(baseline=fingerprint(title), locked=bool(reason), reason=reason, count=0,
                 revision=state.get("revision", 0) + 1)
    state.pop("pending", None)


def record(state, old, new):
    if old and old != new:
        state["history"] = ([{"at": now(), "title": clean(old, 256)}]
                            + state.get("history", []))[:5]
    state["baseline"] = fingerprint(new)


def validate_result(result, cfg):
    if (not isinstance(result, dict) or type(result.get("changed")) is not bool
            or not all(isinstance(result.get(k), str) for k in ("title", "summary"))):
        raise Problem("invalid_result")
    title = clean(result["title"], cfg["max_length"]).strip()
    summary = clean(result["summary"], 240)
    if (not title or MASK in title or not summary or any(ord(c) < 32 for c in title)
            or re.search(r"[\u202a-\u202e\u2066-\u2069]", title)):
        raise Problem("invalid_result")
    return title, summary


def thread(server, sid, expected=None):
    info = server.read(sid)
    if not human(info) or not info.get("path"):
        raise Problem("unsupported_thread")
    path = validate_path(info["path"], HOME, sid)
    if expected and path != expected:
        raise Problem("wrong_rollout")
    if not human(read_meta(path, sid)):
        raise Problem("unsupported_thread")
    return info.get("name") or "", path


def process(action, sid, cfg, event=None, index=None):
    if not sid or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", sid):
        raise Problem("missing_thread_id")
    file = DATA / "threads" / (sid + ".json")
    automatic = action == "hook"
    path = turn = None
    if automatic:
        if (not cfg["enabled"] or event.get("hook_event_name") != "Stop"
                or not event.get("transcript_path") or not event.get("turn_id")
                or event.get("stop_hook_active")):
            return
        path = validate_path(event["transcript_path"], HOME, sid)
        if not human(read_meta(path, sid)):
            return
        turn = event["turn_id"]

    with locked(file):
        state = load(file)
        if action == "history":
            return state.get("history", [])
        if action == "status":
            return describe(state, cfg) | {"tracking": "baseline" in state}
        if automatic:
            if state.get("locked") or turn in state.get("seen", []):
                return
            state["seen"] = (state.get("seen", []) + [turn])[-100:]
            state["count"] = state.get("count", 0) + 1
            if "baseline" in state and state["count"] < cfg["interval"]:
                save(file, state)
                return

        with Server() as server:
            old, path = thread(server, sid, path)
            if action == "lock" or action == "unlock":
                reset(state, old, "locked_by_user" if action == "lock" else None)
                save(file, state)
                return describe(state, cfg)
            if action == "restore":
                history = state.get("history", [])
                if not index or not 1 <= index <= len(history):
                    raise Problem("invalid_history_index")
                title = history[index - 1]["title"]
                if MASK in title:
                    raise Problem("redacted_history")
                if thread(server, sid, path)[0] != old:
                    raise Problem("title_changed")
                server.rename(sid, title)
                record(state, old, title)
                reset(state, title, "restored")
                save(file, state)
                return {"title": title, "locked": True}

        first, count, active, rounds = timeline(
            path, cfg["interval"] + 1, turn, (event or {}).get("last_assistant_message"))
        if automatic:
            if "baseline" not in state:
                if count > 1 and not first_line_title(old, first):
                    reset(state, old, "existing_title")
                else:
                    state["baseline"] = fingerprint(old)
            elif fingerprint(old) != state["baseline"] and not (
                    not state["baseline"] and first_line_title(old, first)):
                reset(state, old, "external_change")
            if state.get("locked") or state["count"] < cfg["interval"]:
                save(file, state)
                return
        else:
            if active and rounds and not rounds[-1]["assistant"]:
                rounds.pop()  # Don't summarize the control request.
            if active:
                state["seen"] = (state.get("seen", []) + [active])[-100:]

        pairs = [{"user": r["user"], "assistant": r["assistant"]}
                 for r in rounds[-cfg["interval"]:] if r["user"]]
        if not pairs:
            raise Problem("no_dialogue")
        request = {"title": clean(old, 120), "summary": clean(state.get("summary", ""), 240),
                   "turns": pairs}
        # A manual lock, restore or another update can supersede this job.
        revision = state.get("revision", 0) + 1
        state.update(revision=revision, count=0, pending=revision)
        save(file, state)

    try:
        result = summarize(request, cfg)
        proposed, summary = validate_result(result, cfg)
        with locked(file):
            state = load(file)
            if state.get("pending") != revision:
                return {"skipped": "superseded"}
            if automatic and not settings()["enabled"]:
                state.pop("pending")
                save(file, state)
                return
            with Server() as server:
                live, _ = thread(server, sid, path)
                if live != old:
                    reset(state, live, "external_change")
                    save(file, state)
                    return {"skipped": "title_changed", "locked": True}
                title = proposed if result["changed"] or not automatic or not old else old
                if title != old:
                    server.rename(sid, title)
                    record(state, old, title)
                state.update(baseline=fingerprint(title), summary=summary, checked=now(), error=None)
                state.pop("pending", None)
                save(file, state)
                return {"title": title, "changed": title != old, "locked": state.get("locked", False)}
    except Exception as exc:
        with locked(file):
            state = load(file)
            if state.get("pending") == revision:
                state.pop("pending")
                state["error"] = error_code(exc)
                save(file, state)
        raise


def error_code(exc):
    return str(exc) if isinstance(exc, Problem) else type(exc).__name__


def log_error(code):
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = DATA / "diagnostics.log"
    with locked(path):
        lines = path.read_text("utf-8").splitlines()[-99:] if path.exists() else []
        path.write_text("\n".join(lines + [now() + " " + code]) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--thread", default=os.getenv("CODEX_THREAD_ID"))
    parser.add_argument("--index", type=int)
    parser.add_argument("--interval", type=int)
    parser.add_argument("--language")
    parser.add_argument("--max-length", type=int)
    parser.add_argument("--enabled", choices=["on", "off"])
    args = parser.parse_args()
    if args.action == "doctor":
        with Server() as server:
            return server.hook_info()
    if args.action == "config":
        changes = {k: v for k, v in vars(args).items() if k in DEFAULTS and v is not None}
        if "enabled" in changes:
            changes["enabled"] = changes["enabled"] == "on"
        return settings(changes)
    if args.action == "hook":
        if os.environ.get("AUTOTITLE_CHILD"):
            return
        event = json.load(sys.stdin.buffer)
        return process("hook", event.get("session_id"), settings(), event)
    return process(args.action, args.thread, settings(), index=args.index)


if __name__ == "__main__":
    silent = sys.argv[1:2] == ["hook"]
    try:
        result = main()
        if not silent:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception as exc:
        if silent:
            try:
                log_error(error_code(exc))
            except Exception:
                pass
        else:
            print(json.dumps({"error": error_code(exc)}), file=sys.stderr)
            sys.exit(1)
