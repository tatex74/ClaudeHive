"""Locking — file locking pessimiste cross-platform pour les agents parallèles."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import filelock


class FileLockManager:
    """Gestionnaire de verrous de fichiers pour agents parallèles.

    Empêche deux agents de modifier le même fichier simultanément.

    Usage::

        manager = FileLockManager()

        async with manager.lock("src/auth.py"):
            # seul agent à la fois peut modifier ce fichier
            ...
    """

    def __init__(self, lock_dir: str | Path = ".claudehive_locks"):
        self._lock_dir = Path(lock_dir)
        self._lock_dir.mkdir(parents=True, exist_ok=True)
        self._locks: dict[str, filelock.FileLock] = {}

    @asynccontextmanager
    async def lock(self, filepath: str | Path, timeout: float = 30.0):
        """Acquiert un verrou sur un fichier de façon async."""
        key = str(Path(filepath).resolve())
        lock = self._get_lock(key)

        # filelock est bloquant → on le run dans un thread pool
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, lambda: lock.acquire(timeout=timeout))
        try:
            yield
        finally:
            lock.release()

    def _get_lock(self, key: str) -> filelock.FileLock:
        if key not in self._locks:
            # Transforme le chemin en nom de fichier de lock safe
            safe = key.replace("/", "_").replace("\\", "_").replace(":", "")
            lock_path = self._lock_dir / f"{safe}.lock"
            self._locks[key] = filelock.FileLock(str(lock_path))
        return self._locks[key]

    def cleanup(self) -> None:
        """Supprime les fichiers de lock (appeler en fin de session)."""
        for lock_file in self._lock_dir.glob("*.lock"):
            try:
                lock_file.unlink(missing_ok=True)
            except OSError:
                pass


# Singleton global (partagé entre agents d'une même session)
_default_manager: FileLockManager | None = None


def get_lock_manager(lock_dir: str | Path = ".claudehive_locks") -> FileLockManager:
    global _default_manager
    if _default_manager is None:
        _default_manager = FileLockManager(lock_dir)
    return _default_manager


def reset_lock_manager() -> None:
    global _default_manager
    if _default_manager:
        _default_manager.cleanup()
    _default_manager = None
