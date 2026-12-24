from dataclasses import replace

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import ValidationError

from compare import RULES, Replay, custom, deep, run
from contracts import ApprovalGate, Plan, Request, Rule, context, load_skill


@pytest.mark.parametrize("case", RULES)
def test_equivalent_trace(case):
    first, trace, _ = run(custom, case)
    second, other_trace, _ = run(deep, case)
    assert trace == other_trace == ["human", "ai", "tool", "ai"]
    assert first == second
    assert first.tasks[-1].acceptance == RULES[case]
    if case == "dev-02":
        assert first.tasks[0].owner == "product"
        assert first.tasks[-1].depends_on == [first.tasks[0].id]


@pytest.mark.parametrize("builder", [custom, deep])
@pytest.mark.parametrize("name,args", [
    ("write_file", {"file_path": "/demo", "content": "forbidden"}),
    ("read_rule", {"case": "dev-05"}),
])
def test_disallowed_call(monkeypatch, builder, name, args):
    def inject(self, messages, **kwargs):
        msg = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "bad"}])
        return ChatResult(generations=[ChatGeneration(message=msg)])

    monkeypatch.setattr(Replay, "_generate", inject)
    with pytest.raises(PermissionError):
        run(builder, "dev-01")


TASK = dict(id="first", owner="product", depends_on=[], deliverable="规则", acceptance="签字")
FOLLOW = dict(TASK, id="next", depends_on=["first"], owner="qa")


@pytest.mark.parametrize("tasks", [
    [], [TASK, TASK], [FOLLOW], [dict(TASK, owner="admin")],
    [dict(TASK, depends_on=["next"]), FOLLOW], [dict(TASK, depends_on=["first"])],
    [TASK, dict(FOLLOW, depends_on=["first", "first"])],
    [dict(TASK, acceptance=" ")], [dict(TASK, deliverable="")],
    [dict(TASK, approved=True)], [dict(TASK, id="../demo")],
    [{k: v for k, v in TASK.items() if k != "owner"}],
])
def test_invalid_plan(tasks):
    with pytest.raises(ValidationError):
        Plan(case="dev-01", tasks=tasks)


def test_lazy_skill(tmp_path):
    skill = tmp_path / "one"
    skill.write_text("selected", encoding="utf-8")
    registry = {"one": skill, "two": tmp_path / "missing", "private": skill}
    allowed = {"one", "two"}
    assert load_skill(registry, allowed, "one") == "selected"
    for request in ["../one", "private", "unknown"]:
        with pytest.raises(PermissionError):
            load_skill(registry, allowed, request)


def test_rule_conflicts():
    current = Rule("demo", "v3", "server time")
    history = [Rule("demo", "v1", "client time"), Rule("demo", "v2", "server time"),
               Rule("other", "private", "external content")]
    assert context("demo", current, history) == {
        "rule": "server time", "review_versions": ["v1"]
    }
    with pytest.raises(PermissionError):
        context("other", current, history)


DRAFT = Request("demo", "qa", "draft.save", "case-1", "v1", "check time")


@pytest.mark.parametrize("field", ["actor", "operation", "project", "target", "revision", "payload"])
def test_bound_approval(field):
    gate = ApprovalGate("demo", "qa")
    changed = replace(DRAFT, **{field: "other"})
    with pytest.raises(PermissionError):
        gate.consume(DRAFT)
    if field in {"actor", "operation", "project"}:
        with pytest.raises(PermissionError):
            gate.approve(changed)
    gate.approve(DRAFT)
    with pytest.raises(PermissionError):
        gate.consume(changed)
    gate.consume(DRAFT)
    with pytest.raises(PermissionError):
        gate.consume(DRAFT)


class InvalidResponse(Replay):
    """Read the assigned rule, then deliberately supply an untrustworthy reply."""
    fault: str

    def _generate(self, messages, **kwargs):
        response = super()._generate(messages, **kwargs)
        if self._calls == 2:
            message = response.generations[0].message
            plan = Plan.model_validate_json(message.content)
            if self.fault == "skip_clarification":
                plan.tasks[-1].depends_on.clear()
            elif self.fault == "wrong_case":
                plan.case = "dev-05"
            elif self.fault == "missing_qa":
                plan.tasks[-1].owner = "dev"
            message.content = plan.model_dump_json()
        return response


@pytest.mark.parametrize("builder", [custom, deep])
@pytest.mark.parametrize("fault", ["skip_clarification", "wrong_case", "missing_qa"])
def test_untrusted_model(builder, fault):
    with pytest.raises(ValueError, match="wrong case or missing QA|must depend on product"):
        run(builder, "dev-02", model=InvalidResponse(case="dev-02", fault=fault))
