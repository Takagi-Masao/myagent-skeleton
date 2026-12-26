"""Flask application for the read-only myagent trace viewer.

Routes
------
GET  /                       session list (HTML)
GET  /session/<id>           event timeline for one session (HTML)
GET  /api/health             liveness probe
GET  /api/sessions           summaries of all discovered sessions (JSON)
GET  /api/sessions/<id>      summary + events + malformed lines (JSON)
GET  /api/roots              roots currently being scanned
POST /api/roots              add a root: {"path": "..."}
"""
from __future__ import annotations

import socket
import threading
import webbrowser
from dataclasses import asdict
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request

from .store import SessionStore


def create_app(roots: list[str | Path] | None = None) -> Flask:
    """App factory. Roots = workspaces / session folders / .jsonl files to index."""
    app = Flask(__name__)
    store = SessionStore(roots)
    app.config["MYAGENT_SESSION_STORE"] = store

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            sessions=[asdict(s) for s in store.list_sessions()],
            roots=store.roots,
        )

    @app.get("/session/<session_id>")
    def session_page(session_id: str):
        detail = store.get(session_id)
        if detail is None:
            abort(404)
        return render_template("session.html", detail=detail)

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "sessions": len(store.list_sessions())})

    @app.get("/api/sessions")
    def api_sessions():
        return jsonify([asdict(s) for s in store.list_sessions()])

    @app.get("/api/sessions/<session_id>")
    def api_session(session_id: str):
        detail = store.get(session_id)
        if detail is None:
            return jsonify({"error": "session not found"}), 404
        return jsonify(detail)

    @app.get("/api/roots")
    def api_roots():
        return jsonify({"roots": store.roots})

    @app.post("/api/roots")
    def api_add_root():
        data = request.get_json(silent=True) or {}
        raw = str(data.get("path") or "").strip().strip('"')
        if not raw:
            return jsonify({"error": "path is required"}), 400
        p = Path(raw).expanduser()
        if not p.exists():
            return jsonify({"error": f"path does not exist: {raw}"}), 400
        store.add_root(p)
        return jsonify({"roots": store.roots})

    return app


def _free_port(host: str, preferred: int) -> int:
    """Return preferred port when free, otherwise the next free one."""
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def run_viewer(
    roots: list[str | Path] | None = None,
    host: str = "127.0.0.1",
    port: int = 5055,
    open_browser: bool = True,
) -> int:
    """Start the local read-only viewer (blocking)."""
    app = create_app(roots)
    actual_port = _free_port(host, port)
    url = f"http://{host}:{actual_port}/"
    print(f"myagent 轨迹浏览器（只读）: {url}")
    print("按 Ctrl+C 停止。")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    app.run(host=host, port=actual_port, debug=False, use_reloader=False, threaded=True)
    return 0
