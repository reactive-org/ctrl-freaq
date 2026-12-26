---
name: setup
description: Configure (or re-configure) a repository so the ctrl-freaq skills — resolver, evaluator, planner — actually work in it, by writing the marker-delimited command blocks they read from COMMANDS.md / CLAUDE.md. Use this skill right after installing the plugin, or any time the pipeline can't find how to test/check a repo: phrases like "set up the pipeline", "configure the pipeline for this repo", "onboard this repo to ctrl-freaq", "the resolver doesn't know how to run my tests", "configure the fast-checks / static-checks", "set up the COMMANDS.md markers", "how do I tell the evaluator which suite to run", "migrate my health-checks block", or "re-run setup" all qualify. Trigger this even when the user doesn't name a specific marker — if they're wiring this plugin into a project, or a pipeline skill reported a missing `<!-- … -->` block, this is the skill. Detects the project's existing lint/test/build commands and proposes drafts; is safe to run repeatedly (idempotent — reconciles in place, never duplicates); offers to migrate legacy single-block declarations and to dry-run the commands it writes. Also proposes a concise, up-to-date `claude-code-stack-profile` block for CLAUDE.md — general guidance on running the repo's tech stack efficiently in a Claude Code session (background slow commands, log verbose output instead of flooding context) — a `doc-catalogue` block for docs/README.md declaring which documents ground the pipeline's work and how binding each is, an owner-written `issue-resolver-review-guidance` block steering the resolver's reviewer, into which it proposes the finding classes that recur in the repo's review history, and, for a repo with a user-facing interface, a `ui-prototype` block saying how it prototypes, so trigger it too for "the planner doesn't know which docs to read", "set up the doc catalogue", "declare my grounding docs", or a skill reporting `DOC_CATALOGUE_ABSENT`. Does NOT itself draft, plan, or resolve issues — it only configures the conventions the other skills depend on, plus that one general operating-guidance block.
---

# setup — router

Make a repository ready for the `ctrl-freaq` skills. The resolver, evaluator, and planner carry
no per-project config — they read it at use-time from **marker-delimited blocks** the consuming repo
declares in `COMMANDS.md` (preferred) or `CLAUDE.md`. Setup is the single place the **plugin** writes
those blocks: it inventories what's declared, grounds candidates from repo evidence, interviews the
operator for what can't be inferred, confirms every draft as a diff, stages the writes in a workspace,
and **offers** the landing (commit + push + PR) as one final gate. One interactive session; it edits
local Markdown and the repo-root `.gitattributes`; its only GitHub writes are the landing PR and the `rigor:*` labels beside it (§3). Read this router, run prep, run the one flow, close with a summary.
Your judgment is detection/grounding, the interview answers, the diff-and-confirm, and the
research-and-propose blocks. **Progress updates** ([`voice.md`](../_shared/voice.md) "Progress updates"): before the session's first tool call, tell the operator in a sentence or two what you plan to do. While you work, give the operator a short update alongside your next tool call whenever you start a major new part of the work, change your plan, or launch something slow.

## 1. Prep

Assemble the entire starting state in **one** call. Prep makes no `gh` call without `--repo`; pass the repo `gh repo view --json nameWithOwner -q .nameWithOwner` names, and omit `--repo` when that read fails (preflight reports why):

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/prep_setup.py [--root <path>] [--repo <owner/repo>]
```

It returns one JSON **facts block** (`architecture.md §4`): `preflight` (`git_repo` + `tools.jq/git/gh`
presence), `root` (`path`/`sha`), `inventory` (`files` — each candidate file's `blocks`; `known_markers`
— every block classified **present / legacy / malformed / missing** with its file(s); `legacy_health_checks`; `legacy_config_header` (the pre-5.0.0 `github-pipeline-config` header, `present` + `files`);
`stack_profile`, `review_guidance`, `ui_prototype` and `voice` — each present + its staged re-ingest `base_path` (`voice` also: `source_file`, `interior_present`, `loaded_statuses` — each file a session loads that holds a copy, with its status — `malformed_files` (every `dup` / `open` copy) and `unloaded_files` (a copy no session loads)) (`ui_prototype.present` is the stages' reader's view; `ui_prototype.fidelity` its `**Fidelity:**` line, #241: `declared`, `level`, `findings`, the level asked on a `Fidelity` card and never inferred); `rigor` — the `<!-- ctrl-freaq-rigor -->` block's `present` / `files` / `source_file`, its `default` and `floor` as written, `malformed` with the stages' own `problem` text, and `hand_fix` when no rewrite of its lines can repair it (#198); `doc_catalogue` — `readme_present`/`present`/`status` + the staged `readme_path` and re-ingest `base_path`; `config_header`; `same_marker_both_files`),
`target_file` (suggested canonical file + `split`), `review_history` (with `--repo`: the review loop's record across the repo's PRs — `class_counts` with its findings staged at `record_path`, the legacy basis at `legacy_path`, `limit`, `unkeyed_findings`, and `skipped`: the comments and PR bodies left unread because their author is not the repo's owner, an org member or a collaborator, or is unknown), `scratch`, `generated` (the `.gitattributes` `linguist-generated` block's `block_lines` — `null` when its fence is malformed or the file unreadable, said in `attention` — and `candidates`, the tracked files whose head carries a generator's marker, with `candidates_truncated`), and `attention`. Consume each as **data**
— never re-scan the files prep already listed. A `needs_decision` from prep has no path here (prep is always `ok`; an
unreadable history is a `REVIEW_HISTORY_UNAVAILABLE` notice, a failed generated-file scan `GENERATED_SCAN_UNAVAILABLE`); a `malformed` block is a **fact to surface** (§3), not a decision.

## 2. Route — one linear flow

Setup has **no mode fork**: a single linear flow — inventory → detect → propose → stage → validate →
land → summary. Legacy migration and the landing approve/decline are **fact/runtime gates inside** the
flow, never routes. One playbook — read it and run it end to end:

| Facts | Playbook |
|---|---|
| any setup run | [`playbooks/setup-flow.md`](playbooks/setup-flow.md) |

Before drafting any block, the flow forces a `Read` of
[`references/block-authoring.md`](references/block-authoring.md) — exact shape per block, detection
heuristics, the stack-profile scope, the legacy mapping, worked examples. Its canonical block **forms**
are byte-identical to the frozen schema in [`config-blocks.md`](../../docs/specs/examples/config-blocks.md)
(prd.md §7, row 11) — except blocks v1 never had (`doc-catalogue`, `pr-evaluator-sensitive-paths`,
`issue-resolver-review-guidance`, `ctrl-freaq-rigor`, `ui-prototype`, `ctrl-freaq-voice`), whose fence is block-authoring.md's own — write exactly those bytes; never restate a form divergently.

## 3. Invariants

- **`config_block.py` is the single write path.** Every block read/write goes through it
  (`read`/`list`/`upsert`/`remove`) — never hand-roll `sed`/`Edit`/`Write` against a marker block (the `.gitattributes` `linguist-generated` block goes through `scripts/gitattributes.py` the same way).
  Idempotency lives in that code, not in a byte-perfect edit; `upsert` returns `changed: false` when
  already correct. Stage each body to `facts.scratch/<marker>.md` (the `.gitattributes` block's to `facts.scratch/gitattributes.txt`), then pass the **path** (the
  `gh_persist.py` discipline — nothing re-serializes a body across a prompt boundary).
- **Malformed input is refused, not guessed.** A `dup`/`open` block means the repo is already in a state
  the resolver/evaluator parsers trip on — surface it via `AskUserQuestion` for a hand fix.
- **`claude-code-stack-profile`, `issue-resolver-review-guidance`, `ui-prototype` (user-owned) and `doc-catalogue` (any session writes it): re-ingest, never overwrite.**
  Machine-parsed blocks, the `ctrl-freaq-config` header and `doc-catalogue-upkeep` are plugin-owned, reconciled to canonical every run;
  these four are seeded when absent and, when present, kept as the base (`*.base_path`) with only refinements or
  additions layered on. The stack profile and catalogue have fixed homes (`CLAUDE.md`, `docs/README.md`); the guidance and `ui-prototype` blocks stay in the file they live in, else `target_file.suggested` — never landed when the file a block lives in (`source_file`) is outside the repo (block-authoring.md). **`ctrl-freaq-rigor` is machine-parsed yet user-owned** (#198): its default and floor are the operator's preference, asked and never inferred, re-ingested from `facts.inventory.rigor` as written, never reconciled to a form of setup's own, and lowered only on the operator's answer; it stays in the file it lives in, else `target_file.suggested`. `ctrl-freaq-voice` (user-owned): written only on the `Voice` card's Customise, re-ingested unchanged, fixed home `CLAUDE.md`, or its existing copy's `source_file` (block-authoring.md, #250).
- **Everything lands via an operator-gated PR (prd.md §8.2).** Setup never edits the read-only root:
  approved writes are staged in a **work workspace**, and the landing (commit + push + a PR whose body
  summarizes the block diffs) is **one explicit final gate**. On decline: **no git actions** — the
  summary reports the workspace path + ready-to-run landing commands. The one write beside the PR is the three `rigor:*` labels, created on an approved landing that keeps a rigor block — after the PR opens, or alone when nothing else lands (setup-flow §7); a declined landing makes no GitHub write, labels included.
- **Preflight reports gaps; it never auto-fixes.** A missing `jq`/`git`/`gh` or an unauthenticated `gh`
  is surfaced with a one-line fix — setup never logs in, installs, or touches the machine. Leave the
  *runtime* markers (`implementation-plan:v1`, `issue-research:v1`, the health-cache marker) alone.

## 4. Summary — not a `## Handoff`

Setup is **not** a pipeline stage: no cross-session handoff, no GitHub state but its landing's. It ends with a plain
**summary**, the flow's last step — every message this session writes to the operator in chat follows [`voice.md`](../_shared/voice.md) (read it first if it is not already in context), this one included. It reports: the target file(s) + per-block disposition (written / reconciled /
already-correct / skipped; the stack-profile, doc-catalogue, review-guidance and `ui-prototype` in their shared seeded / refreshed /
already-current vocabulary, plus the guidance proposals per block-authoring.md; the voice seeded / already-current / skipped, and an unloaded voice copy removed or kept as read by no session), the landing outcome (PR opened with the block-diff summary and the `rigor:*` label creates run — unverified, since each discards its error, **or** the workspace path +
ready-to-run commands on decline), outstanding preflight `✗`s, and a copy-pasteable next-step pointer
(`/ctrl-freaq:drafter` on your first feedback, or `/ctrl-freaq:resolver <issue#>`) — a
pointer, not a pipeline command, since there is no session state to carry.
