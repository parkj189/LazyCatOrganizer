"""Shared, modern-looking styling for all LazyOrganizer windows. Tkinter/ttk
can't do drop shadows or rounded corners, so the "clean/modern" look here
comes from a flat neutral palette, generous spacing, a single accent color,
and thin separators instead of heavy borders."""

import tkinter as tk
from tkinter import ttk

BG = "#f7f8fa"
SURFACE = "#ffffff"
BORDER = "#e2e5ea"
TEXT = "#16181d"
TEXT_MUTED = "#6b7280"

ACCENT = "#3b6fed"
ACCENT_HOVER = "#2f5bd1"
ACCENT_SOFT = "#eaf0ff"
ACCENT_MUTED = "#a7b0c2"  # desaturated accent - tray icon while paused

DANGER = "#e5484d"
DANGER_SOFT = "#fdecec"

WARNING = "#b7791f"
WARNING_SOFT = "#fff6e0"

FONT_FAMILY = "Segoe UI"
FONT_BASE = (FONT_FAMILY, 10)
FONT_MUTED = (FONT_FAMILY, 9)
FONT_TITLE = (FONT_FAMILY, 12, "bold")
FONT_SECTION = (FONT_FAMILY, 10, "bold")
FONT_BUTTON = (FONT_FAMILY, 10, "bold")


def apply(root):
    """Configure a ttk.Style for `root` (and every window sharing its
    interpreter) with a flat, modern theme. Call once per Tk root."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.configure(background=BG)

    style.configure(".", background=BG, foreground=TEXT, font=FONT_BASE)
    style.configure("TFrame", background=BG)
    style.configure("Surface.TFrame", background=SURFACE)
    style.configure("Banner.TFrame", background=WARNING_SOFT)
    style.configure("DangerBanner.TFrame", background=DANGER_SOFT)

    style.configure("TLabel", background=BG, foreground=TEXT, font=FONT_BASE)
    style.configure("Muted.TLabel", background=BG, foreground=TEXT_MUTED, font=FONT_MUTED)
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=FONT_TITLE)
    style.configure("Section.TLabel", background=BG, foreground=TEXT, font=FONT_SECTION)
    style.configure("Banner.TLabel", background=WARNING_SOFT, foreground="#7a5210", font=FONT_MUTED)
    style.configure("DangerBanner.TLabel", background=DANGER_SOFT, foreground="#8f2a2d", font=FONT_MUTED)
    style.configure("Error.TLabel", background=BG, foreground=DANGER, font=FONT_MUTED)

    style.configure("TRadiobutton", background=BG, foreground=TEXT, font=FONT_BASE)
    style.map("TRadiobutton", background=[("active", BG)])

    style.configure("TCheckbutton", background=BG, foreground=TEXT, font=FONT_MUTED)
    style.map("TCheckbutton", background=[("active", BG)])

    style.configure(
        "TEntry",
        fieldbackground=SURFACE,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        insertcolor=TEXT,
        padding=6,
    )
    style.map("TEntry", bordercolor=[("focus", ACCENT)])

    style.configure("TSeparator", background=BORDER)

    style.configure(
        "Primary.TButton",
        background=ACCENT,
        foreground="white",
        font=FONT_BUTTON,
        borderwidth=0,
        focusthickness=0,
        padding=(18, 9),
    )
    style.map(
        "Primary.TButton",
        background=[("active", ACCENT_HOVER), ("pressed", ACCENT_HOVER)],
        foreground=[("disabled", "#dbe4fb")],
    )

    style.configure(
        "Secondary.TButton",
        background=SURFACE,
        foreground=TEXT,
        font=FONT_BASE,
        borderwidth=1,
        focusthickness=0,
        padding=(14, 8),
    )
    style.map(
        "Secondary.TButton",
        background=[("active", "#f0f1f3")],
        bordercolor=[("!disabled", BORDER)],
    )

    style.configure(
        "Treeview",
        background=SURFACE,
        fieldbackground=SURFACE,
        foreground=TEXT,
        rowheight=26,
        borderwidth=0,
        font=FONT_BASE,
    )
    style.configure(
        "Treeview.Heading",
        background=BG,
        foreground=TEXT_MUTED,
        font=(FONT_FAMILY, 9, "bold"),
        borderwidth=0,
        relief="flat",
    )
    style.map(
        "Treeview",
        background=[("selected", ACCENT_SOFT)],
        foreground=[("selected", TEXT)],
    )
    style.map("Treeview.Heading", background=[("active", BG)])

    return style


def style_listbox(listbox):
    """Apply the flat theme to a plain tk.Listbox (ttk has no listbox)."""
    listbox.configure(
        background=SURFACE,
        foreground=TEXT,
        selectbackground=ACCENT_SOFT,
        selectforeground=TEXT,
        highlightthickness=1,
        highlightbackground=BORDER,
        highlightcolor=ACCENT,
        relief="flat",
        borderwidth=0,
        font=FONT_BASE,
        activestyle="none",
    )
