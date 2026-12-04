// The pipeline board (#116, #156): a read-only view of the coordinator prep's facts. It reads the
// feed file each `prep_coordinator.py` run writes (never the tool's stdout), draws two surfaces and
// one status line, and keeps a small log of the stage changes it saw. The `ctrl-freaq-overview`
// pane is the #116 text board, on every surface and style. The `ctrl-freaq-board` band above the
// chat input draws Metro Wave — one `Svg` from the pure `metro-wave.ts`, its lanes divided by a hairline,
// a tooltip on every run and a hover legend in its top-right corner (#180), beside a column of line labels
// whose hover cards share each line's hover scope with its overview row (#157) — on Desktop, with
// `boardStyle` at its default `metro` and the prep's `history` read, and a one-line summary wherever
// else the engine raises the band. Each pipeline stage session's start is recorded as a sighting in
// `$.store` (#157), and the band starts that stage's segment there. It writes nothing to GitHub or
// the repository: the only `$` namespaces it calls are ui, store, fs.read, model.complete and
// command, and an offline scan in tests/test_prep_coordinator.py pins that. The overview pane also lists
// each issue's plan phases from the detail files the prep writes (#215), the first unshipped one expanded
// and, while it is active, a generated paragraph cached in `$.store` under `phase:` keys, each entry fresh per
// prompt version, plan version and phase (#223). Every decision lives in the pure `board-model.ts`; this
// module only calls the host around it.
//
// A resolver session draws into the same pane (#272): each `prep_resolver.py` run writes its own feed, and the
// pane then shows that one issue's resolver layout — its PR, the phase list, the phase and review round in hand
// (from the context ledger `phase_review.py context` appends to) and each shipped phase's waiting threads (from
// the feed and each phase review's `waiting.json`) — re-read after each of those three scripts. The band draws
// its one-line summary there, never Metro Wave. The pane shows the last feed read, coordinator or resolver.
import type { Elements, EngineInterface, Register } from 'claude-code'

import {
  bandText,
  boardKey,
  boardModel,
  commandIssue,
  emptyLog,
  expandedPhase,
  feedPath,
  GLYPH,
  isPhaseFile,
  isSighting,
  isPhaseWaiting,
  isResolverFeed,
  issueUrl,
  LEDGER_FILE,
  ledgerNow,
  normalisePhaseFile,
  observe,
  ORIENTATION_PREFIX,
  orientationRequest,
  paneRows,
  PHASE_PREFIX,
  phaseCacheKey,
  phaseDetailPath,
  phaseEntryOf,
  phaseLayout,
  phaseLine,
  phaseListLines,
  phaseParagraphKey,
  phasePlanPath,
  phaseRequest,
  phaseSummary,
  plainText,
  parseLedger,
  pauseCommandPhase,
  RESOLVER_SCRIPT,
  resolverBandText,
  resolverModel,
  resolverPaneRows,
  resolverStatusText,
  resolverTrigger,
  SCRIPT,
  sha256Hex,
  SIGHTING_PREFIX,
  SIGHTING_TTL_DAYS,
  sightingKey,
  sightingOf,
  staleCacheEntry,
  statusText,
  waitingPath,
} from './board-model.ts'
import type {
  BoardLog,
  Envelope,
  LedgerNow,
  PhaseEntry,
  PhaseFile,
  PhaseView,
  PhaseWaiting,
  ResolverBoard,
  ResolverFeed,
  Row,
  Sighting,
  Waiting,
} from './board-model.ts'
import { CARD_BORDER, lineKey, metroWave } from './metro-wave.ts'
import type { Wave, WaveFrame, WaveRow } from './metro-wave.ts'

const PANE = 'ctrl-freaq-overview'
const OVERVIEW_COMMAND = 'ctrl-freaq-overview'
const BAND_COMMAND = 'ctrl-freaq-board'

type Orientation = { sha: string; text?: string; failed?: boolean }
// A phase paragraph's cache entry (#215): fresh only while `key` is `phaseParagraphKey`'s
// `v<prompt version>:<plan_sha256>:<phase>` (#223).
type PhaseParagraph = { key: string; text?: string; failed?: boolean }

// What the pane and band draw: the last feed read, the coordinator's envelope or a resolver's (#272) with the
// model built from it and the files beside it at that read.
type View = { kind: 'coordinator'; envelope: Envelope } | { kind: 'resolver'; feed: ResolverFeed; board: ResolverBoard }

// Module state, by design: the last view drawn, the panes opened this session, whether the
// operator hid the pane (Hide, Esc or `/ctrl-freaq-overview`), so a later prep run does not reopen
// it, and whether they hid the band (`/ctrl-freaq-board`, its only show and hide). A reload starts
// them over; the next prep run refills them.
let current: View | null = null
// The resolver session's own state (#272): the last resolver feed path and its issue, which the context and
// pause triggers re-read from; whether this session has seen a context run (only then is the ledger beside the
// feed this session's: prep runs before the session's first `--new-session` reading); the phases whose `pause`
// it saw run since the last full prep that counted them (only their waiting files count, and a later prep's own
// count is newer); and the last non-null rigor, waiting baseline and worktree path, which a `--refresh` feed
// reports as null. A feed at another path starts all of it over.
let resolverFeed: string | null = null
let resolverIssue: number | undefined
let ledgerTrusted = false
const pauseSeen = new Set<number>()
let carried: { issue: number; rigor: string | null; baseline: PhaseWaiting | null; workspace: string | null } | null = null
// The sightings as they stood when `current` was read, so a session that starts between prep runs
// changes nothing the band draws until the next one; and this session's folder, a sighting's repo.
let sightings: Sighting[] = []
let sessionCwd: string | undefined
// Metro Wave's frozen frame per board key (#157), taken at each feed read with the board log as it stood
// then, and the band's last drawing keyed by the frame's time and the band's width: every render between
// prep runs hands the band the same `source`, so its SMIL motion runs on unrestarted. Only a width change
// rebuilds it, `elapsedSeconds` into the frame.
const frames = new Map<string, WaveFrame>()
let bandLog: BoardLog | null = null
let bandMemo: { key: string; wave: Wave | null } | null = null
let hidden = false
let bandHidden = false
const opened = new Set<string>()
const inFlight = new Set<string>()
// Each issue's phase detail file as the last feed read found it (#215), with the `sha256` it was read at:
// a render never touches disk for the list. An issue whose view is null, or whose file failed to read or
// failed the shape guard, has no entry and draws its counts line.
let phaseFiles = new Map<number, { sha: string; file: PhaseFile }>()

// Every issue the envelope gives a phase view: the target of a single-issue run, else each epic story.
const phaseViews = (envelope: Envelope): Map<number, PhaseView> => {
  const views = new Map<number, PhaseView>()
  if (envelope.epic) {
    for (const story of envelope.epic.stories) if (story.phase_view) views.set(story.number, story.phase_view)
  } else if (envelope.unit?.phase_view) {
    views.set(envelope.target.number, envelope.unit.phase_view)
  }
  return views
}

// The next phase snapshot: each detail file whose hash moved is read again, the rest kept, an issue whose
// view is gone dropped. A read, hash or guard failure drops that issue alone; the feed read goes on. It
// returns a new map, which the caller swaps in with `current`, so a render never pairs one run's envelope
// with another run's files.
const readPhaseFiles = async (
  $: EngineInterface,
  views: Map<number, PhaseView>,
  feed: string,
): Promise<Map<number, { sha: string; file: PhaseFile }>> => {
  const next = new Map<number, { sha: string; file: PhaseFile }>()
  for (const [n, view] of views) {
    const kept = phaseFiles.get(n)
    if (kept?.sha === view.sha256) {
      next.set(n, kept)
      continue
    }
    try {
      // Every file sits at a fixed `/tmp` path. The detail file must be the one the prep writes beside this
      // feed, and its bytes the ones the feed hashed, so its `plan_sha256` (which the paragraph's plan-text
      // check reads) is the prep's own.
      if (view.path !== phaseDetailPath(feed, n)) {
        $.ui.log(`pipeline-board: ${view.path} is not #${n}'s phase file beside ${feed}; drawing its counts line`, { to: 'debug' })
        continue
      }
      const text = await $.fs.read(view.path)
      if ((await sha256Hex(text)) !== view.sha256) {
        $.ui.log(`pipeline-board: ${view.path} does not match its sha256; drawing its counts line`, { to: 'debug' })
        continue
      }
      // A detail file an older prep wrote says `after: 'pause'`; it reads as `highlight` (#257).
      const file: unknown = normalisePhaseFile(JSON.parse(text))
      // The plan text the paragraph reads must be the sibling the prep writes beside the detail file.
      if (!isPhaseFile(file) || file.issue !== n || file.plan_path !== phasePlanPath(view.path, n)) {
        $.ui.log(`pipeline-board: ${view.path} is not a phase detail file for #${n}; drawing its counts line`, { to: 'debug' })
        continue
      }
      next.set(n, { sha: view.sha256, file })
    } catch (err) {
      $.ui.log(`pipeline-board: phase file for #${n} not read (${String(err)}); drawing its counts line`, { to: 'debug' })
    }
  }
  return next
}

// Metro Wave draws once every line it needs has its `history` read: a null one draws the band's summary.
const historyReady = (envelope: Envelope): boolean =>
  envelope.epic
    ? envelope.epic.stories.every(story => Array.isArray(story.history))
    : Array.isArray(envelope.unit?.history)

// The operator's hide, from the Hide button or `/ctrl-freaq-overview`: hidden for the rest of the session.
const hidePane = async ($: EngineInterface): Promise<void> => {
  hidden = true
  await $.ui.close({ id: PANE })
}

const openArgs = (view: View | null, focus: boolean) => ({
  id: PANE,
  title: view === null
    ? 'ctrl-freaq-overview'
    : `ctrl-freaq-overview · #${view.kind === 'coordinator' ? view.envelope.target.number : view.board.number}`,
  // Every caller runs after a feed read swaps `phaseFiles` in with `current`, so the two are one run's.
  rows: view?.kind === 'resolver' ? resolverPaneRows(view.board) : paneRows(view?.envelope ?? null, phaseFiles),
  closeOnEscape: true as const,
  ...(focus ? { focus: true as const } : {}),
})

// Opens the pane the first time a board key's feed is read, unless the operator hid it.
const openOnce = async ($: EngineInterface, key: string): Promise<void> => {
  if (opened.has(key)) return
  opened.add(key)
  if (hidden) return
  const shown = await $.ui.open(openArgs(current, false))
  if (!shown.isPlaced) $.ui.toast('Pipeline overview ready: run /ctrl-freaq-overview to show it')
}

/**
 * One resolver read (#272): the feed at `path`, its phase detail file, and — beside the feed — the ledger once a
 * context run was seen and each seen phase's waiting file. A feed that fails its guard keeps the last view; a
 * ledger or waiting file that cannot be read or fails its guard is skipped, never drawn. `read` is `switch` for a
 * prep at a new path or issue, which becomes the session's resolver feed — starting the session state over —
 * only once its feed reads and passes the guard; `prep` for a prep at the same feed, whose own waiting counts are
 * newer than any pause seen before it; `reread` for a context or pause run. A command that names the script with
 * no issue argument and no `--scratch-dir` (`sed -n 1p prep_resolver.py 2>&1`) reads nothing; one that names an
 * issue in prep form switches only when that issue's scratch holds an ok resolver feed for it.
 */
async function readResolver(
  $: EngineInterface,
  path: string,
  issue: number | undefined,
  read: 'switch' | 'prep' | 'reread',
): Promise<void> {
  const feed: unknown = JSON.parse(await $.fs.read(path))
  if (!isResolverFeed(feed, issue)) {
    $.ui.log(`pipeline-board: ${path} holds no ok resolver envelope for this issue; the board keeps its last state`, { to: 'debug' })
    return
  }
  if (read === 'switch') {
    // Another scratch dir: its ledger and waiting files are not this session's until seen again.
    resolverFeed = path
    resolverIssue = issue
    ledgerTrusted = false
    pauseSeen.clear()
    carried = null
  } else if (read === 'prep' && feed.phase_waiting) {
    // This prep read the threads after every pause seen so far: its count is the newer one for each phase it
    // counts. A `--refresh` feed counts none (its `phase_waiting` is null), so a seen pause stays newer.
    for (const p of feed.phase_waiting.phases) pauseSeen.delete(p.phase)
  }
  const n = feed.target.number
  if (carried?.issue !== n) carried = { issue: n, rigor: null, baseline: null, workspace: null }
  if (feed.rigor?.level) carried.rigor = feed.rigor.level
  if (feed.phase_waiting) carried.baseline = feed.phase_waiting
  if (feed.workspace?.path) carried.workspace = feed.workspace.path
  const views = new Map<number, PhaseView>()
  if (feed.phase_view) views.set(n, feed.phase_view)
  const files = await readPhaseFiles($, views, path)
  const dir = path.slice(0, path.lastIndexOf('/') + 1)
  let ledger: LedgerNow | null = null
  if (ledgerTrusted) {
    try {
      ledger = ledgerNow(parseLedger(await $.fs.read(`${dir}${LEDGER_FILE}`)))
    } catch (err) {
      $.ui.log(`pipeline-board: no context ledger beside ${path} (${String(err)})`, { to: 'debug' })
      ledger = ledgerNow([])
    }
  }
  const waits = new Map<number, Waiting>()
  for (const phase of pauseSeen) {
    const file = waitingPath(path, phase)
    try {
      const value: unknown = JSON.parse(await $.fs.read(file))
      if (isPhaseWaiting(value, phase)) waits.set(phase, value)
      else $.ui.log(`pipeline-board: ${file} is not phase ${phase}'s waiting count; the feed's count stands`, { to: 'debug' })
    } catch (err) {
      $.ui.log(`pipeline-board: ${file} not read (${String(err)}); the feed's count stands`, { to: 'debug' })
    }
  }
  const board = resolverModel({
    feed,
    file: files.get(n)?.file ?? null,
    ledger,
    waits,
    rigor: carried.rigor,
    baseline: carried.baseline,
    workspace: carried.workspace,
  })
  $.ui.status(resolverStatusText(board))
  phaseFiles = files
  current = { kind: 'resolver', feed, board }
  await openOnce($, `${feed.repo}#${n}`)
  $.ui.invalidate('ui.render')
}

/**
 * A resolver script's Bash call (#272): its prep reads the feed it names and makes that the session's resolver
 * feed; a context reading or a phase review's `pause` re-reads from that feed, and does nothing before one. The
 * match is on the command text, before any `$` call or await.
 */
function resolverRun($: EngineInterface, command: string, run: () => Promise<unknown>): Promise<unknown> {
  const trigger = resolverTrigger(command)
  if (trigger === null) return run()
  const path = trigger === 'prep' ? feedPath(command, RESOLVER_SCRIPT) : undefined
  const issue = trigger === 'prep' ? commandIssue(command, RESOLVER_SCRIPT) : undefined
  const phase = trigger === 'pause' ? pauseCommandPhase(command) : undefined
  return (async () => {
    const ran = await run()
    try {
      if (trigger === 'prep') {
        if (path === undefined) {
          $.ui.log('pipeline-board: no feed path in that resolver prep command; the board keeps its last state', { to: 'debug' })
          return ran
        }
        await readResolver($, path, issue, path !== resolverFeed || issue !== resolverIssue ? 'switch' : 'prep')
        return ran
      } else if (resolverFeed === null) {
        return ran
      } else if (trigger === 'context') {
        ledgerTrusted = true
      } else if (phase !== undefined) {
        pauseSeen.add(phase)
      }
      await readResolver($, resolverFeed, resolverIssue, 'reread')
    } catch (err) {
      $.ui.log(`pipeline-board: resolver feed not read (${String(err)}); the board keeps its last state`, { to: 'debug' })
    }
    return ran
  })()
}

const isFeed = (value: unknown, issue: number | undefined): value is Envelope => {
  const e = value as Envelope | null
  return (
    typeof e === 'object' && e !== null && e.status === 'ok' && typeof e.stage === 'string' &&
    typeof e.target === 'object' && e.target !== null &&
    (issue === undefined || e.target.number === issue)
  )
}

const readLog = async ($: EngineInterface, key: string): Promise<BoardLog> =>
  ((await $.store.get(`board:${key}`)) as BoardLog | undefined) ?? emptyLog()

const readSightings = async ($: EngineInterface): Promise<Sighting[]> => {
  const out: Sighting[] = []
  for (const key of await $.store.keys()) {
    if (!key.startsWith(SIGHTING_PREFIX)) continue
    const value = await $.store.get(key)
    if (isSighting(value)) out.push(value)
  }
  return out
}

export const register: Register = (on, options) => {
  // Read once: a setting change reloads the module with the new options. A stored value outside the
  // field's `options` reads as unset, so the default.
  const style = options.boardStyle === 'text' ? 'text' : 'metro'

  on('session.start', async ($, e, next) => {
    sessionCwd = e.cwd
    await $.command.register({
      name: OVERVIEW_COMMAND,
      description: 'Show or hide the pipeline overview pane',
      immediate: true,
    })
    await $.command.register({
      name: BAND_COMMAND,
      description: 'Show or hide the Metro Wave band above the chat input',
      immediate: true,
    })
    // Prune the logs of targets that reached terminal, with their orientation twins, and sightings
    // older than SIGHTING_TTL_DAYS (an unreadable one too).
    const cutoff = Date.now() - SIGHTING_TTL_DAYS * 86400000
    for (const key of await $.store.keys()) {
      if (key.startsWith(SIGHTING_PREFIX)) {
        const value = await $.store.get(key)
        if (!isSighting(value) || Date.parse(value.at) < cutoff) await $.store.delete(key)
        continue
      }
      if (!key.startsWith('board:')) continue
      const log = (await $.store.get(key)) as BoardLog | undefined
      if (log?.terminalAt) {
        await $.store.delete(key)
        const board = key.slice('board:'.length)
        await $.store.delete(`${ORIENTATION_PREFIX}${board}`)
        // Its generated phase paragraphs (#215): one key per issue under this board.
        for (const other of await $.store.keys()) {
          if (other.startsWith(`${PHASE_PREFIX}${board}:`)) await $.store.delete(other)
        }
      }
    }
    // An orientation or phase-paragraph entry no `board:` log owns (a resolver-only board's, #272, which never
    // reaches terminal here) once its `at` is missing or older than CACHE_TTL_DAYS.
    const keys = await $.store.keys()
    const boards = new Set(keys.filter(key => key.startsWith('board:')).map(key => key.slice('board:'.length)))
    const nowMs = Date.now()
    for (const key of keys) {
      if (!key.startsWith(ORIENTATION_PREFIX) && !key.startsWith(PHASE_PREFIX)) continue
      if (staleCacheEntry(key, await $.store.get(key), boards, nowMs)) await $.store.delete(key)
    }
    return next(e)
  })

  // A pipeline stage session's start: every skill expansion passes here, and only the plugin's
  // planner, resolver and evaluator with a number record one. The skill's text always passes through
  // unchanged, a failed parse or store write included.
  on('skill.prompt', async ($, e, next) => {
    try {
      const sighting = sightingOf(e.skill, e.pluginName, e.text, sessionCwd, new Date().toISOString())
      if (sighting !== null) await $.store.set(sightingKey(sighting), sighting)
    } catch (err) {
      $.ui.log(`pipeline-board: sighting not recorded (${String(err)})`, { to: 'debug' })
    }
    return next(e)
  })

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    // Every Bash call in the session passes here: the match comes before any `$` call or await.
    if (!e.command.includes(SCRIPT)) return resolverRun($, e.command, () => next(e)) as ReturnType<typeof next>
    const path = feedPath(e.command)
    const issue = commandIssue(e.command)
    const ran = await next(e)
    try {
      if (path === undefined) {
        $.ui.log('pipeline-board: no feed path in that prep command; the board keeps its last state', { to: 'debug' })
        return ran
      }
      const envelope: unknown = JSON.parse(await $.fs.read(path))
      if (!isFeed(envelope, issue)) {
        $.ui.log(`pipeline-board: ${path} holds no ok envelope for this target; the board keeps its last state`, { to: 'debug' })
        return ran
      }
      const key = boardKey(envelope)
      // Read again right before writing: another session may have logged since.
      const log = observe(await readLog($, key), envelope, new Date().toISOString())
      await $.store.set(`board:${key}`, log)
      $.ui.status(statusText(envelope, log))
      // Only once the log and status hold this run, so the pane never runs ahead of them. A failed
      // sighting read keeps the last snapshot, and the run still lands.
      try {
        sightings = await readSightings($)
      } catch (err) {
        $.ui.log(`pipeline-board: sightings not read (${String(err)}); the band keeps the previous snapshot`, { to: 'debug' })
      }
      const now = new Date()
      frames.set(key, {
        drawnAt: now.toISOString(),
        previousDrawnAt: frames.get(key)?.drawnAt ?? null,
        utcOffsetMinutes: -now.getTimezoneOffset(),
        sightings,
        elapsedSeconds: 0,
      })
      bandLog = log
      const files = await readPhaseFiles($, phaseViews(envelope), path)
      phaseFiles = files
      current = { kind: 'coordinator', envelope }
      await openOnce($, key)
      $.ui.invalidate('ui.render')
    } catch (err) {
      $.ui.log(`pipeline-board: feed not read (${String(err)}); the board keeps its last state`, { to: 'debug' })
    }
    return ran
  })

  // A pane the operator closes stays hidden for the session. Esc and the close mark reach this hook
  // as the person's close; an unload does not hide it. This plugin's own `$.ui.close` starts the
  // chain beneath its own hooks, so Hide and the command set the flag through `hidePane` instead.
  on('ui.close', { id: PANE }, async (_$, e, next) => {
    if (e.origin.kind === 'plugin' || e.origin.kind === 'person') hidden = true
    return next(e)
  })

  // One toggle: close the pane when it is the one shown, else show it (also after an unasked open
  // left it waiting undrawn, or behind another pane's tab).
  on('command.run', { command: OVERVIEW_COMMAND }, async $ => {
    const pane = (await $.ui.panes()).find(p => p.id === PANE)
    if (pane?.isPlaced && pane.isShown) {
      await hidePane($)
      return { text: 'Pipeline overview hidden.' }
    }
    hidden = false
    await $.ui.open(openArgs(current, true))
    return { text: 'Pipeline overview opened.' }
  })

  // The band's own toggle: the mod cannot see or set the engine's collapse of the band, so this
  // flag is its show and hide. A prep run never changes it.
  on('command.run', { command: BAND_COMMAND }, async $ => {
    bandHidden = !bandHidden
    $.ui.invalidate('ui.render')
    return { text: bandHidden ? 'Pipeline board hidden.' : 'Pipeline board shown.' }
  })

  // The band above the chat input: Metro Wave alone on Desktop, else the one-line summary, at every
  // stage. It is shared, so it yields to a survey and draws the tree beneath under its own.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const view = current
    if (view === null || bandHidden || e.props.hasSurvey) return next(e)
    const elements = $.ui.resolve(e)
    const { Box, Text } = elements
    // A resolver session draws the one summary line (#272): one issue is one line, never Metro Wave.
    if (view.kind === 'resolver') return h(Box, { flexDirection: 'column' }, h(Text, null, resolverBandText(view.board)), await next(e))
    const envelope = view.envelope
    let own: ReturnType<typeof h> = null
    const frame = frames.get(boardKey(envelope))
    if (style === 'metro' && e.surface === 'desktop' && historyReady(envelope) && frame !== undefined) {
      const wave = bandWave(envelope, frame, e.props.bodyColumns)
      if (wave === null) {
        $.ui.log('pipeline-board: Metro Wave over the Svg source limit; drawing the summary line', { to: 'debug' })
      } else {
        // Narrowed by the surface check above: the desktop table carries `Svg`.
        const { Svg } = elements as Elements['desktop']
        own = h(
          Box,
          { flexDirection: 'row', alignItems: 'flex-start' },
          h(Box, { flexDirection: 'column', width: wave.labelCells }, ...wave.rows.map(row => labelCell(row))),
          h(Svg, { source: wave.source, alt: wave.alt, width: wave.width, height: wave.height, isInteractive: true }),
          ...wave.rows.map((row, i) => card(wave, row, i)),
        )
      }
    }
    return h(Box, { flexDirection: 'column' }, own ?? h(Text, null, bandText(envelope)), await next(e))

    // One label cell per drawing row, a band row tall, beside its track; the date row's cell is empty. A
    // line's cell is keyed and joins its line's hover scope, which its overview row shares (#157): hovering
    // either lights both and reveals the line's card.
    function labelCell(row: WaveRow) {
      if (row.kind !== 'line') return h(Box, { height: 1 })
      return h(Box, { key: row.key, height: 1, hover: { scope: row.key, backgroundColor: 'gray' } }, h(Text, null, row.label))
    }

    // A line's card: hidden, absolute, and revealed by its line's hover scope. An absolute Box paints over
    // the siblings before it and under those after it, and the surface has no z-order, so the cards are the
    // band row's last children, after the label column and the `Svg`; inside a label cell the later cells
    // and the `Svg` painted over it. Its background is the theme's `inverseText`, the colour text is drawn
    // on, so nothing beneath it shows through. It sits beside the label column, over the drawing, so the
    // pointer on the label is never under it (the pointer on an absolute Box is on its parent, which would
    // end the hover). It opens down from a top-half line and up from a bottom-half one, toward the
    // drawing's middle, to limit clipping, and the band clips a card that runs past it (its lines plus two
    // border rows), as on a short drawing. Both are placed by `top`, from the label column's top edge,
    // which the row shares: the row is as tall as the taller of the column and the `Svg`, so a `bottom`
    // offset would move with the `Svg`'s height.
    function card(wave: Wave, row: WaveRow, index: number) {
      if (row.kind !== 'line') return null
      const rows = row.card.length + CARD_BORDER
      const top = index < wave.rows.length / 2 ? index : index + 1 - rows
      return h(
        Box,
        {
          position: 'absolute',
          top,
          left: wave.labelCells,
          display: 'none',
          flexDirection: 'column',
          borderStyle: 'round',
          backgroundColor: 'inverseText',
          width: wave.cardCells,
          hover: { scope: row.key, display: 'flex' },
        },
        ...row.card.map(line => h(Text, null, line)),
      )
    }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button, Link } = $.ui.resolve(e)
    const hide = h(Button, { key: 'hide', label: 'Hide', role: 'dismiss', onPress: () => hidePane($) })
    // A generated paragraph (#223): normal weight, wrapping, captioned by a dim run inside its own Text, no row of its own.
    const generatedText = (text: string) => h(Text, null, h(Text, { dimColor: true }, 'Generated: '), text)
    // The view and its phase files, taken together before any await: a feed read that lands mid-render
    // swaps both, never one.
    const view = current
    const files = phaseFiles
    if (view === null) {
      return h(Box, { flexDirection: 'column' }, hide, h(Text, { dimColor: true }, 'No coordinator or resolver prep seen yet in this session.'))
    }
    // A resolver-only board (#272) stamps its cache entries with `at`, so session start can prune them; the
    // coordinator's entries are pruned with their board's log, as before, and keep their shape.
    const stamped = view.kind === 'resolver'
    const repo = view.kind === 'coordinator' ? view.envelope.repo : view.feed.repo
    const target = view.kind === 'coordinator' ? view.envelope.target : view.feed.target
    const key = `${repo}#${target.number}`

    // The orientation paragraph, cached per body sha — a stale or missing one starts one background call, never
    // awaited here.
    const sha = target.body_sha256
    const cached = (await $.store.get(`${ORIENTATION_PREFIX}${key}`)) as Orientation | undefined
    const fresh = cached !== undefined && cached.sha === sha
    if (sha && !fresh && !inFlight.has(key)) {
      inFlight.add(key)
      void orient($, target, key, sha, stamped).finally(() => inFlight.delete(key))
    }
    const orientationText = fresh && cached?.text ? cached.text : null

    // An issue's cached phase paragraph while its expanded phase is active — a stale or missing one starts one
    // background call, never awaited here.
    const paragraphFor = async (n: number, file: PhaseFile, title: string): Promise<string | null> => {
      const expanded = expandedPhase(file, 'resolving')
      if (expanded === null) return null
      const cacheKey = phaseCacheKey(key, n)
      const want = phaseParagraphKey(file.plan_sha256, expanded.phase.number)
      const stored = (await $.store.get(cacheKey)) as PhaseParagraph | undefined
      if (stored?.key === want) return stored.text ?? null
      if (!inFlight.has(cacheKey)) {
        inFlight.add(cacheKey)
        void phaseParagraph($, cacheKey, want, title, file, expanded.phase, stamped).finally(() => inFlight.delete(cacheKey))
      }
      return null
    }

    // An issue's phases drawn in full (#223), the one drawing both layouts use: one line per phase, its title
    // truncated and its mark kept beside it, then the expanded phase as a heading, a summary (the generated
    // paragraph, captioned by a dim run in its own Text, or the clipped deliverable), up to three criteria, a
    // `+N more` line and one dim fact line.
    const phaseBlock = (file: PhaseFile, stage: string, paragraph: string | null) => {
      const expanded = expandedPhase(file, stage)
      const summary = expanded ? phaseSummary(expanded, paragraph, e.props.bodyColumns) : null
      return h(
        Box,
        { flexDirection: 'column' },
        ...phaseListLines(file).map(line =>
          h(
            Box,
            { flexDirection: 'row', marginLeft: 2 },
            // `minWidth: 0` lets the title's cell shrink below its text's width on every surface, so the title
            // truncates and the mark beside it stays drawn.
            h(Box, { flexShrink: 1, minWidth: 0 }, h(Text, { dimColor: true, wrap: 'truncate-end' }, line.text)),
            line.mark ? h(Box, { flexShrink: 0 }, h(Text, { dimColor: true }, line.mark)) : null,
          ),
        ),
        expanded && summary
          ? h(
              Box,
              { flexDirection: 'column', marginLeft: 2 },
              h(Text, { bold: true, wrap: 'truncate-end' }, expanded.heading),
              summary.generated ? generatedText(summary.text) : h(Text, null, summary.text),
              ...expanded.criteria.map(line => h(Text, { wrap: 'truncate-end' }, line)),
              expanded.more ? h(Text, { dimColor: true, wrap: 'truncate-end' }, expanded.more) : null,
              h(Text, { dimColor: true, wrap: 'truncate-end' }, expanded.facts),
            )
          : null,
      )
    }

    // The orientation paragraph (plain words from the model) captioned as generated, with its source link; else the
    // dim title.
    const orientationTree = (summary: string | null) =>
      summary
        ? h(
            Box,
            { flexDirection: 'column', marginBottom: 1 },
            generatedText(summary),
            h(Link, { href: issueUrl(repo, target.number), label: 'the issue' }),
          )
        : h(Text, { dimColor: true }, target.title ?? '')

    if (view.kind === 'resolver') return resolverPane(view.feed, view.board)

    const envelope = view.envelope
    const log = await readLog($, key)
    const board = boardModel(envelope, log, orientationText)

    // Each issue's phase drawing (#215), and for an active phase its cached paragraph.
    const paragraphs = new Map<number, string>()
    for (const [n, { file }] of files) {
      const entry = phaseEntryOf(envelope, n)
      if (entry === undefined || entry.stage !== 'resolving' || phaseLayout(entry, Boolean(envelope.epic)) !== 'full') continue
      const title = envelope.epic
        ? envelope.epic.stories.find(story => story.number === n)?.title ?? ''
        : envelope.target.title ?? ''
      const text = await paragraphFor(n, file, title)
      if (text) paragraphs.set(n, text)
    }

    const phaseTree = (n: number) => {
      const entry = phaseEntryOf(envelope, n)
      if (entry === undefined || !entry.phase_view) return null
      const layout = phaseLayout(entry, Boolean(envelope.epic))
      if (layout === null) return null
      const file = files.get(n)?.file
      if (layout === 'line' || file === undefined) return h(Text, { dimColor: true }, `  ${phaseLine(entry.phase_view)}`)
      return phaseBlock(file, entry.stage, paragraphs.get(n) ?? null)
    }

    const rowTree = (row: Row) => {
      const chips = row.collapsed
        ? GLYPH.done
        : row.rungs.map(rung => `${GLYPH[rung.state]} ${rung.label}`).join('  ')
      const facts = [
        row.rework > 0 ? `rework ×${row.rework}` : null,
        row.firstSeen ? `since ${row.firstSeen}` : null,
        row.reason,
        row.gateText,
        row.nextText,
      ].filter((part): part is string => part !== null)
      // The row Box keeps only its line's hover scope, so a pointer anywhere on the row lights the band's line;
      // only the title restyles (#223), since a background behind the row's dim lines hid them. The title
      // names the scope itself: the row Box is not keyed.
      return h(
        Box,
        { flexDirection: 'column', marginBottom: 1, hover: { scope: lineKey(row.number) } },
        h(Text, { hover: { scope: lineKey(row.number), bold: true, color: 'claude' } }, `#${row.number} ${row.title}  ${chips}`),
        row.subProgress ? h(Text, { dimColor: true }, `  ${row.subProgress}`) : null,
        phaseTree(row.number),
        row.durations.length > 0 ? h(Text, { dimColor: true }, `  ${row.durations.join(' · ')}`) : null,
        facts.length > 0 ? h(Text, { dimColor: true }, `  ${facts.join(' · ')}`) : null,
        h(
          Box,
          { flexDirection: 'row', gap: 2 },
          h(Link, { href: row.issueUrl, label: `issue #${row.number}` }),
          row.prUrl ? h(Link, { href: row.prUrl, label: 'PR' }) : null,
        ),
      )
    }

    return h(
      Box,
      { flexDirection: 'column' },
      hide,
      h(Text, { bold: true }, board.header),
      orientationTree(board.summary),
      ...board.banner.map(line => h(Text, { color: 'yellow' }, line)),
      ...board.groups.map(group =>
        h(Box, { flexDirection: 'column' }, h(Text, { bold: true }, group.name), ...group.rows.map(rowTree)),
      ),
      integrationTree(),
    )

    // The integration row: no rungs, its PR (or "no integration PR yet"), gate and next.
    function integrationTree() {
      const row = board.integration
      if (row === null) return null
      const parts = [
        row.prNumber === null ? 'no integration PR yet' : `PR #${row.prNumber}${row.draft ? ' (draft)' : ''}`,
        row.gateText,
        row.nextText,
      ].filter((part): part is string => part !== null)
      return h(
        Box,
        { flexDirection: 'column', hover: { scope: lineKey(null) } },
        h(Text, { bold: true, hover: { scope: lineKey(null), color: 'claude' } }, 'Integration'),
        h(Text, null, parts.join(' · ')),
        row.prUrl ? h(Link, { href: row.prUrl, label: 'integration PR' }) : null,
      )
    }

    // The resolver layout (#272): Hide, the header, the PR line, the orientation, the Now line, the route's body
    // and one line per shipped phase with threads waiting.
    async function resolverPane(feed: ResolverFeed, board: ResolverBoard) {
      let body: ReturnType<typeof h>
      if (board.body.kind === 'phases') {
        const { view: phaseView, file } = board.body
        body = file === null
          ? h(Text, { dimColor: true }, `  ${phaseLine(phaseView)}`)
          : phaseBlock(file, 'resolving', await paragraphFor(feed.target.number, file, feed.target.title ?? ''))
      } else if (board.body.kind === 'epic') {
        body = h(
          Box,
          { flexDirection: 'column' },
          h(Text, { bold: true }, 'Integration'),
          h(Text, null, board.body.integration),
          board.body.url ? h(Link, { href: board.body.url, label: 'integration PR' }) : null,
          board.body.stories ? h(Text, { dimColor: true }, board.body.stories) : null,
        )
      } else {
        body = h(Box, { flexDirection: 'column' }, ...board.body.lines.map(line => h(Text, { dimColor: true }, `  ${line}`)))
      }
      return h(
        Box,
        { flexDirection: 'column' },
        hide,
        h(Text, { bold: true }, board.header),
        h(
          Box,
          { flexDirection: 'row', gap: 2 },
          h(Text, null, board.pr.text),
          board.pr.url ? h(Link, { href: board.pr.url, label: 'PR' }) : null,
        ),
        orientationTree(orientationText === null ? null : plainText(orientationText) || null),
        board.now ? h(Text, null, board.now) : null,
        body,
        ...board.waiting.map(line => h(Text, { color: 'yellow' }, line)),
      )
    }
  })
}

// The band's drawing for this frame and width: the memoized one while neither has changed since it was
// built. A rebuild at the same frame (the band's width changed) starts its motion as far in as the clock
// says the frame has run, the one place the clock reaches the drawing; the first build after a feed read
// starts at 0.
function bandWave(envelope: Envelope, frame: WaveFrame, columns: number): Wave | null {
  const key = `${frame.drawnAt}|${columns}`
  if (bandMemo?.key === key) return bandMemo.wave
  const rebuilt = bandMemo !== null && bandMemo.key.startsWith(`${frame.drawnAt}|`)
  const elapsedSeconds = rebuilt ? Math.max(0, Math.round((Date.now() - Date.parse(frame.drawnAt)) / 1000)) : 0
  const board = boardModel(envelope, bandLog ?? emptyLog(), null)
  const wave = metroWave(board, envelope, { ...frame, elapsedSeconds }, columns)
  bandMemo = { key, wave }
  return wave
}

// When a resolver-only board writes a cache entry (#272): its `at`, which session start's prune reads.
const stampOf = (stamped: boolean): { at?: string } => (stamped ? { at: new Date().toISOString() } : {})

// A phase's generated paragraph (#215): the plan text through a fixed prompt, cached under the issue's key
// per prompt version, plan version and phase (#223). A failure is cached too, so nothing retries until the
// prompt, plan or phase changes.
async function phaseParagraph(
  $: EngineInterface,
  cacheKey: string,
  want: string,
  title: string,
  file: PhaseFile,
  phase: PhaseEntry,
  stamped: boolean,
): Promise<void> {
  try {
    // The plan file sits at a fixed `/tmp` path too: only the text the prep hashed reaches the model.
    const planText = await $.fs.read(file.plan_path)
    if ((await sha256Hex(planText)) !== file.plan_sha256) {
      await $.store.set(cacheKey, { key: want, failed: true, ...stampOf(stamped) })
      $.ui.log(`pipeline-board: ${file.plan_path} does not match its plan_sha256; no phase paragraph`, { to: 'debug' })
      $.ui.invalidate('ui.render')
      return
    }
    const { system, prompt } = phaseRequest(title, phase, planText)
    const reply = await $.model.complete({ model: 'haiku', effort: 'low', maxTokens: 200, system, prompt })
    if (reply.isAnswered) await $.store.set(cacheKey, { key: want, text: reply.text.trim(), ...stampOf(stamped) })
    else {
      await $.store.set(cacheKey, { key: want, failed: true, ...stampOf(stamped) })
      $.ui.log(`pipeline-board: no phase paragraph (${reply.reason})`, { to: 'debug' })
    }
  } catch (err) {
    await $.store.set(cacheKey, { key: want, failed: true, ...stampOf(stamped) })
    $.ui.log(`pipeline-board: phase paragraph call refused (${String(err)})`, { to: 'debug' })
  }
  $.ui.invalidate('ui.render')
}

// The orientation paragraph: the target's body through a fixed prompt, cached per body sha. The body sits at a
// fixed `/tmp` path, so only the text whose SHA-256 is the feed's `body_sha256` reaches the model (#272); a
// mismatch is cached as failed. A failure (no answer, a model blocked by policy) is cached too, so nothing
// retries until the sha changes.
async function orient(
  $: EngineInterface,
  target: { title?: string | null; body?: string; body_path?: string },
  key: string,
  sha: string,
  stamped: boolean,
): Promise<void> {
  const cacheKey = `${ORIENTATION_PREFIX}${key}`
  try {
    const body = target.body ?? (target.body_path ? await $.fs.read(target.body_path) : '')
    if ((await sha256Hex(body)) !== sha) {
      await $.store.set(cacheKey, { sha, failed: true, ...stampOf(stamped) })
      $.ui.log('pipeline-board: the issue body does not match its body_sha256; no orientation paragraph', { to: 'debug' })
      $.ui.invalidate('ui.render')
      return
    }
    const { system, prompt } = orientationRequest(target.title ?? '', body)
    const reply = await $.model.complete({ model: 'haiku', effort: 'low', maxTokens: 200, system, prompt })
    if (reply.isAnswered) await $.store.set(cacheKey, { sha, text: reply.text.trim(), ...stampOf(stamped) })
    else {
      await $.store.set(cacheKey, { sha, failed: true, ...stampOf(stamped) })
      $.ui.log(`pipeline-board: no orientation paragraph (${reply.reason})`, { to: 'debug' })
    }
  } catch (err) {
    await $.store.set(cacheKey, { sha, failed: true, ...stampOf(stamped) })
    $.ui.log(`pipeline-board: orientation call refused (${String(err)})`, { to: 'debug' })
  }
  $.ui.invalidate('ui.render')
}
