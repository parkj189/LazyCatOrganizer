import os
import threading
import tkinter as tk
from tkinter import ttk

from organizer import actions, index_db
from organizer.config import ROOT_FOLDERS
from organizer.logging_setup import get_logger
from ui import theme

logger = get_logger(__name__)


def _format_size(num_bytes):
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def open_duplicates_window(parent):
    """Scan every file already sitting under ROOT_FOLDERS - not just new
    downloads - and list files that are byte-for-byte identical to another
    file already in the library, so duplicates from long before
    LazyOrganizer was watching can be found and cleaned up too."""
    win = tk.Toplevel(parent)
    theme.apply(win)
    win.title("Duplicate Files - LazyOrganizer")
    win.geometry("780x520")
    win.minsize(600, 360)

    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)

    header_row = ttk.Frame(body)
    header_row.pack(fill="x")
    ttk.Label(header_row, text="Duplicate Files", style="Title.TLabel").pack(side="left")
    rescan_button = ttk.Button(header_row, text="Rescan", style="Secondary.TButton")
    rescan_button.pack(side="right")

    status_var = tk.StringVar(value="Scanning your folders for duplicates...")
    status_label = ttk.Label(body, textvariable=status_var, style="Muted.TLabel")
    status_label.pack(anchor="w", pady=(2, 12))

    def set_status(text, is_error=False):
        status_var.set(text)
        status_label.configure(style="Error.TLabel" if is_error else "Muted.TLabel")

    def _safe_after(fn):
        win.after(0, lambda: fn() if win.winfo_exists() else None)

    list_container = ttk.Frame(body, style="Surface.TFrame")
    list_container.pack(fill="both", expand=True)

    canvas = tk.Canvas(list_container, background=theme.SURFACE, highlightthickness=0)
    scrollbar = ttk.Scrollbar(list_container, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    rows_frame = ttk.Frame(canvas, style="Surface.TFrame")
    rows_window = canvas.create_window((0, 0), window=rows_frame, anchor="nw")

    def on_rows_configure(_event):
        canvas.configure(scrollregion=canvas.bbox("all"))

    def on_canvas_configure(event):
        canvas.itemconfigure(rows_window, width=event.width)

    rows_frame.bind("<Configure>", on_rows_configure)
    canvas.bind("<Configure>", on_canvas_configure)

    def on_mousewheel(event):
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def unbind_wheel(_event=None):
        try:
            canvas.unbind_all("<MouseWheel>")
        except tk.TclError:
            pass

    # Bound on the whole window (not just the canvas) - binding on the
    # canvas alone means moving onto any child row widget fires <Leave> on
    # the canvas (children aren't the canvas), unbinding scroll the instant
    # the pointer is over actual list content. Only steal the global
    # mousewheel binding while the pointer is inside this window at all, so
    # other windows keep scrolling normally.
    win.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", on_mousewheel))
    win.bind("<Leave>", unbind_wheel)
    win.protocol("WM_DELETE_WINDOW", lambda: (unbind_wheel(), win.destroy()))

    def render_groups(groups):
        scroll_pos = canvas.yview()[0]
        for child in rows_frame.winfo_children():
            child.destroy()

        if not groups:
            ttk.Label(
                rows_frame,
                text="No duplicate files found.",
                background=theme.SURFACE,
                foreground=theme.TEXT_MUTED,
            ).pack(anchor="w", padx=12, pady=12)
            return

        for file_hash, paths in sorted(groups.items(), key=lambda kv: os.path.basename(kv[1][0])):
            group_frame = ttk.Frame(rows_frame, style="Surface.TFrame", padding=(12, 10))
            group_frame.pack(fill="x", anchor="w")

            try:
                size_label = _format_size(os.path.getsize(paths[0]))
            except OSError:
                size_label = ""
            ttk.Label(
                group_frame,
                text=f"{os.path.basename(paths[0])}  ·  {len(paths)} copies  ·  {size_label} each",
                background=theme.SURFACE,
                font=theme.FONT_SECTION,
            ).pack(anchor="w")

            for path in paths:
                _build_row(group_frame, path, file_hash)

            ttk.Separator(rows_frame).pack(fill="x", pady=8)

        rows_frame.update_idletasks()
        canvas.configure(scrollregion=canvas.bbox("all"))
        canvas.yview_moveto(scroll_pos)

    def _build_row(group_frame, path, file_hash):
        row = ttk.Frame(group_frame, style="Surface.TFrame")
        row.pack(fill="x", anchor="w", pady=(4, 0))

        # Reserve the buttons' space first (packed right) so a long path
        # can never push them out of view - it just wraps instead.
        button_row = ttk.Frame(row, style="Surface.TFrame")
        button_row.pack(side="right")

        def delete_this():
            try:
                actions.trash(path)
            except Exception as exc:
                logger.error(f"Failed to delete {path}: {exc}")
                set_status(f"Couldn't delete {os.path.basename(path)}: {exc}", is_error=True)
                return
            index_db.remove(path)
            groups = index_db.find_duplicate_groups()
            finish(groups)

        ttk.Button(
            button_row, text="Delete", style="Secondary.TButton", command=delete_this
        ).pack(side="right", padx=(6, 0))
        ttk.Button(
            button_row,
            text="Show in Folder",
            style="Secondary.TButton",
            command=lambda p=path: actions.reveal_in_explorer(p),
        ).pack(side="right")

        ttk.Label(
            row,
            text=path,
            background=theme.SURFACE,
            foreground=theme.TEXT_MUTED,
            font=theme.FONT_MUTED,
            wraplength=380,
            justify="left",
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))

    def finish(groups):
        total = sum(len(paths) for paths in groups.values())
        if groups:
            set_status(f"Found {len(groups)} set(s) of duplicates, {total} files total.")
        else:
            set_status("No duplicates found.")
        render_groups(groups)
        rescan_button.state(["!disabled"])

    def scan_failed(error_message):
        set_status(f"Scan failed: {error_message}", is_error=True)
        rescan_button.state(["!disabled"])

    def rescan():
        rescan_button.state(["disabled"])
        set_status("Scanning your folders for duplicates...")

        def work():
            def on_progress(seen_count):
                # Throttled - firing a Tk update per file would flood the
                # event queue on a large library.
                if seen_count % 200 == 0:
                    _safe_after(lambda: set_status(f"Scanning... {seen_count:,} files checked so far"))

            try:
                index_db.rebuild_index(ROOT_FOLDERS, on_progress=on_progress)
                groups = index_db.find_duplicate_groups()
            except Exception as exc:
                # Log here, inside the except block, while the traceback is
                # still live - `exc` itself can't be captured by the lambda
                # below (Python clears it the moment this block exits), so
                # the message is pulled out into a plain str first.
                logger.exception("Duplicate scan failed")
                error_message = str(exc)
                _safe_after(lambda: scan_failed(error_message))
                return
            _safe_after(lambda: finish(groups))

        threading.Thread(target=work, daemon=True).start()

    rescan_button.configure(command=rescan)
    rescan()
