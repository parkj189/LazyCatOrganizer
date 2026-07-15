import os
import tkinter as tk
from tkinter import messagebox, ttk

from organizer import actions
from ui import theme

_ILLEGAL_NAME_CHARS = set('<>:"|?*')
_RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def _format_size(num_bytes):
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _illegal_name_reason(segment):
    """Checks ONE path segment (no separators) for Windows-illegal
    characters, reserved device names, or a trailing dot/space. Returns a
    human-readable reason it's invalid, or None if it's fine."""
    if any(ch in _ILLEGAL_NAME_CHARS for ch in segment):
        return 'can\'t contain any of: < > : " | ? *'
    if segment != segment.rstrip(" ."):
        return "can't end with a space or a period"
    if segment.split(".", 1)[0].upper() in _RESERVED_NAMES:
        return f'"{segment}" is a reserved Windows name'
    return None


def _normalize_new_folder_path(raw):
    """Turn user-typed text like 'Finance/Invoices' into a safe relative
    path with one or more nested segments (so a brand-new folder can itself
    contain a brand-new subfolder - a big category holding a small one).
    Returns None if the input is empty or tries to escape the parent."""
    raw = raw.strip().strip("/\\")
    if not raw:
        return None
    parts = [p for p in raw.replace("/", os.sep).split(os.sep) if p]
    if not parts or any(p in (".", "..") for p in parts):
        return None
    return os.path.join(*parts)


def _normalize_rename(raw):
    """A folder *rename* is a single new name for the folder the user is
    already moving into - not a path. Returns "" (no rename), the clean
    name, or None if the input is invalid (contains a path separator)."""
    raw = raw.strip()
    if not raw:
        return ""
    if "/" in raw or "\\" in raw or raw in (".", ".."):
        return None
    return raw


def _build_folder_picker(container, candidates, initial_value=""):
    """Entry + filter-as-you-type Listbox for picking an absolute folder
    path out of potentially hundreds of candidates. Returns the StringVar
    holding the currently selected/typed path."""
    value_var = tk.StringVar(value=initial_value)

    entry = ttk.Entry(container, textvariable=value_var, width=46)
    entry.pack(anchor="w", fill="x")

    list_frame = ttk.Frame(container, style="Surface.TFrame")
    listbox = tk.Listbox(list_frame, height=5, exportselection=False)
    theme.style_listbox(listbox)
    scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
    listbox.configure(yscrollcommand=scrollbar.set)
    listbox.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")
    list_frame.pack(anchor="w", fill="x", pady=(4, 0))

    def refresh(*_):
        query = value_var.get().strip().lower()
        matches = [c for c in candidates if query in c.lower()] if query else candidates
        listbox.delete(0, tk.END)
        for path in matches[:30]:
            listbox.insert(tk.END, path)

    def on_select(_event):
        selection = listbox.curselection()
        if selection:
            value_var.set(listbox.get(selection[0]))

    entry.bind("<KeyRelease>", refresh)
    listbox.bind("<<ListboxSelect>>", on_select)
    refresh()

    return value_var


def _normcase_path(path):
    return os.path.normcase(os.path.normpath(path)) if path else ""


def show_confirm_dialog(parent, proposal, on_done, pending_count=0, bulk_eligible_count=0):
    """Show a popup asking the user to approve/edit the AI's suggestion for
    one downloaded file. Calls on_done(decision) exactly once, where decision
    is {"action": "move"|"delete"|"skip", "target_folder": str, "filename": str,
    "rename_target_to": str|None} (target_folder/filename only present for
    "move"), or {"action": "_bulk_approve_suggested"} if the user clicked
    "Approve All as Suggested" *and* confirmed the follow-up prompt - the
    caller is responsible for applying that to every other pending proposal
    as well as this one. The destination, the folder rename, and the file
    name are three independent choices - approving one doesn't require
    accepting the others. Nothing is moved, created, renamed, or deleted
    until the user clicks Approve (or confirms the bulk-approve prompt).

    `pending_count` is how many *other* proposals are already queued behind
    this one, purely for the "N more waiting" indicator - it has no effect
    on this dialog's own decision. `bulk_eligible_count` is exactly how many
    files "Approve All as Suggested" would apply to (this one plus queued
    ones, excluding ask_user suggestions), shown in that button's
    confirmation prompt so a single click can never silently touch a large,
    unreviewed batch.
    """
    summary = proposal["summary"]
    suggestion = proposal["suggestion"]
    existing_folders = proposal["existing_folders"]
    duplicate_of = proposal.get("duplicate_of")

    win = tk.Toplevel(parent)
    theme.apply(win)
    win.title("New Download - LazyOrganizer")
    win.attributes("-topmost", True)
    win.resizable(False, False)
    win.configure(padx=0, pady=0)

    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)

    # -- header --------------------------------------------------------
    ttk.Label(body, text=summary["name"], style="Title.TLabel", wraplength=420).pack(anchor="w")
    ttk.Label(
        body,
        text=f"{_format_size(summary['size'])}  ·  {summary['ext'] or 'no extension'}",
        style="Muted.TLabel",
    ).pack(anchor="w", pady=(2, 0))
    if pending_count > 0:
        waiting_word = "file is" if pending_count == 1 else "files are"
        ttk.Label(
            body, text=f"{pending_count} more {waiting_word} waiting", style="Muted.TLabel"
        ).pack(anchor="w", pady=(2, 0))
    ttk.Frame(body, height=10).pack()

    ai_action = suggestion.get("action")
    suggested_action = ai_action
    suggested_target = suggestion.get("target_folder") or ""
    rename_suggestion = (suggestion.get("rename_folder_to") or "").strip()

    # Match the AI's suggested existing folder against what was actually
    # scanned, normalizing case/trailing-slash drift so a near-miss doesn't
    # silently fall back to an arbitrary unrelated folder while still
    # claiming to be the AI's pick. If nothing matches, don't fake a
    # selection - reinterpret as a new-folder suggestion (or, if the AI gave
    # us no target at all, as "not confident") so the pre-select logic below
    # does the right thing on its own.
    existing_by_normcase = {_normcase_path(f): f for f in existing_folders}
    existing_initial = ""
    folder_not_found_note = ""
    if suggested_action == "move_existing":
        matched = existing_by_normcase.get(_normcase_path(suggested_target)) if suggested_target else None
        if matched:
            existing_initial = matched
        elif suggested_target:
            folder_not_found_note = (
                "The AI's suggested folder wasn't found among your existing "
                "folders - defaulting to creating it as new."
            )
            suggested_action = "new_folder"
        else:
            suggested_action = "ask_user"
    if not existing_initial and existing_folders:
        existing_initial = existing_folders[0]

    if suggested_action == "new_folder" and suggested_target:
        parent_initial = os.path.dirname(suggested_target)
        new_name_initial = os.path.basename(suggested_target)
    else:
        parent_initial = existing_folders[0] if existing_folders else ""
        new_name_initial = ""

    # -- duplicate / AI reasoning / low-confidence banner -----------------
    if duplicate_of:
        banner = ttk.Frame(body, style="DangerBanner.TFrame", padding=10)
        banner.pack(fill="x", pady=(0, 12))
        ttk.Label(
            banner, text="Duplicate detected", style="DangerBanner.TLabel", font=theme.FONT_SECTION
        ).pack(anchor="w")
        ttk.Label(
            banner,
            text=f"Identical to a file you already have:\n{duplicate_of}",
            style="DangerBanner.TLabel",
            wraplength=400,
            justify="left",
        ).pack(anchor="w", pady=(2, 4))
        ttk.Button(
            banner,
            text="Show in Folder",
            style="Secondary.TButton",
            command=lambda: actions.reveal_in_explorer(duplicate_of),
        ).pack(anchor="w")
    elif ai_action == "ask_user":
        banner = ttk.Frame(body, style="Banner.TFrame", padding=10)
        banner.pack(fill="x", pady=(0, 12))
        ttk.Label(
            banner, text="AI isn't confident", style="Banner.TLabel", font=theme.FONT_SECTION
        ).pack(anchor="w")
        ttk.Label(
            banner,
            text=suggestion.get("reason", ""),
            style="Banner.TLabel",
            wraplength=400,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))
    elif folder_not_found_note:
        banner = ttk.Frame(body, style="Banner.TFrame", padding=10)
        banner.pack(fill="x", pady=(0, 12))
        ttk.Label(
            banner, text="Folder not found", style="Banner.TLabel", font=theme.FONT_SECTION
        ).pack(anchor="w")
        ttk.Label(
            banner, text=folder_not_found_note, style="Banner.TLabel", wraplength=400, justify="left"
        ).pack(anchor="w", pady=(2, 0))
        if suggestion.get("reason"):
            ttk.Label(
                banner,
                text=f"Original AI reasoning: {suggestion['reason']}",
                style="Banner.TLabel",
                wraplength=400,
                justify="left",
            ).pack(anchor="w", pady=(4, 0))
    else:
        banner = ttk.Frame(body, style="Surface.TFrame", padding=10)
        banner.pack(fill="x", pady=(0, 12))
        ttk.Label(
            banner,
            text="AI suggestion",
            background=theme.SURFACE,
            foreground=theme.TEXT_MUTED,
            font=theme.FONT_SECTION,
        ).pack(anchor="w")
        ttk.Label(
            banner,
            text=suggestion.get("reason", ""),
            background=theme.SURFACE,
            foreground=theme.TEXT,
            wraplength=400,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

    ttk.Label(body, text="DESTINATION", style="Muted.TLabel").pack(anchor="w", pady=(0, 4))

    action_var = tk.StringVar()

    # -- move to existing folder ----------------------------------------
    ttk.Radiobutton(
        body, text="Move to existing folder", variable=action_var, value="existing"
    ).pack(anchor="w", pady=(2, 0))
    existing_picker_frame = ttk.Frame(body)
    existing_picker_frame.pack(anchor="w", padx=24, fill="x", pady=(2, 0))
    existing_var = _build_folder_picker(existing_picker_frame, existing_folders, existing_initial)

    # Independent of which folder is picked above: optionally give that
    # folder a better name. Typeable by the user regardless of whether the
    # AI proposed anything; left blank, nothing is renamed.
    rename_row = ttk.Frame(body)
    rename_row.pack(anchor="w", padx=24, fill="x", pady=(6, 0))
    ttk.Label(
        rename_row, text="Also rename that folder to (optional)", style="Muted.TLabel"
    ).pack(anchor="w")
    rename_name_var = tk.StringVar(value=rename_suggestion)
    ttk.Entry(rename_row, textvariable=rename_name_var, width=30).pack(anchor="w", pady=(2, 0))

    ttk.Separator(body).pack(fill="x", pady=10)

    # -- create new folder ------------------------------------------------
    ttk.Radiobutton(
        body, text="Create new folder", variable=action_var, value="new"
    ).pack(anchor="w")
    new_frame = ttk.Frame(body)
    new_frame.pack(anchor="w", padx=24, fill="x", pady=(2, 0))
    ttk.Label(new_frame, text="Location", style="Muted.TLabel").pack(anchor="w")
    parent_picker_frame = ttk.Frame(new_frame)
    parent_picker_frame.pack(anchor="w", fill="x")
    parent_var = _build_folder_picker(parent_picker_frame, existing_folders, parent_initial)
    name_frame = ttk.Frame(new_frame)
    ttk.Label(
        name_frame,
        text="New folder name - nest categories with / (e.g. Finance/Invoices)",
        style="Muted.TLabel",
    ).pack(anchor="w")
    new_name_var = tk.StringVar(value=new_name_initial)
    ttk.Entry(name_frame, textvariable=new_name_var, width=32).pack(anchor="w", pady=(2, 0))
    name_frame.pack(anchor="w", fill="x", pady=(8, 0))

    ttk.Separator(body).pack(fill="x", pady=10)

    # -- trash / skip -----------------------------------------------------
    trash_label = "Move to Recycle Bin (duplicate)" if duplicate_of else "Move to Recycle Bin"
    ttk.Radiobutton(body, text=trash_label, variable=action_var, value="delete").pack(
        anchor="w", pady=2
    )
    ttk.Radiobutton(body, text="Decide later (Skip)", variable=action_var, value="skip").pack(
        anchor="w", pady=2
    )

    ttk.Separator(body).pack(fill="x", pady=10)

    # -- filename -----------------------------------------------------
    # Independent of the destination above: whatever folder ends up chosen,
    # the file is saved under this name. Always editable by typing.
    ttk.Label(body, text="FILE NAME", style="Muted.TLabel").pack(anchor="w", pady=(0, 4))
    filename_frame = ttk.Frame(body)
    filename_var = tk.StringVar(value=suggestion.get("suggested_filename") or summary["name"])
    ttk.Entry(filename_frame, textvariable=filename_var, width=40).pack(anchor="w")
    filename_frame.pack(anchor="w", fill="x")

    error_var = tk.StringVar()
    ttk.Label(body, textvariable=error_var, style="Error.TLabel").pack(anchor="w", pady=(6, 0))

    # pre-select a radio option based on the AI's suggestion (or the
    # duplicate check); nothing is actually done until Approve is clicked
    if duplicate_of:
        action_var.set("delete")
    elif suggested_action == "move_existing" and existing_initial:
        action_var.set("existing")
    elif suggested_action == "new_folder":
        action_var.set("new")
    elif suggested_action == "delete":
        action_var.set("delete")
    else:
        action_var.set("skip")

    def finish(decision):
        win.destroy()
        on_done(decision)

    def skip():
        finish({"action": "skip"})

    def approve_all_suggested():
        # A single click here can apply to many files at once with no
        # further per-file review, so require an explicit, specific
        # confirmation before it does anything.
        confirmed = messagebox.askyesno(
            "Approve All as Suggested",
            f"This will immediately apply the AI's own suggestion to "
            f"{bulk_eligible_count} file(s) - moving, deleting, or renaming "
            f"folders as needed - without showing a dialog for each one. "
            f"Files the AI wasn't confident about stay queued for individual "
            f"review.\n\nContinue?",
            parent=win,
        )
        if confirmed:
            finish({"action": "_bulk_approve_suggested"})

    def approve():
        action = action_var.get()
        filename = filename_var.get().strip() or summary["name"]
        if "/" in filename or "\\" in filename:
            error_var.set("File name can't contain / or \\.")
            return
        name_problem = _illegal_name_reason(filename)
        if name_problem:
            error_var.set(f"File name {name_problem}.")
            return

        if action == "existing":
            folder = existing_var.get().strip()
            if not folder or not os.path.isdir(folder):
                error_var.set("Please choose a folder from the list.")
                return
            rename_to = _normalize_rename(rename_name_var.get())
            if rename_to is None:
                error_var.set("Folder rename can't contain / or \\ - just a plain name.")
                return
            if rename_to:
                rename_problem = _illegal_name_reason(rename_to)
                if rename_problem:
                    error_var.set(f"Folder rename {rename_problem}.")
                    return
            finish(
                {
                    "action": "move",
                    "target_folder": folder,
                    "filename": filename,
                    "rename_target_to": rename_to or None,
                }
            )
        elif action == "new":
            parent = parent_var.get().strip()
            if not parent or not os.path.isdir(parent):
                error_var.set("Please choose a location for the new folder from the list.")
                return
            relative = _normalize_new_folder_path(new_name_var.get())
            if not relative:
                error_var.set("Please enter a valid new folder name.")
                return
            for segment in relative.split(os.sep):
                segment_problem = _illegal_name_reason(segment)
                if segment_problem:
                    error_var.set(f'Folder name "{segment}" {segment_problem}.')
                    return
            finish(
                {
                    "action": "move",
                    "target_folder": os.path.join(parent, relative),
                    "filename": filename,
                }
            )
        elif action == "delete":
            finish({"action": "delete"})
        else:
            finish({"action": "skip"})

    button_frame = ttk.Frame(body)
    if pending_count > 0:
        ttk.Button(
            button_frame,
            text="Approve All as Suggested",
            style="Secondary.TButton",
            command=approve_all_suggested,
        ).pack(side="left")
    ttk.Button(button_frame, text="Approve", style="Primary.TButton", command=approve).pack(
        side="right"
    )
    ttk.Button(button_frame, text="Skip", style="Secondary.TButton", command=skip).pack(
        side="right", padx=(0, 8)
    )
    button_frame.pack(anchor="e", fill="x", pady=(16, 0))

    win.protocol("WM_DELETE_WINDOW", skip)
    win.grab_set()
    win.lift()
