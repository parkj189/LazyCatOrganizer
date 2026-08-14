# Mascot Panel UI — Plan

A persistent, always-on-top, docked-right panel with a mascot ("fat cat") that reflects
what the file-organizer backend is currently doing, replacing the popup-and-close
confirm dialog. The Python backend (watcher, extractor, duplicate detection, AI
classifier, pipeline, actions) is already built and does not change — this plan is
purely the UI layer and the thin bridge connecting it to that backend.

---

## 1. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Backend logic | Python (already built) | Unchanged — extractor, classifier, pipeline, actions |
| Desktop window host | `pywebview` | Native window embedding a webview, no Rust/second process needed |
| UI framework | React | Component model fits a state-driven panel; strong resume relevance |
| UI language | TypeScript | Type safety on the Python↔JS data boundary; industry-standard |
| Styling | CSS | Positioning the frameless panel, mascot layout |
| Packaging | None planned | Run directly via Python during dev; add later only if a real need shows up |

---

## 2. Concepts and languages needed — learned progressively, not up front

You already have strong Python/programming fundamentals (data structures, control
flow, threading, JSON, async patterns). What's actually new here is **JS/TS syntax
and browser/DOM APIs**, plus React's specific patterns. Don't do a separate "learn
plain JS first" phase — learn the syntax through building each phase below, with
TypeScript switched on from day one (loosely typed at first is fine).

### HTML
- Basic document structure, elements, attributes
- Enough to lay out: a container div, an image, a text element, a card with buttons

### CSS
- Selectors, basic box model
- `position: fixed` / `absolute` — needed to make the panel behave as "docked"
- Flexbox — needed for vertical layout (mascot, status text, suggestion card stacked)
- Simple transitions (optional, for the `done` state flourish)

### JavaScript/TypeScript fundamentals
- Variables (`let`/`const`), functions, arrow functions
- Objects and arrays, template strings
- `document.querySelector`, `addEventListener` (only if not using React exclusively)
- `JSON.parse`/`JSON.stringify` — same concept as Python's `json` module
- TypeScript: type annotations, `interface`/`type`, optional properties (`?`)

### React fundamentals
- Components as functions returning JSX
- Props (passing data into a component)
- `useState` (component-local state)
- `useEffect` (reacting to state changes — used for a few things below)
- Conditional rendering (`{condition && <Component />}`)

### pywebview API (Python side)
- `webview.create_window(..., frameless=True, on_top=True, x=, y=, width=, height=)`
- `webview.screens` — to compute right-edge position
- `window.evaluate_js(...)` — Python calling into the loaded page
- `js_api` class + `window.pywebview.api.<method>(...)` — page calling back into Python

---

## 3. State machine

Five states. `thinking` only fills a genuine gap — it never interrupts an active
review, and it's skipped entirely when the next suggestion is already finished.

| State | Triggered by | Mascot | Status text | Suggestion card |
|---|---|---|---|---|
| `idle` | Nothing pending, nothing processing | resting pose | "Waiting for a download…" | hidden |
| `thinking` | A file is mid-processing, nothing else waiting | working pose | "Looking at `<filename>`…" | hidden |
| `awaiting_review` | A finished proposal is waiting | alert pose | "Found something!" | visible |
| `done` (brief, ~1s) | Action just executed successfully | happy pose | "Moved to `<folder>`" | hidden |
| `error` | Action failed | concerned pose | error message | hidden (maybe Retry/Dismiss) |

**Transition rule after acting on a suggestion:**
```
Is a finished proposal already waiting in queue?
  YES → awaiting_review (jump straight to it, skip thinking)
  NO  → Is a file still mid-processing (seen processing_started, no proposal yet)?
          YES → thinking (fill the gap)
          NO  → idle
```

A background file that starts processing while the user is reviewing a *different*
suggestion never interrupts the current `awaiting_review` — it's picked up silently
and only affects the decision the next time a transition is evaluated.

냥냥이
1. 기다림 -> 그냥 가만히 앉거나 누워있는다 위에 파일 로고들이 날아다님
2. 파일이 디텍트 -> 팔로 그 해당된 파일 이미지를 낚아옴
3. 프로세싱 -> 공 굴리듯이 양발로 왔다갔다함
4. 서제스쳔 끝남 -> 공을 앞발로 중간에 멈춰둠
5. 액션 끝남 -> 공을 골대 같은데 차서 넣음
---

## 4. Panel layout

```
┌─────────────────────────┐
│                          │
│      [ MASCOT ]          │  ← swaps image/pose per state
│                          │
│   "Waiting for a         │  ← one-line status text
│    download..."           │
│                          │
│  ┌────────────────────┐  │
│  │  (suggestion card)  │  │  ← only rendered during awaiting_review
│  │  file.pdf            │  │
│  │  → Finance/Invoices  │  │
│  │  "matches existing…" │  │
│  │  [Approve] [Deny]    │  │
│  └────────────────────┘  │
│                          │
└─────────────────────────┘
```

**Component breakdown:**
- `App.tsx` — root, owns `{ status, currentProposal, currentFile }`, decides what's on screen
- `Mascot.tsx` — takes `status` prop, renders matching image/shape only
- `SuggestionCard.tsx` — takes proposal data, renders details + calls `window.pywebview.api.approve(...)` / `.deny(...)`; mounted only when `status === 'awaiting_review'`
- `StatusText.tsx` — the one-line text under the mascot

**`Proposal` type — define this on day one, mirrors the classifier's tool schema exactly:**
```typescript
interface Proposal {
  filePath: string;
  action: "move_existing" | "new_folder" | "delete" | "ask_user";
  targetFolder: string;
  suggestedFilename: string;
  reason: string;
  renameFolderTo: string;
  duplicateOf: string | null;
}
```

---

## 5. Bridging Python's existing pipeline to the panel — push, not poll

`pipeline.py` already puts results on a `queue.Queue`. Instead of the tkinter
polling pattern, run a dedicated background thread that blocks on
`result_queue.get()` and, the moment something arrives, calls
`window.evaluate_js(f'onProposal({json.dumps(data)})')`.

**One backend addition needed:** `pipeline.py`'s `_process()` currently only
pushes one message at the end (`proposal` or `error`). Add a line at the top,
before extraction begins, pushing `{"type": "processing_started", "file_path": ...}`
— this is what lets the mascot show `thinking` as soon as a file is detected,
not just once classification finishes.

Reverse direction (button clicks): `js_api` class with `approve(self, decision)` /
`deny(self)` methods, called from TS via `window.pywebview.api.approve(decision)`,
which then calls your existing, unchanged `actions.execute()`.

---

## 6. Staged build order

Each stage isolates one new piece — don't debug two unfamiliar things at once.

1. **Static panel, no data.** Frameless, on-top, right-docked `pywebview` window
   showing one placeholder mascot image and nothing else.
   *New concepts: pywebview window params, CSS positioning/flexbox.*

2. **Bridge test with fake data.** A dummy Python call to `evaluate_js` manually
   cycles the mascot through states; a JS button calls back into Python via
   `js_api` to confirm the return path.
   *New concepts: `evaluate_js`, `js_api`, basic `useState`.*

3. **Wire the real queue.** Replace dummy cycling with the actual `result_queue`
   — `thinking` on `processing_started`, `awaiting_review` with real proposal data.
   *New concepts: `Proposal` type, conditional rendering, JSON shape matching.*

4. **Wire real approve/deny.** Buttons call `js_api` → existing `actions.execute()`.
   *New concepts: passing structured data TS → Python.*

5. **Queue draining + `done`/`error` flourishes.** Apply the transition rule from
   §3; add brief success/error states.
   *New concepts: the state-decision function, `useEffect`, optional CSS transitions.*

6. **(Later, deferred) Real mascot art.** Swap placeholder images/shapes for real
   character art or animation — pure asset swap, no logic changes.

---

## 7. What's explicitly out of scope for now

- Packaging/distribution (PyInstaller, installers) — not needed for personal daily use or resume value; revisit only if a real reason appears
- Rust/Tauri — not needed; app is I/O-bound, no second-process value
- Startup sweep of pre-existing files (`scan_state.py` equivalent) — only live-watched files are handled


## background formattting
---------------------------------------------
-                                           -
-                                           -
-     Cat + any notification area           -
-                                           -
---------------------------------------------
-  ---------------------------------------  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  -                                     -  -
-  ---------------------------------------  -
-                                           -
--------------------------------------------