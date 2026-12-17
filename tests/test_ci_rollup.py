"""scripts/ci_rollup.py (#283): the one CI check-rollup classifier the evaluator and the resolver share.

The evaluator's own `test_classify_ci_rollup_*` tests (tests/test_prep_evaluator.py) stay untouched and prove its
classification unchanged; these pin the shared module itself and that the evaluator binds it, not a copy.
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import ci_rollup  # noqa: E402
import prep_evaluator  # noqa: E402

CASES = {
    "green": [{"name": "a", "conclusion": "SUCCESS"}],
    "skipped and neutral": [{"name": "a", "conclusion": "SKIPPED"}, {"name": "b", "conclusion": "NEUTRAL"}],
    "red": [{"name": "a", "conclusion": "FAILURE"}, {"name": "b", "conclusion": "SUCCESS"},
            {"context": "ci/x", "state": "ERROR"}, {"conclusion": "TIMED_OUT"}],
    "in progress": [{"name": "a", "status": "IN_PROGRESS", "conclusion": None},
                    {"name": "b", "conclusion": "FAILURE"}],
    "queued": [{"name": "a", "status": "QUEUED"}],
    "status context pending": [{"name": "a", "state": "PENDING"}],
    "completed without a conclusion": [{"name": "a", "status": "COMPLETED", "conclusion": None}],
    "unrecognised terminal value": [{"name": "a", "conclusion": "SOMETHING_NEW"}],
}


class ClassifyTests(unittest.TestCase):
    def test_each_rollup_class(self):
        expected = {
            "green": ("green", []),
            "skipped and neutral": ("green", []),
            "red": ("red", ["a", "ci/x", "(unnamed check)"]),
            "in progress": ("pending", []),
            "queued": ("pending", []),
            "status context pending": ("pending", []),
            "completed without a conclusion": ("pending", []),
            "unrecognised terminal value": ("pending", []),
        }
        for name, rollup in CASES.items():
            with self.subTest(name):
                self.assertEqual(ci_rollup.classify(rollup), expected[name])

    def test_empty_is_none(self):
        self.assertEqual(ci_rollup.classify([]), ("none", []))
        self.assertEqual(ci_rollup.classify(None), ("none", []))

    def test_classify_entry_agrees_with_classify(self):
        to_class = {ci_rollup.ENTRY_RUNNING: "pending", ci_rollup.ENTRY_FAILING: "red",
                    ci_rollup.ENTRY_PASSING: "green"}
        for name, rollup in CASES.items():
            for entry in rollup:
                with self.subTest(name, entry=entry):
                    self.assertEqual(ci_rollup.classify([entry])[0], to_class[ci_rollup.classify_entry(entry)])

    def test_the_failure_and_success_sets(self):
        self.assertEqual(ci_rollup._CI_SUCCESS_EQUIVALENT, frozenset({"SUCCESS", "SKIPPED", "NEUTRAL"}))
        self.assertEqual(ci_rollup._CI_FAILURE_EQUIVALENT, frozenset(
            {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "STALE"}))


class OneClassifierTests(unittest.TestCase):
    """DoD 3: the evaluator binds the shared classifier and constants — the same objects, not copies."""

    def test_the_evaluator_binds_the_shared_classifier(self):
        self.assertIs(prep_evaluator._classify_ci_rollup, ci_rollup.classify)

    def test_the_evaluator_binds_the_shared_constants(self):
        for name in ("_CI_RUNNING_CHECK_STATUSES", "_CI_RUNNING_CONTEXT_STATE", "_CI_SUCCESS_EQUIVALENT",
                     "_CI_FAILURE_EQUIVALENT", "EXPECT_CI_TRIES", "EXPECT_CI_DELAY", "CI_NOT_REGISTERED"):
            with self.subTest(name):
                self.assertIs(getattr(prep_evaluator, name), getattr(ci_rollup, name))
        self.assertEqual((ci_rollup.EXPECT_CI_TRIES, ci_rollup.EXPECT_CI_DELAY), (10, 15))
        self.assertEqual(ci_rollup.CI_NOT_REGISTERED, "CI_NOT_REGISTERED")


if __name__ == "__main__":
    unittest.main()
