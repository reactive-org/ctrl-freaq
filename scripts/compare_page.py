"""compare_page.py — the design pages: two local HTML pages, each written by a script from templates in this repo.

- **The review walk's design findings page** (#237, #270): one page for every design item a review walks — each design
  difference, design group and design summary as its own section, the approved design's capture and the build's side
  by side with a **Flip** view (the two in one frame, switched by the Flip button) and an **Overlay** view (the build
  over the record, an opacity slider 0–100%). ``prep_review.py`` builds one finding per design item and calls
  :func:`write_page` once, reporting the page as ``design_page`` (``{path, ids, approve_reply_path}``); the review walk
  opens it in the host's browser pane, or prints its path, and asks one card for every finding on it.
- **The designer's approval page** (#279): one page for a staged design record, one section per agreed state with its
  id, its description and its capture shown as an image, which the designer opens before its ``Approve`` card.
  ``design_record.py page`` stages each state's capture and calls :func:`write_approval_page`; see "The approval page"
  below.

Import-only, composed by ``prep_review.py`` and ``design_record.py``. The model never writes either page (CLAUDE.md
"facts by script, meaning by model").

**The templates.** The page's markup lives in two repo files under :data:`TEMPLATE_DIR`:
``design-review-page.html`` (slots ``csp``, ``title``, ``style_html``, ``findings_html``, ``script_html``) and
``design-review-finding.html`` (slots ``finding``, ``heading``, ``lines_html``, ``captures_html``,
``explanations_html``, ``links_html``). :func:`_fill` fills a template in **one** ``re.sub`` pass, so a value it
inserts is never rescanned and a ``{{…}}`` in GitHub text stays literal; a slot the template uses with no value, or a
value no slot uses, is a ``ValueError``. ``_fill`` escapes every value itself (``html.escape``, ``quote=True``) except
a slot whose name ends ``_html``, which takes a fragment this module built only from fixed markup, the module
constants (:data:`CSP` aside, which is escaped like any value), :func:`_link` anchors and values it escaped itself.
Each rendered section is a value of the page's ``findings_html`` slot, never a template.

**What the page may do.** Its inputs come from GitHub (a design root's state ids, its difference, its template lines
and links; a PR body's departures), so:

- every text value is written through ``html.escape``;
- each image is a copy in ``out_dir`` named ``<seq>-<key>-record<suffix>`` / ``<seq>-<key>-build<suffix>``, the name
  built from the item's ``seq`` and its script-made key only and the suffix taken from :data:`IMAGE_SUFFIXES` only, and
  shown with ``<img>`` alone — an SVG capture is never inlined or embedded, so a script inside one never runs; a staged
  file with any other suffix is not shown, with a line saying why, and its finding stays on the page;
- a ``Content-Security-Policy`` meta lets the page load nothing but its sibling images and its own inline style and
  script, so nothing on it fetches from the network;
- a link becomes an anchor only when it is an ``https`` URL; anything else (a local path) is shown as text;
- it collects no input: no ``<form>``, no ``<textarea>``, no ``<input>`` but each section's overlay range slider.

**The controls.** :data:`_SCRIPT` binds each ``<section data-finding>`` on its own, through ``section.querySelector``:
no element carries an ``id``, and no handler is bound on the document, so one section's Flip, Overlay and slider act
on that section only. Flip is a ``<button>``, which a focused press of the space key already activates.

It writes only ``out_dir`` (created when missing): the images and ``index.html``, after removing any earlier
``*-record.*`` / ``*-build.*`` / ``index.html`` there — a symlink planted at one of those names is unlinked, never
followed.

**The approval page** (#279) keeps every property above, from its own two templates under :data:`TEMPLATE_DIR`:
``design-approval-page.html`` (slots ``csp``, ``title``, ``style_html``, ``prototype_html``, ``states_html``) and
``design-approval-state.html`` (slots ``state``, ``heading``, ``description``, ``capture_html``), filled by the same
one-pass :func:`_fill`, each rendered section a value of ``states_html``, never a template. Its inputs are a staged
record's text (a state's id and description, the prototype line) and the staging's reasons, so every one is escaped.
Each state's capture is copied into ``out_dir`` as ``<seq>-capture<suffix>``, from the state's ``seq`` (an int) and a
suffix in :data:`IMAGE_SUFFIXES` only, and shown with ``<img>`` alone; a state whose capture cannot be shown keeps its
section, with a line saying why. Its policy is :data:`APPROVAL_CSP`, which permits no script at all, because the page
carries none: one capture per state, so no Flip or Overlay. Its style is :data:`_APPROVAL_STYLE`, the review page's
:data:`_STYLE` plus a ``section.state`` rule, so the review page's bytes do not change. It collects no input: no
``<form>``, ``<input>``, ``<textarea>`` or ``<script>``. :func:`write_approval_page` removes any earlier
``<seq>-capture<suffix>`` image and ``index.html`` in ``out_dir`` (a symlink unlinked, never followed), and no other
file, before it copies and writes.

Stdlib only (plus the in-repo `pipelib.limits`).
"""

import html
import re
import shutil
from pathlib import Path

from pipelib.limits import ATTACH_IMAGE_TYPES

# The suffixes the page shows as images, derived from the one definition of the image types `gh` uploads
# (`pipelib.limits.ATTACH_IMAGE_TYPES`, which the upload pre-filter reads too), so everything uploaded is something the
# page shows. Any other staged file (a `.pdf`, a `.bin`) is left off the page, with a line saying why.
IMAGE_SUFFIXES = tuple(sorted("." + t for t in ATTACH_IMAGE_TYPES))
PAGE_NAME = "index.html"
TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
PAGE_TEMPLATE = "design-review-page.html"
FINDING_TEMPLATE = "design-review-finding.html"
APPROVAL_PAGE_TEMPLATE = "design-approval-page.html"
APPROVAL_STATE_TEMPLATE = "design-approval-state.html"
SIDES = ("record", "build")
_SIDE_LABELS = {"record": "Approved design", "build": "Build"}

# img-src 'self' file: — a page opened as file:// has an opaque origin in some browsers, where 'self' matches
# nothing; `file:` admits its sibling images and still no network scheme.
CSP = ("default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "base-uri 'none'; form-action 'none'")
# The approval page's policy (#279): CSP without `script-src`, so `default-src 'none'` refuses every script — the page
# carries none. `img-src 'self' file:` for the same reason as CSP's.
APPROVAL_CSP = "default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"

_STYLE = """
:root { color-scheme: light dark; --bg: #ffffff; --fg: #1f2328; --muted: #59636e; --line: #d1d9e0;
  --accent: #0969da; --panel: #f6f8fa; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #0d1117; --fg: #e6edf3; --muted: #9198a1; --line: #3d444d; --accent: #4493f8; --panel: #151b23; }
}
* { box-sizing: border-box; }
body { margin: 0; padding: 16px; background: var(--bg); color: var(--fg);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }
h1 { font-size: 20px; margin: 0 0 8px; }
h2 { font-size: 17px; margin: 0 0 8px; }
section.finding { border-top: 1px solid var(--line); padding: 16px 0; }
p { margin: 0 0 8px; }
p.missing, p.others { color: var(--muted); }
p.links a, p.links span.link { word-break: break-all; }
a { color: var(--accent); }
span.link { color: var(--muted); }
.controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 8px 0 12px; }
.controls button { font: inherit; padding: 4px 12px; border: 1px solid var(--line); border-radius: 6px;
  background: var(--panel); color: var(--fg); cursor: pointer; }
.controls button[aria-pressed="true"] { border-color: var(--accent); color: var(--accent); }
.controls label { color: var(--muted); }
.view[hidden], [hidden] { display: none; }
.side { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
figure { margin: 0 0 8px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); padding: 8px; }
figcaption { font-weight: 600; margin-bottom: 6px; }
figcaption a, figcaption span.link { font-weight: 400; margin-left: 8px; word-break: break-all; }
img { display: block; max-width: 100%; height: auto; }
.stack { position: relative; display: inline-block; }
.stack img.top { position: absolute; top: 0; left: 0; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; }
th, td { border: 1px solid var(--line); padding: 4px 8px; text-align: left; vertical-align: top; }
th { background: var(--panel); }
@media (max-width: 700px) { .side { grid-template-columns: 1fr; } }
"""

# The approval page's style (#279): the review page's, plus its own section rule (`section.finding`'s), appended here
# rather than added to `_STYLE` so the review page's bytes stay as they are.
_APPROVAL_STYLE = _STYLE + "section.state { border-top: 1px solid var(--line); padding: 16px 0; }\n"

# Each section binds its own controls: no element id, no document-level handler (#270).
_SCRIPT = """
(function () {
  Array.prototype.forEach.call(document.querySelectorAll('section[data-finding]'), function (section) {
    var buttons = section.querySelectorAll('button[data-view]');
    if (!buttons.length) { return; }
    var views = {side: section.querySelector('.view-side'), flip: section.querySelector('.view-flip'),
                 overlay: section.querySelector('.view-overlay')};
    var showing = 'record';
    function show(name) {
      Object.keys(views).forEach(function (key) { views[key].hidden = key !== name; });
      Array.prototype.forEach.call(buttons, function (b) {
        b.setAttribute('aria-pressed', String(b.dataset.view === name));
      });
    }
    function flip() {
      showing = showing === 'record' ? 'build' : 'record';
      section.querySelector('.flip-record').hidden = showing !== 'record';
      section.querySelector('.flip-build').hidden = showing !== 'build';
      section.querySelector('.flip-label').textContent = showing === 'record' ? 'Approved design' : 'Build';
    }
    Array.prototype.forEach.call(buttons, function (b) {
      b.addEventListener('click', function () {
        if (b.dataset.view === 'flip' && !views.flip.hidden) { flip(); return; }
        show(b.dataset.view);
      });
    });
    var slider = section.querySelector('input.opacity');
    var top = section.querySelector('img.top');
    var value = section.querySelector('.opacity-value');
    function opacity() {
      top.style.opacity = String(slider.value / 100);
      value.textContent = slider.value + '%';
    }
    slider.addEventListener('input', opacity);
    opacity();
    show('side');
  });
})();
"""

_SLOT_RE = re.compile(r"\{\{([a-z_]+)\}\}")
_KEY_RE = re.compile(r"[FO][0-9]+")
_SOURCE_LABELS = {"departure": "PR body: design departure", "plan": "plan: agreed UI deviation",
                  "decided": "PR body: decided deviation"}


def _e(value):
    return html.escape("" if value is None else str(value), quote=True)


def _fill(template, values):
    """``template`` with every ``{{name}}`` slot replaced by ``values[name]`` in one ``re.sub`` pass, so no inserted
    value is rescanned. A value is escaped (``html.escape``, ``quote=True``) unless its slot name ends ``_html``. A slot
    the template uses that ``values`` lacks, or a value no slot uses, is a ``ValueError``. Pure."""
    used = set(_SLOT_RE.findall(template))
    missing, unused = used - set(values), set(values) - used
    if missing or unused:
        raise ValueError("template slots do not match the values: missing %s, unused %s"
                         % (sorted(missing), sorted(unused)))

    def replace(match):
        name = match.group(1)
        value = values[name]
        if name.endswith("_html"):
            return "" if value is None else str(value)
        return _e(value)

    return _SLOT_RE.sub(replace, template)


def _template(name):
    """A template's text, read from :data:`TEMPLATE_DIR` at call time; an unreadable one raises ``OSError`` (or a
    ``UnicodeDecodeError``, a ``ValueError``)."""
    return (TEMPLATE_DIR / name).read_text(encoding="utf-8")


def _link(link):
    """An anchor for an ``https`` link, the text itself for anything else, nothing for ``None``."""
    if not link:
        return ""
    text = html.escape(str(link), quote=True)
    if str(link).startswith("https://"):
        return '<a href="%s" rel="noreferrer noopener" target="_blank">%s</a>' % (text, text)
    return '<span class="link">%s</span>' % text


def _stem(finding):
    """``<seq>-<key>``: the finding's ``data-finding`` value and its images' name prefix, from the item's ``seq`` (an
    int) and its script-made key (``F<n>`` / ``O<n>``) only; anything else is a ``ValueError``."""
    seq, key = finding.get("seq"), finding.get("key")
    if not isinstance(seq, int) or isinstance(seq, bool) or not isinstance(key, str) or not _KEY_RE.fullmatch(key):
        raise ValueError("a finding needs an int seq and an F<n> / O<n> key, got %r / %r" % (seq, key))
    return "%d-%s" % (seq, key)


def _unshown_suffix(suffix):
    """Why a staged file with ``suffix`` (lower-cased, with its dot, or empty) is not shown: the wording both pages
    use for a staged file they do not show. A capture refused before staging keeps its staging's own reason (on the
    approval page, ``design_record.copy_local_capture``'s)."""
    return ("the staged capture is %s, which this page does not show (it shows %s files)"
            % ("a `%s` file" % suffix if suffix else "a file with no suffix", ", ".join(IMAGE_SUFFIXES)))


def _sides(finding):
    """Per side, ``{name, staged_path, link, reason}``: ``name`` the image's file name on the page when its staged file
    has a suffix in :data:`IMAGE_SUFFIXES`, else ``None`` with ``reason`` saying why. Pure, and never mutates
    ``finding``."""
    captures = finding.get("captures") or {}
    stem = _stem(finding)
    out = {}
    for side in SIDES:
        entry = captures.get(side) or {}
        staged = entry.get("staged_path")
        name, reason = None, entry.get("error")
        if staged:
            suffix = Path(staged).suffix.lower()
            if suffix in IMAGE_SUFFIXES:
                name, reason = "%s-%s%s" % (stem, side, suffix), None
            else:
                reason = _unshown_suffix(suffix)
        elif not reason:
            reason = "it was not staged"
        out[side] = {"name": name, "staged_path": staged if name else None, "link": entry.get("link"),
                     "reason": reason}
    return out


def _kind(finding):
    if finding.get("explanations") is not None:
        return "summary"
    return "group" if len(finding.get("states") or []) > 1 else "difference"


def _heading(finding):
    key, states = finding["key"], list(finding.get("states") or [])
    kind = _kind(finding)
    if kind == "summary":
        return "%s — Design summary" % key
    if kind == "group":
        return "%s — Design states %s" % (key, ", ".join(states))
    if states:
        return "%s — Design state %s" % (key, states[0])
    return "%s — Design finding" % key


def _img(name, side, state):
    return '<img src="%s" alt="%s: %s">' % (_e(name), _SIDE_LABELS[side], _e(state))


def _captures_html(finding, sides):
    """Both images side by side with the Flip and Overlay controls; one image alone with the other side named; or one
    line saying why there is none."""
    captures = finding.get("captures")
    states = list(finding.get("states") or [])
    if captures is None:
        return ('<p class="missing">The thread carries no captures, so the page shows no image; '
                'the difference is described on the thread.</p>')
    state = captures.get("state") or (states[0] if states else "")
    shown = [side for side in SIDES if sides[side]["name"]]
    figcaption = lambda side: '%s · <code>%s</code> %s' % (_SIDE_LABELS[side], _e(state),  # noqa: E731
                                                           _link(sides[side]["link"]))
    if len(shown) == 2:
        record = _img(sides["record"]["name"], "record", state)
        build = _img(sides["build"]["name"], "build", state)
        return "\n".join([
            '<div class="captures">',
            '<div class="controls" role="toolbar" aria-label="View">',
            '<button type="button" data-view="side" aria-pressed="true">Side by side</button>',
            '<button type="button" data-view="flip" aria-pressed="false">Flip</button>',
            '<button type="button" data-view="overlay" aria-pressed="false">Overlay</button>',
            '</div>',
            '<div class="view view-side side">',
            '<figure><figcaption>%s</figcaption>%s</figure>' % (figcaption("record"), record),
            '<figure><figcaption>%s</figcaption>%s</figure>' % (figcaption("build"), build),
            '</div>',
            '<div class="view view-flip" hidden>',
            '<figure><figcaption><span class="flip-label">Approved design</span> — Flip switches the two</figcaption>',
            '<div class="flip-record">%s</div>' % record,
            '<div class="flip-build" hidden>%s</div>' % build,
            '</figure>',
            '</div>',
            '<div class="view view-overlay" hidden>',
            '<div class="controls"><label>Build opacity <input class="opacity" type="range" min="0" max="100" '
            'value="50"></label> <span class="opacity-value">50%</span></div>',
            '<figure><figcaption>Build over the approved design</figcaption>',
            '<div class="stack">%s<img class="top" src="%s" alt="Build: %s"></div>'
            % (record, _e(sides["build"]["name"]), _e(state)),
            '</figure>',
            '</div>',
            '</div>',
        ])
    def missing_line(side):
        link = _link(sides[side]["link"])
        return "%s not shown: %s.%s" % (_SIDE_LABELS[side], _e(sides[side]["reason"]), " " + link if link else "")

    if len(shown) == 1:
        side = shown[0]
        other = "build" if side == "record" else "record"
        return "\n".join([
            '<div class="captures">',
            '<figure><figcaption>%s</figcaption>%s</figure>' % (figcaption(side), _img(sides[side]["name"], side, state)),
            '<p class="missing">%s</p>' % missing_line(other),
            '</div>',
        ])
    return '<p class="missing">The page shows no image. %s %s</p>' % (missing_line("record"), missing_line("build"))


def _lines_html(finding):
    """The difference (a group's first member's), the line naming a group's other states, and the Decide / Impact
    lines when set; every value escaped here."""
    lines = []
    kind = _kind(finding)
    if kind != "summary":
        caption = (finding.get("captures") or {}).get("caption")
        lines.append('<p class="difference">%s</p>' % (_e(caption) if caption else "The difference is on the thread."))
        states = list(finding.get("states") or [])
        if kind == "group":
            shown = (finding.get("captures") or {}).get("state") or states[0]
            others = [st for st in states if st != shown]
            lines.append('<p class="others">The differences for %s are on the thread.</p>'
                         % ", ".join("<code>%s</code>" % _e(st) for st in others))
    if finding.get("what_to_decide"):
        lines.append("<p><strong>Decide:</strong> %s</p>" % _e(finding["what_to_decide"]))
    if finding.get("impact"):
        lines.append("<p><strong>Impact:</strong> %s</p>" % _e(finding["impact"]))
    return "\n".join(lines)


def _explanations_html(finding):
    """A design summary's rows, one per explanation id its keys name: id, source, states, text and reason; an id with
    no current entry shows "Read it on the thread." Empty for any other finding."""
    rows = finding.get("explanations")
    if rows is None:
        return ""
    out = ['<table class="explanations">',
           "<thead><tr><th>Id</th><th>Source</th><th>States</th><th>Text</th><th>Reason</th></tr></thead>",
           "<tbody>"]
    for row in rows:
        if not row.get("source"):
            out.append('<tr><td>%s</td><td colspan="4">Read it on the thread.</td></tr>' % _e(row.get("id")))
            continue
        states = row.get("states") or []
        out.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _e(row.get("id")), _e(_SOURCE_LABELS.get(row["source"], row["source"])),
            ", ".join("<code>%s</code>" % _e(st) for st in states) if states else "any",
            _e(row.get("text")), _e(row.get("reason")) if row.get("reason") else "—"))
    out += ["</tbody>", "</table>"]
    return "\n".join(out)


def _links_html(finding):
    parts = []
    if finding.get("url"):
        parts.append("Thread: %s" % _link(finding["url"]))
    if finding.get("link"):
        parts.append("Change: %s" % _link(finding["link"]))
    return '<p class="links">%s</p>' % " · ".join(parts) if parts else ""


def _section(template, finding):
    sides = _sides(finding)
    return _fill(template, {
        "finding": _stem(finding),
        "heading": _heading(finding),
        "lines_html": _lines_html(finding),
        "captures_html": "" if _kind(finding) == "summary" else _captures_html(finding, sides),
        "explanations_html": _explanations_html(finding),
        "links_html": _links_html(finding),
    })


def render_page(pr_number, findings):
    """The page's HTML for ``findings`` (in order), its images named as :func:`write_page` copies them. Reads the two
    templates; otherwise pure. Each finding is ``{id, seq, key, states, captures, what_to_decide, impact, url, link,
    explanations}``: ``captures`` an item's ``{state, caption, record, build}`` (each side ``{staged_path, link,
    error, …}``) or ``None``; ``explanations`` ``None`` on a design difference or group, else a design summary's rows
    (``{id, source, states, text, reason}``, or ``{id}`` alone for an id with no current entry)."""
    finding_template = _template(FINDING_TEMPLATE)
    sections = "\n".join(_section(finding_template, finding) for finding in findings)
    return _fill(_template(PAGE_TEMPLATE), {
        "csp": CSP,
        "title": "Design findings — PR #%s" % pr_number,
        "style_html": _STYLE,
        "findings_html": sections,
        "script_html": _SCRIPT,
    })


def write_page(out_dir, pr_number, findings):
    """Write ``index.html`` for ``findings`` in ``out_dir`` with each finding's images beside it; return ``(path,
    ids)``, ``ids`` the findings' ``id``s in order (every finding is rendered).

    The page is rendered first, so a template it cannot read or fill fails before anything is written. Then every
    earlier ``*-record.*`` / ``*-build.*`` / ``index.html`` in ``out_dir`` is removed (a symlink unlinked, never
    followed), each shown image copied under its script name, and the page written. ``findings`` is not mutated. An
    ``OSError`` from a read, copy or write, and a ``ValueError`` from a template, propagate; the caller reports
    them."""
    text = render_page(pr_number, findings)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for stale in list(out.glob("*-record.*")) + list(out.glob("*-build.*")) + [out / PAGE_NAME]:
        if stale.is_symlink() or stale.is_file():
            stale.unlink()
    for finding in findings:
        if _kind(finding) == "summary" or finding.get("captures") is None:
            continue
        for side in _sides(finding).values():
            if side["name"]:
                shutil.copyfile(side["staged_path"], out / side["name"])
    page = out / PAGE_NAME
    page.write_text(text, encoding="utf-8")
    return str(page), [finding.get("id") for finding in findings]


# --- The approval page (#279) ---------------------------------------------------------------------------------------


# The only image names the approval page writes, `<seq>-capture<suffix>`: its stale cleanup removes these and nothing
# else, so a file the caller keeps in `out_dir` under another `*-capture.*` name survives a re-write.
_APPROVAL_IMAGE_RE = re.compile(r"[1-9][0-9]*-capture(?:%s)" % "|".join(re.escape(s) for s in IMAGE_SUFFIXES))


def _approval_seq(state):
    """A state's ``seq``: a positive int (never a bool), which names its image; anything else is a ``ValueError``."""
    seq = state.get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        raise ValueError("an approval state needs a positive int seq, got %r" % (seq,))
    return seq


def approval_shown(state):
    """``(name, reason)`` for one approval-page state: ``name`` its image's file name on the page,
    ``<seq>-capture<suffix>``, when its staged file has a suffix in :data:`IMAGE_SUFFIXES`, else ``None`` with
    ``reason`` saying why — the staging's ``error`` when it has one. ``design_record.build_page`` reports the same
    reason. Pure; never mutates ``state``; a bad ``seq`` is a ``ValueError``."""
    seq = _approval_seq(state)
    staged = state.get("staged_path")
    if staged:
        suffix = Path(staged).suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            return "%d-capture%s" % (seq, suffix), None
        return None, _unshown_suffix(suffix)
    return None, state.get("error") or "it was not staged"


def _approval_capture_html(state, name, reason):
    """The capture as a figure, captioned ``Capture`` and the reference's link; or one line saying why it is not
    shown, then the reference. Every value is escaped here (a reason can carry a URL or an exception's text)."""
    link = _link(state.get("link"))
    if name:
        return ('<figure><figcaption>Capture %s</figcaption><img src="%s" alt="Capture: %s"></figure>'
                % (link, _e(name), _e(state.get("id"))))
    lines = ['<p class="missing">Capture not shown: %s.</p>' % _e(str(reason).rstrip("."))]
    if link:
        lines.append('<p class="links">%s</p>' % link)
    return "\n".join(lines)


def render_approval_page(issue_number, prototype, states):
    """The approval page's HTML for ``states`` (in order), each shown image named as :func:`write_approval_page` copies
    it. Reads the two approval templates; otherwise pure. Each state is ``{seq, id, description, staged_path, link,
    error}``: ``seq`` its 1-based position, ``staged_path`` its staged capture or ``None``, ``link`` its capture's
    reference target or ``None``, ``error`` why it was not staged. ``prototype`` is the record's ``Prototype:`` value or
    ``None``. Two states with one ``seq`` are a ``ValueError``, since they would name one image."""
    seqs = [_approval_seq(state) for state in states]
    if len(set(seqs)) != len(seqs):
        raise ValueError("approval states share a seq: %r" % (seqs,))
    state_template = _template(APPROVAL_STATE_TEMPLATE)
    sections = []
    for state in states:
        name, reason = approval_shown(state)
        sections.append(_fill(state_template, {
            "state": state.get("id"),
            "heading": state.get("id"),
            "description": state.get("description"),
            "capture_html": _approval_capture_html(state, name, reason),
        }))
    states_html = "\n".join(sections) if sections else '<p class="missing">The record has no states.</p>'
    return _fill(_template(APPROVAL_PAGE_TEMPLATE), {
        "csp": APPROVAL_CSP,
        "title": "Design for approval — #%s" % issue_number,
        "style_html": _APPROVAL_STYLE,
        "prototype_html": '<p class="prototype">Prototype: %s</p>' % _e(prototype) if prototype else "",
        "states_html": states_html,
    })


def write_approval_page(out_dir, issue_number, prototype, states):
    """Write the approval page's ``index.html`` in ``out_dir`` with each shown capture beside it; return ``(path,
    shown_ids)``, ``shown_ids`` the ``id`` of each state whose capture the page shows, in order.

    The page is rendered first, so a template it cannot read or fill fails before anything is written. Then every
    earlier ``<seq>-capture<suffix>`` image (the names this page writes, and only those) and ``index.html`` in
    ``out_dir`` is removed (a symlink unlinked, never followed), each shown capture copied as
    ``<seq>-capture<suffix>``, and the page written. ``states`` is not mutated. An ``OSError`` from a
    read, copy or write, and a ``ValueError`` from a template or a state, propagate; the caller reports them."""
    text = render_approval_page(issue_number, prototype, states)
    shown = [(state, approval_shown(state)[0]) for state in states]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for stale in [p for p in out.glob("*-capture.*") if _APPROVAL_IMAGE_RE.fullmatch(p.name)] + [out / PAGE_NAME]:
        if stale.is_symlink() or stale.is_file():
            stale.unlink()
    for state, name in shown:
        if name:
            shutil.copyfile(state["staged_path"], out / name)
    page = out / PAGE_NAME
    page.write_text(text, encoding="utf-8")
    return str(page), [state.get("id") for state, name in shown if name]
