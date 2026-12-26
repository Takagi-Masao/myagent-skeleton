# 本地轨迹浏览器（只读）

`myagent gui` 是一个基于 Flask 的本机只读会话查看器：会话列表 + 事件时间线。

## 启动

```bash
python -m pip install -e ".[gui]"     # 或 python -m pip install flask

python -m myagent gui                 # 默认扫描当前目录
python -m myagent gui --root path/to/workspace --port 5055
python -m myagent gui --no-browser    # 不自动打开浏览器
```

- 默认 root 是当前目录：会递归发现 `**/.myagent/sessions/*.jsonl`，以及当前目录下直接放置的 `*.jsonl`。
- `--root` 可以重复：工作区目录、sessions 目录或单个 `.jsonl` 文件。
- 页面里也可以临时 `添加目录`（只存在于当前服务进程内存里，不落盘）。
- `python -m myagent.gui` 等价于 `python -m myagent gui`。

## 页面

- `/` 会话列表：状态（Submitted / MaxSeconds / … / 未结束）、任务、模型、步数、工具调用数、错误数、
  tokens、费用、耗时；支持搜索框过滤。点击进入会话。
- `/session/<id>` 时间线：按 JSONL 物理行号 `L001 …` 展示
  `run_start / message / tool_call / tool_result / run_end` 事件，
  支持「消息 / 工具 / 错误」筛选和全文搜索；`#L52` 可直达某一行。
  system 提示词、tool 回填消息默认折叠。

只读：不写任何会话文件，也不改 Agent 核心逻辑（`myagent.agent` 未被改动）。
行号与 `python -m myagent trace <file>` 的编号一致（都是文件中的行）。

## HTTP API（可被其他工具复用）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/sessions` | 所有会话的摘要（JSON 数组） |
| GET | `/api/sessions/<id>` | 单个会话：`summary` + `events`（含 `line`）+ `malformed` |
| GET | `/api/roots` | 当前扫描的 roots |
| POST | `/api/roots` | 添加 root：`{"path": "..."}`（仅当前进程内存） |
| GET | `/api/health` | 存活探测 |

## 代码结构

- `src/myagent/gui/store.py`：纯 Python 数据层（`load_events` / `looks_like_trace` / `summarize` /
  `discover_session_files` / `SessionStore`），**不导入 Flask**，可供其它前端或脚本复用。
- `src/myagent/gui/app.py`：Flask app factory `create_app(roots)` 与本地启动函数 `run_viewer`。
- `src/myagent/gui/templates/`、`static/`：服务端渲染 + 原生 JS（无外部 CDN 依赖）。
- CLI 入口：`python -m myagent gui`（`src/myagent/cli.py` 中的 `_cmd_gui`）。

## 后续（尚未实现）

只读查看之后，计划在同一包上继续加：新任务运行与实时时间线、停止/取消、
多轮对话（resume / 继续）、运行对比与归档等。数据层已经按通用事件流设计，
不绑定课程目录或特定实验。
