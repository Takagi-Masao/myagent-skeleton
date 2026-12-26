"""Tests for the read-only GUI data layer (myagent.gui.store) and app."""
from __future__ import annotations

import json

import pytest

from myagent.gui.store import (
    SessionStore,
    discover_session_files,
    load_events,
    summarize,
)


def _ev(eid, parent, etype, ts, payload):
    return {"id": eid, "parent_id": parent, "type": etype, "ts": ts, "payload": payload}


def _write_trace(path, task="demo task"):
    path.parent.mkdir(parents=True, exist_ok=True)
    events = [
        _ev("e1", None, "run_start", "2026-01-01T00:00:00+00:00", {
            "task": task, "workspace": "C:/ws", "model": "demo-model", "tools": ["submit", "run_python"],
        }),
        _ev("e2", "e1", "message", "2026-01-01T00:00:01+00:00", {"message": {"role": "user", "content": task}}),
        _ev("e3", "e2", "tool_call", "2026-01-01T00:00:02+00:00", {"name": "run_python", "args": {"code": "print(1)"}, "call_id": "c1"}),
        _ev("e4", "e3", "tool_result", "2026-01-01T00:00:03+00:00", {"call_id": "c1", "returncode": 1, "output": "boom", "error": "failed", "truncated": False}),
        _ev("e5", "e4", "message", "2026-01-01T00:00:04+00:00", {"message": {"role": "assistant", "content": "done"}}),
        _ev("e6", "e5", "run_end", "2026-01-01T00:00:05+00:00", {"exit_status": "Submitted", "submission": "ok", "steps": 2, "cost": 0.0123, "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}}),
    ]
    path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")
    return path


def test_discover_and_summarize(tmp_path):
    trace = _write_trace(tmp_path / ".myagent" / "sessions" / "a.jsonl")
    nested = _write_trace(tmp_path / "nested" / "quest" / ".myagent" / "sessions" / "b.jsonl", task="nested task")

    files = discover_session_files(tmp_path)
    assert trace.resolve() in files
    assert nested.resolve() in files

    store = SessionStore([tmp_path])
    sessions = store.list_sessions()
    assert len(sessions) == 2
    s = next(x for x in sessions if x.task == "demo task")
    assert s.exit_status == "Submitted" and s.is_complete is True
    assert s.steps == 2
    assert s.cost == pytest.approx(0.0123)
    assert (s.prompt_tokens, s.completion_tokens, s.total_tokens) == (100, 50, 150)
    assert s.tool_calls == 1 and s.tool_results == 1 and s.errors == 1
    assert s.duration_s == pytest.approx(5.0)
    assert s.event_count == 6 and s.malformed_lines == 0
    assert s.model == "demo-model" and s.runs == 1


def test_detail_keeps_physical_line_numbers(tmp_path):
    trace = _write_trace(tmp_path / ".myagent" / "sessions" / "a.jsonl")
    store = SessionStore([tmp_path])
    sid = store.list_sessions()[0].id

    detail = store.get(sid)
    assert detail is not None
    assert detail["summary"]["id"] == sid
    assert detail["events"][2]["line"] == 3
    assert detail["events"][2]["event"]["type"] == "tool_call"
    assert detail["events"][2]["event"]["payload"]["name"] == "run_python"
    assert detail["malformed"] == []
    assert store.get("does-not-exist") is None

    # an explicit file path is also a valid root
    assert SessionStore([trace]).get(sid) is not None


def test_malformed_tail_is_tolerated(tmp_path):
    p = tmp_path / ".myagent" / "sessions" / "c.jsonl"
    p.parent.mkdir(parents=True)
    good = _ev("e1", None, "run_start", "2026-01-01T00:00:00+00:00", {"task": "t"})
    p.write_text(json.dumps(good) + "\n" + '{"id": "half-written', encoding="utf-8")

    records, malformed = load_events(p)
    assert len(records) == 1 and records[0]["line"] == 1
    assert len(malformed) == 1 and malformed[0]["line"] == 2
    s = summarize(p, records, malformed)
    assert s.malformed_lines == 1 and s.is_complete is False

    detail = SessionStore([tmp_path]).get(s.id)
    assert detail is not None and len(detail["malformed"]) == 1


def test_non_trace_jsonl_is_ignored(tmp_path):
    _write_trace(tmp_path / ".myagent" / "sessions" / "a.jsonl")
    (tmp_path / "unrelated.jsonl").write_text('{"hello": "world"}\n', encoding="utf-8")
    store = SessionStore([tmp_path])
    sessions = store.list_sessions()
    assert len(sessions) == 1 and sessions[0].task == "demo task"


def test_flask_app_endpoints(tmp_path):
    pytest.importorskip("flask")
    from myagent.gui.app import create_app

    _write_trace(tmp_path / ".myagent" / "sessions" / "a.jsonl")
    app = create_app([tmp_path])
    client = app.test_client()

    assert client.get("/").status_code == 200
    listing = client.get("/api/sessions").get_json()
    assert len(listing) == 1 and listing[0]["task"] == "demo task"

    sid = listing[0]["id"]
    page = client.get("/session/" + sid)
    assert page.status_code == 200
    assert b"demo task" in page.data

    api = client.get("/api/sessions/" + sid).get_json()
    assert api["summary"]["exit_status"] == "Submitted"
    assert len(api["events"]) == 6

    assert client.get("/session/nope").status_code == 404
    assert client.get("/api/sessions/nope").status_code == 404
    assert client.get("/api/health").get_json()["ok"] is True

    added = client.post("/api/roots", json={"path": str(tmp_path)})
    assert added.status_code == 200 and added.get_json()["roots"]
    assert client.post("/api/roots", json={"path": str(tmp_path / "missing")}).status_code == 400
