# UI Implementation Notes

A record of what actually got built during the pywebview + React panel session, why
certain calls were made, bugs hit along the way, and where things currently stand.
Companion to `UI_PLAN.md` (the plan going in) - this is what happened.

---

## 1. What changed

The old tkinter UI (`ui/app.py`, `theme.py`, `tray.py`, `confirm_dialog.py`,
`history_window.py`, `duplicates_window.py`) was replaced with:

- **`frontend/`** - a Vite + React + TypeScript project. Three "pages" share one
  bundle, told apart by URL hash when each pywebview window is created:
  - `App.tsx` (no hash) - the small always-on-top mascot panel
  - `pages/HistoryWindowPage.tsx` (`#history`) - full activity table + undo
  - `pages/DuplicatesWindowPage.tsx` (`#duplicates`) - duplicate scan + delete
- **`ui/app.py`** - rewritten around `pywebview` instead of `tkinter`. Creates the
  panel window, a `JsApi` class exposing Python methods to all three pages, and a
  background thread pushing `organizer/pipeline.py`'s `result_queue` into the panel
  via `evaluate_js`.
- **`ui/tray.py`** - restored (pystray), now calls straight into the `App` instance
  instead of routing through a tkinter event queue.
- **Backend logic itself (`organizer/`) is unchanged** except one line: `pipeline.py`
  now pushes a `processing_started` event before extraction begins, so the panel can
  show a "thinking" state as soon as a file is detected, not just once classification
  finishes.

Full feature parity with the old tkinter app was a hard requirement partway through -
initial cut had dropped the tray, manual folder override, and duplicate scan UI; all
three were restored (see §3).

---

## 2. Architecture decisions

- **One frontend bundle, hash-routed** - simpler than a second Vite project. Each
  `webview.create_window(...)` call in `ui/app.py` points at the same dev server URL
  with a different `#hash`, and `main.tsx` picks which component to mount.
- **`JsApi` is one shared class** handed to every window - all three windows can call
  `get_history`, `undo`, `reveal_in_explorer`, etc. Only the main panel needs the
  push-based `result_queue` draining; the duplicates window gets its own push channel
  (`window.onDuplicatesEvent`) for scan progress, since it's a different window object
  with its own `evaluate_js`.
- **Folder path validation lives in both places, deliberately** - TypeScript ports of
  `_illegal_name_reason`/`_normalize_new_folder_path`/etc. give instant UI feedback
  without a round trip, but `os.path.isdir()` can't be replicated client-side (no
  filesystem access in a webview), so that specific check is a real `JsApi.is_valid_folder()`
  call, awaited before submitting.

---

## 3. Scope: what's restored vs. simplified vs. dropped

**Restored to full original parity:**
- Manual destination override (existing folder w/ picker + rename, new folder w/
  parent picker + nested name, delete, skip) - not just "approve AI's suggestion as-is"
- "Approve All as Suggested" bulk action with the same confirmation prompt and
  ask_user exclusion
- Tray icon: Pause/Resume, Recent Activity, Find Duplicate Files..., Quit
- Recent Activity window: full table, Undo Last Move
- Duplicate Files window: scan with live progress, per-file Show in Folder/Delete, Rescan

**Deliberately simplified from the original:**
- No `os.path.isdir()` pre-check duplicated client-side before the real backend check
  (would be redundant - see §2)
- Duplicates window doesn't show per-group file size (would need a new backend
  round-trip just for that; original computed it inline since it was all one process)
- Removed the redundant "Decide later (Skip)" radio option that existed alongside a
  separate Skip button doing the same thing in the original - kept just the one Skip
  button

**Not carried over (flagged, not silently dropped):**
- Multi-window de-duplication - clicking "Recent Activity" twice opens two windows,
  same as the original tkinter `Toplevel` behavior (neither prevents duplicates)

---

## 4. Real bugs hit and fixed

1. **`transparent=True` produced a fully invisible window.** Confirmed via screenshot
   testing that even a plain, non-frameless, non-topmost pywebview window doesn't
   render visibly through this environment's screen capture - a red herring at first,
   until the user directly confirmed "empty white screen" was the real symptom on the
   actual physical display. Removed `transparent=True`; window renders now (with
   square corners instead of a floating rounded card - a disclosed cosmetic tradeoff).

2. **`window.pywebview.api` isn't ready the instant a page loads.** `HistoryPanel`
   called it inside a `useEffect` that fires immediately on mount - and since `idle`
   is the default state, that happens on the very first render, sometimes before
   pywebview has injected the bridge. The resulting uncaught error crashed the whole
   React tree with no error boundary present, which is what "blank white screen" (the
   real one) actually was. Fixed by gating the call on `window.pywebview?.api`
   existing, falling back to a `pywebviewready` event listener. Same pattern applied
   proactively to `DuplicatesWindowPage` to avoid the identical race there. Also added
   `ErrorBoundary.tsx` around the whole app so a future bug like this shows a message
   instead of going silently blank.

3. **Folder picker truncation, three attempts.** First cut truncated based on where
   the typed query matched inside the candidate string - broke immediately because
   typing a path from the start (the natural way, since the field holds a real path)
   always matches at index 0. Second cut just showed the last path segment always -
   worked but didn't track what the user was actually mid-typing. Final version splits
   both the query and each candidate into path segments and shows the candidate
   starting from whichever segment the user is currently (possibly partway through)
   typing - dropping only the ancestor segments already fully typed past.

---

## 5. Current status / how to run

```
npm run dev
```
from the repo root - starts both the frontend dev server and `python main.py`
together (via `concurrently`). See `package.json` at the root.

**Confirmed working (verified live):** app starts cleanly, tray constructs without
error, a real file gets picked up by the watcher and enters the pipeline, panel
renders, blank-screen bug is fixed, folder-picker truncation matches the intended
segment-based behavior per the user's own examples.

**Not yet confirmed by direct visual testing** (screenshots of this webview content
aren't reliably visible from this environment - see bug #1): the full rich
`SuggestionCard` form actually looking right at 320px width, the tray menu items
firing correctly end-to-end, and the History/Duplicates windows rendering real data
correctly on first open.

**Known follow-ups, not yet done:**
- Real mascot art (still emoji placeholders) - deliberately deferred per `UI_PLAN.md` §6.6
- `.env` needs `ROOT_FOLDERS` set for the folder picker to have anything to show (done
  during this session, but worth remembering for a fresh machine)
