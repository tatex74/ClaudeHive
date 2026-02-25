"""Hive — point d'entrée principal de ClaudeHive."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import TYPE_CHECKING

from .agent import Agent, make_developer, make_orchestrator, make_reviewer
from .locking import FileLockManager, reset_lock_manager
from .memory import Memory
from .models import Session, Task, TaskResult
from .observer import Observer
from .orchestrator import decompose
from .scheduler import DAGScheduler

if TYPE_CHECKING:
    from .pipeline import DebatePipeline, Pipeline


class Hive:
    """Orchestrateur ClaudeHive.

    Usage simple::

        from claudehive import hive
        result = hive.run("Ajoute une authentification JWT")

    Usage avancé::

        from claudehive import Hive
        h = Hive(workdir="my_project", log_file="session.jsonl")
        result = h.run("Refactore le module auth")
    """

    def __init__(
        self,
        workdir: str | Path = ".",
        log_file: str | Path | None = None,
        memory: str | Path | Memory | None = None,
        max_workers: int = 4,
        max_budget_usd: float | None = None,
        verbose: bool = True,
    ):
        self.workdir = str(Path(workdir).resolve())
        self.max_workers = max_workers
        self.max_budget_usd = max_budget_usd

        self.observer = Observer(log_file=log_file, verbose=verbose)

        if isinstance(memory, Memory):
            self.memory = memory
        elif memory:
            self.memory = Memory(memory)
        else:
            self.memory = Memory()

        self._lock_manager = FileLockManager(
            Path(workdir) / ".claudehive_locks"
        )

    # ------------------------------------------------------------------
    # API principale
    # ------------------------------------------------------------------

    def run(self, project: str, **kwargs) -> Session:
        """Lance un pipeline complet : plan → exécute → révise.

        Bloquant (wrapper autour de run_async).
        """
        return asyncio.run(self.run_async(project, **kwargs))

    async def run_async(
        self,
        project: str,
        max_workers: int | None = None,
        with_review: bool = True,
    ) -> Session:
        """Version async de run()."""
        from .orchestrator import build_review_task

        session = Session(
            project=project,
            workdir=self.workdir,
        )
        self.observer.on_session_start(session)

        # Étape 1 : décompose le projet en tâches (Opus)
        tasks = await decompose(project, workdir=self.workdir)
        if with_review:
            tasks.append(build_review_task(tasks))

        session.tasks = tasks
        self.observer.on_plan(tasks)

        # Étape 2 : exécute le DAG
        results = await self._execute_dag(
            tasks,
            max_workers=max_workers or self.max_workers,
        )
        session.results = results
        self.observer.on_session_end(session)

        if self.memory.path:
            self.memory.save(session)

        return session

    def pipeline(self) -> "Pipeline":
        """Retourne un Pipeline fluent attaché à ce Hive."""
        from .pipeline import Pipeline
        return Pipeline(self)

    def debate(
        self,
        task: str,
        proposer: Agent | None = None,
        challenger: Agent | None = None,
        executor: Agent | None = None,
        rounds: int = 1,
    ) -> TaskResult:
        """Lance un débat contradictoire entre agents."""
        from .pipeline import DebatePipeline
        dp = (
            DebatePipeline(self)
            .task(task)
            .rounds(rounds)
        )
        if proposer:
            dp.proposer(proposer)
        if challenger:
            dp.challenger(challenger)
        if executor:
            dp.executor(executor)
        return dp.run()

    # ------------------------------------------------------------------
    # Méthodes de bas niveau (utilisées par Pipeline)
    # ------------------------------------------------------------------

    async def _execute_dag(
        self,
        tasks: list[Task],
        max_workers: int | None = None,
    ) -> dict[str, TaskResult]:
        developer = make_developer()

        async def execute_task(task: Task) -> TaskResult:
            context = self.memory.context_for_agent()
            return await developer.run(
                task,
                context=context,
                workdir=self.workdir,
                observer=self.observer,
            )

        scheduler = DAGScheduler(
            tasks,
            max_workers=max_workers or self.max_workers,
            observer=self.observer,
        )
        return await scheduler.run(execute_task)

    def __repr__(self) -> str:
        return f"Hive(workdir={self.workdir!r}, workers={self.max_workers})"


# ------------------------------------------------------------------
# Instance globale pour usage one-liner
# ------------------------------------------------------------------

class _GlobalHive:
    """Proxy vers un Hive configuré depuis le répertoire courant.

    Permet : `from claudehive import hive; hive.run("...")`
    """
    _instance: Hive | None = None

    def _get(self) -> Hive:
        if self._instance is None:
            self._instance = Hive()
        return self._instance

    def run(self, project: str, **kwargs) -> Session:
        return self._get().run(project, **kwargs)

    def pipeline(self) -> "Pipeline":
        return self._get().pipeline()

    def debate(self, task: str, **kwargs) -> TaskResult:
        return self._get().debate(task, **kwargs)

    def configure(self, **kwargs) -> None:
        """Reconfigure l'instance globale."""
        self._instance = Hive(**kwargs)


class HiveSession:
    """Contexte d'exécution d'une session (utilisé par Pipeline/DebatePipeline)."""

    def __init__(self, hive: Hive):
        self._hive = hive
        self._developer = make_developer()
        self._orchestrator = make_orchestrator()
        self._reviewer = make_reviewer()

    async def decompose(self, prompt: str) -> list[Task]:
        tasks = await decompose(prompt, workdir=self._hive.workdir)
        self._hive.observer.on_plan(tasks)
        return tasks

    async def execute(
        self, tasks: list[Task], max_workers: int = 4
    ) -> dict[str, TaskResult]:
        session = Session(project="", workdir=self._hive.workdir, tasks=tasks)
        self._hive.observer.on_session_start(session)
        results = await self._hive._execute_dag(tasks, max_workers=max_workers)
        session.results = results
        self._hive.observer.on_session_end(session)
        return results

    async def run_task(self, task: Task, agent: Agent | None = None) -> TaskResult:
        context = self._hive.memory.context_for_agent()
        a = agent or self._developer
        return await a.run(
            task,
            context=context,
            workdir=self._hive.workdir,
            observer=self._hive.observer,
        )
