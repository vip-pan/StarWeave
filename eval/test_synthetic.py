"""P0 synthetic examples only. One account, one activity, integer server times."""
import unittest
from dataclasses import dataclass, field


@dataclass
class Example:
    days: set[int] = field(default_factory=set)
    ledger: list[str] = field(default_factory=list)
    items: int = 1

    def award(self, entitlement):
        if entitlement not in self.ledger:
            self.ledger.append(entitlement)

    def sign(self, day):
        self.days.add(day)
        self.award(f"day-{day}")

    def makeup(self, day, clicked, received, deadline, version, debit_ok=True):
        if version not in {"v1", "v2"}:
            raise ValueError("unknown rule")
        timestamp = clicked if version == "v1" else received
        if timestamp > deadline or day in self.days or not debit_ok or self.items < 1:
            return False
        self.items -= 1
        self.sign(day)
        return True


def decision(streak, total, stacking):
    if streak and total and stacking is None:
        return "needs_product"
    return "ready"


class SyntheticCheckIn(unittest.TestCase):
    def test_dev_01_same_day(self):
        account = Example()
        account.sign(1)
        account.sign(1)
        self.assertEqual(account.days, {1})
        self.assertEqual(account.ledger, ["day-1"])

    def test_dev_02_ambiguous_rule(self):
        self.assertEqual(decision(True, True, None), "needs_product")
        self.assertEqual(decision(True, False, None), "ready")

    def test_dev_03_rule_change(self):
        before, after = Example(), Example()
        self.assertTrue(before.makeup(1, 99, 101, 100, "v1"))
        self.assertFalse(after.makeup(1, 99, 101, 100, "v2"))
        self.assertEqual(after, Example())

    def test_dev_04_debit_failure_then_retry(self):
        account = Example()
        self.assertFalse(account.makeup(1, 90, 95, 100, "v2", debit_ok=False))
        self.assertEqual(account, Example())
        self.assertTrue(account.makeup(1, 90, 98, 100, "v2"))
        self.assertEqual(account, Example({1}, ["day-1"], 0))

    def test_dev_05_entitlement_replay(self):
        account = Example()
        for _ in range(2):
            account.award("approved-reissue")
        self.assertEqual(account.ledger, ["approved-reissue"])


if __name__ == "__main__":
    unittest.main()
