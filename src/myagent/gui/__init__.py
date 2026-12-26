"""Local web GUI for myagent.

- store: read-only JSONL session data layer (no Flask dependency)
- app:   Flask app factory / local server runner

Step 1 is a read-only trace viewer. Agent-loop integration (running tasks,
multi-turn conversation, cancel) will live in later modules on top of this
package without changing the semantics of myagent.agent.
"""
