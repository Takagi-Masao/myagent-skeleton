"""Read-only data layer for browsing myagent JSONL session traces.

This module deliberately has no Flask (or other UI) dependency so the same
reader / store can be reused by other front-ends, tests, or future GUI
features.

A session file is one JSON object per line (see myagent.events.JsonlLogger).
The physical line number (1-based) is preserved as 'line' because report
citations and the 'myagent trace' view refer to those numbers.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

# Event types written by myagent.events.JsonlLogger today. Unknown types are
# still shown by the viewer - they are simply not counted here.
KNOWN_EVENT_TYPES = ("run_start", "message", "tool_call", "tool_result", "run_end")
_SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".idea",
    ".vscode",
}


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt is not None else ""


def load_events(path: str | Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read a JSONL trace without ever raising on bad content.

    Returns (records, malformed) where each record is
    {"line": <1-based physical line number>, "event": <dict>}.
    Blank lines are skipped. A half-written or non-JSON line is returned in
    'malformed' (line, raw, error) so a viewer can still show it.
    """
    records: list[dict[str, Any]] = []
    malformed: list[dict[str, Any]] = []
    p = Path(path)
    try:
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            for lineno, raw in enumerate(fh, start=1):
                text = raw.strip()
                if not text:
                    continue
                try:
                    obj = json.loads(text)
                except json.JSONDecodeError as exc:
                    malformed.append({"line": lineno, "raw": text[:2000], "error": str(exc)})
                    continue
                if not isinstance(obj, dict):
                    malformed.append(
                        {"line": lineno, "raw": text[:2000], "error": "event is not a JSON object"}
                    )
                    continue
                records.append({"line": lineno, "event": obj})
    except OSError as exc:
        malformed.append({"line": 0, "raw": "", "error": f"cannot read file: {exc}"})
    return records, malformed


def looks_like_trace(records: list[dict[str, Any]]) -> bool:
    """True if at least one of the first lines is a myagent-style event."""
    for rec in records[:50]:
        ev = rec.get("event") or {}
        if ev.get("type") in KNOWN_EVENT_TYPES and isinstance(ev.get("payload", {}), dict):
            return True
    return False


def session_id_for(path: str | Path) -> str:
    """Short stable identifier for a session file (used in URLs)."""
    text = str(Path(path).resolve()).lower()
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


@dataclass
class SessionSummary:
    """Everything the session list / cards need, computed from the events."""

    id: str
    name: str
    path: str
    task: str
    workspace: str
    model: str
    started_at: str
    ended_at: str
    exit_status: str
    is_complete: bool
    steps: int
    cost: float | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    tool_calls: int
    tool_results: int
    errors: int
    runs: int
    event_count: int
    malformed_lines: int
    duration_s: float | None
    size_bytes: int
    modified_ts: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if content is None:
        return ""
    try:
        return json.dumps(content, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(content)


def summarize(
    path: str | Path,
    records: list[dict[str, Any]] | None = None,
    malformed: list[dict[str, Any]] | None = None,
) -> SessionSummary:
    """Derive a SessionSummary from loaded events (or load them if omitted)."""
    path = Path(path)
    if records is None or malformed is None:
        records, malformed = load_events(path)
    try:
        st = path.stat()
        size_bytes, mtime = st.st_size, st.st_mtime
    except OSError:
        size_bytes, mtime = 0, 0.0

    task = ""
    workspace = ""
    model = ""
    started: datetime | None = None
    ended: datetime | None = None
    exit_status = ""
    is_complete = False
    steps = 0
    cost_sum = 0.0
    has_cost = False
    prompt_t = comp_t = total_t = 0
    tool_calls = tool_results = errors = runs = 0

    for rec in records:
        ev = rec.get("event") or {}
        et = ev.get("type")
        payload = ev.get("payload") or {}
        if not isinstance(payload, dict):
            payload = {}
        ts = _parse_ts(ev.get("ts"))
        if ts is not None:
            if started is None or ts < started:
                started = ts
            if ended is None or ts > ended:
                ended = ts
        if et == "run_start":
            runs += 1
            if not task:
                task = str(payload.get("task") or "")
            if not workspace:
                workspace = str(payload.get("workspace") or "")
            if not model:
                model = str(payload.get("model") or "")
        elif et == "tool_call":
            tool_calls += 1
        elif et == "tool_result":
            tool_results += 1
            rc = payload.get("returncode")
            err = payload.get("error") or ""
            if (isinstance(rc, (int, float)) and rc != 0) or (
                isinstance(err, str) and err.strip()
            ):
                errors += 1
        elif et == "run_end":
            is_complete = True
            exit_status = str(payload.get("exit_status") or "")
            try:
                steps += int(payload.get("steps") or 0)
            except (TypeError, ValueError):
                pass
            c = payload.get("cost")
            if isinstance(c, (int, float)):
                cost_sum += float(c)
                has_cost = True
            usage = payload.get("usage") or {}
            if isinstance(usage, dict):
                prompt_t += int(usage.get("prompt_tokens") or 0)
                comp_t += int(usage.get("completion_tokens") or 0)
                total_t += int(usage.get("total_tokens") or 0)

    if not task:
        # fall back to the first user message (hand-written / imported traces)
        for rec in records:
            ev = rec.get("event") or {}
            if ev.get("type") == "message":
                msg = (ev.get("payload") or {}).get("message") or {}
                if msg.get("role") == "user":
                    task = _text_of(msg.get("content"))[:200]
                    break

    if not steps:
        steps = sum(
            1
            for rec in records
            if (rec.get("event") or {}).get("type") == "message"
            and (((rec.get("event") or {}).get("payload") or {}).get("message") or {}).get("role")
            == "assistant"
        )

    duration = None
    if started is not None and ended is not None:
        duration = round((ended - started).total_seconds(), 3)

    return SessionSummary(
        id=session_id_for(path),
        name=path.name,
        path=str(path.resolve()),
        task=task,
        workspace=workspace,
        model=model,
        started_at=_iso(started),
        ended_at=_iso(ended),
        exit_status=exit_status,
        is_complete=is_complete,
        steps=steps,
        cost=(round(cost_sum, 6) if has_cost else None),
        prompt_tokens=prompt_t,
        completion_tokens=comp_t,
        total_tokens=total_t,
        tool_calls=tool_calls,
        tool_results=tool_results,
        errors=errors,
        runs=runs,
        event_count=len(records),
        malformed_lines=len(malformed),
        duration_s=duration,
        size_bytes=size_bytes,
        modified_ts=mtime,
    )


def discover_session_files(root: str | Path) -> list[Path]:
    """Find candidate JSONL session files beneath one root.

    A root may be:
    - a workspace/project directory: <root>/.myagent/sessions/*.jsonl and
      the same layout at any depth (nested quests/workspaces);
    - a directory that directly holds exported *.jsonl files;
    - a single .jsonl file.
    """
    root = Path(root).expanduser()
    if not root.exists():
        return []
    if root.is_file():
        return [root.resolve()] if root.suffix.lower() == ".jsonl" else []
    found: set[Path] = set()

    def add_dir(folder: Path) -> None:
        try:
            for f in folder.glob("*.jsonl"):
                if f.is_file():
                    found.add(f.resolve())
        except OSError:
            pass

    add_dir(root)
    add_dir(root / ".myagent" / "sessions")
    for dirpath, dirnames, _filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        p = Path(dirpath)
        if p.name == "sessions" and p.parent.name == ".myagent":
            add_dir(p)
            dirnames[:] = []
    return sorted(found, key=lambda x: str(x).lower())


class SessionStore:
    """Discover and read sessions beneath a set of roots (workspaces/folders/files)."""

    def __init__(self, roots: Iterable[str | Path] | None = None):
        self._roots: list[Path] = []
        for r in list(roots) if roots is not None else [Path.cwd()]:
            self.add_root(r)

    @property
    def roots(self) -> list[str]:
        return [str(r) for r in self._roots]

    def add_root(self, path: str | Path) -> Path:
        p = Path(path).expanduser().resolve()
        if p not in self._roots:
            self._roots.append(p)
        return p

    def _files(self) -> dict[str, Path]:
        index: dict[str, Path] = {}
        for root in self._roots:
            for f in discover_session_files(root):
                index.setdefault(session_id_for(f), f)
        return index

    def list_sessions(self) -> list[SessionSummary]:
        summaries: list[SessionSummary] = []
        for f in self._files().values():
            records, malformed = load_events(f)
            if not looks_like_trace(records):
                continue
            summaries.append(summarize(f, records, malformed))
        summaries.sort(key=lambda s: s.modified_ts, reverse=True)
        return summaries

    def get(self, session_id: str) -> dict[str, Any] | None:
        path = self._files().get(session_id)
        if path is None:
            return None
        records, malformed = load_events(path)
        if not looks_like_trace(records):
            return None
        summary = summarize(path, records, malformed)
        return {"summary": summary.to_dict(), "events": records, "malformed": malformed}
