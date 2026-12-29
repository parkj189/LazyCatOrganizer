# LazyCatOrganizer

A Windows desktop app that helps sort your Downloads folder. When a download finishes, the app sends a short excerpt to
Claude, which suggests a folder and a better file name. You approve, change or skip each suggestion. Nothing is moved or
deleted until you approve it. A pixel cat at the top of the window shows what the app is doing.

[![Demo: a bill is downloaded from an email, filed with one click, and duplicates are cleaned up](docs/demo.gif)](docs/demo.mp4)

*[Full-size video](docs/demo.mp4). Recorded from the real app with example files and prepared answers. The mail window
is a mock-up.*

## Features

- **Sorting:** suggests an existing folder, a new folder, or the Recycle Bin for junk like old installers. If you have
  already filed similar files (monthly payslips, for example), it suggests the same folder again without calling Claude.
- **Duplicates:** new downloads are checked against your folders, and you can scan all folders for duplicates. A copy is
  compared byte for byte with the original before it goes to the Recycle Bin.
- **Undo:** the Activity page shows the last 1,000 files. You can undo a move or deletion if the file is still where the
  app put it.
- Light and dark mode, tray icon, and an option to start with Windows.

## Tech stack

| | |
|---|---|
| Frontend | React 19, TypeScript, CSS Modules, Canvas |
| Desktop | Electron |
| Backend | Python, SQLite |
| AI | Claude API |
| Tests | Vitest, Playwright, pytest |
| Build | Vite, electron-builder, PyInstaller |

Version 2 used Qt Quick for the UI. Version 3 replaced it with React and Electron and kept the Python backend.

## Setup

You need Windows 10 or 11, Node 24 and Python 3.13. There is no installer yet, so you have to build the app yourself.

```
git clone https://github.com/parkj189/LazyCatOrganizer.git
cd LazyCatOrganizer
npm install
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements-dev.txt
npm run dist
```

Then start `release\win-unpacked\LazyCatOrganizer.exe`. You can move the `win-unpacked` folder, but the path can't
contain a semicolon. The first start can take a while because Windows scans the new program.

On first start, the app asks for the folders it may sort files into. To get suggestions from Claude, add an API key in
Settings. You can create one at <https://platform.claude.com/settings/keys>; Anthropic charges for API use. The key is
stored in the Windows Credential Manager. If `ANTHROPIC_API_KEY` is set or you are signed in with `ant auth login`, the
app uses that instead, and you can turn this off in Settings. The default model is Claude Sonnet 5.

Without a key, or when Claude can't be reached, the app guesses from your folder names and marks the result as a guess.
"Approve all" skips guesses.

### What is sent to Claude

The file's name and size, the first 2,000 characters of its text or a small version of the image, and the names of the
folders you picked and their subfolders. Everything else stays on your computer. Settings, history and logs are in
`%LOCALAPPDATA%\LazyCatOrganizer`.

## Development

```
npm run dev             run from source with hot reload
npm run typecheck       TypeScript
npm test                unit tests for the frontend (Vitest)
npm run test:backend    backend tests (pytest)
npm run test:windows    end-to-end tests with the real app (Playwright)
```

Set `LAZYCAT_HOME` to an empty folder if you don't want to use your own settings and history while testing.

The React UI runs in Electron and talks to a Python process with JSON messages over stdin/stdout. All operations on
your files happen in Python.

| Folder | Contents |
|---|---|
| `app/main`, `app/preload` | Electron main process: windows, tray icon, notifications, starting the backend |
| `app/renderer` | React UI and the cat animation |
| `app/shared/protocol.ts` | TypeScript types for the messages between Electron and Python |
| `backend/lazycat` | Message handling and app state |
| `backend/lazycat/core` | File watching, duplicates, classification, Claude API, move/delete/undo |
| `e2e` | Playwright tests |
| `tools` | Scripts that generate the pixel art |
| `packaging` | PyInstaller config |

### Design notes

- **Finding duplicates:** files are grouped by size first, and only files with the same size are read and hashed. The
  hashes are saved in SQLite, so the next scan only reads files that are new or have changed.
- **Moving between drives:** the file is copied under a temporary name, then renamed, and only then is the original
  deleted. If the app is closed halfway, it removes the incomplete copy on the next start.
- **Separate process for the Anthropic SDK:** it is slow to import and uses about 100 MB, so it is loaded when a
  download starts and closed after 10 minutes without use.
- **Untrusted text:** file names and Claude's answers are rendered as plain text, and a content security policy blocks
  anything that isn't part of the app.
