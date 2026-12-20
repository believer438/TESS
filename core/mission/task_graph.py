"""Graphe de tâches — résolution de dépendances (DAG)."""

from __future__ import annotations

from core.mission.models import MissionTask
from core.types.common import ExecutionStatus


class TaskGraph:
    """
    Graphe orienté acyclique de tâches.

    Permet l'exécution par vagues : les tâches dont toutes les dépendances
    sont terminées (SUCCESS ou SKIPPED) deviennent exécutables.
    """

    def __init__(self, tasks: list[MissionTask]) -> None:
        self._tasks = {t.task_id: t for t in tasks}
        if len(self._tasks) != len(tasks):
            raise ValueError("Identifiants de tâches dupliqués")
        self._validate_dependencies()
        self._validate_acyclic()

    @property
    def tasks(self) -> list[MissionTask]:
        return list(self._tasks.values())

    def get_task(self, task_id: str) -> MissionTask | None:
        return self._tasks.get(task_id)

    def add_task(self, task: MissionTask) -> None:
        if task.task_id in self._tasks:
            raise ValueError(f"Tâche déjà présente : {task.task_id}")
        candidate = TaskGraph([*self.tasks, task])
        self._tasks = candidate._tasks

    def _validate_dependencies(self) -> None:
        for task in self._tasks.values():
            unknown = set(task.dependencies) - self._tasks.keys()
            if unknown:
                raise ValueError(f"Dépendances inconnues pour {task.task_id} : {sorted(unknown)}")

    def get_ready_tasks(self) -> list[MissionTask]:
        """Retourne les tâches PENDING dont toutes les dépendances sont résolues."""
        ready: list[MissionTask] = []
        for task in self._tasks.values():
            if task.status != ExecutionStatus.PENDING:
                continue
            if self._dependencies_met(task):
                ready.append(task)
        return ready

    def mark_completed(self, task_id: str, result: dict | None = None) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            return
        task.status = ExecutionStatus.SUCCESS
        task.result = result or {}
        from datetime import datetime, timezone

        task.completed_at = datetime.now(timezone.utc).isoformat()

    def mark_failed(self, task_id: str, error: str) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            return
        task.status = ExecutionStatus.FAILED
        task.error = error
        from datetime import datetime, timezone

        task.completed_at = datetime.now(timezone.utc).isoformat()

    def all_completed(self) -> bool:
        terminal = {
            ExecutionStatus.SUCCESS,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
            ExecutionStatus.SKIPPED,
        }
        return all(t.status in terminal for t in self._tasks.values())

    def has_failures(self) -> bool:
        return any(t.status == ExecutionStatus.FAILED for t in self._tasks.values())

    def _dependencies_met(self, task: MissionTask) -> bool:
        resolved = {
            ExecutionStatus.SUCCESS,
            ExecutionStatus.SKIPPED,
        }
        for dep_id in task.dependencies:
            dep = self._tasks.get(dep_id)
            if dep is None or dep.status not in resolved:
                return False
        return True

    def _validate_acyclic(self) -> None:
        visited: set[str] = set()
        stack: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in stack:
                raise ValueError(f"Cycle détecté dans le graphe de tâches: {task_id}")
            if task_id in visited:
                return
            stack.add(task_id)
            task = self._tasks.get(task_id)
            if task:
                for dep_id in task.dependencies:
                    visit(dep_id)
            stack.discard(task_id)
            visited.add(task_id)

        for tid in self._tasks:
            visit(tid)

    def topological_order(self) -> list[MissionTask]:
        """Ordre topologique pour planification séquentielle."""
        order: list[MissionTask] = []
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visited:
                return
            task = self._tasks.get(task_id)
            if not task:
                return
            for dep_id in task.dependencies:
                visit(dep_id)
            visited.add(task_id)
            order.append(task)

        for tid in self._tasks:
            visit(tid)
        return order
