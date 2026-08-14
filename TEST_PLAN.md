# Test Plan — LazyOrganizer Rebuild

This is a multi-session solo build (see [STUDY_PLAN.md](STUDY_PLAN.md) for the
learning roadmap), not a single implementation pass, so "done" is checked phase
by phase rather than with one end-to-end test suite. Each phase below has its
own manual verification — get one phase demonstrably working before moving to
the next.

## Phase 0 — Cleanup / groundwork

**Goal:** delete dead code, write docs, move business logic out of the UI layer
before any rewrite starts.

**Verification:**
- [ ] Original app still runs identically after any refactor (manual smoke test:
      drop a file into the watched folder, confirm the suggestion dialog and
      bulk-approve still behave the same as before the refactor).
- [ ] No leftover dead files (e.g. throwaway prototypes) referenced anywhere.

## Phase 1 — Python API layer

**Goal:** a FastAPI/uvicorn server that owns the watcher + pipeline, exposing
the same operations the old UI called directly.

**Verification (no frontend involved yet):**
- [ ] Every REST endpoint (history, decisions/approve, undo, duplicates,
      pause/resume, reveal-in-folder) checked by hand via curl or a GUI client
      (Postman/Insomnia/Bruno) — confirm status codes and JSON shapes are correct.
- [ ] WebSocket event stream verified with a simple test client: drop a new file
      in the watched folder and confirm a "proposal" event is pushed without
      polling.
- [ ] Server survives being left running with no client connected (the
      watcher/pipeline must not depend on a UI being open).
- [ ] Restarting the server doesn't double-process files already handled
      (dedupe/index state persists correctly).

## Phase 2 — Frontend shell (Tauri)

**Goal:** a Tauri app shell that shows a tray icon, hides its main window by
default, and can fetch live data from the Phase 1 API.

**Verification:**
- [ ] Tray icon appears and its menu (pause/resume, open history, quit) sends
      correct requests to the API.
- [ ] Closing the main window hides it, does not quit the app or kill the
      backend.
- [ ] Launching a second instance is blocked / focuses the existing instance
      instead of starting a duplicate.
- [ ] A basic view (e.g. history list) renders live data fetched from the
      Phase 1 API — proves the HTTP/WebSocket chain works end-to-end before any
      real UI polish exists.

## Phase 3 — Full UI parity

**Goal:** every window from the original app re-implemented in the new frontend,
checked side-by-side against the original Tkinter version for the same inputs.

**Verification, per window:**
- [ ] **Confirm/approval dialog:** for the same test file and the same AI
      suggestion, the new dialog offers the same choices (move to suggested
      folder, pick a different existing folder, create new folder, delete,
      skip) and produces the same resulting file location as the old dialog
      would have.
- [ ] Filename validation matches exactly: illegal Windows characters, reserved
      device names (`CON`, `PRN`, etc.), and path-escape attempts are all
      rejected the same way as before.
- [ ] Bulk-approve: queue up several files, confirm "approve all as suggested"
      applies to the same subset as before (excluding low-confidence/"ask user"
      suggestions) and shows the same confirmation count.
- [ ] **History window:** recent actions list matches the JSONL log; undo on the
      most recent move actually restores the file and removes it from the
      undoable state.
- [ ] **Duplicates window:** running a duplicate scan against a folder with known
      duplicate files surfaces the same groups as the old implementation;
      deleting a duplicate from the new UI actually removes it from disk and
      from the index.
- [ ] Manual soak test: leave the new app running for a real session, download
      several different file types (PDF, image, docx, a duplicate of an
      existing file) and confirm each is classified, previewed, and organized
      correctly without crashing or hanging on a stalled/never-finishing
      download.

## Phase 4 — Packaging (optional / deferred)

Treat this phase as optional for a GitHub portfolio version of the project —
most reviewers read source and a demo rather than run an installer. Only build
this out if you specifically want a double-click-to-install experience.

**Verification, if pursued:**
- [ ] PyInstaller-built backend runs standalone (no system Python required) on
      a machine/VM without Python installed.
- [ ] Packaged installer installs the Tauri shell + bundled backend together;
      first launch succeeds without manual setup steps.
- [ ] Backend cold-start is handled gracefully — the frontend retries its first
      API call rather than failing outright if the server isn't listening yet.
- [ ] "Reveal in folder" and any other OS-shell-out actions still work from the
      packaged build (these can behave differently from a bundled exe vs. a
      plain `python.exe`).
- [ ] Uninstalling cleanly removes the app (and stops any lingering backend
      process) without leaving an orphaned process holding a port or watching
      a folder.

## Regression safety net

Keep the original Tkinter version runnable throughout Phases 1-3 as a
known-good reference to compare against — it's the fastest way to catch a
subtly wrong reimplementation (especially filename validation and bulk-approve
eligibility, which are easy to get slightly wrong when porting).
