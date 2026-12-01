"""Run-time `updatedAt` stamping for foreign-PR row fixtures (#265, P1.1).

An ACTIVE foreign-PR row is `updatedAt` within `branching.STALE_ACTIVITY_DAYS` (14) of now, so a
fixture that carries a fixed recent date rots across that boundary and silently flips to
`open-pr-other-stale` (the S9 fixed-date-rot regression). An active-classified fixture is therefore
copied and stamped at run time; a stale one keeps its static 2025 date, which is safe forever.
"""

import datetime
import json
import shutil
from pathlib import Path


def stamp_active(src, dst, days_ago=2):
    """Copy fixture dir ``src`` into ``dst`` (which must not exist yet) and re-stamp every PR in its
    ``open_prs.json`` that carries an ``updatedAt`` to ``now(utc) - days_ago`` days. Returns ``dst``
    as a ``Path``."""
    dst = Path(dst)
    shutil.copytree(src, dst)
    fresh = (
        datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days_ago)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    prs_path = dst / "open_prs.json"
    prs = json.loads(prs_path.read_text(encoding="utf-8"))
    for pr in prs:
        if "updatedAt" in pr:
            pr["updatedAt"] = fresh
    prs_path.write_text(json.dumps(prs), encoding="utf-8")
    return dst
