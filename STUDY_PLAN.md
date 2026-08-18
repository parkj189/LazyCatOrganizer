# Study Plan — HTML, CSS, JavaScript, TypeScript, React

Goal: after this, you can open any file under `frontend/src/` and understand it
without help, and extend it yourself. This plan teaches what's needed to read
the code that **already exists** — not a hypothetical rebuild. (A previous
version of this file described a Tauri/Rust/FastAPI/WebSocket architecture —
that was never actually built and has been removed. The real architecture is
`pywebview` + React, documented in `UI_PLAN.md` and `UI_IMPLEMENTATION_NOTES.md`.)

Each section links one real, official, full course/reference, plus a table
mapping each concept to the exact file and line where it's already used in
this codebase.

---

## 1. HTML — ~1 day

**Course:** [freeCodeCamp — Responsive Web Design](https://www.freecodecamp.org/learn/responsive-web-design-v9) (HTML modules only for now)

You won't hand-write much raw HTML — JSX replaces most of it — but you need to
read markup fluently: document structure, `div`/`span`/`button`/`input`/`img`,
attributes, forms.

---

## 2. CSS — ~2-3 days

**Course:** the CSS half of the same [freeCodeCamp Responsive Web Design](https://www.freecodecamp.org/learn/responsive-web-design-v9) path.

Ground it against the real `frontend/src/App.css`:

| Concept | Where |
|---|---|
| CSS custom properties (`--panel-width: 320px`, `var(--panel-width)`) | Lines 5-22 |
| Flexbox (`display: flex; flex-direction: column`) | Line 27-28 |
| Positioning (`position: relative`/`absolute`) | Lines 32, 46-47 |
| `border-radius`, `box-shadow`, `overflow: hidden` | Panel shell styling |

There's a second, larger stylesheet worth reading once you're comfortable:
`frontend/src/pages/window-pages.css` — styles the History and Duplicates
windows, which are full-size table/list layouts rather than the small panel.

---

## 3. JavaScript fundamentals — ~1 week

**Course:** [MDN — JavaScript First Steps](https://developer.mozilla.org/en-US/docs/Learn/Getting_started_with_the_web/JavaScript_basics) → [JavaScript fundamentals module](https://developer.mozilla.org/en-US/curriculum/core/javascript-fundamentals/)

| Concept | Where it's used |
|---|---|
| `let`/`const`, arrow functions | Throughout |
| Template literals | `` `Moved to ${basename(...)}` `` — `App.tsx` |
| Array methods: `.map`, `.filter`, `.slice`, `.split`, `.join` | `pendingProposals.slice(1)`, `FolderPicker.tsx`'s `displayLabel()` |
| Spread syntax | `[...prev, event]`, `new Set(prev).add(...)` |
| `Set` object | `processingFiles` state — `App.tsx` |
| Destructuring | Component props, e.g. `{ candidates, value, onChange }` — `FolderPicker.tsx` |
| Optional chaining `?.` / nullish coalescing `??` | `transient?.message ?? null` |
| Promises: `.then()` / `.finally()` | Every `window.pywebview.api.xxx()` call |
| `Math.max()` | `FolderPicker.tsx`'s `displayLabel()` |
| Regex basics | `path.split(/[\\/]+/)` — splitting a Windows path into segments |

Don't move on until you can explain every "where it's used" cell without
looking anything up.

---

## 4. TypeScript — ~2-3 days on top of JS

**Reference:** [The official TypeScript Handbook](https://www.typescriptlang.org/docs/handbook/intro.html)

Real patterns, all in `frontend/src/types.ts`:

- `interface` for object shapes — `Suggestion`, `FileSummary`, `HistoryEntry`
- Union types — `type SuggestionAction = "move_existing" | "new_folder" | "delete" | "ask_user"` (mirrors `organizer/classifier.py`'s tool schema exactly — comment says so)
- **Discriminated unions** (the more advanced, genuinely important pattern here) — `type Decision = { action: "move"; target_folder: string; ... } | { action: "delete" } | { action: "skip" }`. TypeScript narrows which fields exist based on the `action` value — this is how the frontend mirrors `actions.execute()`'s contract.
- `type BackendEvent = ProcessingStartedEvent | ProposalEvent | BackendErrorEvent` — another discriminated union, this one matching the three message shapes `organizer/pipeline.py` puts on `result_queue`
- Optional properties (`?`) — `rename_folder_to?: string`
- Generics — `useState<ProposalEvent[]>([])`
- `import type { ... }` — type-only import, erased at build time

---

## 5. React — ~1 week

**Course:** [react.dev official Learn](https://react.dev/learn)

The five hooks actually used, and where:

| Hook | Used for | Where |
|---|---|---|
| `useState` | Component-local state | `pendingProposals`, `processingFiles`, `paused` — `App.tsx` |
| `useEffect` | Registering `window.onBackendEvent`; a cleanup timer | `App.tsx` lines 29-64 |
| `useCallback` | Memoizing handlers passed down as props | `handleApprove`, `handleSkip` |
| `useRef` | Holding a timer ID across renders | `transientTimer` — `App.tsx` line 58 |
| `useMemo` | Recomputing a filtered list only when inputs change | `matches` — `FolderPicker.tsx` line 36 |

Also study:
- Props and typed prop interfaces — every component (`FolderPickerProps`, etc.)
- Conditional rendering — `{status === "awaiting_review" && currentProposal && (<SuggestionCard .../>)}`
- Controlled inputs — `value`/`onChange` in `FolderPicker`
- Lists and `key` — `key={currentProposal.file_path}`
- **Error boundaries** — `ErrorBoundary.tsx`. A real bug already hit this exactly: `window.pywebview.api` isn't guaranteed ready the instant a page loads, and an uncaught error there crashed the whole React tree with a blank screen and no message. `ErrorBoundary` is the fix — study why it exists before you remove or "simplify" it.
- **Multi-page routing without a router library** — this project doesn't use React Router. `main.tsx` picks which component to mount based on the URL hash (`#history`, `#duplicates`, or none for the main panel), because `ui/app.py` opens three separate `pywebview` windows pointed at the same dev server with different hashes. Read `main.tsx` alongside `pages/HistoryWindowPage.tsx` and `pages/DuplicatesWindowPage.tsx` to see this pattern.

---

## 6. Capstone check

Re-read `frontend/src/App.tsx` start to finish. Be able to explain, without
looking anything up:

1. Why `useEffect` registers `window.onBackendEvent` instead of just defining
   it as a normal function
2. What the `status` derivation logic (lines 136-145) does, and why it matches
   the transition rule in `UI_PLAN.md` §3
3. Why `handleApprove` uses `.finally(() => setActionInFlight(false))` instead
   of setting it inside `.then()`
4. Why `window.pywebview?.api` gets checked before use in `HistoryPanel`/
   `DuplicatesWindowPage`, and what breaks if that check is removed (see
   `UI_IMPLEMENTATION_NOTES.md` §4, bug #2)

If you can answer all four, you're ready to extend this codebase yourself —
resume `UI_PLAN.md`'s staged build order from wherever it's actually at
(check `UI_IMPLEMENTATION_NOTES.md` §5 for current status first).

---

## Suggested pacing

| Week | Focus |
|---|---|
| 1 | HTML + CSS (freeCodeCamp) |
| 2 | JavaScript fundamentals (MDN) |
| 3 | TypeScript (Handbook) + start React (react.dev) |
| 4 | Finish React, do the capstone re-read |

Adjust freely — the capstone check in §6 is the real gate, not the calendar.
