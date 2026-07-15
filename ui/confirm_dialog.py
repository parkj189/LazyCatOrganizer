import os
import tkinter as tk
from tkinter import ttk

from organizer import actions
from ui import theme


def _format_size(num_bytes):
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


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


def show_confirm_dialog(parent, proposal, on_done):
    """Show a popup asking the user to approve/edit the AI's suggestion for
    one downloaded file. Calls on_done(decision) exactly once, where decision
    is {"action": "move"|"delete"|"skip", "target_folder": str, "filename": str,
    "rename_target_to": str|None} (target_folder/filename only present for
    "move"). The destination, the folder rename, and the file name are three
    independent choices - approving one doesn't require accepting the others.
    Nothing is moved, created, renamed, or deleted until the user clicks
    Approve."""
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
    ).pack(anchor="w", pady=(2, 12))

    # -- duplicate / AI reasoning banner --------------------------------
    if duplicate_of:
        banner = ttk.Frame(body, style="DangerBanner.TFrame", padding=10)
        banner.pack(fill="x", pady=(0, 12))
        ttk.Label(
            banner,
            text="Duplicate detected",
            background=theme.DANGER_SOFT,
            foreground="#8f2a2d",
            font=theme.FONT_SECTION,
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
    else:
        banner = ttk.Frame(body, style="Surface.TFrame", padding=10)
        banner.pack(fill="x", pady=(0, 12))
        ttk.Label(
            banner,
            text="AI suggestion",
            background=theme.SURFACE,
            foreground=theme.TEXT_MUTED,
            font=(theme.FONT_FAMILY, 9, "bold"),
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

    suggested_action = suggestion.get("action")
    suggested_target = suggestion.get("target_folder") or ""
    rename_suggestion = (suggestion.get("rename_folder_to") or "").strip()

    existing_initial = (
        suggested_target
        if suggested_action == "move_existing" and suggested_target in existing_folders
        else (existing_folders[0] if existing_folders else "")
    )
    if suggested_action == "new_folder" and suggested_target:
        parent_initial = os.path.dirname(suggested_target)
        new_name_initial = os.path.basename(suggested_target)
    else:
        parent_initial = existing_folders[0] if existing_folders else ""
        new_name_initial = ""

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

    def approve():
        action = action_var.get()
        filename = filename_var.get().strip() or summary["name"]
        if action == "existing":
            folder = existing_var.get().strip()
            if not folder or not os.path.isdir(folder):
                error_var.set("Please choose a folder from the list.")
                return
            rename_to = _normalize_rename(rename_name_var.get())
            if rename_to is None:
                error_var.set("Folder rename can't contain / or \\ - just a plain name.")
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
    win.focus_force()
