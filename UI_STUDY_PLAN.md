# UI Study Plan

Goal: learn HTML/CSS/TypeScript/React/pywebview well enough to rebuild the panel UI
yourself, from scratch, in your own separate project - the same way you already did
with the backend (`organizer/actions.py`, `duplicates.py`, etc.): study this repo's
implementation as a reference, but write your own version and get it reviewed rather
than copying it.

**Rule for using this repo while learning: don't open the reference file for a stage
until you've already tried to build that stage yourself first.** Looking at the
answer before attempting the problem defeats the point - same principle you already
applied to the backend.

---

## 0. Where you're starting from

You already have real, transferable knowledge from the backend you actually built
yourself: your own `actions.py` (move/delete/rename/undo, folder-cleanup logic),
your own fixed `monitor.py` (the `downloaded_queue`/`mark_path_free` bug you found
and fixed), threading, defensive error handling, data structures. That's real
programming judgment, and it transfers.

What's genuinely new, not just new syntax: browser/DOM concepts, React's component
model, and the JS↔Python bridge itself (`ui/app.py`'s `JsApi` class and everything in
`frontend/`) - that entire file was written by me this session as your reference
material, not something you've built before. Don't assume you already understand how
it works going in; Stage 4 exists specifically to teach it.

---

## Stage 1 - HTML & CSS basics

**Learn:** document structure, elements/attributes, the box model, `flexbox`,
`position: fixed`/`absolute`.

**Resources:** MDN's "Learn HTML" and "Learn CSS" sections (search "MDN learn html",
"MDN flexbox") - just enough to lay out a box, an image, and some text.

**Build:** a plain `.html` file (no React, no build tool yet) with a fixed-position
box in a corner of the screen, containing a placeholder image and a line of text
below it, using flexbox to stack them. Open it directly in a browser.

**Check against:** don't check against this repo yet - there's no direct equivalent
file (the real version is JSX, not raw HTML). This stage is just about the CSS
concepts working in isolation.

---

## Stage 2 - JavaScript/TypeScript fundamentals + the DOM

**Learn:** `let`/`const`, functions, arrow functions, objects/arrays, template
strings, `JSON.parse`/`stringify` (same concept as Python's `json` module), then
TypeScript specifically: type annotations, `interface`, optional (`?`) properties.

Also, specifically: **the DOM** - the browser's live tree representation of a page,
and the handful of APIs you'll actually see used in this project: `document.getElementById`,
`window.addEventListener`, `window.location`. React sits on top of the DOM and hides
most of it from you, but this repo still touches it directly in a few places
(`main.tsx`'s routing, the `pywebviewready` listeners) - worth knowing what it is
*before* those show up, not figuring it out from context when you hit them.

**Resources:** MDN JavaScript Guide for the JS half; TypeScript Handbook's "The
Basics" and "Everyday Types" chapters for the TS half (search
"typescriptlang.org handbook") - don't read the whole handbook, just those two;
MDN's "Introduction to the DOM" page for the DOM half (search "MDN introduction to
the DOM").

**Build:** a plain `.html` file with a button and a paragraph, no React or build
tool - use `document.querySelector` to grab the button, `addEventListener('click', ...)`
to change the paragraph's text when it's clicked. Small, but it's the actual
mechanism React is built on top of, and the last time you'll write it by hand instead
of letting React handle it.

---

## Stage 3 - Project setup + a static panel

**Learn:** what `npm`/Vite actually do, React components as functions returning JSX,
props.

**Resources:** react.dev/learn, just the "Describing the UI" section. Vite's
"Getting Started" guide for the `npm create vite@latest` scaffolding step.

**Build:** scaffold your own React+TS project (`npm create vite@latest`, react-ts
template). Replace the generated `App.tsx` with a static container div + placeholder
image, positioned like your Stage 1 HTML/CSS experiment. Run `npm run dev`, view it
in a browser. No pywebview yet.

**Check against:** `frontend/src/App.tsx` and `App.css` in this repo (the shell/
layout parts only - ignore the state logic for now, you're not there yet).

---

## Stage 4 - pywebview + the bridge

**Learn:** `webview.create_window()`, `webview.start()`, `js_api` classes,
`window.pywebview.api.<method>()`, `window.evaluate_js()`. Also: the
`pywebviewready` timing gotcha we actually hit and fixed - the bridge isn't
guaranteed to exist the instant a page loads.

**Resources:** pywebview's own docs (search "pywebview create a window", "pywebview
js api"). Short library, read the whole guide.

**Build:** get your Stage 3 panel to open inside a real pywebview window instead of
a browser tab. Then wire a *fake* two-way test: a Python function that calls
`window.evaluate_js()` to change some text on the page, and a button on the page
that calls back into a Python method and you can see the result (print it, or show
it back on the page).

**Check against:** `ui/app.py`'s `JsApi` class and `_pump_events()`, and
`frontend/src/components/HistoryPanel.tsx`'s `pywebviewready` guard specifically -
that guard is the fix for a real bug we hit, worth understanding *why* it's there,
not just copying it.

---

## Stage 5 - React state + the real state machine

**Learn:** `useState`, `useEffect`, conditional rendering (`{condition && <X/>}`).

**Resources:** react.dev/learn - "Adding Interactivity" and "Managing State"
sections.

**Build:** implement the actual 5-state machine from `UI_PLAN.md` §3
(`idle`/`thinking`/`awaiting_review`/`done`/`error`) driven by real events from your
own backend's `pipeline.py` `result_queue` - not fake data this time.

**Check against:** `frontend/src/App.tsx` in full now - this is the file that ties
everything together, worth comparing your version against closely once you've built
your own.

---

## Stage 6 - The rich form (biggest single stage)

**Learn:** controlled form inputs, radio groups in React, list rendering with
`.map()`, basic client-side validation patterns.

**Build:** the full suggestion form - destination radios (existing folder w/
searchable picker, new folder w/ parent picker + nested name, delete), editable
filename, the banners (duplicate/ask_user/folder-not-found), "Approve All as
Suggested" with a confirmation prompt. Port the path/name validation helpers from
`organizer`'s original `confirm_dialog.py` logic yourself instead of looking at the
TypeScript port first.

**Check against:** `frontend/src/components/SuggestionCard.tsx` and
`FolderPicker.tsx` - and specifically the three attempts documented in
`UI_IMPLEMENTATION_NOTES.md` §4.3 for the folder-picker truncation logic, since
that's a good example of "first obvious approach doesn't actually work" that's worth
understanding rather than just taking the final version.

---

## Stage 7 - Secondary windows

**Learn:** nothing conceptually new here - this is applying everything above again,
plus one new idea: multiple pywebview windows sharing one frontend bundle via
URL-hash routing.

**Build:** the History and Duplicates windows as their own routed pages, plus the
tray icon wiring.

**Check against:** `frontend/src/main.tsx`'s hash routing, `pages/HistoryWindowPage.tsx`,
`pages/DuplicatesWindowPage.tsx`, `ui/tray.py`.

---

## Pacing note

Don't schedule this by calendar time - go stage by stage, and only move on once your
own version of that stage actually runs correctly. Some stages (3, 4) are small;
Stage 6 is genuinely the biggest chunk of work here, expect it to take longer than
the others combined.
