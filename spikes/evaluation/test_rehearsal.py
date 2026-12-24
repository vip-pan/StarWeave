"""Public controls. No evaluation dataset or hidden answers are loaded."""
from dataclasses import replace
from hashlib import sha256
from xml.etree import ElementTree as ET

import pytest

from rehearsal import inspect_result, rehearse


@pytest.fixture(scope="module")
def evidence():
    return rehearse()


def test_fresh_run_requires_manual_review(evidence):
    receipt, xml = evidence
    assert inspect_result(receipt.assignment, receipt, xml) == "awaiting_human_review"


@pytest.mark.parametrize("field", ["commit", "run", "task", "policy"])
def test_wrong_assignment(evidence, field):
    receipt, xml = evidence
    expected = replace(receipt.assignment, **{field: "different"})
    assert inspect_result(expected, receipt, xml) == "wrong_assignment"


@pytest.mark.parametrize("delta", [b"", b"changed"])
def test_missing_or_replaced(evidence, delta):
    receipt, _ = evidence
    assert inspect_result(receipt.assignment, receipt, delta) == "missing_or_changed"


def test_runner_failed_despite_green_xml(evidence):
    receipt, xml = evidence
    assert inspect_result(receipt.assignment, replace(receipt, exit_code=1), xml) == "review_failure"


@pytest.mark.parametrize("fault,expected", [
    ("missing", "incomplete_coverage"), ("duplicate", "incomplete_coverage"),
    ("foreign_run", "incomplete_coverage"), ("broken_xml", "invalid_xml"),
    ("skipped", "review_failure"), ("failure", "review_failure"),
    ("error", "review_failure"), ("extra_suite", "invalid_suite"),
])
def test_negative_controls(evidence, fault, expected):
    receipt, xml = evidence
    root = ET.fromstring(xml)
    suite = root[0]
    cases = suite.findall("testcase")
    if fault == "missing":
        suite.remove(cases[0])
    elif fault == "duplicate":
        cases[0].set("name", cases[1].get("name"))
    elif fault == "foreign_run":
        suite.set("name", "old")
    elif fault == "extra_suite":
        ET.SubElement(root, "testsuite")
    elif fault != "broken_xml":
        # A green summary must not mask a failed or skipped individual test.
        ET.SubElement(cases[0], fault)
    data = b"<broken" if fault == "broken_xml" else ET.tostring(root)
    updated = replace(receipt, report_sha256=sha256(data).hexdigest())
    assert inspect_result(receipt.assignment, updated, data) == expected
