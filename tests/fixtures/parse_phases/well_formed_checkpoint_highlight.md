## Approach
A four-phase plan in the #257 grammar: a `highlight` naming its category, a category written with no
spaces around the `·`, a bare `highlight`, and the last code-shipping phase, which carries no key.

## Phases
1. **Phase 1 — session token check**
   - kind: code-shipping
   - ships: PR commits to the issue branch
   - closes-dod: 1
   - deliverable: the session token validated before any request is served
   - depends-on: (none)
   - checkpoint: highlight · security
2. **Phase 2 — export file format**
   - kind: code-shipping
   - ships: PR commits to the issue branch
   - closes-dod: 2
   - deliverable: the export file format other tools read
   - depends-on: 1
   - checkpoint: highlight·contract
3. **Phase 3 — writer core**
   - kind: code-shipping
   - ships: PR commits to the issue branch
   - closes-dod: 3
   - deliverable: the export writer producing a well-formed file
   - depends-on: 2
   - checkpoint: highlight
4. **Phase 4 — flag plumbing**
   - kind: code-shipping
   - ships: PR commits to the issue branch
   - closes-dod: 4
   - deliverable: the command-line flag wired through to the writer
   - depends-on: 3
