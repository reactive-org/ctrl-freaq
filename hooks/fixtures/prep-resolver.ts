export default {
  "status": "ok",
  "repo": "octo/widgets",
  "target": {
    "number": 100,
    "title": "Fix the widget",
    "body_path": "/tmp/gh-resolver-100/target/body.txt",
    "body_sha256": "9653f4f99d08c0443c01572b71a90f8442e7a69403ae3660a87f4818c918f9ec",
    "sub_issues_summary": {
      "completed": 0,
      "total": 0
    }
  },
  "vector": {
    "type": "standard",
    "mode": "continue",
    "comment_only": false
  },
  "prior_pr": {
    "number": 58,
    "url": "https://github.com/octo/widgets/pull/58",
    "isDraft": true
  },
  "phases": [
    {
      "number": 1
    },
    {
      "number": 2
    },
    {
      "number": 3
    }
  ],
  "rigor": {
    "level": "full"
  },
  "workspace": {
    "path": "/repo/.worktrees/100-fix-the-widget"
  },
  "phase_view": {
    "path": "/tmp/gh-resolver-100/phases/100.json",
    "sha256": "9c1d6f2a4b7e8c3d5f0a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f6a",
    "total": 3,
    "shipped": 1,
    "next_phase": 2
  },
  "phase_waiting": {
    "truncated": false,
    "phases": [
      {
        "phase": 1,
        "waiting": 2
      }
    ]
  }
}
