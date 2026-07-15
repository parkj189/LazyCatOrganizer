import os
import tkinter as tk
from tkinter import ttk

from organizer import actions, history
from organizer.logging_setup import get_logger
from ui import theme

logger = get_logger(__name__)

_ACTION_LABELS = {
    "moved": "Moved",
    "deleted": "Deleted",
    "skipped": "Skipped",
    "undo": "Undone",
    "failed": "Failed",
}


def open_history_window(parent):
    win = tk.Toplevel(parent)
    theme.apply(win)
    win.title("Recent Activity - LazyOrganizer")
    win.geometry("760x480")
    win.minsize(600, 360)

    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)

    ttk.Label(body, text="Recent Activity", style="Title.TLabel").pack(anchor="w")
    ttk.Label(
        body,
        text="Everything LazyOrganizer has done to your downloads.",
        style="Muted.TLabel",
    ).pack(anchor="w", pady=(2, 12))

    table_frame = ttk.Frame(body, style="Surface.TFrame")
    table_frame.pack(fill="both", expand=True)

    columns = ("time", "file", "action", "location")
    tree = ttk.Treeview(table_frame, columns=columns, show="headings")
    tree.heading("time", text="TIME")
    tree.heading("file", text="FILE")
    tree.heading("action", text="ACTION")
    tree.heading("location", text="LOCATION")
    tree.column("time", width=175, minwidth=175)
    tree.column("file", width=190)
    tree.column("action", width=90)
    tree.column("location", width=260)

    scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    tree.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    footer = ttk.Frame(body)
    footer.pack(fill="x", pady=(12, 0))

    status_var = tk.StringVar()
    ttk.Label(footer, textvariable=status_var, style="Muted.TLabel").pack(side="left")

    undo_button = ttk.Button(footer, text="Undo Last Move", style="Secondary.TButton")
    undo_button.pack(side="right")

    error_var = tk.StringVar()
    ttk.Label(body, textvariable=error_var, style="Error.TLabel").pack(anchor="w", pady=(6, 0))

    def refresh():
        tree.delete(*tree.get_children())
        for entry in history.read_recent():
            action = entry.get("action")
            location = entry.get("destination") or entry.get("original_path") or ""
            tree.insert(
                "",
                "end",
                values=(
                    entry.get("timestamp", "")[:19].replace("T", " "),
                    os.path.basename(entry.get("original_path", "")),
                    _ACTION_LABELS.get(action, action),
                    location,
                ),
            )

        undoable = history.last_undoable_entry()
        if undoable:
            undo_button.state(["!disabled"])
            status_var.set(f"Can undo: {os.path.basename(undoable['original_path'])}")
        else:
            undo_button.state(["disabled"])
            status_var.set("Nothing to undo (Recycle Bin moves must be restored from Explorer)")

    def do_undo():
        entry = history.last_undoable_entry()
        if not entry:
            return
        error_var.set("")
        try:
            restored_path = actions.undo_move(entry["original_path"], entry["destination"])
        except Exception as exc:
            logger.error(f"Undo failed for {entry['original_path']}: {exc}")
            error_var.set(f"Undo failed: {exc}")
            return
        history.record(
            {
                "original_path": entry["destination"],
                "action": "undo",
                "destination": restored_path,
                "filename": os.path.basename(restored_path),
                "reason": f"Undid move of {os.path.basename(entry['original_path'])}",
            }
        )
        refresh()

    undo_button.configure(command=do_undo)
    refresh()
