"""Shapes approvals for reading, with one query per kind of row instead of many."""
from collections import defaultdict

from app.core.approval_engine import repository
from app.core.approval_engine.repository import OPEN_TASK
from app.models.approval_instance import ApprovalInstance

INSTANCE = ("id", "document", "requester", "cycle_no", "revision_no", "status", "current_level",
            "problems", "started_at", "finished_at")
CYCLE = ("cycle_no", "revision_no", "status", "current_level", "requester", "problems",
         "started_at", "finished_at")


def _group(rows) -> dict:
    grouped = defaultdict(list)
    for row in rows:
        grouped[row.instance_id].append(row)
    return grouped


def with_open_tasks(instances: list[ApprovalInstance]) -> list[dict]:
    tasks = _group(repository.tasks_in([row.id for row in instances]))
    return [{name: getattr(row, name) for name in INSTANCE} | {
        "waiting_for": [task for task in tasks[row.id] if task.status in OPEN_TASK],
    } for row in instances]


def cycles(instances: list[ApprovalInstance]) -> list[dict]:
    ids = [row.id for row in instances]
    tasks, entries = _group(repository.tasks_in(ids)), _group(repository.history(ids))
    result = []
    for row in instances:
        workflow = row.workflow_snapshot or {"name": None, "version": None, "levels": []}
        progress = {level.level_no: level for level in row.levels}
        levels = []
        for rules in workflow["levels"]:
            state = progress.get(rules["level_no"])
            levels.append({
                **{name: rules[name] for name in ("level_no", "name", "completion",
                                                  "min_approvals")},
                "status": state.status if state else "WAITING",
                "started_at": state and state.started_at,
                "finished_at": state and state.finished_at,
                "tasks": [task for task in tasks[row.id] if task.level_no == rules["level_no"]],
            })
        result.append({name: getattr(row, name) for name in CYCLE} | {
            "instance_id": row.id, "workflow_name": workflow["name"],
            "workflow_version": workflow["version"], "levels": levels,
            "entries": entries[row.id],
        })
    return result
