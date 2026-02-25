"""Modèles de données ClaudeHive."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


class TaskType(str, Enum):
    PLAN = "plan"
    EXECUTE = "execute"
    REVIEW = "review"
    DEBUG = "debug"
    TEST = "test"
    CUSTOM = "custom"


# Routing modèle par type de tâche
MODEL_ROUTING: dict[TaskType, str] = {
    TaskType.PLAN:    "claude-opus-4-6",
    TaskType.EXECUTE: "claude-haiku-4-5-20251001",
    TaskType.REVIEW:  "claude-sonnet-4-6",
    TaskType.DEBUG:   "claude-sonnet-4-6",
    TaskType.TEST:    "claude-haiku-4-5-20251001",
    TaskType.CUSTOM:  "claude-haiku-4-5-20251001",
}

# Outils par défaut selon le type de tâche
DEFAULT_TOOLS: dict[TaskType, list[str]] = {
    TaskType.PLAN:    ["Read", "Glob", "Grep"],
    TaskType.EXECUTE: ["Read", "Write", "Edit", "Bash", "Glob", "Grep"],
    TaskType.REVIEW:  ["Read", "Bash", "Glob", "Grep"],
    TaskType.DEBUG:   ["Read", "Bash", "Glob", "Grep"],
    TaskType.TEST:    ["Read", "Bash", "Glob", "Grep"],
    TaskType.CUSTOM:  ["Read", "Write", "Edit", "Bash", "Glob", "Grep"],
}


@dataclass
class AgentConfig:
    """Configuration d'un agent."""
    name: str
    role: str
    model: str | None = None          # None = routing automatique selon task_type
    tools: list[str] | None = None    # None = outils par défaut selon task_type
    budget_usd: float | None = None
    permission_mode: str = "acceptEdits"


@dataclass
class Task:
    """Une tâche à exécuter par un agent."""
    id: str
    title: str
    instruction: str
    type: TaskType = TaskType.EXECUTE
    depends_on: list[str] = field(default_factory=list)   # IDs des tâches dont celle-ci dépend
    agent_name: str | None = None                          # agent assigné (None = auto)
    model_override: str | None = None
    status: TaskStatus = TaskStatus.PENDING
    created_at: float = field(default_factory=time.time)


@dataclass
class TaskResult:
    """Résultat d'une tâche exécutée."""
    task_id: str
    agent_name: str
    output: str
    cost_usd: float = 0.0
    duration_ms: int = 0
    model_used: str = ""
    success: bool = True
    error: str | None = None
    raw_messages: list[Any] = field(default_factory=list)
    finished_at: float = field(default_factory=time.time)


@dataclass
class Session:
    """Une session de travail ClaudeHive."""
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    project: str = ""
    workdir: str = "."
    tasks: list[Task] = field(default_factory=list)
    results: dict[str, TaskResult] = field(default_factory=dict)
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    @property
    def total_cost_usd(self) -> float:
        return sum(r.cost_usd for r in self.results.values())

    @property
    def tasks_completed(self) -> int:
        return sum(1 for r in self.results.values() if r.success)

    @property
    def tasks_failed(self) -> int:
        return sum(1 for r in self.results.values() if not r.success)
