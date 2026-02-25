"""Pipeline — API fluent pour composer des pipelines multi-agents."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .agent import Agent, make_developer, make_orchestrator, make_reviewer
from .models import Task, TaskType
from .orchestrator import build_review_task, tasks_from_dict

if TYPE_CHECKING:
    from .hive import Hive


class Pipeline:
    """API fluent pour composer un pipeline multi-agents.

    Usage::

        result = (
            Pipeline(hive)
            .plan("Analyse et décompose le projet")
            .execute_parallel(max_workers=3)
            .review("Vérifie la cohérence et lance les tests")
            .run()
        )
    """

    def __init__(self, hive: "Hive"):
        self._hive = hive
        self._plan_prompt: str | None = None
        self._manual_tasks: list[Task] = []
        self._review_prompt: str | None = None
        self._max_workers: int = 4
        self._custom_executor: Agent | None = None

    # ------------------------------------------------------------------
    # Configuration du pipeline
    # ------------------------------------------------------------------

    def plan(self, prompt: str) -> "Pipeline":
        """Utilise Opus pour décomposer le projet en tâches.

        Si non appelé, les tâches doivent être ajoutées manuellement via .task().
        """
        self._plan_prompt = prompt
        return self

    def task(
        self,
        title: str,
        instruction: str,
        type: TaskType = TaskType.EXECUTE,
        depends_on: list[str] | None = None,
        task_id: str | None = None,
    ) -> "Pipeline":
        """Ajoute une tâche manuellement au pipeline."""
        import uuid
        self._manual_tasks.append(Task(
            id=task_id or f"t{len(self._manual_tasks) + 1}",
            title=title,
            instruction=instruction,
            type=type,
            depends_on=depends_on or [],
        ))
        return self

    def execute_parallel(self, max_workers: int = 4) -> "Pipeline":
        """Configure l'exécution parallèle avec N agents max simultanés."""
        self._max_workers = max_workers
        return self

    def execute_sequential(self) -> "Pipeline":
        """Force l'exécution séquentielle (1 agent à la fois)."""
        self._max_workers = 1
        return self

    def review(self, prompt: str | None = None) -> "Pipeline":
        """Ajoute une étape de révision finale (Sonnet)."""
        self._review_prompt = prompt or (
            "Révise l'ensemble du travail produit. "
            "Vérifie la cohérence, lance les tests disponibles, "
            "et synthétise un rapport."
        )
        return self

    def with_executor(self, agent: Agent) -> "Pipeline":
        """Utilise un agent spécifique pour toutes les tâches d'exécution."""
        self._custom_executor = agent
        return self

    # ------------------------------------------------------------------
    # Exécution
    # ------------------------------------------------------------------

    async def run_async(self):
        """Lance le pipeline de façon asynchrone."""
        from .hive import HiveSession

        session = HiveSession(self._hive)

        # Étape 1 : récupère ou construit les tâches
        if self._plan_prompt:
            tasks = await session.decompose(self._plan_prompt)
        elif self._manual_tasks:
            tasks = self._manual_tasks
        else:
            raise ValueError("Pipeline vide : utilise .plan() ou .task() pour ajouter des tâches")

        # Étape 2 : ajoute la révision finale si demandée
        if self._review_prompt:
            review_task = build_review_task(tasks)
            review_task.instruction = self._review_prompt
            tasks.append(review_task)

        # Étape 3 : exécute
        return await session.execute(tasks, max_workers=self._max_workers)

    def run(self):
        """Lance le pipeline de façon synchrone (bloquant)."""
        import asyncio
        return asyncio.run(self.run_async())


class DebatePipeline:
    """Pipeline de débat contradictoire : Proposant vs Critique.

    Usage::

        result = (
            DebatePipeline(hive)
            .proposer(architect_agent)
            .challenger(critic_agent)
            .executor(dev_agent)
            .task("Implémente un système de cache Redis")
            .rounds(2)
            .run()
        )
    """

    def __init__(self, hive: "Hive"):
        self._hive = hive
        self._proposer: Agent = make_orchestrator()
        self._challenger: Agent = make_reviewer()
        self._executor: Agent = make_developer()
        self._task_description: str = ""
        self._rounds: int = 1

    def proposer(self, agent: Agent) -> "DebatePipeline":
        self._proposer = agent
        return self

    def challenger(self, agent: Agent) -> "DebatePipeline":
        self._challenger = agent
        return self

    def executor(self, agent: Agent) -> "DebatePipeline":
        self._executor = agent
        return self

    def task(self, description: str) -> "DebatePipeline":
        self._task_description = description
        return self

    def rounds(self, n: int) -> "DebatePipeline":
        self._rounds = n
        return self

    async def run_async(self):
        """Exécute le débat : propose → critique → [itère] → implémente."""
        from .hive import HiveSession

        session = HiveSession(self._hive)
        context = ""

        for i in range(self._rounds):
            # Proposant soumet une solution
            proposal_task = Task(
                id=f"propose_{i}",
                title=f"Proposition (round {i+1})",
                instruction=f"Propose une solution concrète pour : {self._task_description}\n\n{context}",
                type=TaskType.PLAN,
            )
            proposal = await session.run_task(proposal_task, agent=self._proposer)

            # Critique analyse et contre-argumente
            critique_task = Task(
                id=f"critique_{i}",
                title=f"Critique (round {i+1})",
                instruction=(
                    f"Analyse cette proposition et identifie les problèmes, risques "
                    f"et améliorations possibles :\n\n{proposal.output}"
                ),
                type=TaskType.REVIEW,
                depends_on=[f"propose_{i}"],
            )
            critique = await session.run_task(critique_task, agent=self._challenger)
            context = f"Proposition précédente :\n{proposal.output}\n\nCritiques :\n{critique.output}"

        # Implémentation finale
        implement_task = Task(
            id="implement",
            title="Implémentation finale",
            instruction=(
                f"Implémente la solution finale en tenant compte du débat :\n\n{context}"
            ),
            type=TaskType.EXECUTE,
        )
        return await session.run_task(implement_task, agent=self._executor)

    def run(self):
        import asyncio
        return asyncio.run(self.run_async())
