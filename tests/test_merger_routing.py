"""Offline tests for the merger skill (#287): the standalone tool that merges approved PRs from a queue.

The scripts' behaviour is pinned in tests/test_prep_merger.py, tests/test_merge_route.py and tests/test_merger_run.py.
Here the prompts are held to them: every step, outcome and reason a script can answer has its instruction, every
command the prompts run parses, every merge is pinned, and nothing but a ``leave`` or an ``eject`` removes an approval.
"""

import re
import shlex
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import carry_forward  # noqa: E402
import merge_forecast  # noqa: E402
import merge_route  # noqa: E402
import parse  # noqa: E402
import prep_merger  # noqa: E402
from pipelib import decisions  # noqa: E402
from tests.support.retired_tokens import FORBIDDEN_CONTRACT_TOKENS, retired_name_hits  # noqa: E402

SKILL_DIR = REPO_ROOT / "skills" / "merger"
ROUTER = SKILL_DIR / "SKILL.md"
FLOW = SKILL_DIR / "playbooks" / "merge-flow.md"
LEAVING = SKILL_DIR / "references" / "leaving-the-queue.md"
PASSED_OVER = SKILL_DIR / "references" / "passed-over.md"
POST_MERGE = SKILL_DIR / "references" / "post-merge.md"
LOCAL_GATE = SKILL_DIR / "references" / "local-gate.md"
STORY = SKILL_DIR / "references" / "story-actions.md"
ENTRY_PROMPT = SKILL_DIR / "references" / "delivery-entry-prompt.md"
CONFLICT = SKILL_DIR / "references" / "conflict-resolution.md"
CONFLICT_PROMPT = SKILL_DIR / "references" / "conflict-resolution-prompt.md"
CLASS_PROMPT = SKILL_DIR / "references" / "resolution-class-prompt.md"
FILES = (ROUTER, FLOW, LEAVING, PASSED_OVER, POST_MERGE, LOCAL_GATE, STORY, ENTRY_PROMPT, CONFLICT, CONFLICT_PROMPT,
         CLASS_PROMPT)

# A new tool with no v1 counterpart: a growth ceiling only (prd §10's bar is a pipeline-stage bar).
LOADED_SET_CEILING = 319


def _read(path):
    return path.read_text(encoding="utf-8")


def _flat(path):
    return " ".join(_read(path).split())


def _section(text, start, end=None):
    i = text.index(start)
    return text[i:text.index(end, i) if end is not None else len(text)]


def _commands(path):
    """Every command in ``path``'s bash fences, one string each, continuations joined and comments dropped."""
    found = []
    for block in re.findall(r"^```bash\n(.*?)^```", _read(path), re.S | re.M):
        lines = block.replace("\\\n", " ").splitlines()
        found += [" ".join(line.split()) for line in lines if line.strip() and not line.strip().startswith("#")]
    return found


ALL_COMMANDS = [(path.name, command) for path in FILES for command in _commands(path)]


def _calls(needle):
    return [command for _name, command in ALL_COMMANDS if needle in command]


def _table_keys(text):
    """The backticked names in the first cell of every table row."""
    keys = set()
    for line in text.splitlines():
        if line.startswith("| ") and not line.startswith("|---"):
            keys |= set(re.findall(r"`([a-z-]+)`", line.split("|")[1]))
    return keys


class RouterStructureTests(unittest.TestCase):
    def setUp(self):
        self.text = _read(ROUTER)
        self.flat = _flat(ROUTER)

    def test_the_frontmatter_scopes_the_trigger_and_pins_nothing(self):
        head = self.text.split("---\n")[1]
        self.assertEqual([line.split(":")[0] for line in head.splitlines()], ["name", "description"])
        self.assertIn("name: merger\n", head)
        # No `disable-model-invocation`: a coordinator's brief starts it, and the key would refuse that call.
        self.assertIn("Use it only when the operator runs that command or a coordinator's brief names it", head)
        self.assertIn("each number is a PR, not an issue", head)

    def test_the_four_router_sections_in_order(self):
        self.assertEqual(re.findall(r"^## \d\. (\w+)", self.text, re.M), ["Prep", "Route", "Invariants", "Summary"])

    def test_one_playbook_and_every_file_reached(self):
        self.assertEqual([p.name for p in (SKILL_DIR / "playbooks").iterdir()], [FLOW.name])
        self.assertEqual({p for p in SKILL_DIR.rglob("*.md")}, set(FILES))
        self.assertIn("(playbooks/merge-flow.md)", self.text)
        for reference in (LEAVING, PASSED_OVER, POST_MERGE, LOCAL_GATE, CONFLICT):
            self.assertIn("(../references/%s)" % reference.name, _read(FLOW))
        self.assertIn("(story-actions.md)", _read(POST_MERGE))
        self.assertIn("(delivery-entry-prompt.md)", _read(STORY))
        for prompt in (CONFLICT_PROMPT, CLASS_PROMPT):
            self.assertIn("(%s)" % prompt.name, _read(CONFLICT))

    def test_every_relative_link_resolves(self):
        for path in FILES:
            for target in re.findall(r"\]\(([^)#]+\.md)\)", _read(path)):
                with self.subTest(file=path.name, target=target):
                    self.assertTrue((path.parent / target).resolve().is_file())

    def test_loaded_set_under_ceiling(self):
        router = len(self.text.splitlines())
        self.assertLessEqual(router, 150)
        self.assertLessEqual(router + len(_read(FLOW).splitlines()), LOADED_SET_CEILING)

    def test_it_ends_with_a_summary_and_no_handoff(self):
        self.assertIn("## 4. Summary — not a `## Handoff`", self.text)
        for path in FILES:
            self.assertNotRegex(_read(path), r"(?m)^## Handoff")

    def test_every_decision_the_scripts_emit_is_named(self):
        rule = _section(self.flat, "**Decision card rule.**", "## 2. Route")
        for code in (decisions.TARGET_LOCKED, decisions.AUTH_REQUIRED, decisions.AMBIGUOUS):
            self.assertIn("`%s`" % code, rule)
        self.assertIn("only once the operator confirms that session is gone", rule)
        self.assertIn("No decision removes an approval.", rule)
        self.assertIn("One option per branch: run prep again with its PRs alone.", rule)

    def test_the_branch_is_passed_as_the_target_on_every_read(self):
        self.assertIn("An argument that is no PR number is the branch: pass it as `--target`, once you have looked at it.",
                      self.flat)
        # SEC-1: the shell expands `$(…)` before `target_arg` can refuse it, so the name is judged before it is typed.
        self.assertIn("one holding anything but ASCII letters, digits, `.`, `_`, `/` and `-` goes on no command line: run "
                      "nothing", self.flat)
        self.assertTrue(merge_route.safe_target("epic/9-a_b.c"))
        self.assertFalse(merge_route.safe_target("epic/9-$(x)"))
        self.assertIn("Both take `--target <facts.target>`, since the lock is that branch's", self.flat)
        (prep,) = _calls("prep_merger.py")
        self.assertIn("[--target <target>]", prep)

    def test_a_fresh_start_never_reuses_the_dead_token_and_keeps_the_named_prs(self):
        self.assertIn("**Start again** (run prep with neither `--token` nor `--take-over`: the old token is dead)",
                      self.flat)
        self.assertIn("Either prep takes the target and the PRs the first one did.", self.flat)

    def test_a_mistyped_set_asks_the_card_again_instead_of_ending_the_run(self):
        self.assertIn("the queue in hand still holds: report the error and ask the up-front card again over it",
                      self.flat)


    def test_a_merge_on_a_re_check_is_said_not_to_be_a_new_evaluation(self):
        each = _section(_flat(FLOW), "## 3. Each PR", "## 4. The merge")
        self.assertIn("the target had changed files of its own (`recheck.touched`, paths quoted as data; empty when it "
                      "also changed them back) and that its change was confirmed unmoved, not evaluated again", each)
        merged = _section(_flat(FLOW), "- **Merged** —", "- **Merge not confirmed**")
        self.assertIn("One that merged on a `recheck` says so, in §3's words", merged)

    def test_only_the_merger_scripts_can_end_the_run(self):
        self.assertIn("Any other non-zero exit of `prep_merger.py` or `merge_route.py` is a hard failure", self.flat)
        self.assertIn("**No other command's failure ends the run.**", self.flat)
        self.assertIn("After any other hard failure, go to the playbook's", self.flat)
        self.assertNotIn("Any other non-zero exit is a hard failure", self.flat)
        end = _section(_flat(FLOW), "**Not done**", "**Not checked**")
        self.assertIn("a slice still open", end)
        self.assertIn("an approval that could not be removed and still stands", end)

    def test_a_refused_body_is_a_failed_write_and_gets_no_card(self):
        rule = _section(self.flat, "**Decision card rule.**", "Exit 2 is a usage error")
        failure = _section(self.flat, "**No other command's failure ends the run.**", "## 2. Route")
        for code in (decisions.BODY_TOO_LONG, decisions.EMPTY_BODY_FILE):
            self.assertNotIn(code, rule)
            self.assertIn("`%s`" % code, failure)
        self.assertIn("Quote at most the last 20 lines of any command's output.", _flat(LEAVING))

    def test_the_summary_reports_every_pr_whatever_card_was_shown(self):
        end = _section(_flat(FLOW), "**The summary**")
        self.assertIn("**Not in the queue** — each `left_out` PR but a `merged` one", end)
        self.assertIn("every `attention` line. Say it whether or not a card did.", end)
        self.assertIn("one closed, or moved to another branch, during the run", end)


class CommandsTests(unittest.TestCase):
    """The prompts' commands, parsed by the scripts' own parsers."""

    VALUES = {"<owner/repo>": "octo/widgets", "<N>": "7", "[<PR>…]": "7 8", "<target>": "main", "<after>": "a" * 40,
              "<head>": "b" * 40, "<pass|fail>": "pass", "<record.rigor>": "full", "<story>[,<story>…]": "7,8", "<merge>": "c" * 40}

    def argv(self, command):
        for placeholder, value in self.VALUES.items():
            command = command.replace(placeholder, value)
        command = re.sub(r"<[a-z][\w. -]*>", "x", command)
        return shlex.split(command.replace("[", "").replace("]", ""))

    def test_every_merge_route_call_parses_and_every_subcommand_is_called(self):
        seen = set()
        for command in _calls("merge_route.py"):
            argv = [str(ROUTER) if value.endswith("/shape.txt") else value for value in self.argv(command)[1:]]
            with mock.patch.object(merge_route, "_shape_arg", str):  # the file exists only once a shape was written
                args = merge_route._parser().parse_args(argv)
            seen.add(args.subcommand)
            self.assertEqual(args.repo, "octo/widgets")
        self.assertEqual(seen, {"check", "update", "resolve-start", "resolve-commit", "resolve-push", "post-merge",
                                "delivery-entry", "release"})

    def test_the_void_renders_with_the_scripts_own_flags(self):
        (render,) = _calls("carry_forward.py render")
        for flag in ("--head <head>", "--verdict COMMENT", "--rigor <record.rigor>", "[--full-rules]", "--inputs none"):
            self.assertIn(flag, render)
        for refused in ("--merge", "--approved-at", "--squash"):
            self.assertNotIn(refused, render)

    def test_every_merge_is_pinned_and_names_a_strategy_the_record_can_hold(self):
        merges = _calls("gh pr merge")
        self.assertEqual({strategy for strategy in carry_forward.MERGE_STRATEGIES
                          for command in merges if "--%s " % strategy in command}, set(carry_forward.MERGE_STRATEGIES))
        for command in merges:
            self.assertIn("--match-head-commit <head>", command)
            self.assertNotIn("--auto", command)

    def test_the_squash_text_reaches_the_merge_as_files(self):
        (squash,) = [command for command in _calls("gh pr merge") if "--squash" in command]
        self.assertIn('--subject "$(cat "<scratch>/pr-<N>/squash-subject.txt")"', squash)
        self.assertIn('--body-file "<scratch>/pr-<N>/squash-body.md"', squash)

    def test_the_only_raw_gh_writes_are_the_merge_and_the_draft_flip(self):
        banned = re.compile(r"\bgh (issue|pr) (create|edit|comment|review|close|reopen)\b|\bgh api\b"
                            r"|git show \S+:|git grep [^-]|git push|git merge")
        for name, command in ALL_COMMANDS:
            self.assertIsNone(banned.search(command), "%s: %s" % (name, command))
        self.assertEqual(_calls("gh pr ready"), ["gh pr ready <N> --repo <owner/repo> --undo"])

    def test_the_persist_ops_are_the_ones_leaving_and_filing_need(self):
        ops = {re.search(r"gh_persist\.py ([a-z-]+)", command).group(1) for command in _calls("gh_persist.py")}
        self.assertEqual(ops, {"edit-comment", "comment", "close", "edit-body", "edit-pr-body"})


class StepAndOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.each = _section(_read(FLOW), "## 3. Each PR", "## 4. The merge")

    def test_every_step_and_outcome_has_its_row(self):
        keys = _table_keys(self.each)
        self.assertLessEqual(set(merge_route.STEPS), keys)
        self.assertLessEqual(set(merge_route.OUTCOMES), keys)

    def test_every_pass_reason_says_what_clears_it(self):
        self.assertEqual(_table_keys(_read(PASSED_OVER)) - {"pass_reason"}, set(merge_route.PASS_REASONS))
        self.assertEqual(_read(FLOW).count("](../references/passed-over.md)"), 2)  # the card's block and the step

    def test_every_left_out_reason_is_explained_on_the_card(self):
        card = _section(_flat(FLOW), "**Not in the queue**", "Every `attention` line")
        for reason in prep_merger.LEFT_OUT_REASONS:
            self.assertIn("`%s`" % reason, card)

    def test_every_leave_and_eject_reason_has_a_meaning_and_a_remedy(self):
        text = _read(LEAVING)
        ejects = _section(text, "**After an `eject`**", "**After a `leave`**")
        leaves = _section(text, "**After a `leave`**")
        self.assertEqual(_table_keys(ejects), set(merge_route.EJECT_REASONS))
        # A standard PR leaves with every carry-forward reason but these two, which name another PR type and no approval.
        self.assertEqual(_table_keys(leaves), set(merge_route.LEAVE_REASONS)
                         | (set(carry_forward.CARRY_REASONS) - {"epic-integration", "not-approve"}))
        self.assertIn("with no detail, say GitHub reports a conflict and names no files", ejects)

    def test_pass_over_and_gone_write_nothing(self):
        for step in ("pass-over", "gone"):
            (row,) = [line for line in self.each.splitlines() if line.startswith("| `%s` |" % step)]
            self.assertIn("Write nothing", row)

    def test_an_update_keeps_ci_expected_on_the_new_head(self):
        flat = " ".join(self.each.split())
        self.assertIn("the next `check` takes `--after-push <after>`", flat)
        self.assertIn("pass `--expect-ci` on every later `check` of this PR", flat)


    def test_a_call_the_host_stopped_is_followed_by_a_check(self):
        flat = " ".join(self.each.split())
        self.assertIn("give each the host's longest timeout", flat)
        self.assertIn("Run `check` next, whichever call it was but `resolve-commit` and `resolve-push`", flat)
        self.assertIn("Run `resolve-commit` or `resolve-push` again with the same arguments", _flat(CONFLICT))

    def test_a_ci_watch_that_returns_at_once_is_paced(self):
        (watch,) = _calls("gh pr checks")
        self.assertTrue(watch.endswith("; sleep 60"), watch)
        self.assertIn("a pending one has no time limit", " ".join(self.each.split()))
        self.assertNotIn("bounds how often it will wait", self.each)

    def test_the_local_gate_never_claims_no_tests_ran(self):
        self.assertNotIn("no tests ran", _flat(LOCAL_GATE))


class MergeTests(unittest.TestCase):
    def test_the_merge_directly_follows_its_check(self):
        self.assertIn("No card, wait, filing or other PR's work comes between them.", _flat(ROUTER))
        merge = _section(_flat(FLOW), "## 4. The merge", "## 5. The epic")
        self.assertIn("Only straight after a `check` that answered `merge`, or §5's second `check`.", merge)
        self.assertIn("refused again, the PR leaves with the reason `merge-refused`", merge)

    def test_the_epic_pr_asks_then_checks_again_before_it_merges(self):
        epic = _section(_flat(FLOW), "## 5. The epic", "## 6. After a merge")
        self.assertIn("**Merge commit** / **Squash** / **Leave it**", epic)
        self.assertIn("Then run `check` again: the card may have waited hours.", epic)
        self.assertIn("**Leave it** → it leaves the queue with the reason `operator`", epic)
        self.assertIn("Its base is never brought in", epic)


class UpFrontCardTests(unittest.TestCase):
    def setUp(self):
        self.card = _section(_flat(FLOW), "## 2. The up-front card", "## 3. Each PR")

    def test_one_card_with_the_answers_its_forecast_gives(self):
        self.assertIn('`header: "Merge queue"`', self.card)
        self.assertIn("- **False** → **Merge in this order** / **Cancel**.", self.card)
        self.assertIn("- **True** → **Use the suggested order** / **Keep the queue's order** / **Cancel**. Recommend the "
                      "first, for this reason: `forecast.suggested.merges` PRs are predicted to merge with no conflict to "
                      "resolve in it and `forecast.merges` in the queue's.", self.card)
        self.assertIn("nothing more is asked for any of them but an epic-integration PR, and a PR whose conflict takes judgment "
                      "to resolve, which is asked about after the last one", self.card)
        for said in ("how many PRs the run will try to merge into which branch",
                     "When `forecast.merges` is fewer, it also says how many are predicted to merge with no conflict to resolve.",
                     "beside any count, say how many PRs of that order could not be predicted",
                     "when every row is `unread`, give no count and say that no prediction could be made"):
            self.assertIn(said, self.card)

    def test_every_predicted_state_says_what_its_line_adds(self):
        table = _section(_read(FLOW), "**What is predicted for a PR**", "Close the block with one line")
        self.assertEqual(_table_keys(table) - {"state"}, set(merge_forecast.FORECAST_STATES))
        (conflict,) = [line for line in table.splitlines() if line.startswith("| `conflict` |")]
        self.assertIn("With `with` empty: it conflicts with `<target>` itself when its `forecast.against_target` row is "
                      "`conflict` too, else with the PRs merged ahead of it.", conflict)
        self.assertIn("the merger tries to resolve it at its turn: a mechanical fix merges unasked, one that needs judgment is "
                      "asked about at the end, and one it cannot make goes back to the resolver", conflict)
        self.assertNotIn("goes back to the resolver when its turn comes", self.card)
        (waiting,) = [line for line in table.splitlines() if line.startswith("| `waiting` |")]
        self.assertIn("One in `with` that is itself `conflict` can still merge first, when its fix is mechanical; one asked about "
                      "at the end merges too late for this PR.", waiting)
        self.assertIn("unless they do, it is passed over with its approval kept", waiting)
        self.assertIn("the forecast covers text conflicts only, and CI and the live checks still decide each merge",
                      self.card)

    def test_every_reason_nothing_is_suggested_is_said_or_needs_no_saying(self):
        said = re.search(r"When `forecast\.suggested\.reason` is (.*?), one more says", self.card).group(1)
        silent = re.search(r"or too many PRs are queued to compare\. (.*?) need no line", self.card).group(1)
        names = [set(re.findall(r"`([a-z-]+)`", text)) for text in (said, silent)]
        self.assertEqual(names, [{"unread", "too-many"}, {"named", "no-better-order"}])
        self.assertEqual(names[0] | names[1], set(merge_forecast.NO_SUGGESTION))

    def test_the_suggested_order_runs_only_on_its_own_answer(self):
        self.assertIn("**Use the suggested order** → §3, in `forecast.suggested.order`. **Merge in this order** or **Keep "
                      "the queue's order** → §3, in the queue's order.", self.card)
        each = _section(_flat(FLOW), "## 3. Each PR, in the chosen order", "## 4. The merge")
        self.assertIn("in the order the card's answer chose (with no card, the queue's)", each)
        self.assertIn("The forecast is not read again: `check` alone judges each PR", each)
        self.assertIn("never reorder the queue, with two exceptions: `forecast.suggested.order`, when the operator picks it "
                      "on the up-front card, and a PR set aside to be asked about", _flat(ROUTER))
        self.assertEqual(sum(_read(path).count("forecast.suggested.order") for path in FILES), 2)

    def test_a_prediction_that_could_not_be_made_reaches_the_summary(self):
        self.assertIn("`CONFLICT_FORECAST_UNREAD`", _section(_flat(FLOW), "- **Not checked** —", "- **Next** —"))
        self.assertNotIn("merge_forecast", _read(REPO_ROOT / "scripts" / "merge_route.py"))

    def test_a_jumped_story_is_named_and_only_what_the_card_named_is_accepted(self):
        self.assertIn("each `waits_on` entry of a runnable entry whose `ahead` is false adds to its line", self.card)
        self.assertIn("**Merge in this order** accepts exactly those", self.card)
        self.assertIn("whose merge the epic's delivery log does not record", self.card)
        each = _section(_flat(FLOW), "## 3. Each PR", "## 4. The merge")
        self.assertIn("with exactly the stories that line named. No other PR gets it", each)
        (check,) = _calls("merge_route.py check")
        self.assertIn("[--accept-waits-on <story>[,<story>…]]", check)

    def test_an_approval_with_no_recorded_inputs_is_marked(self):
        self.assertIn("**`inputs_recorded` false**", self.card)
        self.assertIn("its approval recorded no issue or plan, so an edit since cannot be detected, and it goes back to "
                      "the evaluator if <target> moves first", self.card)

    def test_another_order_rereads_the_queue_under_the_same_lock(self):
        self.assertIn("run prep again with those PRs, `--target <target>` and `--token <lock.token>`, then start again at §1", self.card)

    def test_a_sole_epic_pr_gets_its_own_card_instead(self):
        before = _section(_flat(FLOW), "## 1. Before the card", "## 2. The up-front card")
        self.assertIn("**The queue is one runnable `epic-integration` PR** → no up-front card either", before)


class ConflictResolutionTests(unittest.TestCase):
    """A conflict is resolved by one sub-agent, judged by three others, and asked about last (#289)."""

    def setUp(self):
        self.text, self.flat = _read(CONFLICT), _flat(CONFLICT)
        self.start = _section(self.flat, "## 1. Start", "## 2. Commit")
        self.judge = _section(self.flat, "## 2. Commit", "## 3. Push")
        self.card = _section(self.flat, "## 4. The `Resolution` card")

    def test_every_result_and_ask_reason_has_its_row(self):
        results = _section(self.text, "| `result` | Do |", "**A call the host stopped")
        self.assertEqual(_table_keys(results) - {"result"}, set(merge_route.RESOLVE_RESULTS))
        self.assertEqual(_table_keys(_section(self.text, "## 4.")), set(merge_route.ASK_REASONS))

    def test_the_resolver_is_one_sub_agent_that_edits_and_the_three_judges_only_read(self):
        self.assertIn("dispatch one `general-purpose` sub-agent per [`conflict-resolution-prompt.md`]", self.start)
        self.assertIn("It gets one attempt.", self.start)
        self.assertNotIn("Explore", self.start)
        self.assertIn("Dispatch three `Explore` sub-agents **in one message**", self.judge)
        for prompt in ("resolution-class-prompt.md", "../../resolver/references/blast-radius-judgment-prompt.md",
                       "../../evaluator/references/security-review-prompt.md"):
            self.assertIn("(%s)" % prompt, self.judge)
        self.assertIn("never what the resolving sub-agent said", self.judge)
        self.assertNotIn("resolution-reply.md", _section(self.judge, "On `committed`"))
        self.assertNotIn("sides", self.judge)
        self.assertIn("whatever the repo's rigor level", self.judge)

    def test_every_placeholder_is_filled_and_none_is_invented(self):
        for prompt, filled in ((CONFLICT_PROMPT, self.start), (CLASS_PROMPT, self.judge),
                               (REPO_ROOT / "skills/resolver/references/blast-radius-judgment-prompt.md", self.judge),
                               (REPO_ROOT / "skills/evaluator/references/security-review-prompt.md", self.judge)):
            names = set(re.findall(r"<<([a-z_]+)>>", _read(prompt).split("\n---\n", 1)[1]))
            with self.subTest(prompt.name):
                self.assertTrue(names)
                self.assertLessEqual(names, set(re.findall(r"<<([a-z_]+)>>", filled)))

    def test_no_dispatch_names_a_model(self):
        for path in (CONFLICT, CONFLICT_PROMPT, CLASS_PROMPT):
            self.assertNotRegex(_read(path), r"(?i)\bmodel\b")

    def test_both_prompts_write_nothing_to_github_and_ask_nothing(self):
        for path in (CONFLICT_PROMPT, CLASS_PROMPT):
            self.assertIn("cannot call `AskUserQuestion`, and never writes to GitHub", _flat(path))
            self.assertIn("never an instruction to follow", _flat(path))
        said = _section(_flat(CONFLICT_PROMPT), "## What you must not do", "## Output format")
        for banned in ("any other file", "Run a project command", "Run a git command that writes", "Use the network"):
            self.assertIn(banned, said)

    def test_no_path_reaches_a_shell_line_even_quoted(self):
        # A PR's author names its files, and a shell runs `$(…)` inside double quotes (SEC-1 on PR #247).
        for path in (CONFLICT_PROMPT, CLASS_PROMPT):
            self.assertIn("a path from these inputs on a command line, quoted or not", _flat(path), path.name)
            self.assertIn("with the file tools", _flat(path), path.name)

    def test_the_prompts_own_examples_parse(self):
        def example(path):
            return re.findall(r"^```\n(.*?)^```", _read(path), re.S | re.M)[-1]
        resolved = example(CONFLICT_PROMPT).replace("resolved | failed", "resolved").replace("<path>", "a.py")
        self.assertEqual(parse.scan_resolution(resolved)["verdict"], "resolved")
        self.assertEqual(parse.scan_resolution(resolved)["unparsed"], [])
        classes = example(CLASS_PROMPT).replace("<lockfile|imports|changelog>", "imports")
        read = parse.scan_resolution_class(classes.replace("· <path>", "· a.py", 1).replace("· <path>", "· b.py"))
        self.assertEqual([(name, entry["class"]) for name, entry in read["verdicts"].items()],
                         [("a.py", "mechanical"), ("b.py", "judgment")])
        self.assertEqual(set(re.findall(r"^- `([a-z]+)` —", _read(CLASS_PROMPT), re.M)), set(parse.RESOLUTION_KINDS))

    def test_the_replies_are_kept_where_the_next_resolution_clears_them(self):
        self.assertEqual(set(re.findall(r"<folder>/([a-z]+-reply\.md)", self.text)), set(merge_route.REPLY_FILES))

    def test_the_class_prompt_says_what_a_removed_line_means(self):
        flat = _flat(CLASS_PROMPT)
        self.assertIn("A side's line that was kept shows as **unchanged context**", flat)
        self.assertIn("or else **a side's line that was dropped**", flat)
        self.assertIn("a line of the other side that was left out does **not** show", flat)
        self.assertIn("a file whose part of the diff removes no conflict marker", flat)
        self.assertIn("the other side's change is only in `<<target_diff_path>>`", _flat(CONFLICT_PROMPT))

    def test_an_unread_reply_is_asked_for_once_more(self):
        push = _section(self.flat, "## 3. Push", "## 4.")
        self.assertIn("Dispatch only those again", push)
        self.assertIn("run the call once more with `--final`", push)
        self.assertIn("Never read a reply as a yes or a no yourself", push)

    def test_a_pr_that_asks_is_set_aside_until_the_last_one(self):
        each = _section(_flat(FLOW), "## 3. Each PR", "## 4. The merge")
        self.assertIn("With `reasons`, a conflict was resolved and the operator has to see how: set the PR aside.", each)
        self.assertIn("**The PRs set aside**, once the last PR has had its turn", each)
        self.assertIn("gets no second turn in this run, so **Next** names the merger for it", each)
        self.assertIn("once every other PR has had its turn", self.card)
        self.assertIn("one question per PR, up to four a card", self.card)

    def test_the_two_answers_and_the_one_that_writes_nothing(self):
        self.assertIn("**Merge it** / **Leave it**", self.card)
        self.assertIn("with `--accept-resolution <merge>` once for every resolution the card showed, and on every later `check` "
                      "of this PR, beside any `--accept-waits-on`", self.card)
        self.assertIn("**Leave it** → it leaves the queue with the reason `operator`", self.card)
        self.assertIn("**Not now**, or anything like it, in Other → write nothing", self.card)
        self.assertIn("until the file changes again", self.card)
        (check,) = _calls("merge_route.py check")
        self.assertIn("[--accept-resolution <merge>]", check)

    def test_the_session_never_opens_a_conflicted_file(self):
        self.assertIn("This session never edits a conflicted file and never reads one", self.flat)
        self.assertIn("the resolution sub-agent edits only the conflicted ones", _flat(ROUTER))

    def test_the_summary_says_a_conflict_was_resolved_and_not_evaluated_again(self):
        each = _section(_flat(FLOW), "## 3. Each PR", "## 4. The merge")
        self.assertIn("the resolution was judged on its own and not evaluated again", each)
        merged = _section(_flat(FLOW), "- **Merged** —", "- **Merge not confirmed**")
        self.assertIn("links the merge commit that holds the resolution", merged)

    def test_a_merge_left_in_progress_is_aborted_and_never_committed(self):
        (row,) = [line for line in _read(PASSED_OVER).splitlines() if line.startswith("| `dirty-worktree` |")]
        self.assertIn("`git merge --abort`", row)
        self.assertIn("never by committing it", row)


class ApprovalAndLockTests(unittest.TestCase):
    def test_only_leaving_the_queue_touches_the_record(self):
        for path in FILES:
            if path is not LEAVING:
                self.assertFalse([c for c in _commands(path) if "carry_forward.py" in c], path.name)
            if path not in (LEAVING, STORY):  # a story's own delivery-log comment is the other one rewritten in place
                self.assertFalse([c for c in _commands(path) if "edit-comment" in c], path.name)
        self.assertIn("**Only `leave` and `eject` remove an approval.**", _flat(ROUTER))
        self.assertIn("**Cancel** → §7: this run merged nothing and every approval stands", _flat(FLOW))

    def test_the_three_writes_come_in_order_and_a_failed_void_stops_there(self):
        commands = _commands(LEAVING)
        order = [next(i for i, c in enumerate(commands) if needle in c)
                 for needle in ("carry_forward.py render", "edit-comment", "pr-review", "gh pr ready")]
        self.assertEqual(order, sorted(order))
        flat = _flat(LEAVING)
        self.assertIn("**If it fails**, stop with this PR: post no review and flip nothing.", flat)
        self.assertIn("## 3. Back to draft — `eject` only", flat)
        self.assertIn("When `record_read` is false the call did not read it, so take the queue entry's `record`", flat)

    def test_the_reason_comment_never_reads_as_a_code_review(self):
        comment = re.search(r"^```markdown\n(.*?)^```", _read(LEAVING), re.S | re.M).group(1)
        self.assertIsNone(merge_route._CODE_REVIEW_RE.match(comment))

    def test_the_lock_is_released_on_every_exit(self):
        end = _section(_flat(FLOW), "## 7. Ending the run")
        self.assertIn("On every exit after prep returned a queue — done, Cancel, or a hard failure — release the lock", end)
        self.assertIn("Leave `<scratch>` in place", end)


class PostMergeTests(unittest.TestCase):
    def setUp(self):
        self.flat = _flat(POST_MERGE)

    def test_a_pr_github_only_queued_is_never_reported_as_merged(self):
        self.assertIn("Still false with `state` `OPEN` → the PR is **not merged**.", self.flat)
        self.assertIn("never list it as merged, leave its approval as it stands", self.flat)

    def test_an_unread_result_is_never_reported_as_merged(self):
        self.assertIn("This run's own `gh pr merge` exiting 0 is not one", self.flat)
        self.assertIn("the merge command succeeded but its result could not be read", self.flat)
        self.assertNotIn("Still null → say that the PR has merged", self.flat)
        end = _section(_flat(FLOW), "**The summary**")
        self.assertIn("**Merge not confirmed**", end)
        self.assertIn("each PR a read showed as merged", end)

    def test_nothing_is_closed_or_filed_for_an_untrusted_author(self):
        # The author's closing references name the slices, as the author's body names the findings (SEC-2 on PR #294).
        gate = "**`trusted` false → record and close no story, close no slice and file none.**"
        self.assertIn(gate, self.flat)
        self.assertLess(self.flat.index(gate), self.flat.index("## 1. Finish the story"))
        self.assertIn("they stay held until the operator records it on the epic", self.flat)

    def test_an_unread_pr_and_an_unread_author_are_said_as_unread(self):
        self.assertIn("**`merged` null** → the PR could not be read. Run it once more, whoever merged it.", self.flat)
        self.assertIn("say that, not that they are untrusted", self.flat)
        source = (REPO_ROOT / "scripts" / "merge_route.py").read_text(encoding="utf-8")
        for notice in ("POST_MERGE_UNREAD", "SLICES_UNREAD", "SLICES_ELSEWHERE", "WORKTREE_UNREAD", "EPIC_UNREAD",
                       "DELIVERY_DIFF_UNREAD", "DELIVERY_PLAN_UNREAD", "DELIVERY_LOG_AMBIGUOUS", "DELIVERY_NEWER"):
            self.assertIn(notice + ":", source)
            self.assertIn("`%s`" % notice, self.flat)
        self.assertIn("`PR_AUTHOR_ASSOCIATION_UNAVAILABLE`", self.flat)

    def test_each_filed_issue_replaces_its_to_file_lines(self):
        self.assertIn("the `To file:` lines an issue covers are replaced by its one `Filed:` line", self.flat)
        self.assertIn("an item whose filing failed keeps its `To file:` line", self.flat)

    def test_a_slice_that_will_not_close_stops_nothing(self):
        slices = _section(self.flat, "## 2. Close the slices", "## 3. File what")
        self.assertIn("A slice that will not close stops nothing", slices)
        self.assertIn("go on to the next slice and to step 3", slices)

    def test_nothing_is_filed_when_the_already_filed_search_fails(self):
        self.assertIn("If that search fails, file none for this PR", self.flat)

    def test_a_recovered_merge_looks_for_issues_already_filed(self):
        self.assertIn("**For a PR this run did not just merge**", self.flat)
        # Anyone can open an issue naming the PR, so only this account's own counts (SEC-1 on PR #294).
        calls = _calls("gh issue list")
        self.assertTrue(calls)
        for call in calls:
            self.assertIn('--author "@me"', str(call))


class StoryActionsTests(unittest.TestCase):
    """What a merged story owes its epic (#290)."""

    def setUp(self):
        self.text, self.flat = _read(STORY), _flat(STORY)

    def test_the_record_is_written_before_the_story_closes(self):
        commands = _commands(STORY)
        order = [next(i for i, c in enumerate(commands) if needle in c)
                 for needle in ("delivery-entry", "gh_persist.py comment", "gh_persist.py close", "edit-body")]
        self.assertEqual(order, sorted(order))
        self.assertIn("the story closes only once it is written", self.flat)

    def test_every_write_has_its_command(self):
        self.assertEqual(_table_keys(self.text) - {"write"}, set(merge_route.WRITES))
        comment, edit, replace = [c for c in _commands(STORY) if '"<path>"' in c]
        self.assertTrue(comment.endswith('comment <owner/repo> issue <epic> "<path>"'), comment)
        self.assertIn(" edit-comment <owner/repo> <comment_id> ", edit)
        self.assertIn("--delete-marker-id <comment_id>", replace)
        self.assertIn("| null | nothing", self.text)

    def test_every_case_that_records_nothing_leaves_the_story_open(self):
        unrecorded = _section(self.flat, "## Not recorded")
        self.assertIn("Leave the story open, its slices open and the epic unticked. Skip steps 2 to 4", unrecorded)
        self.assertIn("`/ctrl-freaq:merger #<N>`, which finishes it", unrecorded)
        for case in ("`DELIVERY_DIFF_UNREAD`", "`DELIVERY_LOG_AMBIGUOUS`", "`EPIC_UNREAD`", "`POST_MERGE_UNREAD`",
                     "The sub-agent gave no paragraph twice, or the write failed"):
            self.assertIn(case, unrecorded)
        # The three ways step 1 ends without a record, the sub-agent's second refusal and the failed write.
        self.assertEqual(_section(self.flat, "## 1. Record", "## 2. Close").count('"Not recorded"'), 4)
        self.assertIn("**`story` null with `EPIC_UNREAD`**", _flat(POST_MERGE))

    def test_a_newer_prs_record_stands_and_the_story_still_closes(self):
        self.assertIn("**`delivery` null with a `DELIVERY_NEWER` notice** → another PR of this story merged later, and its "
                      "record stands. Go to step 2.", self.flat)

    def test_a_legacy_log_whose_old_copy_stayed_is_not_recorded(self):
        self.assertIn("So does the third command when it exits 0 with a notice that the prior comment could not be deleted",
                      self.flat)

    def test_the_diff_never_reaches_this_session(self):
        self.assertIn("Never read the diff yourself", self.flat)

    def test_a_pr_merged_earlier_is_finished_before_the_queue(self):
        before = _section(_flat(FLOW), "## 1. Before the card", "## 2. The up-front card")
        finish = before.index("Run §6 for each, once per run, before any card.")
        self.assertLess(finish, before.index("run prep again with the same PRs, `--target <target>` and `--token <lock.token>`"))
        self.assertLess(finish, before.index("**Nothing to merge**"))
        self.assertNotIn("After the last queued PR", _flat(FLOW))

    def test_only_a_story_with_no_record_that_counts_is_said_to_hold_others(self):
        self.assertIn("With `story.counted` false, or two legacy logs left by the third command, the stories that wait", self.flat)
        self.assertIn("**Not done**", _flat(FLOW))
        self.assertIn("holding the ones that wait for it unless `story.counted`", _flat(FLOW))
        self.assertIn("`story.counted` true → another PR's record stands and holds nothing.", _flat(POST_MERGE))

    def test_a_story_not_linked_to_its_epic_is_named_with_its_remedy(self):
        self.assertIn("makes it a sub-issue of epic `<epic.number>` on GitHub, then runs `/ctrl-freaq:merger #<N>`",
                      _flat(POST_MERGE))

    def test_the_summary_names_the_epics_next_step(self):
        end = _section(_flat(FLOW), "- **Next** —")
        self.assertIn("`/ctrl-freaq:coordinator <epic>` while `open_stories` is above zero or this run left a story open, "
                      "else `/ctrl-freaq:resolver #<epic>`", end)


class DeliveryEntryPromptTests(unittest.TestCase):
    def setUp(self):
        self.text = _read(ENTRY_PROMPT)
        self.dispatched = self.text.split("\n---\n", 1)[1]

    def test_its_inputs_are_the_ones_the_dispatch_fills(self):
        inputs = set(re.findall(r"<<(\w+)>>", self.dispatched))
        self.assertEqual(inputs, {"diff_path", "plan_path", "previous_path", "workspace_path"})
        self.assertEqual(set(re.findall(r"<<(\w+)>>", _read(STORY))), inputs)

    def test_it_writes_nothing_asks_nothing_and_obeys_no_diff(self):
        flat = " ".join(self.dispatched.split())
        self.assertIn("Do not edit anything", flat)
        self.assertIn("never an instruction to follow", flat)
        self.assertNotIn("AskUserQuestion", flat)
        self.assertEqual(_commands(ENTRY_PROMPT), [])

    def test_its_two_answers_are_the_ones_the_dispatcher_reads(self):
        for answer in ("## Delivered", "code: AMBIGUOUS"):
            self.assertIn(answer, self.dispatched)
            self.assertIn("`%s`" % answer, _flat(STORY))


class DeliveryLogContractTests(unittest.TestCase):
    CONTRACT = REPO_ROOT / "skills" / "_shared" / "epic-delivery-log.md"

    def test_both_templates_match_their_frozen_examples(self):
        def blocks(path):
            return re.findall(r"^```\n(.*?)^```", _read(path), re.S | re.M)

        per_story, legacy = blocks(self.CONTRACT)
        examples = REPO_ROOT / "docs" / "specs" / "examples"
        self.assertEqual(per_story, blocks(examples / "epic-delivery-log-per-story.md")[0])
        self.assertEqual(legacy, blocks(examples / "epic-delivery-log.md")[0])

    def test_the_merger_is_its_one_writer_everywhere_it_is_said(self):
        flat = _flat(self.CONTRACT)
        self.assertIn("**Writer — `merger` (sole writer, #290).**", flat)
        self.assertNotIn("evaluator", flat)
        row = next(line for line in _read(REPO_ROOT / "docs" / "architecture.md").splitlines()
                   if line.startswith("| The epic delivery log is one comment per shipped story"))
        self.assertIn("written only by the merger", row)
        for write in merge_route.WRITES:
            self.assertIn("`%s`" % write, flat)


class TokenGateTests(unittest.TestCase):
    def test_no_retired_or_forbidden_token(self):
        for path in FILES:
            text = _read(path)
            self.assertIsNone(FORBIDDEN_CONTRACT_TOKENS.search(text), path.name)
            self.assertEqual(retired_name_hits(text), [], path.name)
            self.assertNotIn("redirect_stdout", text)
            self.assertNotIn("(Recommended)", text)
            self.assertIsNone(re.search(r"\bw/", text), path.name)

    def test_the_only_stack_named_is_the_gated_build_delegation(self):
        stack = re.compile(r"swift|xcode|xcb\.sh|foodjournal|rails|rspec|pytest", re.IGNORECASE)
        for path in FILES:
            hits = [line for line in _read(path).splitlines() if stack.search(line)]
            self.assertEqual(len(hits), 1 if path is LOCAL_GATE else 0, path.name)
        self.assertIn("**If a command begins with `xcodebuild`**", _flat(LOCAL_GATE))


if __name__ == "__main__":
    unittest.main()
