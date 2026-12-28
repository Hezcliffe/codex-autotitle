"""Read only the target rollout. Never pass tool output or instructions to the model."""
import json
import re
from collections import deque
from pathlib import Path

from bridge import Problem

MASK = "[已隐藏]"
PATTERNS = [
    r"(?s)~~~.*?(?:~~~|\Z)",
    r"(?s)\x60{3}.*?(?:\x60{3}|\Z)",
    r"(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)",
    r"(?i)\b(?:bearer|basic)\s+\S+",
    r"(?i)(?:sk-|gh[pousr]_|github_pat_|glpat-|xox[baprs]-|AKIA)[\w.-]{6,}",
    r"(?i)https?://[^\s/@]+:[^\s/@]+@\S+",
    r"""(?ix)(?:\b[\w-]{0,64}(?:password|passwd|token|secret|api[_-]?key|authorization|cookie)|密码|令牌|密钥)
    ["']?\s*[:=：]\s*(?:"[^"\n]*"|'[^'\n]*'|[^\s,;]+)""",
    r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}",
    r"\b[A-Za-z0-9+/_=-]{32,}\b"
]
REDACT = [re.compile(p) for p in PATTERNS]


def clean(text, limit=700):
    # Bound regex work before filtering very long messages.
    text = text[:max(8192, 4 * limit)]
    for regex in REDACT:
        text = regex.sub(MASK, text)
    return " ".join(text.split())[:limit]


def human(meta):
    source = meta.get("source")
    if source not in ("cli", "vscode", "appServer"):
        return False
    if any(meta.get(k) for k in ("parent_thread_id", "parentThreadId", "ephemeral",
                                  "automation_id", "automationId", "agent_role")):
        return False
    kind = meta.get("thread_source", meta.get("threadSource"))
    return kind == "user" or (kind is None and source == "cli"
                              and meta.get("originator") == "codex_cli_rs")


def first_line_title(title, question):
    def norm(s):
        return re.sub(r"\s+", "", s).rstrip(".…").casefold()
    t, q = norm(title), norm(question)
    return not title or (bool(t) and (q == t or (len(t) >= 12 and q.startswith(t))))


def validate_path(path, home, sid):
    p = Path(path).resolve(strict=True)
    if (not p.is_relative_to((home / "sessions").resolve())
            or not p.name.endswith(sid + ".jsonl") or not p.is_file()):
        raise Problem("unexpected_rollout")
    return p


def read_meta(p, sid):
    with p.open("rb") as f:
        first = json.loads(f.readline(4 * 1024 * 1024))
    if first.get("type") != "session_meta" or first["payload"].get("id") != sid:
        raise Problem("wrong_rollout")
    return first["payload"]


def timeline(p, limit, stop_id=None, fallback=None):
    # Keep a bounded window in memory even for long-running projects.
    rounds = deque(maxlen=limit)
    first = ""
    current = None
    count = 0
    active = None
    with p.open("rb") as f:
        for line in f:
            if len(line) > 2_000_000 or not any(marker in line[:1024] for marker in (
                    b'"task_started"', b'"message"', b'"task_complete"', b'"turn_aborted"')):
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue  # The last line may still be in flight.
            item = row.get("payload", {})
            if not isinstance(item, dict):
                continue
            kind = item.get("type")
            if row.get("type") == "event_msg":
                if kind == "task_started":
                    if current and current["id"] == stop_id:
                        break
                    active = item.get("turn_id")
                    current = {"id": active, "user": "", "assistant": ""}
                    rounds.append(current)
                    count += 1
                elif current and kind == "task_complete":
                    if item.get("last_agent_message"):
                        current["assistant"] = clean(item["last_agent_message"])
                    active = None
                elif current and kind == "turn_aborted":
                    rounds.pop()
                    active = current = None
                continue
            if not current or row.get("type") != "response_item" or kind != "message":
                continue
            role = item.get("role")
            if role not in ("user", "assistant") or item.get("phase") not in (None, "final_answer"):
                continue
            parts = [part.get("text", "") for part in item.get("content", [])
                     if part.get("type") in ("input_text", "output_text")]
            text = "\n".join(part for part in parts if not part.lstrip().startswith(
                ("<environment_context>", "<skill>", "<permissions instructions>",
                 "<subagent_notification>", "<turn_aborted>", "<collaboration_mode>")))
            if not text.strip():
                continue
            if role == "user" and not first:
                first = text[:1000]
            current[role] = clean(current[role] + " " + text)
    if stop_id and (not current or current["id"] != stop_id):
        raise Problem("turn_not_visible")
    if current and fallback:
        current["assistant"] = clean(fallback)
    return first, count, active, list(rounds)
