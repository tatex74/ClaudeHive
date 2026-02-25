"""Scheduler — exécution DAG parallèle avec gestion des dépendances."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Callable, Awaitable

import networkx as nx

from .models import Task, TaskResult, TaskStatus

if TYPE_CHECKING:
    from .observer import Observer


# Type d'un exécuteur de tâche
TaskExecutor = Callable[[Task], Awaitable[TaskResult]]


class DAGScheduler:
    """Exécute une liste de tâches en respectant les dépendances, en parallèle.

    Usage::

        scheduler = DAGScheduler(tasks, max_workers=4)
        results = await scheduler.run(my_executor_fn)
    """

    def __init__(
        self,
        tasks: list[Task],
        max_workers: int = 4,
        observer: "Observer | None" = None,
    ):
        self.tasks = {t.id: t for t in tasks}
        self.max_workers = max_workers
        self.observer = observer
        self._graph = self._build_graph(tasks)
        self._results: dict[str, TaskResult] = {}
        self._semaphore = asyncio.Semaphore(max_workers)

    # ------------------------------------------------------------------
    # Exécution principale
    # ------------------------------------------------------------------

    async def run(self, executor: TaskExecutor) -> dict[str, TaskResult]:
        """Lance toutes les tâches dans l'ordre du DAG, en parallèle au max."""
        self._validate_dag()

        pending = set(self.tasks.keys())
        running: set[asyncio.Task] = set()

        while pending or running:
            # Identifie les tâches dont toutes les dépendances sont terminées
            ready = [
                tid for tid in pending
                if all(
                    dep in self._results and self._results[dep].success
                    for dep in self.tasks[tid].depends_on
                )
            ]

            # Lance les tâches prêtes
            for tid in ready:
                pending.discard(tid)
                task = self.tasks[tid]
                task.status = TaskStatus.RUNNING
                atask = asyncio.create_task(
                    self._run_one(task, executor),
                    name=tid,
                )
                running.add(atask)

            if not running:
                # Des tâches restent en attente mais aucune ne peut démarrer
                # → dépendances bloquées par des échecs
                self._mark_remaining_skipped(pending)
                break

            # Attend qu'au moins une tâche se termine
            done, running = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
            for atask in done:
                result: TaskResult = atask.result()
                self._results[result.task_id] = result

        return self._results

    # ------------------------------------------------------------------
    # Helpers privés
    # ------------------------------------------------------------------

    async def _run_one(self, task: Task, executor: TaskExecutor) -> TaskResult:
        async with self._semaphore:
            try:
                result = await executor(task)
            except Exception as exc:
                result = TaskResult(
                    task_id=task.id,
                    agent_name="unknown",
                    output="",
                    success=False,
                    error=str(exc),
                )
            task.status = TaskStatus.DONE if result.success else TaskStatus.FAILED
            return result

    def _build_graph(self, tasks: list[Task]) -> nx.DiGraph:
        g = nx.DiGraph()
        for task in tasks:
            g.add_node(task.id)
            for dep in task.depends_on:
                g.add_edge(dep, task.id)
        return g

    def _validate_dag(self) -> None:
        if not nx.is_directed_acyclic_graph(self._graph):
            cycles = list(nx.simple_cycles(self._graph))
            raise ValueError(f"Le DAG de tâches contient des cycles : {cycles}")
        # Vérifie que les dépendances référencées existent
        for task in self.tasks.values():
            for dep in task.depends_on:
                if dep not in self.tasks:
                    raise ValueError(
                        f"Tâche '{task.id}' dépend de '{dep}' qui n'existe pas"
                    )

    def _mark_remaining_skipped(self, pending: set[str]) -> None:
        for tid in pending:
            task = self.tasks[tid]
            task.status = TaskStatus.SKIPPED
            self._results[tid] = TaskResult(
                task_id=tid,
                agent_name="scheduler",
                output="",
                success=False,
                error="Skipped: dépendances non satisfaites",
            )
            if self.observer:
                self.observer.on_task_skip(task)

    def execution_order(self) -> list[list[str]]:
        """Retourne les vagues d'exécution (pour affichage/debug)."""
        waves = []
        remaining = set(self.tasks.keys())
        completed: set[str] = set()

        while remaining:
            wave = [
                tid for tid in remaining
                if all(dep in completed for dep in self.tasks[tid].depends_on)
            ]
            if not wave:
                break
            waves.append(sorted(wave))
            completed.update(wave)
            remaining -= set(wave)

        return waves
