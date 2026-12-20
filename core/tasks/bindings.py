"""Transmission explicite des résultats entre tâches dépendantes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from core.mission.models import MissionTask
from core.mission.task_graph import TaskGraph
from core.types.common import ExecutionStatus


class StepBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_id: StrictStr
    path: list[StrictStr | StrictInt] = Field(default_factory=list)


def resolve_task_arguments(task: MissionTask, graph: TaskGraph) -> MissionTask:
    """Résout les références sur une copie sans modifier le plan enregistré."""
    bindings = task.input.get("argument_bindings", {})
    if not bindings:
        return task
    arguments = dict(task.input.get("tool_arguments", {}))
    for name, binding in bindings.items():
        if name in arguments or not isinstance(binding, dict):
            raise ValueError("Référence d'argument invalide")
        source_id = binding.get("task_id")
        path: Any = binding.get("path", [])
        if source_id not in task.dependencies or not isinstance(path, list):
            raise ValueError("Dépendance d'argument invalide")
        source = graph.get_task(source_id)
        if source is None or source.status != ExecutionStatus.SUCCESS:
            raise ValueError("Résultat de dépendance indisponible")
        value: Any = source.result
        for segment in path:
            if isinstance(value, dict) and type(segment) is str and segment in value:
                value = value[segment]
            elif isinstance(value, list) and type(segment) is int and 0 <= segment < len(value):
                value = value[segment]
            else:
                raise ValueError(f"Résultat introuvable pour l'argument {name}")
        arguments[name] = value
    return task.model_copy(update={"input": {**task.input, "tool_arguments": arguments}})
