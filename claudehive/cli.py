"""CLI ClaudeHive — claudehive run / replay / status."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from .hive import Hive
from .observer import cost_report, load_jsonl

app = typer.Typer(
    name="claudehive",
    help="Orchestration multi-agents Claude Code.",
    add_completion=False,
)
console = Console()


# ------------------------------------------------------------------
# claudehive run
# ------------------------------------------------------------------

@app.command()
def run(
    project: str = typer.Argument(..., help="Description du projet à exécuter"),
    workdir: str = typer.Option(".", "--dir", "-d", help="Répertoire de travail"),
    workers: int = typer.Option(4, "--workers", "-w", help="Agents parallèles max"),
    budget: Optional[float] = typer.Option(None, "--budget", "-b", help="Budget max en USD"),
    log: Optional[str] = typer.Option(None, "--log", "-l", help="Fichier de log JSONL"),
    memory: Optional[str] = typer.Option(None, "--memory", "-m", help="Fichier de mémoire JSON"),
    no_review: bool = typer.Option(False, "--no-review", help="Désactive la révision finale"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Affiche le plan sans exécuter"),
):
    """Lance un pipeline multi-agents sur un projet."""
    h = Hive(
        workdir=workdir,
        log_file=log,
        memory=memory,
        max_workers=workers,
        max_budget_usd=budget,
    )

    if dry_run:
        _dry_run(project, workdir)
        return

    session = h.run(project, with_review=not no_review)

    if session.tasks_failed:
        raise typer.Exit(code=1)


def _dry_run(project: str, workdir: str) -> None:
    """Affiche le plan sans exécuter."""
    from .orchestrator import decompose, build_review_task

    console.print("\n[bold yellow]Mode dry-run — plan uniquement[/bold yellow]\n")

    async def _plan():
        tasks = await decompose(project, workdir=workdir)
        tasks.append(build_review_task(tasks))
        return tasks

    tasks = asyncio.run(_plan())

    table = Table(title="Plan d'exécution", show_header=True)
    table.add_column("ID")
    table.add_column("Titre")
    table.add_column("Type")
    table.add_column("Dépendances")

    for task in tasks:
        table.add_row(
            task.id,
            task.title,
            task.type.value,
            ", ".join(task.depends_on) or "—",
        )
    console.print(table)


# ------------------------------------------------------------------
# claudehive replay
# ------------------------------------------------------------------

@app.command()
def replay(
    log_file: str = typer.Argument(..., help="Fichier JSONL de session"),
    cost: bool = typer.Option(False, "--cost", "-c", help="Affiche le rapport de coûts"),
    diff: bool = typer.Option(False, "--diff", "-d", help="Affiche les fichiers modifiés"),
):
    """Analyse ou rejoue une session depuis un fichier JSONL."""
    path = Path(log_file)
    if not path.exists():
        console.print(f"[red]Fichier introuvable : {log_file}[/red]")
        raise typer.Exit(1)

    events = load_jsonl(path)

    if cost:
        report = cost_report(path)
        console.print(f"\n[bold]Coût total :[/bold] [yellow]${report['total_usd']:.4f}[/yellow]\n")
        table = Table(title="Coûts par agent")
        table.add_column("Agent")
        table.add_column("Coût USD")
        for agent, usd in sorted(report["by_agent"].items(), key=lambda x: -x[1]):
            table.add_row(agent, f"${usd:.4f}")
        console.print(table)
        return

    # Affichage chronologique des événements
    console.print(f"\n[bold]Replay :[/bold] {log_file}\n")
    for event in events:
        etype = event.get("type", "")
        if etype == "session_start":
            console.print(f"[cyan]SESSION[/cyan] {event.get('id')} — {event.get('project')}")
        elif etype == "task_start":
            console.print(
                f"  [blue]START[/blue] {event.get('title')} "
                f"[dim]({event.get('agent')} / {event.get('model', '')})[/dim]"
            )
        elif etype == "task_end":
            status = "[green]OK[/green]" if event.get("success") else "[red]FAIL[/red]"
            console.print(
                f"  {status} [dim]{event.get('duration_ms')}ms "
                f"${event.get('cost_usd', 0):.4f}[/dim]"
            )
        elif etype == "session_end":
            console.print(
                f"[cyan]END[/cyan] {event.get('tasks_completed')} tâches "
                f"[yellow]${event.get('total_cost_usd', 0):.4f}[/yellow] "
                f"{event.get('duration_s')}s"
            )


# ------------------------------------------------------------------
# claudehive status
# ------------------------------------------------------------------

@app.command()
def status(
    memory_file: str = typer.Option("session.json", "--memory", "-m", help="Fichier mémoire"),
):
    """Affiche le statut de la dernière session."""
    from .memory import Memory

    path = Path(memory_file)
    if not path.exists():
        console.print("[dim]Aucune session sauvegardée.[/dim]")
        return

    mem = Memory(path)
    session = mem.load()
    if not session:
        console.print("[dim]Aucune session dans le fichier mémoire.[/dim]")
        return

    console.print(f"\n[bold]Session[/bold] [yellow]{session.id}[/yellow] — {session.project}")
    console.print(f"  Tâches : {session.tasks_completed} OK / {session.tasks_failed} FAIL")
    console.print(f"  Coût   : [yellow]${session.total_cost_usd:.4f}[/yellow]\n")

    table = Table(show_header=True)
    table.add_column("ID")
    table.add_column("Titre")
    table.add_column("Statut")
    table.add_column("Coût")

    for task in session.tasks:
        result = session.results.get(task.id)
        if result:
            status_str = "[green]OK[/green]" if result.success else "[red]FAIL[/red]"
            cost_str = f"${result.cost_usd:.4f}"
        else:
            status_str = "[dim]pending[/dim]"
            cost_str = "—"
        table.add_row(task.id, task.title, status_str, cost_str)

    console.print(table)


if __name__ == "__main__":
    app()
