# Study Plan — Rebuilding LazyOrganizer as a Modern Desktop App

This project (watcher → AI classifier → tray UI, see the original Python implementation
in this repo) was originally built with AI assistance. This document is the learning
roadmap for rebuilding it from scratch, solo, with a modern UI stack: a **Tauri**
desktop shell talking to a **Python/FastAPI** backend over HTTP + WebSocket, instead
of the original Tkinter/pystray UI.

Target architecture:

```
[Tauri shell]  <- native window, tray icon, installer
     |  HTTP / WebSocket (localhost)
[Python backend]  <- FastAPI server, its own process
     |- watcher (watchdog)       - detects new files in a folder
     |- pipeline (queue/thread)  - orchestrates the steps below
     |- extractor                - pulls preview text/image from a file
     |- duplicate index (SQLite) - hash-based dedupe
     |- classifier                - calls Claude API for a placement suggestion
     `- actions                   - actually moves/deletes/renames on disk
```

The frontend never touches files directly — it renders UI and talks to the backend
over HTTP/WebSocket. That separation is the whole point of the rebuild.

## 1. Python backend fundamentals (recap / fill gaps)

- [ ] `watchdog` — filesystem event watching (`on_created` / `on_moved`), and why
      downloads need a "wait until file size stops changing" step (browsers write
      `.crdownload` / `.part` then rename on completion).
- [ ] `threading` + `queue.Queue` — one thread watches files, another processes them,
      so a slow classification call never blocks new-file detection.
- [ ] `sqlite3` — a persistent duplicate-hash index (hash a file once, look it up
      instantly afterward).
- [ ] Calling an LLM API with **forced tool-use** — define a tool schema
      (`action`, `target_folder`, `suggested_filename`, `reason`) and force the model
      to call it, so the response is always structured/parseable, never free-text
      you have to regex.

## 2. FastAPI + uvicorn (new — this is the API layer)

- [ ] Path/body params, Pydantic models for request/response validation.
- [ ] `@app.websocket` for push events (new-file proposals pushed to the frontend
      instantly, instead of the frontend polling).
- [ ] Running the server as a long-lived background process, independent of any
      UI window being open.
- [ ] Testing it standalone with curl / Postman / Bruno *before* any frontend
      exists — the single most valuable habit for this build, since it decouples
      "is my backend logic right" from "is my frontend right."

## 3. Tauri (v2) — the shell

- [ ] Project layout: `src-tauri/` (Rust config + minimal glue code) vs. the
      frontend folder (HTML/JS or React).
- [ ] Just enough Rust to read/edit `tauri.conf.json` and a short `main.rs` —
      this is mostly configuration, not general-purpose programming.
- [ ] Tray icon API (`TrayIconBuilder`) and the "hide on close, don't quit"
      pattern for a tray-only app.
- [ ] The **sidecar** feature — how Tauri launches and manages an external binary
      (the bundled Python server) alongside itself, and kills it on quit.

## 4. Frontend basics

- [ ] Fetch/HTTP calls to the local API.
- [ ] WebSocket client handling — reconciling pushed events into UI state.
- [ ] Basic form validation (filename rules, folder picker).
- [ ] CSS for a modern look — shadows, rounded corners, etc. (the thing the
      original Tkinter/ttk UI explicitly couldn't do).
- Plain HTML/JS/CSS is a legitimate starting point — nothing in this UI is
  animation-heavy (forms, lists, a tray menu). Use React only if you want the
  practice.

## 5. PyInstaller (packaging — optional/deferred, see TEST_PLAN.md)

- [ ] `--onefile` vs. `--onedir` tradeoffs.
- [ ] Hidden-import / `--collect-all` flags for libraries with dynamic imports
      (`watchdog`, `pypdf`, `python-docx`, `openpyxl`, `python-pptx`) — expect to
      iterate here, it rarely works on the first try.
- Note: for a GitHub portfolio project, packaging is genuinely optional — most
  reviewers read source code and a demo GIF rather than download and run an
  unsigned `.exe`. Treat this as a bonus step, not a requirement.

## Suggested build order

1. **Backend first, no UI at all.** Recreate watcher -> pipeline -> classifier ->
   actions as plain Python, run it from a terminal, confirm it actually organizes
   files correctly. Fastest to debug without a frontend in the loop.
2. **Wrap it in FastAPI.** Turn the working backend into API endpoints + a
   WebSocket event stream. Verify entirely with curl/a WebSocket test tool.
3. **Scaffold Tauri.** Get a tray icon and a hidden window showing data fetched
   from the Phase 2 API.
4. **Build the real UI** — confirm-dialog equivalent, history view, duplicates view.
5. **(Optional) Package** with PyInstaller + Tauri's bundler into one installer.

## Gotchas worth knowing up front

- Two processes (Tauri + Python) means you need "only one instance running"
  logic on both sides, not just one.
- The backend/watcher must survive the window being closed — only quitting from
  the tray should kill the Python process.
- Let the Python server pick a free port and report it back, rather than
  hardcoding one.
- The frontend should retry its first API call rather than assume the backend
  is already listening — a bundled Python exe cold-starts slower than running
  `python.exe` directly.
