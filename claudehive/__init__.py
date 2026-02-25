"""ClaudeHive — Orchestration multi-agents Claude Code."""

from .agent import Agent, make_developer, make_orchestrator, make_reviewer
from .hive import Hive, HiveSession, _GlobalHive
from .memory import Memory
from .models import Task, TaskResult, TaskType, Session
from .observer import Observer
from .pipeline import DebatePipeline, Pipeline

# Instance globale pour usage one-liner : `from claudehive import hive`
hive = _GlobalHive()

__all__ = [
    "hive",
    "Hive",
    "HiveSession",
    "Agent",
    "Pipeline",
    "DebatePipeline",
    "Memory",
    "Observer",
    "Task",
    "TaskResult",
    "TaskType",
    "Session",
    "make_orchestrator",
    "make_developer",
    "make_reviewer",
]

__version__ = "0.1.0"
