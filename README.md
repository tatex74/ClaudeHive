# ClaudeHive

**Orchestration multi-agents Claude Code en Python.**

Lance plusieurs instances de Claude en parallèle sur ton projet — planification, exécution, révision — avec une API de 3 lignes ou une commande CLI.

---

## Pourquoi ClaudeHive ?

Les frameworks multi-agents existants (CrewAI, LangGraph, AutoGen) traitent Claude comme un simple LLM : tu dois câbler toi-même les outils, le filesystem, les commandes shell. ClaudeHive s'appuie sur le **Claude Agent SDK** officiel — les agents ont accès nativement aux fichiers, au terminal, à la recherche, sans configuration.

| | ClaudeHive | CrewAI / LangGraph | claude-swarm |
|---|---|---|---|
| Accès fichiers natif | ✓ | à câbler | ✓ |
| Python pur | ✓ | ✓ | Ruby |
| Routing modèle auto | ✓ | non | non |
| Cross-platform (Windows) | ✓ | ✓ | partiel |
| API 1 ligne | ✓ | non | non |
| Logs JSONL + coûts | ✓ | non | non |

---

## Installation

```bash
pip install claudehive
```

Prérequis : Python 3.11+, [Claude Code](https://claude.ai/code) installé et authentifié.

---

## Démarrage rapide

### Une ligne

```python
from claudehive import hive

session = hive.run("Ajoute des tests unitaires au module payments")
```

### CLI

```bash
claudehive run "Ajoute des tests unitaires au module payments"
```

ClaudeHive va :
1. Demander à **Opus** de décomposer le projet en tâches atomiques
2. Lancer les tâches indépendantes en **parallèle** avec **Haiku** (économique)
3. Faire réviser le résultat par **Sonnet**

---

## Routing automatique des modèles

ClaudeHive choisit le bon modèle selon la phase — sans configuration :

| Phase | Modèle | Pourquoi |
|---|---|---|
| Planification | `claude-opus-4-6` | Raisonnement complexe |
| Exécution | `claude-haiku-4-5` | Volume élevé, coût minimal |
| Révision | `claude-sonnet-4-6` | Équilibre qualité/coût |
| Debug | `claude-sonnet-4-6` | Analyse fine |

---

## API Python

### Pipeline fluent

```python
from claudehive import Hive, Pipeline

h = Hive(workdir=".", log_file="session.jsonl")

result = (
    Pipeline(h)
    .plan("Analyse et décompose le projet")   # Opus planifie
    .execute_parallel(max_workers=3)           # Haiku exécute en parallèle
    .review()                                  # Sonnet vérifie
    .run()
)
```

### Agents personnalisés

```python
from claudehive import Hive, Agent

h = Hive(workdir=".")

architect = Agent(
    name="architect",
    role="Expert architecture Python. Conçois des solutions SOLID.",
    model="claude-opus-4-6",
    tools=["Read", "Glob", "Grep"],
)

developer = Agent(
    name="developer",
    role="Développeur senior. Écris du code propre et testé.",
    model="claude-haiku-4-5-20251001",
)

reviewer = Agent(
    name="reviewer",
    role="Critique de code. Cherche les bugs et failles de sécurité.",
    model="claude-sonnet-4-6",
)

result = h.debate(
    task="Implémente un système de cache Redis pour les sessions",
    proposer=architect,
    challenger=reviewer,
    executor=developer,
    rounds=2,
)
```

### Tâches manuelles

```python
from claudehive import Hive, Pipeline, TaskType

h = Hive(workdir=".")

result = (
    Pipeline(h)
    .task("Lire le code existant",   "Analyse auth.py et liste les problèmes", type=TaskType.PLAN,    task_id="t1")
    .task("Écrire les tests",        "Écris des tests pytest pour auth.py",     depends_on=["t1"],     task_id="t2")
    .task("Implémenter JWT",         "Remplace le système d'auth par JWT",      depends_on=["t1"],     task_id="t3")
    .task("Vérification finale",     "Vérifie la cohérence et lance les tests", type=TaskType.REVIEW,  depends_on=["t2","t3"])
    .execute_parallel(max_workers=2)
    .run()
)
```

### Mémoire persistante

```python
from claudehive import Hive, Memory

mem = Memory("sessions/mon_projet.json")
mem.set("stack", "FastAPI + PostgreSQL")
mem.set("convention", "snake_case, type hints obligatoires")

h = Hive(workdir=".", memory=mem)

# Première session
h.run("Crée le modèle User et les routes d'authentification")

# Reprend le contexte plus tard
h.run("Ajoute la gestion des rôles")
```

---

## CLI

```bash
# Pipeline auto sur le répertoire courant
claudehive run "Description du projet"

# Avec options
claudehive run "Refactore l'API REST" \
  --dir ./mon_projet \
  --workers 4 \
  --budget 2.00 \
  --log session.jsonl \
  --memory session.json

# Voir le plan sans exécuter
claudehive run "..." --dry-run

# Analyser les coûts d'une session
claudehive replay session.jsonl --cost

# Voir le statut de la dernière session
claudehive status
```

---

## Logs et observabilité

Chaque session produit un fichier JSONL :

```jsonl
{"type":"session_start","id":"a1b2c3","project":"Add JWT auth","ts":1740000000}
{"type":"plan","tasks":[{"id":"t1","title":"Analyser auth.py"},...],"ts":1740000001}
{"type":"task_start","task_id":"t1","agent":"developer","model":"claude-haiku-4-5","ts":1740000002}
{"type":"task_end","task_id":"t1","success":true,"cost_usd":0.0008,"duration_ms":1240,"ts":1740000003}
{"type":"session_end","total_cost_usd":0.0087,"tasks_completed":4,"duration_s":18.3,"ts":1740000022}
```

```bash
claudehive replay session.jsonl          # chronologie
claudehive replay session.jsonl --cost   # rapport de coûts par agent
```

---

## Patterns disponibles

### Séquentiel
```
Analyse → Implémente → Teste → Révise
```

### Parallèle (DAG)
```
Analyse → [Tâche A ‖ Tâche B ‖ Tâche C] → Révise
```

### Débat contradictoire
```
Proposant → Critique → [N rounds] → Implémentation finale
```

---

## Structure du projet

```
claudehive/
├── __init__.py       # exports : hive, Hive, Agent, Pipeline…
├── hive.py           # Hive + instance globale
├── agent.py          # Agent (wraps claude-agent-sdk query)
├── orchestrator.py   # décomposition DAG via Opus
├── scheduler.py      # exécution parallèle avec dépendances
├── pipeline.py       # API fluent + DebatePipeline
├── observer.py       # logs JSONL, résumé Rich
├── locking.py        # file locking pessimiste cross-platform
├── memory.py         # mémoire persistante JSON
├── models.py         # Task, TaskResult, Session, AgentConfig
└── cli.py            # claudehive run / replay / status
```

---

## Dépendances

| Package | Rôle |
|---|---|
| `claude-agent-sdk` | SDK officiel Anthropic — boucle agent native |
| `filelock` | File locking cross-platform |
| `typer` | CLI |
| `rich` | Affichage terminal |
| `networkx` | Validation et parcours du DAG de tâches |
