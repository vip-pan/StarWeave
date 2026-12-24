"""Offline rehearsal for one public task. No holdouts, credentials or final approvals."""
import argparse
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
CASES = (
    "test_duplicate_approval_grants_one_use",
    "test_no_approval_transfer_between_instances",
    "test_consuming_one_revision_preserves_other",
)


@dataclass(frozen=True)
class Assignment:
    commit: str
    run: str
    task: str = "SW-04"
    policy: str = "public-v1"


@dataclass(frozen=True)
class Receipt:
    assignment: Assignment
    report_sha256: str
    exit_code: int


def inspect_result(expected: Assignment, receipt: Receipt, xml: bytes) -> str:
    """Check the verifier's own receipt, never a developer's self-reported grade."""
    if expected != receipt.assignment or expected.task != "SW-04" or expected.policy != "public-v1":
        return "wrong_assignment"
    if not xml or sha256(xml).hexdigest() != receipt.report_sha256:
        return "missing_or_changed"
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return "invalid_xml"
    if root.tag != "testsuites" or len(root) != 1 or root[0].tag != "testsuite":
        return "invalid_suite"
    suite = root[0]
    cases = suite.findall("testcase")
    if (suite.get("name") != expected.run or suite.get("tests") != str(len(CASES))
            or sorted(c.get("name", "") for c in cases) != sorted(CASES)
            or any(c.get("classname") != "test_pilot" for c in cases)):
        return "incomplete_coverage"
    if (receipt.exit_code or any(suite.get(k) != "0" for k in ("failures", "errors", "skipped"))
            or any(len(c) for c in cases)):
        return "review_failure"
    return "awaiting_human_review"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=10)


def rehearse():
    # This is a public fixture in a temporary directory, not a security sandbox.
    commit = git("rev-parse", "HEAD").decode().strip()
    assignment = Assignment(commit, uuid4().hex)
    with TemporaryDirectory(prefix="starweave-public-") as directory:
        work = Path(directory)
        for name in ("contracts.py", "pilot.py", "test_pilot.py"):
            (work / name).write_bytes(git("show", f"{commit}:spikes/planning/{name}"))
        result = subprocess.run(
            [sys.executable, "-I", "-m", "pytest", "-q", "--disable-plugin-autoload",
             "-o", f"junit_suite_name={assignment.run}", "--junitxml=result.xml",
             *(f"test_pilot.py::{case}" for case in CASES)],
            cwd=work, env={"HOME": directory, "LANG": "C.UTF-8"},
            capture_output=True, timeout=60,
        )
        path = work / "result.xml"
        xml = path.read_bytes() if path.is_file() else b""
        receipt = Receipt(assignment, sha256(xml).hexdigest(), result.returncode)
        return receipt, xml


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, help="save this public run in a fresh subdirectory")
    args = cli.parse_args()
    evidence, report = rehearse()
    status = inspect_result(evidence.assignment, evidence, report)
    record = json.dumps({**asdict(evidence), "decision": status}, indent=2)
    if args.out:
        folder = args.out / evidence.assignment.run
        folder.mkdir(parents=True, exist_ok=False)
        (folder / "receipt.json").write_text(record + "\n", encoding="utf-8")
        if report:
            (folder / "result.xml").write_bytes(report)
    print(record)
    sys.exit(0 if status == "awaiting_human_review" else 1)
