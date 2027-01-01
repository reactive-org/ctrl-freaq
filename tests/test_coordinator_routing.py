"""Offline tests for the coordinator skill (#83).

A standalone tool with a shared spine and two routable playbooks (epic / single): router
structure and frontmatter (`disable-model-invocation: true` — it must never auto-trigger on "work
on #N", the resolver's trigger), the router naming every `stage` and `refusal` token the prep
defines (the requirements-gatherer pattern — the table the model reads and the set the script
emits cannot drift apart), the fence-scoped write/ref-arithmetic/raw-git bans, and the language
that carries the design's load-bearing rules: starts only on the operator's word, never on an event
turn; open, close and the epic sync are routine steps announced in one line, while the workspace
scripts' own safety cards still render; everything that waits on the operator is a card or a one-click
button (the closed coordinator card set); GitHub is the authority; the stage brief points at the
relayed-cards contract and asks each stage for its human-readable summaries.
"""

import re
import sys
import unittest
from pathlib import Path

from tests.support.retired_tokens import FORBIDDEN_CONTRACT_TOKENS, retired_name_hits

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import prep_coordinator  # noqa: E402

SKILL_DIR = REPO_ROOT / "skills" / "coordinator"
ROUTER = SKILL_DIR / "SKILL.md"
PLAYBOOKS_DIR = SKILL_DIR / "playbooks"
SPINE = "coordinate-spine.md"
ROUTABLE = {"epic.md", "single.md"}
BRIEF = SKILL_DIR / "references" / "stage-brief.md"

# A new tool — no v1 counterpart, so no ≤half-v1 metric (prd §10's bar is a pipeline-stage bar).
# Growth ceiling only, for the largest loaded set (router + spine + epic.md).
# 264 → 270 with #290: one merger for an epic's branch, and an approval with no record, are rules of their own.
LOADED_SET_CEILING = 270


def _iter_md(dir_path):
    yield from sorted(dir_path.rglob("*.md"))


def _flat(text):
    return re.sub(r"\s+", " ", text)


def _fence_lines(path):
    in_fence = False
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        yield i, line, in_fence


class RouterStructureTests(unittest.TestCase):
    def setUp(self):
        self.router = ROUTER.read_text(encoding="utf-8")

    def test_frontmatter(self):
        head = "\n".join(self.router.splitlines()[:8])
        self.assertIn("name: coordinator", head)
        self.assertIn("disable-model-invocation: true", head)
        self.assertNotIn("model:", head)
        self.assertNotIn("effort:", head)

    def test_playbooks_on_disk_are_the_spine_and_the_two_routes(self):
        self.assertEqual({p.name for p in PLAYBOOKS_DIR.glob("*.md")}, ROUTABLE | {SPINE})
        for name in ROUTABLE | {SPINE}:
            self.assertIn("playbooks/%s" % name, self.router)

    def test_router_routes_on_the_preps_suggested_playbook(self):
        self.assertEqual({prep_coordinator.PLAYBOOK_EPIC, prep_coordinator.PLAYBOOK_SINGLE}, ROUTABLE)
        for name in ROUTABLE:
            self.assertIn("`suggested_playbook: %s`" % name, self.router)

    def test_router_at_most_150_lines(self):
        n = len(self.router.splitlines())
        self.assertLessEqual(n, 150, "router is %d lines (architecture.md §9 bar <= 150)" % n)

    def test_loaded_set_under_ceiling(self):
        total = sum(len(p.read_text(encoding="utf-8").splitlines())
                    for p in (ROUTER, PLAYBOOKS_DIR / SPINE, PLAYBOOKS_DIR / "epic.md"))
        self.assertLessEqual(total, LOADED_SET_CEILING)

    def test_prep_invoked_by_plugin_root_path(self):
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/scripts/prep_coordinator.py", self.router)

    def test_router_names_every_stage_and_refusal(self):
        for token in prep_coordinator.STAGES + prep_coordinator.REFUSALS:
            self.assertIn("`%s`" % token, self.router, "router does not name %r" % token)

    def test_router_names_every_next_kind(self):
        for kind in (prep_coordinator.NEXT_SESSION, prep_coordinator.NEXT_OPEN, prep_coordinator.NEXT_CLOSE,
                     prep_coordinator.NEXT_STORIES, prep_coordinator.NEXT_NONE):
            self.assertIn("`%s`" % kind, self.router)


class DesignRuleLanguageTests(unittest.TestCase):
    def setUp(self):
        self.router = _flat(ROUTER.read_text(encoding="utf-8"))
        self.spine = _flat((PLAYBOOKS_DIR / SPINE).read_text(encoding="utf-8"))
        self.all = _flat(" ".join(p.read_text(encoding="utf-8") for p in _iter_md(SKILL_DIR)))

    def test_starts_only_on_the_operators_word_never_on_an_event_turn(self):
        self.assertIn("A stage session starts only on the operator's word, in this chat.", self.router)
        self.assertIn("carries the command **and** the absolute folder", self.router)
        self.assertIn("a standing instruction", self.router)
        # Any stage message makes an event turn, a milestone update as much as a session's end.
        self.assertIn("a turn a stage's message woke you for (its end or an update)", self.router)

    def test_environment_gated_with_a_print_fallback(self):
        self.assertIn("**Environment-gated.**", self.router)
        self.assertIn("on a `Run stage` card", self.router)
        self.assertIn("in the same message as", self.spine)

    def test_workspace_steps_are_routine_and_announced(self):
        """The consent card for every open, close and sync is retired (#113): the cards confirmed
        routine steps the workspace scripts' own safety cards already guard."""
        self.assertIn("**Routine workspace steps.**", self.router)
        self.assertIn("without a consent card of their own, each announced in one line", self.router)
        self.assertIn("`BRANCH_IN_USE`", self.router)
        self.assertIn("dirty, unpushed or diverged", self.router)
        self.assertIn("no stage session this run started is still running in that worktree", self.router)
        self.assertIn("never on a milestone-update wake", self.spine)
        self.assertIn("does not close unprompted", self.spine)
        for path in _iter_md(SKILL_DIR):
            text = _flat(path.read_text(encoding="utf-8"))
            self.assertNotIn("Consent before every", text, path.name)
            text = text.lower()
            self.assertEqual(text.count("consent card"), text.count("consent card of their own"),
                             "%s: a consent card crept back in" % path.name)

    def test_the_design_detour_re_routes(self):
        # #205: the coordinator follows the planner's design detour as it follows the researcher re-route.
        section = self.spine[self.spine.index("## 3. Reconcile"):self.spine.index("## 4. Offer")]
        self.assertIn("planner → designer (the design detour, #205)", section)
        self.assertIn("designer → planner (revise:", section)
        self.assertIn("`routes.designer`", section)
        self.assertIn("\"Open the worktree for #N, then start designer #N in it\"", section)
        start = self.spine[self.spine.index("## 5. Start the stage"):self.spine.index("## 6.")]
        self.assertIn("The one carve-out is an open folded into a planner → designer go-ahead", start)
        self.assertIn("start `/ctrl-freaq:designer #N` in the new worktree instead", start)
        # R2.4: the carve-out covers a planned unit too, whose post-open `next` reads the resolver.
        self.assertIn("for any unit: after the open a plan-less unit still derives `needs-plan` → planner, and a planned unit", start)
        self.assertIn("the resolver — neither is the route the operator just chose", start)
        # At `stories` `routes.designer` is the root: a story's designer runs in its own entry's worktree.
        self.assertIn("or at `stories` the story entry's `worktree.path`", start)
        self.assertIn("a story's designer: its entry's `worktree.path` when one is open", section)
        # R2.19: any planner start for a non-epic unit with an open PR grounds on the PR head (row
        # `open-pr-head`, whatever route reached it): its worktree, never `routes.planner`.
        self.assertIn("a planner start for a standalone issue or story with an open PR, whichever handoff names it", section)
        self.assertIn("any detour's hand-back to a planner revise", section)
        self.assertIn("since the planner prep grounds any issue with an open PR on that PR's head (row `open-pr-head`), which `routes.planner` does not hold", section)

    def test_single_plan_folder_names_the_open_pr_exception(self):
        # A standalone issue's planner runs in its worktree once it has an open PR (spine §3, R2.19).
        single = _flat((PLAYBOOKS_DIR / "single.md").read_text(encoding="utf-8"))
        self.assertIn("runs in the project root for a standalone issue, and in its worktree once it has an open PR (spine §3)", single)
        # P2.11: a story with an open PR plans in its own worktree too.
        self.assertIn("A story with an open PR plans in its own entry's worktree instead (spine §3).", single)
        # P2.5: a designer start takes the setup failure in its brief, as a planner or slicer does.
        self.assertIn("a planner, slicer or designer, whose prep runs no setup hooks, starts with the failure in", self.spine)

    def test_folded_open_go_ahead(self):
        self.assertIn("the open that creates the folder", self.router)
        self.assertIn("only when the post-open `next` (on an epic, the named story's entry) is a `session`", self.spine)
        self.assertIn("a `setup_failed` receipt stops the start", self.spine)
        # There is no focus to carry through the click: each folded step runs its own prep call, and
        # a card from one holds only its own start.
        self.assertIn("one prep call per folded `--open` or `--sync`", self.spine)
        self.assertIn("a card from one holds only the starts that need it", self.spine)
        # A closed story's worktree is released from its own entry; no held-back close is left to relay.
        self.assertIn("an epic entry's `close` runs the same way", self.spine)

    def test_operator_task_rule_and_the_woken_turn_button(self):
        self.assertIn("**Everything that waits on the operator is a card or a one-click button.**", self.router)
        self.assertIn("inside the same turn", self.router)
        self.assertIn("`start_session`", self.router)
        self.assertIn("never a card answer", self.router)
        self.assertIn("`wrap_up`", self.router)
        faithful = self.router[self.router.index("**Faithful reporting.**"):self.router.index("## 4.")]
        self.assertIn("renders per the operator-task rule", faithful)
        self.assertIn("never on a milestone-update wake or a run's first turn", faithful)
        self.assertIn("(spine §4's project-root card, which precedes the start it guards, excepted)", faithful)
        # An entry waiting on the operator is a card too, while its siblings run.
        self.assertIn("a `Your step` card (§3) naming the story and the decision's code, once a run", self.router)
        self.assertIn("an epic entry's `refusal` is that card for that story alone", self.router)
        # A close left open is asked once, or prep's merged-needs-close would re-raise it every turn.
        self.assertIn("`Leave it open` for a close left to them (asked once a run;", self.router)

    def test_the_coordinator_card_set(self):
        """The closed set of cards the coordinator raises; anything else it needs the operator for is a
        button or an announced line."""
        for literal in ("**workspace tool's own card**",      # a decision the prep's core raises
                        "a card saying why",                  # refused
                        "the `gate` card verbatim",           # gated
                        "quotes the handoff's `Why:` line verbatim",  # the re-route judgment card
                        "a card, with the facts' reading first",      # the state contradiction
                        'header: "Your step"',                # an operator task
                        'header: "Run stage"'):               # the no-session-start fallback
            self.assertIn(literal, self.all)
        # Closed: the only headers the coordinator itself declares are the two operator-task cards and the
        # first-run `Rigor` card (#198), which writes the target's label.
        self.assertEqual(set(re.findall(r'header: ?"([^"]+)"', self.all)), {"Your step", "Run stage", "Rigor"})
        rows = {}
        for line in ROUTER.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\| `([a-z-]+)` \|(.*)\|$", line)
            if m:
                rows[m.group(1)] = m.group(2)
        for stage in ("needs-workspace", "merged-needs-close"):
            self.assertIn(stage, rows)
            self.assertNotIn("card", rows[stage], stage)

    def test_github_is_the_authority_and_disagreement_is_a_card(self):
        self.assertIn("**GitHub is the authority.**", self.router)
        self.assertIn("never a silent pick", self.router)
        self.assertIn("quotes the handoff's `Why:` line verbatim", self.spine)

    def test_a_handoff_one_step_past_the_coordinators_own_step_agrees(self):
        """The normal path: a stage never opens, closes or syncs, so its next command names the
        stage after the coordinator's step — that must never raise a disagreement card."""
        self.assertIn("**The handoff names the step after one the coordinator runs itself**", self.spine)
        self.assertIn("That is agreement, never a card", self.spine)

    def test_summary_not_a_handoff(self):
        self.assertIn("Summary — not a `## Handoff`", self.router)

    def test_never_answers_a_mirrored_card(self):
        self.assertIn("never answers a stage's mirrored card", self.router)

    def test_core_decisions_render_as_the_tools_own(self):
        self.assertIn("**workspace tool's own card**", self.router)
        # Its one option is an operator task, so it is one card, not the core's card plus a `Your step`.
        self.assertIn("`cwd_inside_target`, an operator task, renders once, as the `Your step` card", self.router)

    def test_brief_points_at_relayed_cards_and_scopes_the_stage(self):
        brief = _flat(BRIEF.read_text(encoding="utf-8"))
        self.assertIn('"Relayed cards" in <<contract_path>>', brief)
        # #250: milestone updates follow the shared voice; their parsed first line and context tail keep their form.
        flat = " ".join(brief.split())
        self.assertIn("Write each update per <<voice_path>>; a first line another rule parses (`review requested:` / "
                      "`highlight:`) and a resolver's `context:` tail keep their form.", flat)
        # #257: the resolver's two-line update is `highlight:`; `review owed:` is retired.
        self.assertIn("one line each (a resolver's `highlight:` update is two)", flat)
        self.assertNotIn("review owed:", flat)
        # #245: the stage brief renders the contract: the brief prints before the card, its compact core in the question.
        self.assertIn('every card prints its brief before it and carries its compact core in its question, which opens '
                      'with "<<stage>> · #<<number>> · <step>"', brief)
        self.assertIn('the brief, any block the card relies on, and the evidence for "more", print in the same message '
                      'as the card', brief)
        self.assertNotIn("self-contained", brief)
        self.assertIn("send your full `## Handoff` block to the coordinator verbatim", brief)
        self.assertIn("outside the pipeline record", brief)
        for summary in ("`## Plan summary`", "Polish digest", "`## Session summary`", "verdict and merge plan",
                        "never only in running output"):
            self.assertIn(summary, brief)
        # #275: with no Polish card to mirror, the digest rides in a milestone update with the announcement.
        self.assertIn("its Polish digest alongside the `Polish` card when one renders — when none does, right after the "
                      "milestone update that carries finalisation's announcement line word for word, since no card "
                      "mirrors", flat)
        self.assertIn("posted verbatim in this chat as it arrives", self.spine)
        # #304: the planner's draft digest reaches this chat as its review starts, and a comment on it goes back.
        self.assertIn("the planner's draft digest (`## Draft plan summary — unreviewed, not posted`, heading included) "
                      "in the same message that starts its plan review, then its `## Plan summary` once the plan is "
                      "posted", flat)
        self.assertIn("a comment on the draft plan that the coordinator forwards, marked as the operator's, is the "
                      "operator's own", flat)
        self.assertIn("send your answer back at once as a one-line milestone update", flat)
        spine = " ".join(self.spine.split())
        self.assertIn("a summary it sends (a planner's draft digest, a `## Plan summary`", spine)
        self.assertIn("goes at once to that planner session, word for word and marked as the operator's; answer none "
                      "of it yourself", spine)
        # A planner that posts nothing sends no summary, so its handoff closes the window too.
        self.assertIn("before that planner's `## Plan summary` or `## Handoff` arrives", spine)
        self.assertIn("never a message to the finished session", spine)
        # §4 offers prep's `next`, which reads past planning once a plan is posted: it can never offer the revise.
        self.assertNotIn("a new planner start (§4)", spine)
        self.assertIn("never §4's step, which reads past planning once a plan is posted", spine)
        self.assertIn("once no stage runs for that issue, end the turn with the button for `/ctrl-freaq:planner #<N>`",
                      spine)
        self.assertIn("in the folder §3 gives a planner start, in place of that issue's `next`", spine)
        self.assertIn("the brief carries the change word for word as an operator decision", spine)
        # With its review in the background a healthy planner ends its turn, so that end is not the stage's end.
        self.assertIn("**A planner mid-review has not stopped:** its draft digest arrived, or its note says its plan "
                      "review is still running, and that session has sent no `## Plan summary` or `## Handoff`.", spine)
        self.assertIn("Unless its note reports a card, an error or an early stop, it counts as running on every turn",
                      spine)
        self.assertIn("for that issue offer no start or close", spine)
        # The host archives every finished linked session, and stories share the epic worktree: both holds are run-wide.
        self.assertIn("neither offer nor run, for any issue, an archive", spine)
        self.assertIn("or a sync of the worktree it grounds in", spine)
        self.assertIn("other stories' steps that need neither carry on", spine)
        self.assertIn("if its session is gone the operator can say so here; then offer to re-start it", spine)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/skills/_shared/asking-the-user.md", self.router)


class ContractTokenGateTests(unittest.TestCase):
    def test_no_forbidden_contract_tokens_or_v1_names(self):
        for path in _iter_md(SKILL_DIR):
            text = path.read_text(encoding="utf-8")
            for i, line in enumerate(text.splitlines(), 1):
                hit = FORBIDDEN_CONTRACT_TOKENS.search(line)
                self.assertIsNone(hit, "forbidden token at %s:%d" % (path.relative_to(REPO_ROOT), i))
            self.assertEqual(retired_name_hits(text), [], "%s names a retired v1 skill" % path.name)

    def test_no_gh_writes_raw_git_or_ref_arithmetic_in_fences(self):
        banned = re.compile(
            r"\bgh\s+(issue|pr)\s+(create|edit|comment|review|close|reopen|merge|develop)\b"
            r"|\bgh\s+api\b[^\n]*\bDELETE\b"
            r"|^\s*git\s"  # no raw git on a work workspace — the sync is workspace.py's
            r"|git\s+show\s+[^\s]+:|git\s+grep\s+[^-]"
        )
        for path in _iter_md(SKILL_DIR):
            for i, line, in_fence in _fence_lines(path):
                if in_fence:
                    self.assertIsNone(banned.search(line), "%s:%d %r" % (path.relative_to(REPO_ROOT), i, line))

    def test_never_spells_the_remove_core(self):
        for path in _iter_md(SKILL_DIR):
            self.assertNotIn("remove --work", path.read_text(encoding="utf-8"), path.name)

    def test_no_w_slash_shorthand(self):
        for path in _iter_md(SKILL_DIR):
            self.assertIsNone(re.search(r"\bw/", path.read_text(encoding="utf-8")), path.name)


class ResolverReviewTests(unittest.TestCase):
    """#155, #257: a multi-phase resolver session keeps building past a highlighted phase and stops only
    where its own context rule ends it, before an operator phase, or on `--pause`; the coordinator shows the
    resolver's context figure and never acts on it, and the stage brief restates the thresholds
    `phase_review.py` owns."""

    def test_single_playbook_states_the_highlight_and_context_endings(self):
        flat = " ".join((PLAYBOOKS_DIR / "single.md").read_text(encoding="utf-8").split())
        self.assertNotIn("stops at each `checkpoint: pause`", flat)
        self.assertNotIn("raises a look", flat)
        self.assertNotIn("does not continue past", flat)
        self.assertIn("keeps building past a highlighted phase", flat)
        self.assertIn("It stops where its context usage leaves no room for another phase", flat)
        self.assertIn("or after every phase with `--pause`", flat)
        self.assertNotIn("ends at a checkpoint", flat)

    def test_the_brief_restates_the_thresholds_phase_review_owns(self):
        import phase_review
        brief = " ".join((SKILL_DIR / "references" / "stage-brief.md").read_text(encoding="utf-8").split())
        self.assertIn("finish the current phase and end from %d%%" % round(phase_review.FINISH_SHARE * 100), brief)
        self.assertIn("wrap up the phase unpushed from %d%%" % round(phase_review.WRAP_SHARE * 100), brief)
        self.assertIn("`context: <share>% of auto-compact`", brief)
        self.assertIn("`context: no reading`", brief)
        self.assertNotIn("at a look", brief)
        # #257: no Review card, so no provisional handoff rides the card mirror.
        self.assertNotIn("Review card", brief)
        self.assertNotIn("provisional handoff", brief)

    def test_the_coordinator_never_acts_on_the_context_figure(self):
        spine = " ".join((PLAYBOOKS_DIR / SPINE).read_text(encoding="utf-8").split())
        self.assertIn("the coordinator never ends, steers or messages a session on a resolver's `context:` figure",
                      spine)


class ReviewSessionTests(unittest.TestCase):
    """#172, #257: a resolver's `highlight:` update or an evaluator's `review requested:` asks for a review
    session, which the coordinator starts on a button."""

    def setUp(self):
        self.router = _flat(ROUTER.read_text(encoding="utf-8"))
        self.spine = _flat((PLAYBOOKS_DIR / SPINE).read_text(encoding="utf-8"))
        self.brief = _flat(BRIEF.read_text(encoding="utf-8"))

    def test_every_skill_a_brief_starts_is_model_invocable(self):
        # A brief asks the fresh session to call the skill, and the host refuses that call on a skill carrying
        # the key: the session starts and the skill never runs.
        for skill in ("drafter", "researcher", "slicer", "planner", "resolver", "evaluator", "review"):
            head = (ROUTER.parent.parent / skill / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0]
            self.assertNotIn("disable-model-invocation", head, skill)

    def test_the_request_is_a_button_never_a_start_on_the_wake(self):
        self.assertIn("an evaluator's update whose first line is `review requested: /ctrl-freaq:review #<N> in <folder>`, "
                      "sent from its `Threads` card. Relay it in one line and end the turn with the button `Start review "
                      "#<N> in <routes.review>`", self.spine)
        self.assertIn("never a start on that wake (router §3)", self.spine)
        self.assertIn("Act once per request — the card mirror carries the same line, never a second button", self.spine)
        self.assertIn("starts the same way, on the button an evaluator's `review requested:` update raises, or a "
                      "resolver's `highlight:` update raises beside the still-building resolver", self.router)

    def test_a_highlight_is_a_non_blocking_button(self):
        # #257: the resolver keeps building; each `highlight:` update gets its own button, none is held.
        self.assertIn("a resolver's update whose first line is `highlight: /ctrl-freaq:review #<N> --phase <P> in "
                      "<folder>` names a phase it highlighted and kept building past. Relay it in one line and end that "
                      "wake's turn with the button `Start review #<N> --phase <P> in <routes.review>`", self.spine)
        self.assertIn("It is non-blocking: the resolver never waits for it, each update gets its own button, and none "
                      "is held for a later turn", self.spine)
        self.assertIn("Nor does it hold a later stage: when the resolver ends, §4 offers the next step whether or not "
                      "the review has run", self.spine)
        # A resolver that ends with the resolver next again restarts on one button that also starts its issue's
        # unstarted highlight reviews; the coordinator never advises holding the resolver for one.
        section4 = self.spine[self.spine.index("## 4. Offer the next step"):self.spine.index("## 5. Start the stage")]
        self.assertIn("wherever this turn's button carries `/ctrl-freaq:resolver #<N>` (a `session` start, or a story "
                      "entry's `next` at `stories`), it carries, right after that start, a start for each review a "
                      "`highlight:` update for #<N> raised this run that has not started (§6)", section4)
        self.assertIn("A story's resolver start brings its reviews (`session`).", section4)
        self.assertIn("Recommend no order between them and never advise holding the resolver for a review", section4)
        self.assertIn("When that next step is the resolver again, its button also starts every such review not yet "
                      "started (§4).", self.spine)
        # A re-cut earlier phase's re-review rides the same button.
        self.assertIn("the same button also starting each re-review of an earlier phase the update's text names with its "
                      "own `--phase` command", self.spine)

    def test_a_review_sessions_start_report_sends_the_operator_there(self):
        # #245: the walk happens in the review session, so its one-line start report says to open it; no card.
        self.assertIn("Report the start in one line, linked; for a review session it ends by telling the operator to "
                      "open that session to do the review", self.spine)
        self.assertIn("No card is added, and the review's end still wakes you with its plain summary.", self.spine)

    def test_a_review_session_starts_on_the_skills_pinned_model(self):
        self.assertIn("a review session: a Sonnet model at `medium`, since the review skill's own pin lasts only its turn",
                      self.spine)

    def test_the_owed_review_is_retired(self):
        # #257: `review owed:`, its hold, its first-button rule and its spending retire with the Review card.
        for text in (self.spine, self.router, self.brief):
            self.assertNotIn("review owed:", text)
            self.assertNotIn("skipping the review", text)
        # The evaluator's request still holds every stage while its review runs.
        self.assertIn("While that review runs, start no stage for that issue; its end re-runs prep and takes §4", self.spine)

    def test_the_folder_is_the_script_fact(self):
        self.assertIn("(a story: its entry's `worktree.path`;", self.spine)
        self.assertIn("a folder the line names that differs from the fact is said so, and the fact wins", self.spine)

    def test_the_run_stage_fallback_never_stops_the_run_under_a_waiting_stage(self):
        self.assertIn("for a review session (§6), `Done` (say the review ran, re-run prep; an evaluator's card still "
                      "waits, a resolver keeps building) / `Skip the review` (say none started), never `Stop the run`",
                      self.spine)

    def test_it_is_no_stage_and_counts_for_the_close_guard_and_the_archive_point(self):
        self.assertIn("It is no stage: `stage` and `next` do not change", self.spine)
        self.assertIn("a review session beside the resolver that keeps building, or the evaluator waiting at its card, is "
                      "no stage, so it falls outside this", self.router)
        self.assertIn("at `stories` it joins that turn's one button, §4", self.spine)
        self.assertIn("is still running in that worktree (a review session this run started counts too)", self.router)
        self.assertIn("its review sessions included, by their start names", self.router)

    def test_the_review_brief(self):
        self.assertIn("## The review brief", self.brief)
        self.assertIn("This is the standalone review tool, not a pipeline stage", self.brief)
        self.assertIn('"Relayed cards" in <<contract_path>>', self.brief)
        self.assertIn('"review · #<<number>> · thread <key>"', self.brief)
        self.assertIn('every card prints its brief before it and carries its compact core in its question, which opens '
                      'with "review · #<<number>> · thread <key>"', self.brief)
        self.assertIn("send your plain summary to the coordinator verbatim, as one message", self.brief)
        self.assertIn("never answer a stage's card", self.brief)
        self.assertIn("The coordinator's address is the sender of the first message you receive", self.brief)
        self.assertIn("`<<number>>` its issue `<N>`", self.brief)
        self.assertIn("`resolver #<N> keeps building while you run; its next pass reads the decisions you record on "
                      "phase <P>'s threads and runs any change you ask for before it builds further` on a `highlight:`, "
                      "and `the evaluator of #<N> waits at its Threads card while you run", self.brief)
        self.assertNotIn("Review card", self.brief)
        # #264: the review walk prints each item's excerpt before its card and offers no "more".
        review = self.brief[self.brief.index("## The review brief"):self.brief.index("## The merger brief")]
        self.assertIn("— and the brief, each item's excerpt and captures, and any block the card relies on, print in "
                      "the same message as the card.", review)
        self.assertNotIn('and the evidence for "more", print in', review)
        # #270: the Design page and Notes cover cards are mirrored beside the Thread cards, and offer no "more".
        self.assertIn("- Your Thread cards, and the Design page card and its Notes cover cards, are mirrored into the "
                      "coordinator, where the operator may answer them.", review)
        self.assertIn('The Design page and Notes cover cards (step "design") offer no "more": the design findings page '
                      'is their evidence', review)
        # The session's other cards no thread owns keep "more", so the brief still says so for them.
        self.assertIn('Any other card no thread owns keeps "more", so its evidence for "more" prints in the same '
                      'message too.', review)
        self.assertIn("its end wakes no §2–§3 check: it writes no handoff", self.spine)


class MergerSessionTests(unittest.TestCase):
    """#287, #290: an approved PR, whatever its branch, is offered to the merger, a standalone tool the coordinator starts
    like a review session — no stage, its own brief, and its end read from the facts."""

    def setUp(self):
        self.router = _flat(ROUTER.read_text(encoding="utf-8"))
        spine = _flat((PLAYBOOKS_DIR / SPINE).read_text(encoding="utf-8"))
        self.spine = spine
        self.merger = spine[spine.index("**While a merger runs**"):]
        self.raw_brief = BRIEF.read_text(encoding="utf-8")
        self.raw_brief = self.raw_brief[self.raw_brief.index("## The merger brief"):]
        self.brief = _flat(self.raw_brief)

    def test_an_approved_pr_is_never_a_fresh_evaluators(self):
        self.assertIn("**The merger**, from the project root, when the PR is approved, whatever branch it is into "
                      "(#287, #290; spine §6): never a fresh evaluator there.", self.router)
        self.assertNotIn("approved", prep_coordinator.STAGES)
        for name in ROUTABLE:
            playbook = _flat((PLAYBOOKS_DIR / name).read_text(encoding="utf-8"))
            self.assertIn("the evaluator, then the merger)", playbook, name)
        self.assertIn("A PR ends its evaluation approved, not merged, whatever branch it is into",
                      _flat((PLAYBOOKS_DIR / "single.md").read_text(encoding="utf-8")))

    def test_an_epic_run_starts_one_merger_for_the_branch(self):
        # #290: a branch has one lock, and naming the PRs would put the operator's order over the epic's edges.
        epic = _flat((PLAYBOOKS_DIR / "epic.md").read_text(encoding="utf-8"))
        self.assertIn("The `next` of every approved story into the epic's branch is the same `/ctrl-freaq:merger <epic branch>` "
                      "(`#<PR>` when that branch's name is unsafe on a command line), so it is one start, "
                      "offered once at least one of those entries has no unmet edge (one the plan does not list has none)", epic)
        self.assertIn("offer `/ctrl-freaq:merger #<its pr.number>` from `routes.merger` instead, whose card names each "
                      "story that PR jumps", epic)
        self.assertIn("One merger runs on the branch at a time, and none while GitHub may still make a merge it took (spine §6), "
                      "so offer one: a merged PR to finish first (spine §4), then "
                      "the branch, then a settled PR.", epic)
        self.assertIn("entries that name the same command as one start", self.spine)
        self.assertIn("so the entries that share it are one start", self.router)
        self.assertIn("a story's too when its entry's merger command names the epic's branch", self.spine)

    def test_a_run_over_several_stories_holds_each_of_them(self):
        self.assertIn("started on an epic's branch, every PR its first update names (until that update arrives, every "
                      "entry whose `next` was that command)", self.merger)
        self.assertIn("start no other merger into that branch; every other story carries on as its gates allow", self.merger)
        self.assertIn("Take each issue it held in turn, a story from its own entry", self.merger)
        self.assertIn("and no second merger into the same branch, whose lock it has", self.router)
        self.assertIn("one that held several stories goes with the last of them to close", self.router)
        # A story held behind another needs nothing from the operator.
        self.assertIn("passed over as `waits-on`, no card", self.merger)
        # The brief asks for the update that says which PRs those are.
        self.assertIn("naming every PR in your queue with its story: it starts nothing for those until you end", self.brief)

    def test_a_merged_story_still_open_is_finished_before_its_close(self):
        close = self.spine[self.spine.index("- **`close`**"):self.spine.index("- **`open`**")]
        self.assertIn("**A merged story with no record, open or closed** (its `attention` line names that command, with a worktree or "
                      "without) comes before its close: until it is recorded, every story that waits for it is held", close)
        self.assertIn("unless a merger is running on that branch", close)
        # What no run can finish is the operator's, and §6 sends its cases here rather than offering the run again.
        self.assertIn("recording and closing the story is the operator's, a `Your step` card", close)
        self.assertIn("a `Your step` card for the comment to delete, or the issue to make a sub-issue, then that command", close)
        self.assertIn("once more, unless only the operator can finish it (§4 `close`)", self.merger)
        self.assertIn("after the start a merged story with no record needs (`close`)", self.spine)

    def test_an_approval_with_no_record_is_not_simply_restarted(self):
        section = self.spine[self.spine.index("## 3. Reconcile"):self.spine.index("## 4. Offer")]
        self.assertIn("**The evaluator approved but could write no record** (`merge: skipped (no-record)`)", section)
        self.assertIn("a `Your step` card quoting that, `Done` (re-run prep, offer the evaluator)", section)
        # The record that could not be voided still counts, so any run on the branch would merge the PR on it.
        self.assertIn("no merger starts into that branch, an epic's shared start included, until prep reads the PR unapproved",
                      section)

    def test_the_brief_can_start_it(self):
        head = (ROUTER.parent.parent / "merger" / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0]
        self.assertNotIn("disable-model-invocation", head)
        self.assertIn('(a merger: its "The merger brief")', self.spine)

    def test_it_holds_the_issue_the_close_and_the_archive_point(self):
        self.assertIn("start no stage and no review for any of those issues while it runs", self.router)
        self.assertIn("and no merger is running for its PR (it works in that worktree from the root)", self.router)
        self.assertIn("goes with the last of them to close — only when no session this run started waits on the operator", self.router)
        self.assertIn("start nothing for those issues and close nothing there until it ends", self.merger)

    def test_its_end_is_read_from_the_facts(self):
        self.assertIn("its end wakes §1, then this instead of §2–§3", self.merger)
        self.assertIn("the facts say where each PR stands, and win where the two differ", self.merger)
        # Each place a run can leave a PR, with what comes next.
        for state in ("**Merged** → the close (§4)", "**Back in draft** → the resolver `next` names",
                      "**Ready, no longer approved** → the evaluator", "**Still approved, not merged** → nothing was lost"):
            self.assertIn(state, self.merger)
        # A PR that cannot pass yet is not sent straight back into the loop it came from.
        self.assertIn("a `Your step` card for it comes before the start, with `Start anyway`", self.merger)
        self.assertIn("passed over for anything else, a `Your step` card with what the summary says clears it", self.merger)
        self.assertIn("(after a merger run that left its PR approved, §6 comes first)", self.spine)
        # A merged PR whose slices or findings were never dealt with is finished before its worktree closes.
        self.assertIn("offer `/ctrl-freaq:merger #<PR>` in `routes.merger` once more",
                      self.merger)

    def test_a_merge_github_only_queued_is_waited_for(self):
        # Another run would push to, or send back, a PR GitHub is about to merge.
        self.assertIn("**GitHub took the merge but has not made it, or nobody could confirm it** → a `Your step` card, the "
                      "PR linked: `Done` once GitHub shows the PR merged", self.merger)
        self.assertIn("Never the merger before `Done` while prep still reads the PR open and approved", self.merger)
        # GitHub's queue can drop a merge, and prep reads a dropped one like a queued one: only the answer tells them apart.
        self.assertIn("or shows it open and out of its merge queue, which means GitHub gave the merge up", self.merger)
        self.assertIn("still open and approved, say GitHub dropped the merge and offer the merger again", self.merger)
        self.assertIn("ask again on the next turn that would offer that merger", self.merger)
        # The branch form's queue would take the unconfirmed PR in, so it waits too, whoever else is ready (#290).
        self.assertIn("On an epic's branch that holds the branch's one start too, whatever other story is ready, and ends "
                      "with it", self.merger)
        stopped = self.merger[self.merger.index("stopped for another reason"):]
        self.assertNotIn("queued", stopped[:stopped.index(")")])

    def test_the_folded_open_names_the_merger_on_either_target(self):
        # An epic target has no `unit`: its integration PR's approval is its own fact.
        opened = self.spine[self.spine.index("- **`open`**"):self.spine.index("- **`stories`**")]
        self.assertIn("once it is approved (`unit.pr.approved`; on an epic, the entry's `pr.approved` or `epic.integration.approved`)", opened)
        self.assertIn("`integration` (the epic's own PR: `number` / `draft` / `approved` / `gate`", self.router)

    def test_a_conflict_asks_the_resolver_to_bring_the_target_in(self):
        self.assertIn("For a `conflict` or a `resolution-failed` (the merger tried to resolve it and could not) on a standard or "
                      "story PR the line also asks it to merge the target's tip in (never a "
                      "rebase), resolve the files, re-run its gates and push, as §3 does", self.merger)

    def test_a_merged_pr_is_finished_before_its_worktree_closes(self):
        # A first turn sees no merger an earlier run started, so it says what would finish one.
        close = self.spine[self.spine.index("- **`close`**"):self.spine.index("- **`open`**")]
        self.assertIn("`/ctrl-freaq:merger #<PR>` in `routes.merger` finishes a merge that was interrupted", close)
        # The evaluator's handoff for a PR merged on GitHub under it names the merger while `next` is the close.
        section = self.spine[self.spine.index("## 3. Reconcile"):self.spine.index("## 4. Offer")]
        self.assertIn("**The evaluator found its PR already merged on GitHub**", section)
        self.assertIn("or it names the merger for an open PR, and the facts find no approval that counts", section)

    def test_a_held_target_is_the_mergers_own_card(self):
        self.assertIn("**Wait** on a target another merger holds", self.merger)
        self.assertIn("Never take over a held target yourself: that answer is on the merger's own card.", self.merger)

    def test_the_merger_brief(self):
        self.assertEqual(set(re.findall(r"<<([a-z_]+)>>", self.raw_brief)),
                         {"command", "folder", "number", "queue", "voice_path", "contract_path"})
        for literal in ("not a pipeline stage", "Merge only the PR the command names, or, when it names a branch, the queue your prep reads",
                        "`/ctrl-freaq:merger #<PR>`", "`/ctrl-freaq:merger <epic branch>`",
                        'which opens with "merger · #<<number>> · <step>"',
                        "send your plain summary to the coordinator verbatim, as one message",
                        "The coordinator's address is the sender of the first message you receive",
                        "Start no session, open or close no worktree, and evaluate nothing"):
            self.assertIn(literal, self.brief)


class StackAgnosticTests(unittest.TestCase):
    def test_no_stack_assumptions(self):
        stack = re.compile(r"swift|xcode|xcb\.sh|foodjournal|rails|rspec|pytest", re.IGNORECASE)
        for path in _iter_md(SKILL_DIR):
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(stack.search(line), "%s:%d %r" % (path.relative_to(REPO_ROOT), i, line))


class ConcurrentDrivingLanguageTests(unittest.TestCase):
    """#115: the epic plan's concurrency replaces single focus — the `stories` stage, gate per step,
    every start in one button, the base-moved re-entry and its base check, the archive point, and the
    trust pointer on a run's first open."""

    def setUp(self):
        self.router = _flat(ROUTER.read_text(encoding="utf-8"))
        self.spine = _flat((PLAYBOOKS_DIR / SPINE).read_text(encoding="utf-8"))
        self.epic = _flat((PLAYBOOKS_DIR / "epic.md").read_text(encoding="utf-8"))
        self.single = _flat((PLAYBOOKS_DIR / "single.md").read_text(encoding="utf-8"))
        self.brief = _flat(BRIEF.read_text(encoding="utf-8"))

    def test_the_stories_row_replaces_single_focus(self):
        self.assertIn("| `stories` | act on every `epic.stories[]` entry's own `next`, as its gates allow", self.router)
        for literal in ("`concurrency`", "`set` / `start` / `build` / `merge`", "`base_moved`"):
            self.assertIn(literal, self.router)
        for retired in ("next-story", "epic.candidates", "Stories are serial", "`pick`"):
            for path in _iter_md(SKILL_DIR):
                self.assertNotIn(retired, path.read_text(encoding="utf-8"), "%s: %s" % (path.name, retired))

    def test_story_focus_appears_nowhere(self):
        for path in _iter_md(SKILL_DIR):
            self.assertNotIn("--story", path.read_text(encoding="utf-8"), path.name)

    def test_gate_per_step(self):
        self.assertIn("**Gate per step.** An entry's `start` gate holds its `needs-plan`; `build`, its own open "
                      "(`needs-workspace` naming the story) and `resolving` start; `merge`, its merger, "
                      "never its evaluator", self.epic)
        self.assertIn("each later step needs the earlier gates too", self.epic)
        self.assertIn("a `needs-workspace` naming the epic is planning, held by `start` only", self.epic)
        self.assertIn("An edge holds until `merged` unless you settle its `condition` as not holding; one you "
                      "can't settle holds", self.epic)
        self.assertIn("a `None` gate offers no start", self.epic)
        self.assertIn("A `serial-fallback` `epic.concurrency.source` is said once", self.epic)
        # #290: the merger moves the branch, an evaluation never does, so evaluators are not kept one at a time.
        self.assertIn("Several stories' evaluators run at once: an evaluation moves no branch", self.epic)
        for path in _iter_md(SKILL_DIR):
            text = _flat(path.read_text(encoding="utf-8"))
            self.assertIsNone(re.search(r"stay serial|no evaluator start|kept serial", text), path.name)
        self.assertIn("never while a planner this run started grounds there", self.epic)

    def test_every_start_in_one_button_and_its_composition(self):
        self.assertIn("offering every start in one one-click button", self.router)
        self.assertIn("each start a fresh session", self.router)
        self.assertIn("one button carrying, in order, the first-turn close, the archive offer and every start "
                      "the gates allow", self.spine)
        self.assertIn("The second button: the same without the archive when it rides beside other steps; "
                      "`Not now` when it is alone", self.spine)
        self.assertIn("else, with two or more starts, the first start alone", self.spine)
        self.assertIn("A behind epic worktree's sync is named once, before the first planner start", self.spine)
        # The host cuts a reply button's message at 300 characters; folders resolve from prep on the click.
        self.assertIn("Past the host's 300-character button cap, name each start by command alone; the click "
                      "reads its folder from its entry's `next.folder`", self.spine)

    def test_a_stories_handoff_reconciles_against_its_own_entry(self):
        self.assertIn("at `stories`, with the `next` of the entry for the story the session was started for",
                      self.spine)
        self.assertIn("never the number in the command, since a resolver's `evaluator #<PR>` names a PR", self.spine)
        self.assertNotIn("story merge, `planner", self.spine)  # the merger's now, and it writes no handoff (#290)
        self.assertIn("its entry's `worktree.path`", self.spine)

    def test_a_moved_base_goes_to_the_evaluator_which_brings_it_in(self):
        # #255: a ready PR whose base moved is `pr-ready`, never a resolver re-entry.
        self.assertIn("a ready PR whose base moved too (`next.base_moved`): the evaluator brings the base in "
                      "itself and re-gates the new head", self.router)
        resolving = next(line for line in self.router.split("| `resolving` |")[1:2])
        self.assertNotIn("base moved", resolving.split("| `pr-ready` |")[0])
        self.assertNotIn("merge-base", self.brief)
        # Its `base-moved` re-gate handoff and the entry's evaluator `next` are one step, never a card.
        self.assertIn("**The evaluator stopped as `base-moved`** (a story PR or a standard one)", self.spine)
        self.assertIn("re-gate handoff and the evaluator `next` agree, never a card", self.spine)
        self.assertIn("offer the evaluator restart", self.spine)
        # A conflicting base update is the one moved-base case the evaluator cannot clear (#255 R4.3).
        # #287: a standard PR the merger merges stops on a conflict too, with no files named.
        self.assertIn("**The evaluator stopped on a conflict** (`merge: skipped (DIRTY)`, naming `evaluator #<PR>`; a story "
                      "PR or a standard one)", self.spine)
        self.assertIn("naming the files its `Why:` names, or saying that GitHub reports a conflict and names none", self.spine)
        self.assertIn("Offer, on one card, a resolver re-entry in the PR's worktree", self.spine)
        self.assertIn("but never one that stopped on a conflict or could write no record", self.spine)
        self.assertIn("evaluator → resolver on an epic-integration PR (`base-moved` or `DIRTY`: the PR stays ready, so "
                      "`next` still reads the evaluator)", self.spine)
        epic = " ".join((SKILL_DIR / "playbooks" / "epic.md").read_text(encoding="utf-8").split())
        self.assertIn("A ready story PR whose base moved is `pr-ready` too (`next.base_moved`): its evaluator brings the epic "
                      "tip in itself", epic)
        # The stage brief's Base check line is gone.
        background = self.brief[self.brief.index("Background"):self.brief.index("How to report")]
        self.assertNotIn("- Base check:", background)
        self.assertNotIn("base_moved", self.brief)

    def test_the_archive_point(self):
        self.assertIn("**The archive point.** After a unit's worktree closes, offer as the turn's button (never a "
                      "routine step)", self.router)
        self.assertIn("only when no session this run started waits on the operator (an unanswered card, a stop "
                      "its note reported) or holds a `## Handoff` not yet reconciled (spine §3)", self.router)
        self.assertIn("between waves, the epic's final close", self.router)
        self.assertIn("Environment-gated: with no archive tool, no offer", self.router)
        self.assertIn("After a close, the archive point (router §3)", self.spine)
        self.assertIn("offering the epic planner's sessions for archive", self.epic)

    def test_the_trust_pointer_rides_the_first_open(self):
        self.assertIn("A run's first open of a work worktree says beside the button", self.spine)
        self.assertIn("Desktop may ask once to trust that folder: "
                      "`${CLAUDE_PLUGIN_ROOT}/skills/workspace-open/references/workspace-trust.md` "
                      "`## What you can set yourself`, its first item (accept once per worktree folder)", self.spine)
        trust = REPO_ROOT / "skills" / "workspace-open" / "references" / "workspace-trust.md"
        self.assertIn("## What you can set yourself", trust.read_text(encoding="utf-8"))

    def test_the_parent_epic_offer_is_a_button(self):
        self.assertIn("offer, as the button the router §3 operator-task rule names, to carry on with its parent epic",
                      self.single)


class RigorTests(unittest.TestCase):
    """#198 phase 3: the level on the status line, the first-run `Rigor` card, a chat change, and the coordinator's one
    GitHub write — the target's `rigor:*` label through `gh_persist.py edit-labels`, never a label it creates."""

    def setUp(self):
        from tests.support import rigor_prose
        self.rigor_prose = rigor_prose
        self.paths = list(rigor_prose.markdown_files(SKILL_DIR))
        self.router = _flat(ROUTER.read_text(encoding="utf-8"))
        self.spine = _flat((PLAYBOOKS_DIR / SPINE).read_text(encoding="utf-8"))
        self.ref_path = SKILL_DIR / "references" / "rigor.md"
        self.ref = _flat(self.ref_path.read_text(encoding="utf-8"))

    def test_every_named_step_key_exists_and_no_rule_conditions_on_a_level(self):
        self.assertEqual(self.rigor_prose.unknown_step_keys(self.paths), [])
        self.assertEqual(self.rigor_prose.level_conditions(self.paths), [])

    def test_the_one_write_is_named_in_the_description_and_the_invariants(self):
        self.assertIn("writes nothing to GitHub but the issue's `rigor:*` label, on the operator's answer", self.router)
        self.assertIn("makes no GitHub write of its own but the target's `rigor:*` label (`gh_persist.py edit-labels`",
                      self.router)
        self.assertIn("references/rigor.md", self.router)
        self.assertIn("../references/rigor.md", self.spine)

    def test_the_status_line_names_the_level(self):
        self.assertIn("`<target> · <stage> · rigor <level> · <one-line state>`, the level `facts.rigor`'s", self.router)

    def test_the_card_reads_the_offer_and_always_writes(self):
        self.assertIn("While `facts.rigor_offer.first_run` holds", self.ref)
        self.assertIn('`header: "Rigor"`', self.ref)
        self.assertIn("One option per `facts.rigor_offer.levels` entry, `facts.rigor_offer.recommended` first", self.ref)
        self.assertIn("which stops this card asking again", self.ref)
        self.assertIn("its `Rigor` card comes before this turn offers any stage start", self.spine)

    def test_a_request_below_the_floor_writes_nothing(self):
        self.assertIn("A level outside `facts.rigor_offer.levels` is refused in plain words naming the floor", self.ref)
        self.assertIn("and nothing is written", self.ref)
        self.assertIn("one `--remove` per other `facts.rigor_offer.target_labels` entry", self.ref)
        self.assertIn("saying the repo has no usable rigor block", self.ref)
        self.assertIn("When `facts.rigor_offer.target_labels` is null, the target's labels were not read", self.ref)

    def test_a_label_naming_no_level_never_reaches_the_command(self):
        # SEC-3 (PR #199): only level-naming labels are removed; an unknown `rigor:*` one stays, said so.
        self.assertIn("A `rigor:*` label naming no level is never in `target_labels` and never goes into", self.ref)
        self.assertIn("other meaning its name, lowercased, is not `rigor:<level>`", self.ref)
        self.assertIn("naming no level stays on the target", self.ref)

    def test_a_failed_write_ends_the_card_for_the_run(self):
        self.assertIn("Either failure on the card's write ends the card for this run", self.ref)
        self.assertIn("unless its write already failed this run", self.ref)

    def test_the_write_is_edit_labels_on_rigor_labels_only_and_no_label_is_created(self):
        fences = re.findall(r"```bash\n(.*?)```", self.ref_path.read_text(encoding="utf-8"), re.S)
        self.assertEqual(len(fences), 1)
        self.assertIn("gh_persist.py edit-labels <owner/repo> <target> --add rigor:<level>", fences[0])
        self.assertIn("`LABEL_MISSING: <label>`", self.ref)
        self.assertIn("never create the label here", self.ref)
        for path in self.paths:
            self.assertNotIn("gh label create", path.read_text(encoding="utf-8"), path.name)
        brief = _flat(BRIEF.read_text(encoding="utf-8"))
        self.assertIn("- Rigor: <<a planner, resolver or evaluator stage: the level the coordinator read", brief)
        self.assertIn("Any other stage: drop this line, since its prep reads no level", brief)


if __name__ == "__main__":
    unittest.main()
