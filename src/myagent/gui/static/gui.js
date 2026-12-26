/* myagent trace viewer - front-end (vanilla JS, no external dependencies) */
(function () {
  "use strict";

  function $id(id) { return document.getElementById(id); }
  function pad(n) { return String(n).padStart(2, "0"); }

  function fmtTime(ts) {
    if (!ts) return "";
    var d = new Date(ts);
    if (isNaN(d.getTime())) return ts;
    return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
  }

  function fmtDateTime(ts) {
    if (!ts) return "";
    var d = new Date(ts);
    if (isNaN(d.getTime())) return ts;
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " +
      pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function pretty(value) {
    if (typeof value === "string") {
      try { return JSON.stringify(JSON.parse(value), null, 2); } catch (e) { return value; }
    }
    try { return JSON.stringify(value, null, 2); } catch (e) { return String(value); }
  }

  function contentBlock(text, cls) {
    var pre = document.createElement("pre");
    pre.className = "content" + (cls ? " " + cls : "");
    pre.textContent = text;
    return pre;
  }

  function addKv(grid, key, value) {
    grid.appendChild(el("div", "kv-key", key));
    grid.appendChild(el("div", "kv-val", value));
  }

  function hasToolError(p) {
    return (typeof p.returncode === "number" && p.returncode !== 0) || !!String(p.error || "").trim();
  }

  // ---------- index page ----------
  var search = $id("session-search");
  if (search) {
    var cards = Array.prototype.slice.call(document.querySelectorAll(".session-card"));
    var countEl = $id("session-count");
    var applySessionFilter = function () {
      var q = search.value.trim().toLowerCase();
      var shown = 0;
      cards.forEach(function (card) {
        var hit = !q || (card.dataset.search || "").indexOf(q) >= 0;
        card.style.display = hit ? "" : "none";
        if (hit) shown++;
      });
      if (countEl) countEl.textContent = "显示 " + shown + " / " + cards.length;
    };
    search.addEventListener("input", applySessionFilter);
    applySessionFilter();
  }
  document.querySelectorAll(".sc-time[data-ts]").forEach(function (node) {
    if (node.dataset.ts) node.textContent = fmtDateTime(node.dataset.ts);
  });

  var rootForm = $id("add-root-form");
  if (rootForm) {
    rootForm.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var input = $id("add-root-input");
      var msg = $id("add-root-msg");
      var p = (input.value || "").trim();
      if (!p) return;
      msg.textContent = "添加中…";
      fetch("/api/roots", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: p })
      }).then(function (resp) {
        return resp.json().then(function (data) { return { ok: resp.ok, data: data }; });
      }).then(function (res) {
        if (!res.ok) { msg.textContent = res.data.error || "添加失败"; return; }
        window.location.reload();
      }).catch(function (err) {
        msg.textContent = "请求失败: " + err;
      });
    });
  }

  // ---------- session page ----------
  var dataEl = $id("session-data");
  if (!dataEl) return;
  var detail;
  try { detail = JSON.parse(dataEl.textContent || "{}"); }
  catch (e) { $id("timeline").textContent = "无法解析会话数据"; return; }

  var records = detail.events || [];
  var malformed = detail.malformed || [];
  var timeline = $id("timeline");
  var nodes = [];

  function renderEvent(rec) {
    var ev = rec.event || {};
    var type = ev.type || "unknown";
    var p = ev.payload || {};
    var card = el("article", "event ev-" + type);
    card.id = "L" + rec.line;
    card.dataset.type = type;

    var head = el("header", "ev-head");
    head.appendChild(el("span", "ev-line", "L" + String(rec.line).padStart(3, "0")));
    head.appendChild(el("span", "ev-type", type));
    var title = el("span", "ev-title");
    head.appendChild(title);
    var timeEl = el("time", "ev-time", fmtTime(ev.ts));
    if (ev.ts) timeEl.title = ev.ts;
    head.appendChild(timeEl);
    head.appendChild(el("span", "ev-id", ev.id ? String(ev.id).slice(0, 8) : ""));
    card.appendChild(head);

    var body = el("div", "ev-body");

    if (type === "run_start") {
      title.textContent = "开始运行";
      body.appendChild(contentBlock(p.task || "(无任务)", "task-text"));
      var grid = el("div", "kv-grid");
      addKv(grid, "workspace", p.workspace || "—");
      addKv(grid, "model", p.model || "—");
      if (Array.isArray(p.tools)) addKv(grid, "tools", p.tools.join(", "));
      body.appendChild(grid);
    } else if (type === "message") {
      var msg = p.message || {};
      var role = msg.role || "?";
      card.classList.add("role-" + role);
      title.appendChild(el("span", "role-pill role-" + role, role));
      var text = msg.content == null ? "" : (typeof msg.content === "string" ? msg.content : JSON.stringify(msg.content, null, 2));
      if (role === "system") {
        var det = el("details", "fold");
        det.appendChild(el("summary", "", "system 提示词 · " + text.length + " 字符（点击展开）"));
        det.appendChild(contentBlock(text));
        body.appendChild(det);
      } else if (role === "tool") {
        var det2 = el("details", "fold");
        det2.appendChild(el("summary", "", "tool 回填消息 · tool_call_id=" + (msg.tool_call_id || "?")));
        det2.appendChild(contentBlock(text));
        body.appendChild(det2);
      } else {
        if (text) body.appendChild(contentBlock(text));
        var tcs = msg.tool_calls || [];
        if (tcs.length) {
          var box = el("div", "msg-calls");
          tcs.forEach(function (tc) {
            var fn = tc.function || {};
            var row = el("div", "msg-call");
            row.appendChild(el("span", "fn-name", fn.name || tc.name || "?"));
            row.appendChild(el("code", "fn-args", pretty(fn.arguments !== undefined ? fn.arguments : (tc.arguments || ""))));
            box.appendChild(row);
          });
          body.appendChild(box);
        }
      }
    } else if (type === "tool_call") {
      title.textContent = p.name || "(tool)";
      if (p.call_id) body.appendChild(el("div", "call-id", "call_id: " + p.call_id));
      body.appendChild(contentBlock(pretty(p.args !== undefined ? p.args : {}), "args-text"));
    } else if (type === "tool_result") {
      var rc = p.returncode;
      var errText = p.error || "";
      var isErr = hasToolError(p);
      card.classList.add(isErr ? "is-error" : "is-ok");
      title.appendChild(el("span", "rc-pill " + (isErr ? "rc-fail" : "rc-ok"), "rc=" + (rc === undefined ? "?" : rc)));
      if (p.truncated) title.appendChild(el("span", "tag", "truncated"));
      if (errText) body.appendChild(el("div", "err-text", "error: " + errText));
      if (p.output) body.appendChild(contentBlock(String(p.output), "output-text"));
      else if (!errText) body.appendChild(el("div", "muted", "(无输出)"));
      if (p.call_id) body.appendChild(el("div", "call-id", "call_id: " + p.call_id));
    } else if (type === "run_end") {
      var st = p.exit_status || "?";
      title.textContent = "结束运行";
      title.appendChild(el("span", "status status-" + String(st).toLowerCase(), st));
      if (p.submission) body.appendChild(contentBlock(p.submission, "submission-text"));
      var grid2 = el("div", "kv-grid");
      addKv(grid2, "steps", String(p.steps === undefined ? "—" : p.steps));
      addKv(grid2, "cost", p.cost === undefined ? "—" : ("¥" + String(p.cost)));
      var u = p.usage || {};
      addKv(grid2, "tokens", "prompt " + (u.prompt_tokens || 0) + " · completion " + (u.completion_tokens || 0) + " · total " + (u.total_tokens || 0));
      body.appendChild(grid2);
    } else {
      title.textContent = "(未知事件)";
      body.appendChild(contentBlock(pretty(ev), "raw-text"));
    }

    card.appendChild(body);

    var kind = type;
    if (type === "tool_result") kind = hasToolError(p) ? "error" : "tool";
    card.dataset.kind = kind;
    return card;
  }

  records.forEach(function (rec) {
    var card = renderEvent(rec);
    timeline.appendChild(card);
    nodes.push(card);
  });

  if (malformed.length) {
    var md = el("details", "panel malformed-block");
    md.appendChild(el("summary", "", "有 " + malformed.length + " 行无法解析为 JSON 事件（点击查看）"));
    malformed.forEach(function (m) {
      md.appendChild(el("div", "malformed-line", "line " + m.line + ": " + m.error));
      md.appendChild(contentBlock(m.raw || "", "raw-text"));
    });
    timeline.appendChild(md);
  }

  var filterButtons = Array.prototype.slice.call(document.querySelectorAll(".filter"));
  var eventSearch = $id("event-search");
  var eventCount = $id("event-count");
  var activeFilter = "all";

  function kindMatches(card, filter) {
    var type = card.dataset.type || "";
    if (filter === "all") return true;
    if (filter === "messages") return type === "message";
    if (filter === "tools") return type === "tool_call" || type === "tool_result";
    if (filter === "errors") return card.dataset.kind === "error";
    return true;
  }

  function applyEventFilter() {
    var q = (eventSearch && eventSearch.value || "").trim().toLowerCase();
    var shown = 0;
    nodes.forEach(function (card) {
      var hit = kindMatches(card, activeFilter);
      if (hit && q) hit = card.textContent.toLowerCase().indexOf(q) >= 0;
      card.style.display = hit ? "" : "none";
      if (hit) shown++;
    });
    if (eventCount) eventCount.textContent = "显示 " + shown + " / " + nodes.length + " 条事件";
  }

  filterButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      activeFilter = btn.dataset.filter || "all";
      filterButtons.forEach(function (b) { b.classList.toggle("is-active", b === btn); });
      applyEventFilter();
    });
  });
  if (eventSearch) eventSearch.addEventListener("input", applyEventFilter);
  applyEventFilter();

  function jumpToHash() {
    if (!location.hash) return;
    var target = document.getElementById(location.hash.slice(1));
    if (target && target.classList.contains("event")) {
      target.classList.add("is-target");
      target.scrollIntoView({ block: "start" });
    }
  }
  window.addEventListener("hashchange", jumpToHash);
  jumpToHash();
})();
