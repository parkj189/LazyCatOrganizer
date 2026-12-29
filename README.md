# LazyCatOrganizer

A pixel cat that lives in the corner of your Windows desktop and files your downloads. When a download finishes, the
cat hooks it, Claude reads the start of it and suggests a folder and a better name, and you say yes, change it or skip.
Nothing is moved or deleted without your answer.

[![A one-minute tour. The cat hooks a downloaded scan and rolls it between its paws while Claude reads it. The panel
suggests the Bills folder and the name "Electricity bill March 2026.pdf", and once that is approved, the cat kicks the
file into a goal. Then a second copy of a file is recognised, four files are approved together, copies are found in
all folders, and a deletion is undone.](docs/demo.gif)](docs/demo.mp4)

*Made-up files and prepared answers. [Watch it in full size](docs/demo.mp4) (1080p, 3 MB). Recorded with version 2,
which looks the same.*

- **Sorts downloads.** Into a folder you have, a new one, or the Recycle Bin for obvious junk. Files of a series you
  have filed before ("Payslip 2026-03") are suggested at once, without asking Claude.
- **Spots duplicates.** Every download is compared with your folders right away, and "Find duplicates" checks
  everything you have. It ticks only the clearest cases for you: copies still lying in Downloads and files named like a
  copy. Each one is compared byte for byte with the copy that stays before it goes to the Recycle Bin.
- **Undoes what it did.** Activity lists the last 1,000 files and what happened to them. A move or a deletion can be
  taken back for as long as the file is where the app put it.

## What it's made with

| Part | With |
|---|---|
| The windows and the cat | React 19, TypeScript, CSS Modules, Canvas |
| The desktop app around them | Electron |
| Files, duplicates and undo | Python, SQLite |
| Suggestions | Claude API |
| Tests | Vitest, Playwright, pytest |
| Build | Vite, electron-builder, PyInstaller |

Up to version 2 the windows were made with Qt Quick. Version 3 has the same windows in React, on top of the same Python
code for the files.

## Using it

The repository holds the source, so build the app first ([below](#working-on-it)). Then start `LazyCatOrganizer.exe` in
`release\win-unpacked`. You can move that folder anywhere, as a whole, as long as there is no semicolon in the path. The
very first start may take half a minute, because Windows checks a new program for viruses. The cat asks for two things:

1. **Your folders**: the ones files may be sorted into, for example Documents and Pictures.
2. **An Anthropic API key**, which you can create at <https://platform.claude.com/settings/keys>. It is kept in the
   Windows Credential Manager. Without a key you still get duplicate detection and guesses based on folder names.

If you save no key, but other programs on the computer have access to Claude (an `ANTHROPIC_API_KEY`, or a sign-in with
`ant auth login`), the app uses that. Settings says so, and "Don't use it" stops it.

When Claude can't be reached, you get a guess that is marked as one. The app tries again by itself later, or right away
if you click "Ask again". A guess is never part of "Approve all".

The panel can be minimized to the taskbar like any other window. When you put it away completely (Esc), the cat keeps
watching from the tray, and a click on its icon there brings it back. Settings has "Start with Windows".

**What is sent to Claude:** the file's name and size, the first 2,000 characters of its text or a small version of the
picture, and the names of your folders, starting at the ones you picked. Everything else stays on your computer.
Settings, history and logs are in `%LOCALAPPDATA%\LazyCatOrganizer`.

## Working on it

You need Windows 10 or 11, Node 24 and Python 3.13.

```
npm install
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements-dev.txt

npm run dev             run it; what you change in the windows shows up at once
npm run typecheck       check the types
npm test                test the interface and the cat
npm run test:backend    test everything to do with files
npm run test:windows    use the real app, in windows that stay invisible
npm run dist            build release\win-unpacked
```

From source, instead of saving a key in Settings:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Set `LAZYCAT_HOME` to an empty folder to try things out without touching your own settings, history or key.

The windows are React pages in Electron's sandbox. Electron passes on what they ask for to a Python process, one line of
JSON at a time, and only that process ever touches a file.

| Where | What |
|---|---|
| `app/shared/protocol.ts` | Everything the windows and the Python half say to each other, as types. A test compares it with the Python side |
| `app/main`, `app/preload` | Electron: starts the Python half, makes the windows, the tray icon and the notifications |
| `app/renderer` | The React part: `panel` (the small window), `dashboard` (the big one), `controls` (what both use), `cat` (`choreographer` decides what the cat does, `sprites` paints it) |
| `backend/lazycat` | `server` (talks to Electron), `controller` (what the windows show, and what they can ask for) |
| `backend/lazycat/core` | Everything with files: `inbox` (notices finished downloads), `library` (folders and duplicates), `classify` (where a file belongs), `claude` (the API, in a helper process of its own), `actions` (move, delete, undo), `engine` (ties them together) |
| `e2e` | The tests that use the real app |
| `tools` | The pixel art, drawn in code. `make_sprites.py` writes `app/renderer/assets` and the icon |
| `packaging`, `electron-builder.yml` | How the Python half becomes an exe, and how everything is packed together |

A few decisions that are easy to undo by accident:

- **There is no file index.** Listing folders gives sizes for free, so only files of exactly the same size are ever
  read. That is quicker than keeping an index and never out of date.
- **A file only leaves its old place once it is complete in the new one.** That matters between two drives, where Windows
  copies and then deletes. Every step is noted in the database first, so the app can tidy up if it is interrupted.
- **Only the folder the user asked for is made.** If a suggested folder has disappeared in the meantime, that is an error
  on the card and not a reason to make it again.
- **The Anthropic SDK runs in a second process.** It takes seconds and about 100 MB to load. The helper starts when a
  download begins and ends when it hasn't been needed for ten minutes.
- **The Python half keeps its pipes to itself.** Windows gives a new process a copy of its parent's standard input, and
  the helper would hang on that one while it starts. `claim_pipes` in `server.py` puts both pipes out of reach first.
- **Electron draws in software.** That saves 65 MB and leaves the graphics card asleep.
- **A window is shown once its first picture is ready, and the cat rests while nobody can see it.** Chromium takes a new
  window for a visible one, so a panel that starts in the tray is hidden once to make that clear.
- **Text from outside stays text.** File names and reasons can contain anything. React shows them as they are, and the
  content security policy lets a window load nothing but the app's own files.
