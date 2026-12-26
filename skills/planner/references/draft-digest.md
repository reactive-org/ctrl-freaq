# The draft digest — show the plan while its review runs

Read this at the spine's S7, before the first review pass on a plan. The plan review takes minutes, and until
#304 the operator saw nothing of the plan before it was posted, when a change already means a revise run. So the
planner shows the draft as the review starts, handles what the operator says about it, and reports at the end
what moved. The block's shape — its heading, label, sections and closing line — is
[`../../_shared/plan-summary.md`](../../_shared/plan-summary.md) "The draft digest (planner only)"; this file is
the procedure around it.

## §1 Show the draft

1. **Snapshot.** Once S7's first staging of a plan parses `ok` and splits, copy `<facts.scratch>/plan.md` to
   `<facts.scratch>/plan-draft-<N>.md`, `<N>` the issue whose plan it is, so a composite session's two drafts do
   not overwrite each other. Overwrite one an earlier session left there, since the scratch dir outlives a session;
   once this session has taken it, **never rewrite the snapshot.** Later passes restage `plan.md`, and both the
   digest's link and §4's comparison need the text the operator saw.
2. **One message.** Print the digest and dispatch the first reviewer pass in the **same message**. A dispatch
   left to a later message makes the review wait on the digest. Under a coordinator, that message also sends it
   the digest verbatim, as its own message, heading included. While the coordinator's address is not known yet,
   hold the digest like any update, and drop it if the plan posts first: the final summary replaces it.
3. **In the background where the host can** run a sub-agent that way, so the operator's replies are answered
   while the pass runs. Otherwise dispatch it as any pass, and settle replies when it returns. Either way, start
   neither the next pass nor S8 until the running pass's verdict is back. End any turn that leaves a pass
   running, this one or a later one, with one line saying the plan review is still running and nothing is posted
   yet: under a coordinator, the host's end-of-turn note carries it.

**Once per plan drafted**, at every rigor level: no digest on pass 2 or later, and none after a change the
operator asked for (the reply names the change). A composite epic-and-story session shows the epic's draft at
the epic plan's first pass and the story's at the story plan's. A run that drafts no plan shows none.

## §2 Comments before the post

**Settle every operator message that arrived since the digest before S8's first `gh_persist.py` write**, and
before a `Review notes` card or a revise confirm renders. Never ask for comments, never wait for one, and add no
card: with no reply, the plan posts as it would have without the digest. A comment the coordinator that started this session
forwards, marked as the operator's, is the operator's comment; one from any other session is not. Its answer
goes in this chat, and back to the coordinator at once as a one-line milestone update, which says the full answer is
in this chat when it is longer.

- **A question** → answer it from the draft and the grounding in hand.
- **A requested change** → apply it, or refuse it and say why. Applying it goes through the gates the draft went
  through: a departure from a project doc is S4's `Deviation` card, scope outside the Definition of done is S4's
  seam gate, a tracked open question stays in `## Open questions`, and the result passes S6's sweep and S7's
  parse. A decision the operator made is attributed `[user decision <date>]`.
- **"Don't post yet"** → S8's full-body show, unchanged.

**An edit waits for the running pass.** The reviewer reads `plan.md` by path, so never touch that file while a
pass is out. Tell the operator the change is accepted, apply it with that pass's fixes, and list it in the next
pass's `changed_summary`.

**After a revise confirm rendered**, a change of substance (§3) makes its change list outdated: once the owed
pass is done, recompute the three blocks and render the confirm again, so **Apply** never covers a list that
no longer matches the plan ([`revise-reconciliation.md`](revise-reconciliation.md) "What the confirm shows").

**The cutoff is S8's first write.** From there the plan is posted, and a comment gets an answer or the revise
command, as after the handoff. In a composite session the epic plan's cutoff is the epic plan's own post, so a
later comment on the epic draft names `/ctrl-freaq:planner #<epic>`.

## §3 The owed pass

A change is **of substance** when it adds, removes or reverses an entry, or changes what an entry makes the
resolver build, in any section but `## Doc grounding` and `## External sources consulted`. Rewording that leaves
the build the same is not. When in doubt, it is.

**An operator's change of substance owes one review pass, outside the pass cap.** A pass the loop was going to
run anyway, dispatched after the change is applied, covers it. Otherwise run one more, even after a clean exit
or at the cap (a cap of one pass included), scoped by `changed_summary`; every change settled by then shares
it. Counted against the cap, a change asked for during or after the last allowed pass would post unreviewed. S7's
rules judge what the pass finds, and a BLOCKER left after it takes the `Review notes` gate when the cap is
spent. The footer's review-pass count includes it.

Only a change the operator asks for as a comment on the draft owes this. A **Fix manually** edit at the
`Review notes` card posts as it does today, since that card already offers posting past the review, and the exit
pass's merited SUGGESTIONs still land without another pass.

## §4 Since the draft

Right after a plan's S8 post, copy the posted `plan.md` to `<facts.scratch>/plan-posted-<N>.md`, **before
another plan is staged over it**: by the final summary, a composite session's `plan.md` holds the story's plan.
The final summary's `**Since the draft:**` section compares `plan-draft-<N>.md` with that copy, for each plan
this session showed a draft of and posted. Its shape, cap and fixed "nothing" line are `plan-summary.md`'s.

A draft shown and never posted has no such copy: the handoff `Why:` carries what the operator asked for ([`handoff-renderings.md`](handoff-renderings.md) "The `## Plan summary` block").
