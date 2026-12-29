# LazyCatOrganizer

A pixel cat that lives in the corner of your Windows desktop and files your downloads. When a download finishes, the
cat hooks it, Claude reads the start of it and suggests a folder and a better name, and you say yes, change it or skip.
Nothing is moved or deleted without your answer.

[![A one-minute tour. The cat hooks a downloaded scan and rolls it between its paws while Claude reads it. The panel
suggests the Bills folder and the name "Electricity bill March 2026.pdf", and once that is approved, the cat kicks the
file into a goal. Then a second copy of a file is recognised, four files are approved together, copies are found in
all folders, and a deletion is undone.](docs/demo.gif)](docs/demo.mp4)

*The real app, with made-up files and prepared answers. [Watch it in full size](docs/demo.mp4) (1080p, 3 MB).*

- **Sorts downloads.** Into a folder you have, a new one, or the Recycle Bin for obvious junk. Files of a series you
  have filed before ("Payslip 2026-03") are suggested at once, without asking Claude.
- **Spots duplicates.** Every download is compared with your folders right away, and "Find duplicates" checks
  everything you have. It ticks only the clearest cases for you: copies still lying in Downloads and files named like a
  copy. Each one is compared byte for byte with the copy that stays before it goes to the Recycle Bin.
- **Undoes what it did.** Activity lists the last 1,000 files and what happened to them. A move or a deletion can be
  taken back for as long as the file is where the app put it.

It is a native app, made with Python and Qt Quick. There is no browser or HTML in it.

## Using it

The repository holds the source, so build the app first ([below](#working-on-it)). Then start `LazyCatOrganizer.exe` in
`dist\LazyCatOrganizer`. The folder can live anywhere without a semicolon in its path, but keep the exe and `_internal`
together. The first time, the cat asks for two things:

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

You need Windows 10 or 11 and Python 3.13.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt

python main.py                                                    run it
python -m pytest -n 6                                             test it
python -m PyInstaller --noconfirm packaging\LazyCatOrganizer.spec     build dist\LazyCatOrganizer
```

From source, instead of saving a key in Settings:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Set `LAZYCAT_HOME` to an empty folder to try things out without touching your own settings, history or key.

| Where | What |
|---|---|
| `lazycat/core` | Everything without a window: `inbox` (notices finished downloads), `library` (folders and duplicates), `classify` (where a file belongs), `claude` (the API, in a helper process of its own), `actions` (move, delete, undo), `engine` (ties them together) |
| `lazycat/ui` | `controller` (what the windows show), `choreography` (what the cat does), `stage` (draws the cat), `qml` (the windows) |
| `tools` | The pixel art, drawn in code. `python tools/make_sprites.py` writes `lazycat/assets` |
| `packaging` | How the exe is built |

A few decisions that are easy to undo by accident:

- **There is no file index.** Listing folders gives sizes for free, so only files of exactly the same size are ever
  read. That is quicker than keeping an index and never out of date.
- **A file only leaves its old place once it is complete in the new one.** That matters between two drives, where Windows
  copies and then deletes. Every step is noted in the database first, so the app can tidy up if it is interrupted.
- **Only the folder the user asked for is made.** If a suggested folder has disappeared in the meantime, that is an error
  on the card and not a reason to make it again.
- **The Anthropic SDK runs in a second process.** It takes seconds and about 100 MB to load. The helper starts when a
  download begins and ends when it hasn't been needed for ten minutes.
- **Qt draws in software.** That takes half the memory of Direct3D and leaves the graphics card asleep. It also keeps
  drawing on the main thread: the cat is painted from Python, and with Qt's render thread the two can wait for each
  other forever.
- **Words on a card are a `Label`, not a `Text`.** Screen readers only find a `Label`. A plain `Text` is for icons and
  for words inside a button, which has a name of its own. Either way they are plain text: names and reasons come from
  outside, and markup in them could make Qt load a picture from the internet.
