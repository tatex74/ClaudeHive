"""Observer — logs JSONL structurés, coûts par agent, métriques de session."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import TextIO

from rich.console import Console
from rich.table import Table
from rich import print as rprint

from .models import Session, Task, TaskResult, TaskStatus


console = Console()


class Observer:
    """Observe les événements d'une session et produit logs + affichage Rich.

    Usage::

        obs = Observer(log_file="session.jsonl", verbose=True)
        obs.on_session_start(session)
        obs.on_task_start(task, agent_name="developer", model="haiku")
        obs.on_task_end(task, result)
        obs.on_session_end(session)
    """

    def __init__(
        self,
        log_file: str | Path | None = None,
        verbose: bool = True,
        out: TextIO = sys.stdout,
    ):
        self.log_file = Path(log_file) if log_file else None
        self.verbose = verbose
        self._log_handle: TextIO | None = None
        self._console = Console(file=out)

        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            self._log_handle = self.log_file.open("a", encoding="utf-8")

    # ------------------------------------------------------------------
    # Événements
    # ------------------------------------------------------------------

    def on_session_start(self, session: Session) -> None:
        self._write({
            "type": "session_start",
            "id": session.id,
            "project": session.project,
            "workdir": session.workdir,
            "ts": time.time(),
        })
        if self.verbose:
            self._console.print(
                f"\n[bold cyan]ClaudeHive[/bold cyan] session [yellow]{session.id}[/yellow]"
                f" — [white]{session.project}[/white]\n"
            )

    def on_session_end(self, session: Session) -> None:
        session.finished_at = time.time()
        self._write({
            "type": "session_end",
            "id": session.id,
            "total_cost_usd": round(session.total_cost_usd, 4),
            "tasks_completed": session.tasks_completed,
            "tasks_failed": session.tasks_failed,
            "duration_s": round(session.finished_at - session.started_at, 1),
            "ts": session.finished_at,
        })
        if self.verbose:
            self._print_summary(session)
        if self._log_handle:
            self._log_handle.flush()

    def on_task_start(self, task: Task, agent_name: str, model: str) -> None:
        self._write({
            "type": "task_start",
            "task_id": task.id,
            "title": task.title,
            "agent": agent_name,
            "model": model,
            "ts": time.time(),
        })
        if self.verbose:
            model_short = model.split("-")[1] if "-" in model else model
            self._console.print(
                f"  [dim]→[/dim] [bold]{task.title}[/bold]"
                f" [dim]({agent_name} / {model_short})[/dim]"
            )

    def on_task_end(self, task: Task, result: TaskResult) -> None:
        self._write({
            "type": "task_end",
            "task_id": task.id,
            "agent": result.agent_name,
            "success": result.success,
            "cost_usd": round(result.cost_usd, 4),
            "duration_ms": result.duration_ms,
            "error": result.error,
            "ts": time.time(),
        })
        if self.verbose:
            status = "[green]✓[/green]" if result.success else "[red]✗[/red]"
            cost_str = f"${result.cost_usd:.4f}" if result.cost_usd else ""
            self._console.print(
                f"  {status} [bold]{task.title}[/bold]"
                f" [dim]{result.duration_ms}ms {cost_str}[/dim]"
            )
            if not result.success and result.error:
                self._console.print(f"    [red]{result.error}[/red]")

    def on_task_skip(self, task: Task) -> None:
        self._write({
            "type": "task_skip",
            "task_id": task.id,
            "title": task.title,
            "ts": time.time(),
        })
        if self.verbose:
            self._console.print(f"  [yellow]⊘[/yellow] [dim]{task.title} (skipped)[/dim]")

    def on_plan(self, tasks: list[Task]) -> None:
        """Affiche le plan de tâches avant exécution."""
        self._write({
            "type": "plan",
            "tasks": [{"id": t.id, "title": t.title, "depends_on": t.depends_on} for t in tasks],
            "ts": time.time(),
        })
        if self.verbose:
            self._console.print("\n[bold]Plan d'exécution :[/bold]")
            for task in tasks:
                deps = f" [dim](après {', '.join(task.depends_on)})[/dim]" if task.depends_on else ""
                self._console.print(f"  [cyan]{task.id}[/cyan] {task.title}{deps}")
            self._console.print()

    # ------------------------------------------------------------------
    # Résumé final
    # ------------------------------------------------------------------

    def _print_summary(self, session: Session) -> None:
        table = Table(title="Résumé de session", show_header=True, header_style="bold")
        table.add_column("Tâche")
        table.add_column("Agent")
        table.add_column("Durée")
        table.add_column("Coût")
        table.add_column("Statut")

        for tid, result in session.results.items():
            task_title = next(
                (t.title for t in session.tasks if t.id == tid), tid
            )
            status = "[green]OK[/green]" if result.success else "[red]FAIL[/red]"
            table.add_row(
                task_title,
                result.agent_name,
                f"{result.duration_ms}ms",
                f"${result.cost_usd:.4f}",
                status,
            )

        self._console.print(table)
        self._console.print(
            f"\n[bold]Total :[/bold] {session.tasks_completed} tâches"
            f" | [bold yellow]${session.total_cost_usd:.4f}[/bold yellow]"
            f" | {round((session.finished_at or time.time()) - session.started_at, 1)}s\n"
        )

    # ------------------------------------------------------------------
    # I/O
    # ------------------------------------------------------------------

    def _write(self, event: dict) -> None:
        if self._log_handle:
            self._log_handle.write(json.dumps(event, ensure_ascii=False) + "\n")

    def close(self) -> None:
        if self._log_handle:
            self._log_handle.close()
            self._log_handle = None

    def __del__(self) -> None:
        self.close()


# ------------------------------------------------------------------
# Lecture des logs (pour replay / analyse)
# ------------------------------------------------------------------

def load_jsonl(path: str | Path) -> list[dict]:
    """Charge un fichier JSONL de session."""
    events = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    return events


def cost_report(path: str | Path) -> dict:
    """Calcule un rapport de coûts depuis un fichier JSONL."""
    events = load_jsonl(path)
    by_agent: dict[str, float] = {}
    total = 0.0

    for event in events:
        if event.get("type") == "task_end":
            agent = event.get("agent", "unknown")
            cost = event.get("cost_usd", 0.0)
            by_agent[agent] = by_agent.get(agent, 0.0) + cost
            total += cost

    return {"total_usd": round(total, 4), "by_agent": by_agent}
