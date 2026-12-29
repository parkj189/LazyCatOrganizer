# LazyCatOrganizer

A pixel cat that lives in the corner of your Windows desktop and files your downloads. When a download finishes, the
cat hooks it, Claude reads the start of it and suggests a folder and a better name, and you say yes, change it or skip.
Nothing is moved or deleted without your answer.

<img src="docs/demo.gif" width="380" alt="The cat waits while file logos fly overhead, hooks the one that was downloaded, rolls it
between its paws while Claude reads it, stops it when the suggestion is ready, and kicks it into a goal once it is filed">

- **Sorts downloads.** Into a folder you have, a new one, or the Recycle Bin for obvious junk. Files of a series you
  have filed before ("Statement 2026-03") are suggested at once, without asking Claude.
- **Spots duplicates.** Every download is compared with your folders right away, and "Find duplicates" checks
  everything you have. Copies are compared byte for byte before they go to the Recycle Bin.
- **Undoes anything.** Every move and delete is listed under Activity and can be taken back.

It is a native app, made with Python and Qt Quick. There is no browser or HTML in it.

## Using it

Start `LazyCatOrganizer.exe` in `dist\LazyCatOrganizer`. The folder can live anywhere, but keep the exe and
`_internal` together. The first time, the cat asks for two things:

1. **Your folders**: the ones files may be sorted into, for example Documents and Pictures.
2. **An Anthropic API key**, which you can create at <https://platform.claude.com/settings/keys>. It is kept in the
   Windows Credential Manager. Without a key you still get duplicate detection and guesses based on folder names.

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
- **The Anthropic SDK runs in a second process.** It takes seconds and about 100 MB to load. The helper starts when a
  download begins and ends when it hasn't been needed for ten minutes.
- **Qt draws in software.** That takes half the memory of Direct3D and leaves the graphics card asleep. It also keeps
  drawing on the main thread: the cat is painted from Python, and with Qt's render thread the two can wait for each
  other forever.
- **Words on a card are a `Label`, not a `Text`.** Screen readers only find a `Label`. A plain `Text` is for icons and
  for words inside a button, which has a name of its own.
