"""Orchestrateur — décompose un projet en DAG de tâches (via Opus)."""

from __future__ import annotations

import json
import re
import time
import uuid

from claude_agent_sdk import query
from claude_agent_sdk.types import ClaudeAgentOptions, ResultMessage

from .models import Task, TaskType


_DECOMPOSE_SYSTEM = """\
Tu es un chef de projet expert en développement logiciel.
Ton rôle : analyser un projet et le décomposer en tâches atomiques exécutables par des agents autonomes.

Règles :
- Chaque tâche doit être réalisable de façon autonome par un agent qui a accès aux fichiers du projet
- Indique les dépendances entre tâches (quelles tâches doivent être terminées avant)
- Assigne un type parmi : execute, review, test, debug
- Maximum 8 tâches par décomposition
- Les instructions doivent être précises et actionnables, sans ambiguïté

Réponds UNIQUEMENT avec du JSON valide, sans aucun texte avant ou après, au format :
{
  "tasks": [
    {
      "id": "t1",
      "title": "Titre court",
      "instruction": "Instruction détaillée pour l'agent exécuteur",
      "type": "execute",
      "depends_on": []
    }
  ]
}
"""


async def decompose(project: str, workdir: str = ".") -> list[Task]:
    """Utilise Opus pour décomposer un projet en liste de tâches avec dépendances.

    Returns une liste de Task prêtes à être schedulées.
    """
    prompt = f"Analyse ce projet et décompose-le en tâches atomiques :\n\n{project}"

    raw_output = ""
    options = ClaudeAgentOptions(
        model="claude-opus-4-6",
        allowed_tools=["Read", "Glob", "Grep"],
        system_prompt=_DECOMPOSE_SYSTEM,
        permission_mode="acceptEdits",
        cwd=workdir,
    )

    async for message in query(prompt=prompt, options=options):
        if isinstance(message, ResultMessage):
            raw_output = message.result or ""

    return _parse_tasks(raw_output)


def _parse_tasks(raw: str) -> list[Task]:
    """Parse le JSON produit par Opus en liste de Task."""
    # Extrait le bloc JSON même si Opus ajoute du texte autour
    match = re.search(r'\{.*\}', raw, re.DOTALL)
    if not match:
        raise ValueError(f"Impossible de parser le plan JSON :\n{raw[:500]}")

    data = json.loads(match.group())
    tasks = []

    for item in data.get("tasks", []):
        task_type = TaskType(item.get("type", "execute"))
        tasks.append(Task(
            id=item.get("id", str(uuid.uuid4())[:6]),
            title=item["title"],
            instruction=item["instruction"],
            type=task_type,
            depends_on=item.get("depends_on", []),
        ))

    return tasks


def tasks_from_dict(data: list[dict]) -> list[Task]:
    """Construit des tâches depuis un dict (pour les pipelines manuels)."""
    return _parse_tasks(json.dumps({"tasks": data}))


def build_review_task(tasks: list[Task]) -> Task:
    """Crée une tâche de révision finale qui dépend de toutes les autres."""
    return Task(
        id="review",
        title="Révision finale",
        instruction=(
            "Révise l'ensemble du travail produit par les agents. "
            "Vérifie la cohérence, lance les tests disponibles (pytest, npm test, etc.), "
            "et synthétise un rapport de ce qui a été fait."
        ),
        type=TaskType.REVIEW,
        depends_on=[t.id for t in tasks],
    )
