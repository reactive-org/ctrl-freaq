"""Unit tests for scripts/sensitive_paths.py — the `<!-- pr-evaluator-sensitive-paths -->` declaration
and its one matcher (#96). A real temp git origin+clone (tests/support/gitsandbox); no `gh` shim, the
module spawns only `git`.

Coverage: the block grammar; the glob table (exact, `*` crossing `/`, `*.tf` at depth, a trailing `/`,
a leading `/`, a case-sensitive miss, no match); absent and empty blocks; the self-edit rule against a
committed `base_rev` (add / edit / remove / move / break, an unrelated host edit, an unreadable base,
an absolute `@`-include host) and its `base_rev=None` fallback; a host reached outside the root, or out
and back in (SEC-1), which supplies no patterns and is reported `unparsed`; `changed_paths` (rename, deletion, a
missing base); `assess` (#97: an unparsed line, a `BaseReadError` and a failed fetch fold into `error`),
`changed_paths_since` (only the phase's files, no fetch) and `pattern_matches` agreeing with `match`.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import sensitive_paths  # noqa: E402
from tests.support import gitsandbox  # noqa: E402

SELF = sensitive_paths.SELF_EDIT_PATTERN


def _block(*entries):
    return "<!-- pr-evaluator-sensitive-paths -->\n%s<!-- /pr-evaluator-sensitive-paths -->\n" % "".join(
        line + "\n" for line in entries
    )


def _git(args, cwd):
    result = subprocess.run(["git"] + args, cwd=str(cwd), capture_output=True, encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), result.stderr))
    return result.stdout.strip()


class SandboxCase(unittest.TestCase):
    def setUp(self):
        self.origin = gitsandbox.mk_origin()
        self.addCleanup(self.origin.cleanup)
        self.clone = gitsandbox.mk_clone(self.origin)
        self.addCleanup(self.clone.cleanup)
        self.root = self.clone.path

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message="change"):
        _git(["add", "-A"], self.root)
        _git(["commit", "-q", "-m", message], self.root)
        return _git(["rev-parse", "HEAD"], self.root)

    def changed_since(self, base):
        return [p for p in _git(["diff", "--name-only", "--no-renames", base, "HEAD"], self.root).splitlines() if p]


class GrammarTests(unittest.TestCase):
    def test_pattern_with_and_without_reason_and_skipped_lines(self):
        entries = sensitive_paths.parse_entries([
            "- `.github/workflows/` — CI definitions",
            "  - `infra/*.tf`  ",
            "prose that is not an entry",
            "- infra/no-backticks",
            "",
        ])
        self.assertEqual(entries, [
            {"pattern": ".github/workflows/", "reason": "CI definitions"},
            {"pattern": "infra/*.tf", "reason": None},
        ])


class UnparsedEntryTests(unittest.TestCase):
    """A list item the matcher cannot read is reported, never silently dropped (#96: a typo must make
    the gate ask more, never less); prose lines in the block stay ignored."""

    def test_typoed_list_items_are_unparsed_and_prose_is_not(self):
        lines = [
            "- `.github/workflows/` — CI definitions",
            "- `infra/` - ascii hyphen instead of the em dash",
            "- infra/no-backticks",
            "* `deploy/`",
            "1. `ops/` — numbered",
            "---",
            "Paths below always need a person:",
            "",
        ]
        self.assertEqual(
            sensitive_paths.unparsed_entries(lines),
            [
                "- `infra/` - ascii hyphen instead of the em dash",
                "- infra/no-backticks",
                "* `deploy/`",
                "1. `ops/` — numbered",
            ],
        )
        self.assertEqual([e["pattern"] for e in sensitive_paths.parse_entries(lines)], [".github/workflows/"])


class MatchTableTests(SandboxCase):
    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", _block(
            "- `deploy.sh` — exact",
            "- `secrets/*` — star crosses slash",
            "- `*.tf` — any depth",
            "- `.github/workflows/` — folder",
            "- `/Makefile` — leading slash",
            "- `Docs/*` — case-sensitive",
        ))

    def match(self, path):
        return sensitive_paths.match(self.root, [path])

    def test_exact_path(self):
        self.assertEqual(self.match("deploy.sh"), [("deploy.sh", "deploy.sh")])

    def test_star_crosses_slash(self):
        self.assertEqual(self.match("secrets/a/b/key.pem"), [("secrets/*", "secrets/a/b/key.pem")])

    def test_extension_glob_at_depth(self):
        self.assertEqual(self.match("infra/prod/main.tf"), [("*.tf", "infra/prod/main.tf")])

    def test_trailing_slash_covers_nested_files(self):
        self.assertEqual(
            self.match(".github/workflows/sub/ci.yml"),
            [(".github/workflows/", ".github/workflows/sub/ci.yml")],
        )

    def test_leading_slash_is_stripped(self):
        self.assertEqual(self.match("Makefile"), [("/Makefile", "Makefile")])

    def test_case_sensitive_miss(self):
        self.assertEqual(self.match("docs/readme.md"), [])

    def test_no_match(self):
        self.assertEqual(self.match("src/app.py"), [])

    def test_brackets_are_a_character_class(self):
        self.write("CLAUDE.md", _block("- `app/[id]/page.tsx`", "- `web/[[]id]/page.tsx`"))
        self.assertEqual(sensitive_paths.match(self.root, ["app/[id]/page.tsx"]), [])
        self.assertEqual(
            sensitive_paths.match(self.root, ["web/[id]/page.tsx"]),
            [("web/[[]id]/page.tsx", "web/[id]/page.tsx")],
        )

    def test_folder_without_trailing_slash_matches_only_itself(self):
        self.write("CLAUDE.md", _block("- `infra`"))
        self.assertEqual(sensitive_paths.match(self.root, ["infra/main.tf", "infra"]), [("infra", "infra")])

    def test_dot_slash_prefix_is_not_normalized(self):
        self.write("CLAUDE.md", _block("- `./deploy.sh`"))
        self.assertEqual(sensitive_paths.match(self.root, ["deploy.sh"]), [])

    def test_pairs_follow_declaration_then_input_order(self):
        pairs = sensitive_paths.match(self.root, ["b.tf", "deploy.sh", "a.tf"])
        self.assertEqual(pairs, [("deploy.sh", "deploy.sh"), ("*.tf", "b.tf"), ("*.tf", "a.tf")])

    def test_read_declaration_reports_source_and_entries(self):
        declaration = sensitive_paths.read_declaration(self.root)
        self.assertTrue(declaration["present"])
        self.assertEqual(declaration["source"], "CLAUDE.md")
        self.assertEqual(declaration["entries"][0], {"pattern": "deploy.sh", "reason": "exact"})


class AbsentAndEmptyTests(SandboxCase):
    def test_absent_block_matches_nothing(self):
        self.assertEqual(sensitive_paths.match(self.root, ["anything", "CLAUDE.md"]), [])
        self.assertEqual(
            sensitive_paths.read_declaration(self.root),
            {"present": False, "source": None, "entries": [], "unparsed": []},
        )

    def test_empty_block_matches_nothing(self):
        self.write("CLAUDE.md", _block())
        self.assertEqual(sensitive_paths.match(self.root, ["anything"]), [])


class SelfEditTests(SandboxCase):
    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", "# Guide\n\n" + _block("- `infra/` — infrastructure"))
        self.base = self.commit("base")

    def match(self):
        return sensitive_paths.match(self.root, self.changed_since(self.base), base_rev=self.base)

    def test_add_block_where_base_had_none(self):
        self.write("CLAUDE.md", "# Guide\n")
        base = self.commit("drop")
        self.write("CLAUDE.md", "# Guide\n\n" + _block("- `x/`"))
        self.commit("add")
        pairs = sensitive_paths.match(self.root, self.changed_since(base), base_rev=base)
        self.assertEqual(pairs, [(SELF, "CLAUDE.md")])

    def test_edit_a_pattern(self):
        self.write("CLAUDE.md", "# Guide\n\n" + _block("- `infrastructure/` — infrastructure"))
        self.commit()
        self.assertEqual(self.match(), [(SELF, "CLAUDE.md")])

    def test_remove_block(self):
        self.write("CLAUDE.md", "# Guide\n")
        self.commit()
        self.assertEqual(self.match(), [(SELF, "CLAUDE.md")])

    def test_move_block_to_commands_md(self):
        self.write("CLAUDE.md", "# Guide\n")
        self.write("COMMANDS.md", _block("- `infra/` — infrastructure"))
        self.commit()
        self.assertEqual(self.match(), [(SELF, "CLAUDE.md"), (SELF, "COMMANDS.md")])

    def test_break_block_with_duplicate_marker(self):
        self.write("CLAUDE.md", "# Guide\n\n" + _block("- `infra/`") + "\n<!-- pr-evaluator-sensitive-paths -->\n")
        self.commit()
        self.assertEqual(self.match(), [(SELF, "CLAUDE.md")])

    def test_unrelated_edit_to_the_host_file_is_not_a_self_edit(self):
        self.write("CLAUDE.md", "# Guide, retitled\n\n" + _block("- `infra/` — infrastructure"))
        self.commit()
        self.assertEqual(self.match(), [])

    def test_patterns_still_match_beside_a_self_edit(self):
        self.write("CLAUDE.md", "# Guide\n\n" + _block("- `infra/` — infra"))
        self.write("infra/main.tf", "x\n")
        self.commit()
        self.assertEqual(self.match(), [(SELF, "CLAUDE.md"), ("infra/", "infra/main.tf")])

    # The rigor block (#198) is a self-edit pair too, on the same comparison, carrying its own marker.
    RIGOR = "<!-- ctrl-freaq-rigor -->\n- default: medium\n- floor: light\n<!-- /ctrl-freaq-rigor -->\n"

    def test_adding_the_rigor_block_is_a_self_edit(self):
        self.write("CLAUDE.md", "# Guide\n\n" + _block("- `infra/` — infrastructure") + "\n" + self.RIGOR)
        self.commit()
        self.assertEqual(self.match(), [(sensitive_paths.RIGOR_SELF_EDIT_PATTERN, "CLAUDE.md")])

    def test_editing_the_rigor_block_is_a_self_edit_and_unrelated_edits_are_not(self):
        self.write("COMMANDS.md", self.RIGOR)
        base = self.commit("rigor")
        self.write("COMMANDS.md", "# Commands\n\n" + self.RIGOR)
        unrelated = self.commit("retitle")
        self.assertEqual(sensitive_paths.match(self.root, self.changed_since(base), base_rev=base), [])
        self.write("COMMANDS.md", "# Commands\n\n" + self.RIGOR.replace("medium", "light"))
        self.commit("lower")
        self.assertEqual(
            sensitive_paths.match(self.root, self.changed_since(unrelated), base_rev=unrelated),
            [(sensitive_paths.RIGOR_SELF_EDIT_PATTERN, "COMMANDS.md")],
        )

    def test_both_blocks_changing_emit_the_declaration_pair_first(self):
        self.write("CLAUDE.md", "# Guide\n\n" + _block("- `x/`") + "\n" + self.RIGOR)
        self.commit()
        self.assertEqual(self.match(), [(SELF, "CLAUDE.md"), (sensitive_paths.RIGOR_SELF_EDIT_PATTERN, "CLAUDE.md")])

    # The ui-prototype block (#241) is the third self-edit pair: its `Fidelity:` line and reading prose set how a
    # build is design-checked, so a branch changing them forces the merge gate to ask.
    UI = "<!-- ui-prototype -->\n**Fidelity:** `arrangement`\nPrototypes live in `proto/`.\n<!-- /ui-prototype -->\n"

    def test_the_ui_prototype_marker_is_the_design_records(self):
        import design_record

        self.assertEqual(sensitive_paths.UI_PROTOTYPE_MARKER, design_record.BLOCK_MARKER)
        self.assertEqual(sensitive_paths.UI_PROTOTYPE_SELF_EDIT_PATTERN, "<!-- ui-prototype -->")

    def test_changing_the_ui_prototype_block_is_a_self_edit_and_unrelated_edits_are_not(self):
        self.write("COMMANDS.md", self.UI)
        base = self.commit("ui")
        self.write("COMMANDS.md", "# Commands\n\n" + self.UI)
        unrelated = self.commit("retitle")
        self.assertEqual(sensitive_paths.match(self.root, self.changed_since(base), base_rev=base), [])
        self.write("COMMANDS.md", "# Commands\n\n" + self.UI.replace("`arrangement`", "`state-text`"))
        self.commit("loosen")
        self.assertEqual(
            sensitive_paths.match(self.root, self.changed_since(unrelated), base_rev=unrelated),
            [(sensitive_paths.UI_PROTOTYPE_SELF_EDIT_PATTERN, "COMMANDS.md")],
        )

    def test_adding_the_ui_prototype_block_is_a_self_edit_after_the_other_two(self):
        self.write("CLAUDE.md", "# Guide\n\n" + _block("- `x/`") + "\n" + self.RIGOR + "\n" + self.UI)
        self.commit()
        self.assertEqual(
            self.match(),
            [
                (SELF, "CLAUDE.md"),
                (sensitive_paths.RIGOR_SELF_EDIT_PATTERN, "CLAUDE.md"),
                (sensitive_paths.UI_PROTOTYPE_SELF_EDIT_PATTERN, "CLAUDE.md"),
            ],
        )

    def test_without_a_base_a_changed_rigor_host_is_a_self_edit(self):
        self.write("COMMANDS.md", self.RIGOR)
        self.commit()
        self.assertEqual(
            sensitive_paths.match(self.root, ["COMMANDS.md"]),
            [(sensitive_paths.RIGOR_SELF_EDIT_PATTERN, "COMMANDS.md")],
        )

    def test_moving_the_block_into_an_absolute_include_is_a_self_edit(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        host = Path(outside.name).resolve() / "shared.md"
        host.write_text(_block("- `infra/` — infrastructure"), encoding="utf-8")
        self.write("CLAUDE.md", "# Guide\n\nSee @%s\n" % host)
        self.commit()
        self.assertEqual(self.match(), [(SELF, "CLAUDE.md")])

    def test_non_utf8_base_blob_raises(self):
        (self.root / "CLAUDE.md").write_bytes(b"\xff\xfe not utf-8\n")
        base = self.commit("binary host")
        self.write("CLAUDE.md", "# Guide\n")
        self.commit()
        with self.assertRaises(sensitive_paths.BaseReadError):
            sensitive_paths.match(self.root, self.changed_since(base), base_rev=base)

    def test_unreadable_base_raises(self):
        with self.assertRaises(sensitive_paths.BaseReadError):
            sensitive_paths.match(self.root, ["CLAUDE.md"], base_rev="0" * 40)

    def test_a_dotdot_include_outside_the_repo_is_unreached(self):
        outside = self.root.parent / ("%s-shared.md" % self.root.name)
        outside.write_text(_block("- `x/`"), encoding="utf-8")
        self.addCleanup(outside.unlink)
        self.write("CLAUDE.md", "See @../%s\n" % outside.name)
        declaration = sensitive_paths.read_declaration(self.root)
        self.assertEqual((declaration["present"], declaration["source"], declaration["entries"]), (False, None, []))
        self.assertEqual(len(declaration["unparsed"]), 1)
        self.assertIn(str(outside), declaration["unparsed"][0])

    def test_no_base_falls_back_to_the_head_host_path(self):
        self.assertEqual(sensitive_paths.match(self.root, ["CLAUDE.md"]), [(SELF, "CLAUDE.md")])
        self.assertEqual(sensitive_paths.match(self.root, ["README.md"]), [])

    def test_an_absolute_include_host_supplies_no_patterns_and_is_unparsed(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        host = Path(outside.name).resolve() / "shared.md"
        host.write_text(_block("- `deploy/`"), encoding="utf-8")
        self.write("CLAUDE.md", "# Guide\n\nSee @%s\n" % host)
        base = self.commit("include")
        host.write_text(_block("- `deploy/` — edited outside the repo"), encoding="utf-8")
        self.write("deploy/run.sh", "x\n")
        self.commit("touch deploy")
        pairs = sensitive_paths.match(self.root, self.changed_since(base), base_rev=base)
        self.assertEqual(pairs, [])
        self.assertEqual(len(sensitive_paths.read_declaration(self.root)["unparsed"]), 1)


class SymlinkHostTests(SandboxCase):
    """A host candidate that is a symlink reads as its in-repo target on both sides, so it compares
    like a plain file (`CLAUDE.md -> AGENTS.md` is a common layout)."""

    def setUp(self):
        super().setUp()
        self.write("AGENTS.md", "# Agents\n\n" + _block("- `infra/` — infrastructure"))
        os.symlink("AGENTS.md", str(self.root / "CLAUDE.md"))
        self.base = self.commit("symlinked host")

    def match(self):
        return sensitive_paths.match(self.root, self.changed_since(self.base), base_rev=self.base)

    def test_an_unchanged_symlinked_host_is_not_a_self_edit(self):
        self.write("src/app.py", "x = 1\n")
        self.commit()
        self.assertEqual(self.match(), [])

    def test_a_symlinked_host_is_not_reported_unreached(self):
        declaration = sensitive_paths.read_declaration(self.root)
        self.assertEqual((declaration["source"], declaration["unparsed"]), ("AGENTS.md", []))

    def test_an_absolute_alias_of_the_in_repo_host_is_not_reported_unreached(self):
        os.symlink(str((self.root / "AGENTS.md").resolve()), str(self.root / "COMMANDS.md"))
        declaration = sensitive_paths.read_declaration(self.root)
        self.assertEqual((declaration["source"], declaration["unparsed"]), ("AGENTS.md", []))

    def test_a_link_out_of_the_repo_is_named_by_its_repo_path(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        host = Path(outside.name).resolve() / "shared.md"
        host.write_text(_block("- `deploy/`"), encoding="utf-8")
        os.symlink(str(host), str(self.root / "COMMANDS.md"))
        [line] = sensitive_paths.read_declaration(self.root)["unparsed"]
        self.assertIn(" block in COMMANDS.md that ", line)

    def test_editing_the_block_behind_the_link_is_a_self_edit(self):
        self.write("AGENTS.md", "# Agents\n\n" + _block("- `ops/` — infrastructure"))
        self.commit()
        self.assertEqual(self.match(), [(SELF, "AGENTS.md")])

    def test_retargeting_the_link_to_another_block_is_a_self_edit(self):
        self.write("OTHER.md", _block("- `ops/`"))
        os.remove(str(self.root / "CLAUDE.md"))
        os.symlink("OTHER.md", str(self.root / "CLAUDE.md"))
        self.commit()
        self.assertIn((SELF, "CLAUDE.md"), self.match())

    def test_a_link_out_of_the_repo_supplies_no_patterns_and_is_unparsed(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        host = Path(outside.name).resolve() / "shared.md"
        host.write_text(_block("- `deploy/`"), encoding="utf-8")
        os.remove(str(self.root / "CLAUDE.md"))
        os.remove(str(self.root / "AGENTS.md"))
        os.symlink(str(host), str(self.root / "CLAUDE.md"))
        base = self.commit("link out")
        host.write_text(_block("- `deploy/` — edited outside the repo"), encoding="utf-8")
        self.write("deploy/run.sh", "x\n")
        self.commit()
        pairs = sensitive_paths.match(self.root, self.changed_since(base), base_rev=base)
        self.assertEqual(pairs, [])
        self.assertEqual(len(sensitive_paths.read_declaration(self.root)["unparsed"]), 1)

    def test_a_dangling_link_on_both_sides_is_not_a_self_edit(self):
        os.remove(str(self.root / "CLAUDE.md"))
        os.symlink("MISSING.md", str(self.root / "CLAUDE.md"))
        os.remove(str(self.root / "AGENTS.md"))
        base = self.commit("dangling")
        self.write("src/app.py", "x = 1\n")
        self.commit()
        self.assertEqual(sensitive_paths.match(self.root, self.changed_since(base), base_rev=base), [])

    def test_an_include_through_a_symlinked_directory_compares_unchanged(self):
        self.write("real/config.md", _block("- `x/`"))
        os.symlink("real", str(self.root / "docs"))
        self.write("COMMANDS.md", "See @docs/config.md\n")
        os.remove(str(self.root / "CLAUDE.md"))
        os.remove(str(self.root / "AGENTS.md"))
        base = self.commit("dir link")
        self.write("src/app.py", "x = 1\n")
        self.commit()
        self.assertEqual(sensitive_paths.match(self.root, self.changed_since(base), base_rev=base), [])


class OutAndBackHostTests(SandboxCase):
    """SEC-1: a host reached by a route that leaves the root and comes back in (a `..` symlink or
    include through the checkout's own directory name, or an absolute one) is content the PR commits.
    The patterns and the self-edit comparison read it through one discovery, so it can never put an
    empty declaration ahead of the real one unseen."""

    def setUp(self):
        super().setUp()
        self.write("docs/gate.md", _block("- `.github/workflows/` — CI"))
        self.write("CLAUDE.md", "# Guide\n\nSee @docs/gate.md\n")
        self.base = self.commit("base")
        self.write("x.md", _block())
        self.write(".github/workflows/ci.yml", "on: push\n")

    def assert_still_gated(self):
        self.commit("head")
        declaration = sensitive_paths.read_declaration(self.root)
        self.assertEqual(declaration["source"], "docs/gate.md")
        self.assertEqual([e["pattern"] for e in declaration["entries"]], [".github/workflows/"])
        self.assertEqual(len(declaration["unparsed"]), 1)
        self.assertIn("the in-repo read does not reach", declaration["unparsed"][0])
        self.assertNotIn(str(self.root), declaration["unparsed"][0])
        pairs = sensitive_paths.match(self.root, self.changed_since(self.base), base_rev=self.base)
        self.assertIn((".github/workflows/", ".github/workflows/ci.yml"), pairs)

    def test_a_dotdot_symlink_back_into_the_repo(self):
        os.symlink("../%s/x.md" % self.root.name, str(self.root / "COMMANDS.md"))
        self.assert_still_gated()

    def test_an_absolute_symlink_back_into_the_repo(self):
        os.symlink(str((self.root / "x.md").resolve()), str(self.root / "COMMANDS.md"))
        self.assert_still_gated()

    def test_a_dotdot_include_back_into_the_repo(self):
        self.write("COMMANDS.md", "See @../%s/x.md\n" % self.root.name)
        self.assert_still_gated()


class ChangedPathsTests(SandboxCase):
    def setUp(self):
        super().setUp()
        self.write("old.txt", "keep\n")
        self.write("gone.txt", "bye\n")
        self.commit("seed")
        _git(["push", "-q", "origin", "HEAD:main"], self.root)
        _git(["checkout", "-q", "-b", "feature"], self.root)

    def test_rename_lists_both_paths_and_deletion_is_listed(self):
        _git(["mv", "old.txt", "new.txt"], self.root)
        _git(["rm", "-q", "gone.txt"], self.root)
        self.commit("rename + delete")
        paths, merge_base, error = sensitive_paths.changed_paths(self.root, "main")
        self.assertIsNone(error)
        self.assertEqual(merge_base, _git(["rev-parse", "origin/main"], self.root))
        self.assertEqual(sorted(paths), ["gone.txt", "new.txt", "old.txt"])

    def test_non_utf8_git_output_returns_an_error_never_raises(self):
        def undecodable(root, base_ref, head="HEAD"):
            raise UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid continuation byte")

        original = sensitive_paths._changed_paths
        sensitive_paths._changed_paths = undecodable
        self.addCleanup(setattr, sensitive_paths, "_changed_paths", original)
        paths, merge_base, error = sensitive_paths.changed_paths(self.root, "main")
        self.assertEqual((paths, merge_base), ([], None))
        self.assertIn("not UTF-8", error)

    def test_missing_base_returns_an_error_never_raises(self):
        paths, merge_base, error = sensitive_paths.changed_paths(self.root, "no-such-branch")
        self.assertEqual((paths, merge_base), ([], None))
        self.assertIn("git fetch origin no-such-branch failed", error)


class RigorBlockChangedTests(SandboxCase):
    """#198: `rigor_block_changed` compares the branch with its merge base, never a phase's `--since` base."""

    RIGOR = "<!-- ctrl-freaq-rigor -->\n- default: %s\n<!-- /ctrl-freaq-rigor -->\n"

    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", "# Guide\n" + self.RIGOR % "full")
        self.commit("seed")
        _git(["push", "-q", "origin", "HEAD:main"], self.root)
        _git(["checkout", "-q", "-b", "feature"], self.root)

    def test_a_block_lowered_in_an_earlier_phase_is_still_changed(self):
        # The PR #199 cold-read case: phase 1 lowers the block; phase 2's `--since` base already holds it,
        # so the per-pass self-edit pair no longer fires, but the branch-wide comparison still does.
        self.write("CLAUDE.md", "# Guide\n" + self.RIGOR % "light")
        phase_base = self.commit("phase 1 lowers the block")
        self.write("src/app.py", "x = 1\n")
        self.commit("phase 2")
        self.assertEqual(sensitive_paths.assess(self.root, since=phase_base)["matches"], [])
        self.assertEqual(sensitive_paths.rigor_block_changed(self.root, "main"), ("branch", None))

    def test_a_base_that_changed_the_block_after_the_cut_is_changed(self):
        # `main` raises the block after the branch was cut; the branch never syncs, so its block is the older
        # one. The merge base sees no change; the base tip does.
        self.write("src/app.py", "x = 1\n")
        self.commit("branch work")
        _git(["checkout", "-q", "main"], self.root)
        self.write("CLAUDE.md", "# Guide\n" + self.RIGOR % "medium")
        self.commit("main changes the block")
        _git(["push", "-q", "origin", "HEAD:main"], self.root)
        _git(["checkout", "-q", "feature"], self.root)
        self.assertEqual(sensitive_paths.rigor_block_changed(self.root, "main"), ("base", None))
        # Once the branch has the base's block (a sync), nothing differs.
        _git(["merge", "-q", "--no-edit", "origin/main"], self.root)
        self.assertEqual(sensitive_paths.rigor_block_changed(self.root, "main"), (False, None))

    def test_an_unchanged_block_is_not_changed(self):
        self.write("CLAUDE.md", "# Guide, reworded\n" + self.RIGOR % "full")
        self.write("src/app.py", "x = 1\n")
        self.commit()
        self.assertEqual(sensitive_paths.rigor_block_changed(self.root, "main"), (False, None))

    def test_an_uncommitted_change_counts(self):
        # The block is read from the working tree, so the comparison is too.
        self.write("CLAUDE.md", "# Guide\n" + self.RIGOR % "medium")
        self.assertEqual(sensitive_paths.rigor_block_changed(self.root, "main"), ("branch", None))

    def test_a_failed_fetch_is_an_error(self):
        changed, error = sensitive_paths.rigor_block_changed(self.root, "no-such-branch")
        self.assertFalse(changed)
        self.assertIn("git fetch origin no-such-branch failed", error)


class AssessTests(SandboxCase):
    """`assess` (#97) — the merge gate's read, lifted out of prep_evaluator so blast_radius.py runs the
    same function: every failed read folds into `error`, never raised."""

    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", _block("- `infra/`"))
        self.write("a.txt", "a\n")
        self.commit("seed")
        _git(["push", "-q", "origin", "HEAD:main"], self.root)
        _git(["checkout", "-q", "-b", "feature"], self.root)

    def test_a_match_over_the_cumulative_range(self):
        self.write("infra/main.tf", "x\n")
        self.commit()
        fact = sensitive_paths.assess(self.root, base_ref="main")
        self.assertIsNone(fact["error"])
        self.assertEqual(fact["paths"], ["infra/main.tf"])
        self.assertEqual(fact["matches"], [{"pattern": "infra/", "path": "infra/main.tf"}])
        self.assertEqual(fact["base"], _git(["rev-parse", "origin/main"], self.root))

    def test_an_unparsed_line_is_an_error(self):
        self.write("CLAUDE.md", _block("- `infra/`", "- infra/no-backticks"))
        self.commit()
        fact = sensitive_paths.assess(self.root, base_ref="main")
        self.assertIn("unreadable declaration", fact["error"])
        self.assertIn("infra/no-backticks", fact["error"])

    def test_a_base_read_error_is_an_error(self):
        original = sensitive_paths.match

        def failing(root, changed, base_rev=None):
            raise sensitive_paths.BaseReadError("base deadbeef is not a readable commit")

        sensitive_paths.match = failing
        self.addCleanup(setattr, sensitive_paths, "match", original)
        self.write("b.txt", "b\n")
        self.commit()
        fact = sensitive_paths.assess(self.root, base_ref="main")
        self.assertEqual(fact["error"], "base deadbeef is not a readable commit")
        self.assertEqual(fact["matches"], [])

    def test_a_failed_fetch_is_an_error(self):
        fact = sensitive_paths.assess(self.root, base_ref="no-such-branch")
        self.assertIn("git fetch origin no-such-branch failed", fact["error"])
        self.assertEqual((fact["paths"], fact["base"], fact["matches"]), ([], None, []))
        self.assertTrue(fact["present"])

    def test_exactly_one_range(self):
        with self.assertRaises(ValueError):
            sensitive_paths.assess(self.root)
        with self.assertRaises(ValueError):
            sensitive_paths.assess(self.root, base_ref="main", since="HEAD")

    def test_since_lists_only_the_phase_and_never_fetches(self):
        self.write("before.txt", "1\n")
        phase_base = self.commit("an earlier phase")
        self.write("infra/net.tf", "2\n")
        self.commit("this phase")
        # A broken origin proves no fetch runs: changed_paths would fail on it.
        _git(["remote", "set-url", "origin", str(self.root / "no-such-remote")], self.root)
        paths, merge_base, error = sensitive_paths.changed_paths_since(self.root, phase_base)
        self.assertIsNone(error)
        self.assertEqual((paths, merge_base), (["infra/net.tf"], phase_base))
        fact = sensitive_paths.assess(self.root, since=phase_base)
        self.assertEqual(fact["matches"], [{"pattern": "infra/", "path": "infra/net.tf"}])

    def test_since_an_unknown_rev_is_an_error(self):
        paths, merge_base, error = sensitive_paths.changed_paths_since(self.root, "no-such-rev")
        self.assertEqual((paths, merge_base), ([], None))
        self.assertIn("git merge-base HEAD no-such-rev failed", error)

    def test_pattern_matches_agrees_with_match(self):
        paths = ["infra/a.tf", "infra", "x/infra/b", "a.txt"]
        for pattern in ("infra/", "/infra/", "*.tf", "infra", "a.txt"):
            self.write("CLAUDE.md", _block("- `%s`" % pattern))
            matched = [path for _p, path in sensitive_paths.match(self.root, paths)]
            self.assertEqual(
                matched, [path for path in paths if sensitive_paths.pattern_matches(pattern, path)], pattern
            )


class AssessPathsTests(SandboxCase):
    """`assess_paths` (#289): `assess`'s declaration-and-match half over paths the caller holds — the files a conflict's
    resolution wrote, read once against each side of the merge."""

    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", _block("- `infra/`"))
        self.write("infra/a.tf", "a\n")
        self.commit("seed")
        _git(["push", "-q", "origin", "HEAD:main"], self.root)
        _git(["checkout", "-q", "-b", "feature"], self.root)

    def test_it_is_assess_for_the_same_paths(self):
        self.write("infra/main.tf", "x\n")
        self.write("CLAUDE.md", _block("- `infra/`", "- `docs/`"))
        self.commit()
        whole = sensitive_paths.assess(self.root, base_ref="main")
        part = sensitive_paths.assess_paths(self.root, whole["paths"], whole["base"])
        self.assertEqual(len(whole["matches"]), 2)
        self.assertEqual(part, {key: whole[key] for key in ("present", "source", "patterns", "matches", "error")})
        self.assertEqual(sensitive_paths.assess_paths(self.root, ["infra/a.tf"], whole["base"])["matches"][-1],
                         {"pattern": "infra/", "path": "infra/a.tf"})

    def _resolved(self, pr, base, resolution):
        """Merge a base whose `CLAUDE.md` is `base` into a PR whose is `pr`, resolved to `resolution`: both parents."""
        self.write("CLAUDE.md", pr)
        before = self.commit("pr")
        _git(["checkout", "-q", "-B", "base-work", "origin/main"], self.root)
        self.write("CLAUDE.md", base)
        tip = self.commit("base")
        _git(["checkout", "-q", "feature"], self.root)
        subprocess.run(["git", "merge", "--no-ff", "--no-commit", tip], cwd=str(self.root), capture_output=True)
        self.write("CLAUDE.md", resolution)
        self.commit("merge")
        return before, tip

    def _self_edits(self, revs):
        return [[m["path"] for m in sensitive_paths.assess_paths(self.root, ["CLAUDE.md"], rev)["matches"]
                 if m["pattern"] == SELF] for rev in revs]

    def test_a_block_dropped_from_either_parent_is_a_match(self):
        block, wider = _block("- `infra/`"), _block("- `infra/`", "- `docs/`")
        # The base widened the block and the resolution lost it; then the PR did.
        self.assertEqual(self._self_edits(self._resolved("pr\n" + block, "base\n" + wider, "both\n" + block)),
                         [[], ["CLAUDE.md"]])
        _git(["checkout", "-q", "-B", "feature", "origin/main"], self.root)
        self.assertEqual(self._self_edits(self._resolved("pr\n" + wider, "base\n" + block, "both\n" + block)),
                         [["CLAUDE.md"], []])

    def test_a_block_neither_side_touched_is_no_match(self):
        block = _block("- `infra/`")
        self.assertEqual(self._self_edits(self._resolved("pr\n" + block, "base\n" + block, "both\n" + block)), [[], []])

    def test_a_failed_read_is_an_error(self):
        self.assertIn("not a readable commit", sensitive_paths.assess_paths(self.root, ["a"], "1" * 40)["error"])
        self.write("CLAUDE.md", _block("- `infra/`", "- infra/no-backticks"))
        fact = sensitive_paths.assess_paths(self.root, ["infra/a.tf"], _git(["rev-parse", "HEAD"], self.root))
        self.assertIn("unreadable declaration", fact["error"])
        self.assertIn({"pattern": "infra/", "path": "infra/a.tf"}, fact["matches"])


if __name__ == "__main__":
    unittest.main()
