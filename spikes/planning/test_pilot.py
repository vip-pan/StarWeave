from dataclasses import replace

import pytest

from contracts import ApprovalGate, Plan, Request
from pilot import validate_pilot


def test_duplicate_approval_grants_one_use():
    gate = ApprovalGate("starweave", "qa")
    request = Request("starweave", "qa", "draft.save", "sw-04", "v1", "test")
    gate.approve(request)
    gate.approve(request)
    gate.consume(request)
    with pytest.raises(PermissionError):
        gate.consume(request)


def test_no_approval_transfer_between_instances():
    first = ApprovalGate("starweave", "qa")
    second = ApprovalGate("starweave", "qa")
    request = Request("starweave", "qa", "draft.save", "sw-04", "v1", "test")
    first.approve(request)
    with pytest.raises(PermissionError):
        second.consume(request)
    first.consume(request)


def test_consuming_one_revision_preserves_other():
    gate = ApprovalGate("starweave", "qa")
    original = Request("starweave", "qa", "draft.save", "sw-04", "v1", "test")
    updated = replace(original, revision="v2")
    gate.approve(original)
    gate.approve(updated)
    gate.consume(updated)
    with pytest.raises(PermissionError):
        gate.consume(updated)
    gate.consume(original)


def task(owner, *deps):
    return dict(id=owner, owner=owner, depends_on=list(deps),
                deliverable="artifact", acceptance="reviewed")


@pytest.mark.parametrize("case", ["sw-01", "sw-02", "sw-03"])
def test_non_dev_dependency_is_not_a_patch(case):
    plan = Plan(case=case, tasks=[task("product"), task("dev"), task("qa", "product")])
    with pytest.raises(ValueError, match="dev patch"):
        validate_pilot(plan)


@pytest.mark.parametrize("case", ["sw-04", "sw-05"])
def test_qa_scope_rejects_dev(case):
    plan = Plan(case=case, tasks=[task("dev"), task("qa", "dev")])
    with pytest.raises(ValueError, match="QA-only"):
        validate_pilot(plan)


def test_preview_never_invokes_provider(monkeypatch, capsys):
    import online

    monkeypatch.setattr("sys.argv", ["online.py", "--case", "sw-05"])
    monkeypatch.setattr(online, "compare_one", lambda *a: pytest.fail("provider invoked"))
    online.main()
    assert '"mode": "preview"' in capsys.readouterr().out


def test_online_rejected_in_ci(monkeypatch):
    import online

    monkeypatch.setattr("sys.argv", ["online.py", "--case", "sw-04", "--model", "mock", "--execute"])
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setattr(online, "compare_one", lambda *a: pytest.fail("provider invoked"))
    with pytest.raises(SystemExit) as error:
        online.main()
    assert error.value.code == 2
