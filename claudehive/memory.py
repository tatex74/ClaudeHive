"""Memory — mémoire persistante de sessions en JSON."""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path

from .models import Session, Task, TaskResult, TaskStatus, TaskType


class Memory:
    """Mémoire persistante d'une session ClaudeHive.

    Stocke les sessions et permet de reprendre un projet là où il s'était arrêté.
    Peut aussi partager du contexte entre agents via des clés arbitraires.

    Usage::

        mem = Memory("sessions/mon_projet.json")
        mem.set("stack", "FastAPI + PostgreSQL")
        # ...
        mem.save(session)

        # Plus tard :
        session = mem.load()
        context = mem.context_for_agent()
    """

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self._data: dict = self._load_raw()

    # ------------------------------------------------------------------
    # Contexte partagé entre agents
    # ------------------------------------------------------------------

    def set(self, key: str, value: str) -> None:
        """Stocke une information de contexte partagée entre tous les agents."""
        self._data.setdefault("context", {})[key] = value
        self._persist()

    def get(self, key: str, default: str = "") -> str:
        return self._data.get("context", {}).get(key, default)

    def context_for_agent(self) -> str:
        """Retourne le contexte formaté à injecter dans les prompts agents."""
        ctx = self._data.get("context", {})
        if not ctx:
            return ""
        lines = ["Contexte du projet :"]
        for k, v in ctx.items():
            lines.append(f"- {k}: {v}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------

    def save(self, session: Session) -> None:
        """Sérialise et persiste une session."""
        self._data["session"] = _session_to_dict(session)
        self._data["saved_at"] = time.time()
        self._persist()

    def load(self) -> Session | None:
        """Charge la dernière session sauvegardée."""
        raw = self._data.get("session")
        if not raw:
            return None
        return _session_from_dict(raw)

    def has_session(self) -> bool:
        return "session" in self._data

    # ------------------------------------------------------------------
    # I/O
    # ------------------------------------------------------------------

    def _persist(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _load_raw(self) -> dict:
        if self.path and self.path.exists():
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        return {}


# ------------------------------------------------------------------
# Sérialisation Session ↔ dict
# ------------------------------------------------------------------

def _session_to_dict(session: Session) -> dict:
    return {
        "id": session.id,
        "project": session.project,
        "workdir": session.workdir,
        "started_at": session.started_at,
        "finished_at": session.finished_at,
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "instruction": t.instruction,
                "type": t.type.value,
                "depends_on": t.depends_on,
                "status": t.status.value,
            }
            for t in session.tasks
        ],
        "results": {
            tid: {
                "task_id": r.task_id,
                "agent_name": r.agent_name,
                "output": r.output,
                "cost_usd": r.cost_usd,
                "duration_ms": r.duration_ms,
                "model_used": r.model_used,
                "success": r.success,
                "error": r.error,
            }
            for tid, r in session.results.items()
        },
    }


def _session_from_dict(data: dict) -> Session:
    tasks = [
        Task(
            id=t["id"],
            title=t["title"],
            instruction=t["instruction"],
            type=TaskType(t.get("type", "execute")),
            depends_on=t.get("depends_on", []),
            status=TaskStatus(t.get("status", "pending")),
        )
        for t in data.get("tasks", [])
    ]
    results = {
        tid: TaskResult(
            task_id=r["task_id"],
            agent_name=r["agent_name"],
            output=r["output"],
            cost_usd=r.get("cost_usd", 0.0),
            duration_ms=r.get("duration_ms", 0),
            model_used=r.get("model_used", ""),
            success=r.get("success", True),
            error=r.get("error"),
        )
        for tid, r in data.get("results", {}).items()
    }
    session = Session(
        id=data["id"],
        project=data.get("project", ""),
        workdir=data.get("workdir", "."),
        tasks=tasks,
        results=results,
        started_at=data.get("started_at", time.time()),
        finished_at=data.get("finished_at"),
    )
    return session
