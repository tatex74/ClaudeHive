"""Agent — wrappeur autour du Claude Agent SDK query()."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from claude_agent_sdk import query
from claude_agent_sdk.types import ClaudeAgentOptions, ResultMessage

from .models import (
    AgentConfig,
    DEFAULT_TOOLS,
    MODEL_ROUTING,
    Task,
    TaskResult,
    TaskType,
)

if TYPE_CHECKING:
    from .observer import Observer


class Agent:
    """Un agent Claude spécialisé.

    Usage::

        agent = Agent(name="developer", role="Expert Python.", model="haiku")
        result = await agent.run(task)
    """

    def __init__(
        self,
        name: str,
        role: str,
        model: str | None = None,
        tools: list[str] | None = None,
        budget_usd: float | None = None,
        permission_mode: str = "acceptEdits",
    ):
        self.config = AgentConfig(
            name=name,
            role=role,
            model=model,
            tools=tools,
            budget_usd=budget_usd,
            permission_mode=permission_mode,
        )

    # ------------------------------------------------------------------
    # Exécution principale
    # ------------------------------------------------------------------

    async def run(
        self,
        task: Task,
        context: str = "",
        workdir: str = ".",
        observer: "Observer | None" = None,
    ) -> TaskResult:
        """Exécute une tâche et retourne le résultat."""
        model = self._resolve_model(task)
        tools = self._resolve_tools(task)
        prompt = self._build_prompt(task, context)

        if observer:
            observer.on_task_start(task, agent_name=self.config.name, model=model)

        start = time.monotonic()
        output = ""
        cost = 0.0
        raw_messages: list = []
        error: str | None = None
        success = True

        try:
            options = ClaudeAgentOptions(
                model=model,
                allowed_tools=tools,
                system_prompt=self.config.role if self.config.role else None,
                permission_mode=self.config.permission_mode,  # type: ignore[arg-type]
                max_budget_usd=self.config.budget_usd,
                cwd=workdir,
            )

            async for message in query(prompt=prompt, options=options):
                raw_messages.append(message)
                if isinstance(message, ResultMessage):
                    output = message.result or ""
                    if hasattr(message, "cost_usd") and message.cost_usd:
                        cost = message.cost_usd

        except Exception as exc:
            success = False
            error = str(exc)
            output = ""

        duration_ms = int((time.monotonic() - start) * 1000)

        result = TaskResult(
            task_id=task.id,
            agent_name=self.config.name,
            output=output,
            cost_usd=cost,
            duration_ms=duration_ms,
            model_used=model,
            success=success,
            error=error,
            raw_messages=raw_messages,
        )

        if observer:
            observer.on_task_end(task, result)

        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resolve_model(self, task: Task) -> str:
        """Détermine le modèle à utiliser (override > config agent > routing auto)."""
        if task.model_override:
            return task.model_override
        if self.config.model:
            return self.config.model
        return MODEL_ROUTING.get(task.type, MODEL_ROUTING[TaskType.EXECUTE])

    def _resolve_tools(self, task: Task) -> list[str]:
        """Détermine les outils disponibles."""
        if self.config.tools:
            return self.config.tools
        return DEFAULT_TOOLS.get(task.type, DEFAULT_TOOLS[TaskType.EXECUTE])

    def _build_prompt(self, task: Task, context: str) -> str:
        parts = []
        if context:
            parts.append(context)
        parts.append(task.instruction)
        return "\n\n".join(parts)

    def __repr__(self) -> str:
        return f"Agent(name={self.config.name!r}, model={self.config.model or 'auto'})"


# ------------------------------------------------------------------
# Agents prédéfinis (réutilisables)
# ------------------------------------------------------------------

def make_orchestrator() -> Agent:
    return Agent(
        name="orchestrator",
        role=(
            "Tu es un chef de projet expert. Ton rôle est d'analyser un projet, "
            "de le décomposer en tâches atomiques et de produire un plan JSON structuré. "
            "Sois concis et précis dans tes instructions."
        ),
        model="claude-opus-4-6",
        tools=["Read", "Glob", "Grep"],
    )


def make_developer() -> Agent:
    return Agent(
        name="developer",
        role=(
            "Tu es un développeur senior. Implémente la tâche demandée de façon concrète, "
            "propre et testable. Écris du vrai code, modifie les vrais fichiers."
        ),
        model="claude-haiku-4-5-20251001",
        tools=["Read", "Write", "Edit", "Bash", "Glob", "Grep"],
    )


def make_reviewer() -> Agent:
    return Agent(
        name="reviewer",
        role=(
            "Tu es un expert en qualité logicielle. Révise le code produit, "
            "vérifie la cohérence, cherche les bugs et problèmes de sécurité, "
            "lance les tests disponibles."
        ),
        model="claude-sonnet-4-6",
        tools=["Read", "Bash", "Glob", "Grep"],
    )
