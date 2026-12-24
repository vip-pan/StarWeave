"""Small, deterministic policy checks for the P0 experiment. No external writes."""
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,31}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Task(Contract):
    id: Identifier
    owner: Literal["product", "dev", "qa", "manager"]
    depends_on: list[Identifier]
    deliverable: Text
    acceptance: Text


class Plan(Contract):
    case: Identifier
    tasks: list[Task] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def valid_graph(self):
        graph = {t.id: t.depends_on for t in self.tasks}
        if len(graph) != len(self.tasks):
            raise ValueError("duplicate task id")
        for deps in graph.values():
            if len(deps) != len(set(deps)) or set(deps) - graph.keys():
                raise ValueError("duplicate or unknown dependency")
        try:
            TopologicalSorter(graph).prepare()
        except CycleError as exc:
            raise ValueError("cyclic plan") from exc
        return self


@dataclass(frozen=True)
class Rule:
    project: str
    version: str
    text: str


def context(project: str, current: Rule, history: list[Rule]):
    if current.project != project:
        raise PermissionError("project mismatch")
    # Historical text is not injected into the instruction channel.
    conflicts = [h.version for h in history if h.project == project and h.text != current.text]
    return {"rule": current.text, "review_versions": conflicts}


def load_skill(registry: dict[str, Path], allowed: set[str], requested: str) -> str:
    if requested not in allowed or requested not in registry:
        raise PermissionError("skill unavailable")
    return registry[requested].read_text(encoding="utf-8")


@dataclass(frozen=True)
class Request:
    project: str
    actor: str
    operation: str
    target: str
    revision: str
    payload: str


class ApprovalGate:
    """Trusted approvals are injected by the test harness, never by the model."""

    def __init__(self, project: str, actor: str):
        self.scope = (project, actor)
        self._approved: set[Request] = set()

    def approve(self, request: Request):
        if self.scope != (request.project, request.actor) or request.operation != "draft.save":
            raise PermissionError("out of scope")
        self._approved.add(request)

    def consume(self, request: Request):
        if request not in self._approved:
            raise PermissionError("missing matching approval")
        self._approved.remove(request)
