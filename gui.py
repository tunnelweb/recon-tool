#!/usr/bin/env python3
"""
gui.py - desktop gui for the recon tool. just run: python gui.py
"""

import os
import sys
import json
import queue
import threading
import webbrowser
import tempfile
import urllib.parse
from pathlib import Path

try:
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import ttk, filedialog, messagebox
except ImportError:
    sys.stderr.write(
        "tkinter is missing. It ships with Python on Windows, but most Linux\n"
        "distributions package it separately:\n"
        "  Debian/Ubuntu   sudo apt install python3-tk\n"
        "  Fedora          sudo dnf install python3-tkinter\n"
        "  Arch            sudo pacman -S tk\n"
        "  openSUSE        sudo zypper install python313-tk\n"
    )
    raise SystemExit(1)

from modules.username_search import search_username, search_name, SITES
from modules.email_check import check_email, check_domain_signals
from modules.gravatar_check import check_gravatar
from modules.phone_check import check_phone
from modules.paste_search import search_pastes
from modules.wayback import get_snapshots
from modules.dork_generator import generate_dorks
from modules.html_report import generate_html_report
from modules.pdf_report import generate_pdf_report
from modules.domain_info import get_domain_info
from modules.subdomain_enum import enumerate_subdomains
from modules.exif_tool import extract_exif
from modules.doc_metadata import extract_document_metadata
from modules.graph_builder import build_graph_svg
from modules.timeline import build_timeline_svg
from modules.correlate import build_correlations
from modules.confidence_tier import confidence_tier
from modules.config import read_config, write_config, get_config_path
from modules.cache import cache_clear
from datetime import datetime, timezone

BG = "#22252a"
PANEL = "#2b2f35"
PANEL_LIGHT = "#353a41"
TEXT = "#d9d7d2"
ACCENT = "#5f97b0"
ACCENT_HOVER = "#78adc4"
ACCENT_TEXT = "#1b1e22"
GREEN = "#7fa96b"
RED = "#c8695e"
YELLOW = "#c6a02c"
MUTED = "#8b9098"
BORDER = "#3b4149"

FONT = FONT_BOLD = FONT_SUB = MONO = MONO_BOLD = None

# tk only reaches for these when fontconfig gives it nothing. theyre bitmap
# fonts and they look it
LEGACY = ("helvetica", "fixed", "clean", "courier", "times")


def _replace_legacy(family, candidates):
    if family.lower() not in LEGACY:
        return family
    installed = {f.lower() for f in tkfont.families()}
    for face in candidates:
        if face.lower() in installed:
            return face
    return family


def _init_fonts():
    """has to run after theres a root window, tk cant read font settings before one exists."""
    global FONT, FONT_BOLD, FONT_SUB, MONO, MONO_BOLD
    base = tkfont.nametofont("TkDefaultFont").actual()
    # segoe ui on windows, whatever the desktop is set to on linux. matching the
    # rest of the users windows beats picking a face we happen to like
    ui = _replace_legacy(base["family"], ("DejaVu Sans", "Liberation Sans"))
    mono = _replace_legacy(tkfont.nametofont("TkFixedFont").actual("family"),
                           ("DejaVu Sans Mono", "Liberation Mono"))
    # negative means pixels, positive means points, so smaller moves toward zero
    size = base["size"] or 9
    sub = size - 1 if size > 0 else size + 1
    FONT = (ui, size)
    FONT_BOLD = (ui, size, "bold")
    FONT_SUB = (ui, sub)
    MONO = (mono, size)
    MONO_BOLD = (mono, size, "bold")


def _init_ttk_style():
    """progress bar is the only ttk widget here, clam is the one theme both platforms have."""
    style = ttk.Style()
    if "clam" in style.theme_names():
        style.theme_use("clam")
    style.configure(
        "Recon.Horizontal.TProgressbar",
        troughcolor=PANEL, bordercolor=BORDER, background=ACCENT,
        lightcolor=ACCENT, darkcolor=ACCENT, thickness=8,
    )
    # plain tk.Scrollbar draws motif grey on x11 and cant be recoloured
    style.configure(
        "Recon.Vertical.TScrollbar",
        troughcolor=PANEL, background=PANEL_LIGHT, bordercolor=PANEL,
        lightcolor=PANEL_LIGHT, darkcolor=PANEL_LIGHT, arrowcolor=MUTED,
        arrowsize=12,
    )
    style.map(
        "Recon.Vertical.TScrollbar",
        background=[("active", BORDER)], arrowcolor=[("active", TEXT)],
    )


def _resource_path(relative_path):
    """works whether were running from source or a pyinstaller build."""
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


def _apply_window_icon(root):
    """windows takes the .ico as is, x11 tk cant read that format so convert it first."""
    icon = _resource_path(os.path.join("assets", "icon.ico"))
    if not os.path.exists(icon):
        return
    if sys.platform == "win32":
        try:
            root.iconbitmap(icon)
            return
        except tk.TclError:
            pass
    try:
        from PIL import Image
        png = os.path.join(tempfile.gettempdir(), "recon-tool-icon.png")
        Image.open(icon).convert("RGBA").save(png)
        photo = tk.PhotoImage(file=png)
        root.iconphoto(True, photo)
        # tk throws the image away if nothing on our side still holds it
        root._recon_icon = photo
    except Exception:
        pass


class ReconGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Recon Tool")
        # form keeps growing, this fits it without a scrollbar
        self.root.geometry("860x800")
        # linux ui fonts run wider than segoe, the bottom row clips below this
        self.root.minsize(760, 620)
        self.root.configure(bg=BG)

        _apply_window_icon(self.root)

        self.report = None
        self.image_path = None
        self.document_path = None
        self.msg_queue = queue.Queue()
        self._link_counter = 0
        self._username_heading_written = False
        self._username_found_count = 0
        self._username_total = 0
        self._username_skipped_count = 0
        self._name_search_found_count = 0
        self._green_hits = []

        self._build_menubar()
        self._build_form()
        self._build_files_section()
        self._build_run_bar()
        # status bar before output, pack gives out space in call order and
        # output expands, so it eats everything left if it goes first
        self._build_status_bar()
        self._build_output()

        self.root.after(100, self._poll_queue)


    def _build_menubar(self):
        opts = dict(
            bg=PANEL, fg=TEXT, activebackground=ACCENT, activeforeground=ACCENT_TEXT,
            disabledforeground=MUTED, borderwidth=0, tearoff=0,
        )
        bar = tk.Menu(self.root, **opts)

        file_menu = tk.Menu(bar, **opts)
        file_menu.add_command(label="Save JSON", command=self._save_json, state="disabled")
        file_menu.add_command(label="Save HTML report", command=self._save_html, state="disabled")
        file_menu.add_command(label="Save PDF", command=self._save_pdf, state="disabled")
        file_menu.add_separator()
        file_menu.add_command(label="Quit", command=self.root.destroy)
        bar.add_cascade(label="File", menu=file_menu)

        self.view_menu = tk.Menu(bar, **opts)
        self.view_menu.add_command(label="Graph", command=self._view_graph, state="disabled")
        self.view_menu.add_command(label="Timeline", command=self._view_timeline, state="disabled")
        bar.add_cascade(label="View", menu=self.view_menu)

        tools = tk.Menu(bar, **opts)
        tools.add_command(label="Settings", command=self._open_settings)
        tools.add_command(label="Clear cache", command=self._clear_cache)
        bar.add_cascade(label="Tools", menu=tools)

        help_menu = tk.Menu(bar, **opts)
        help_menu.add_command(label="About", command=self._show_about)
        bar.add_cascade(label="Help", menu=help_menu)

        self.root.config(menu=bar)

        # everything that needs a finished report before it does anything
        self._report_entries = [
            (file_menu, "Save JSON"), (file_menu, "Save HTML report"),
            (file_menu, "Save PDF"), (self.view_menu, "Graph"),
            (self.view_menu, "Timeline"),
        ]

    def _set_report_actions(self, state):
        for menu, label in self._report_entries:
            menu.entryconfig(label, state=state)

    def _clear_cache(self):
        cache_clear()
        self.status_label.config(text="Cache cleared")

    def _show_about(self):
        messagebox.showinfo(
            "Recon Tool",
            "Recon Tool\n\n"
            "Looks up a name, handle, email, phone or domain across public\n"
            "sources, and reads metadata out of local images and documents.\n\n"
            "Everything it queries is public. Nothing is sent to whoever\n"
            "you are looking up.",
        )

    def _section_label(self, parent, text):
        tk.Label(
            parent, text=text, bg=BG, fg=TEXT, font=FONT_BOLD,
        ).pack(anchor="w", pady=(2, 6))

    def _build_form(self):
        outer = tk.Frame(self.root, bg=BG, padx=12, pady=10)
        outer.pack(fill="x")
        self._section_label(outer, "Identity lookup")

        frame = tk.Frame(outer, bg=BG)
        frame.pack(fill="x")

        self.entries = {}
        fields = [
            ("Name", "name", "Full Name"),
            ("Username", "username", "handle"),
            ("Email", "email", "name@example.com"),
            ("Phone", "phone", "+15551234567"),
            ("Domain", "domain", "example.com"),
        ]

        for i, (label, key, placeholder) in enumerate(fields):
            tk.Label(frame, text=label, bg=BG, fg=TEXT, font=FONT, width=9, anchor="w").grid(
                row=i, column=0, sticky="w", pady=3
            )
            entry = tk.Entry(
                frame, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                font=FONT, relief="flat", highlightthickness=1,
                highlightbackground=BORDER, highlightcolor=ACCENT,
            )
            entry.grid(row=i, column=1, sticky="ew", padx=(8, 0), pady=3, ipady=3)
            self.entries[key] = entry

        frame.columnconfigure(1, weight=1)

        # these two hit slow apis so theyre off unless you ask for them
        toggles = tk.Frame(outer, bg=BG)
        toggles.pack(fill="x", pady=(8, 0))

        self.paste_var = tk.BooleanVar(value=False)
        self.wayback_var = tk.BooleanVar(value=False)
        self.name_search_var = tk.BooleanVar(value=False)

        tk.Checkbutton(
            toggles, text="Search paste dumps", variable=self.paste_var,
            bg=BG, fg=TEXT, selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
            font=FONT_SUB, anchor="w", highlightthickness=0, borderwidth=0,
        ).pack(side="left", padx=(0, 16))

        tk.Checkbutton(
            toggles, text="Wayback snapshots", variable=self.wayback_var,
            bg=BG, fg=TEXT, selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
            font=FONT_SUB, anchor="w", highlightthickness=0, borderwidth=0,
        ).pack(side="left", padx=(0, 16))

        tk.Checkbutton(
            toggles, text="Guess handles from the name",
            variable=self.name_search_var,
            bg=BG, fg=TEXT, selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
            font=FONT_SUB, anchor="w", highlightthickness=0, borderwidth=0,
        ).pack(side="left")

    def _build_files_section(self):
        outer = tk.Frame(self.root, bg=BG, padx=12)
        outer.pack(fill="x", pady=(0, 6))
        self._section_label(outer, "Local file analysis")

        frame = tk.Frame(outer, bg=BG)
        frame.pack(fill="x")
        frame.columnconfigure(1, weight=1)

        tk.Label(frame, text="Image", bg=BG, fg=TEXT, font=FONT, width=9, anchor="w").grid(
            row=0, column=0, sticky="w", pady=4
        )
        self.image_label = tk.Label(
            frame, text="No file selected", bg=PANEL, fg=MUTED, font=FONT,
            anchor="w", relief="flat", padx=8,
        )
        self.image_label.grid(row=0, column=1, sticky="ew", padx=(8, 6), pady=3, ipady=3)
        self._ghost_button(frame, "Browse...", self._pick_image).grid(row=0, column=2, pady=4)

        tk.Label(frame, text="Document", bg=BG, fg=TEXT, font=FONT, width=9, anchor="w").grid(
            row=1, column=0, sticky="w", pady=4
        )
        self.document_label = tk.Label(
            frame, text="No file selected", bg=PANEL, fg=MUTED, font=FONT,
            anchor="w", relief="flat", padx=8,
        )
        self.document_label.grid(row=1, column=1, sticky="ew", padx=(8, 6), pady=3, ipady=3)
        self._ghost_button(frame, "Browse...", self._pick_document).grid(row=1, column=2, pady=4)

    def _ghost_button(self, parent, text, command):
        return tk.Button(
            parent, text=text, command=command,
            bg=PANEL, fg=TEXT, font=FONT, relief="flat", padx=10, pady=3,
            activebackground=PANEL_LIGHT, activeforeground=TEXT,
            borderwidth=0, highlightthickness=1, highlightbackground=BORDER,
            disabledforeground=MUTED,
        )

    def _build_run_bar(self):
        btn_frame = tk.Frame(self.root, bg=BG, padx=12, pady=4)
        btn_frame.pack(fill="x")

        self.run_btn = tk.Button(
            btn_frame, text="Run scan", command=self._start_scan,
            bg=ACCENT, fg=ACCENT_TEXT, font=FONT_BOLD,
            relief="flat", padx=14, pady=5, activebackground=ACCENT_HOVER,
            borderwidth=0, highlightthickness=0,
        )
        self.run_btn.pack(side="left")

    def _build_output(self):
        out_frame = tk.Frame(self.root, bg=BG, padx=12, pady=2)
        out_frame.pack(fill="both", expand=True, pady=(0, 6))

        container = tk.Frame(out_frame, bg=PANEL, highlightthickness=1, highlightbackground=BORDER)
        container.pack(fill="both", expand=True)

        self.output = tk.Text(
            container, bg=PANEL, fg=TEXT, font=MONO, relief="flat",
            wrap="word", padx=8, pady=6, highlightthickness=0, borderwidth=0,
        )
        scrollbar = ttk.Scrollbar(
            container, command=self.output.yview, style="Recon.Vertical.TScrollbar")
        self.output.configure(yscrollcommand=scrollbar.set)
        self.output.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.output.tag_configure("hit", foreground=GREEN)
        self.output.tag_configure("breach", foreground=RED)
        self.output.tag_configure("caution", foreground=YELLOW)
        self.output.tag_configure("muted", foreground=MUTED)
        self.output.tag_configure("heading", foreground=ACCENT, font=MONO_BOLD)
        self.output.tag_configure("link", foreground=ACCENT)
        self.output.tag_configure("underline", underline=True)
        self.output.config(state="disabled")

        self._write_placeholder()

    def _write_placeholder(self):
        self.output.config(state="normal")
        self.output.insert(
            "end",
            "Fill in a field above, or pick a file, then hit Run scan.\n"
            "Results appear here as each check finishes.",
            "muted",
        )
        self.output.config(state="disabled")

    def _build_status_bar(self):
        # packed before the output panel, pack hands out space in call order and
        # output has expand=True so it would swallow the lot otherwise
        bar = tk.Frame(self.root, bg=PANEL, height=24)
        bar.pack(fill="x", side="bottom")
        tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x", side="bottom")

        self.status_label = tk.Label(
            bar, text="Ready", bg=PANEL, fg=MUTED, font=FONT_SUB, anchor="w", padx=8,
        )
        self.status_label.pack(side="left", pady=3)

        # starts empty rather than indeterminate, a parked block looks like a stall
        self.progress = ttk.Progressbar(
            bar, mode="determinate", maximum=100, value=0, length=120,
            style="Recon.Horizontal.TProgressbar",
        )
        self.progress.pack(side="right", padx=8, pady=6)


    def _pick_image(self):
        path = filedialog.askopenfilename(
            title="Select an image",
            filetypes=[("Images", "*.jpg *.jpeg *.png *.tiff *.heic"), ("All files", "*.*")],
        )
        if path:
            self.image_path = path
            display = path if len(path) < 55 else "..." + path[-52:]
            self.image_label.config(text=display, fg=TEXT)

    def _pick_document(self):
        path = filedialog.askopenfilename(
            title="Select a document",
            filetypes=[("Documents", "*.pdf *.docx"), ("All files", "*.*")],
        )
        if path:
            self.document_path = path
            display = path if len(path) < 55 else "..." + path[-52:]
            self.document_label.config(text=display, fg=TEXT)


    def _start_scan(self):
        name = self.entries["name"].get().strip() or None
        username = self.entries["username"].get().strip() or None
        email = self.entries["email"].get().strip() or None
        phone = self.entries["phone"].get().strip() or None
        domain = self.entries["domain"].get().strip() or None
        image = self.image_path
        document = self.document_path
        do_paste = self.paste_var.get()
        do_wayback = self.wayback_var.get()
        do_name_search = self.name_search_var.get()

        if not any([name, username, email, phone, domain, image, document]):
            messagebox.showinfo("Recon Tool", "Fill in at least one field, or pick a file.")
            return

        self.run_btn.config(state="disabled")
        self._set_report_actions("disabled")
        self.progress.config(mode="indeterminate")
        self.progress.start(12)
        self.status_label.config(text="Running...")

        self._clear_output()
        self._username_heading_written = False
        self._username_found_count = 0
        self._username_total = 0
        self._username_skipped_count = 0
        self._green_hits = []

        thread = threading.Thread(
            target=self._run_scan_thread,
            args=(name, username, email, phone, domain, image, document, do_paste, do_wayback, do_name_search),
            daemon=True,
        )
        thread.start()

    def _run_scan_thread(self, name, username, email, phone, domain, image, document,
                          do_paste, do_wayback, do_name_search):
        try:
            report = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "target_name": name,
                "targets": {},
            }

            if username:
                self.msg_queue.put(("status", f"Checking username: {username}"))
                self.msg_queue.put(("username_start", username))

                def on_result(r):
                    self.msg_queue.put(("username_result", r))

                results = search_username(username, real_name=name, on_result=on_result)
                report["targets"]["username"] = {"value": username, "results": results}
                self.msg_queue.put(("username_finished", None))

            if email:
                self.msg_queue.put(("status", f"Checking email: {email}"))
                report["targets"]["email"] = {
                    "value": email,
                    "results": check_email(email),
                }
                report["targets"]["email"]["domain_signals"] = check_domain_signals(email)

                self.msg_queue.put(("status", f"Checking Gravatar: {email}"))
                report["targets"]["gravatar"] = {"value": email, "results": check_gravatar(email)}

            if phone:
                self.msg_queue.put(("status", f"Checking phone: {phone}"))
                report["targets"]["phone"] = {"value": phone, "results": check_phone(phone)}

            if domain:
                self.msg_queue.put(("status", f"WHOIS + DNS lookup: {domain}"))
                self.msg_queue.put(("domain_progress", (0, 3)))
                report["targets"]["domain_info"] = get_domain_info(
                    domain,
                    on_progress=lambda stage, total: self.msg_queue.put(("domain_progress", (stage, 3))),
                )

                self.msg_queue.put(("status", f"Enumerating subdomains: {domain}"))
                report["targets"]["subdomains"] = enumerate_subdomains(
                    domain, on_status=lambda msg: self.msg_queue.put(("status", msg))
                )
                self.msg_queue.put(("domain_progress", (3, 3)))
                self.msg_queue.put(("domain_progress_done", None))

                if do_wayback:
                    self.msg_queue.put(("status", f"Pulling Wayback snapshots: {domain}"))
                    report["targets"]["wayback"] = {"value": domain, "results": get_snapshots(domain)}

            if image:
                self.msg_queue.put(("status", "Reading EXIF data"))
                report["targets"]["exif"] = {"value": image, "results": extract_exif(image)}

            if document:
                self.msg_queue.put(("status", "Reading document metadata"))
                report["targets"]["document"] = {
                    "value": document, "results": extract_document_metadata(document)
                }

            if do_paste and (username or email):
                paste_query = email or username
                self.msg_queue.put(("status", f"Searching paste sites: {paste_query}"))
                report["targets"]["pastes"] = {"value": paste_query, "results": search_pastes(paste_query)}

            if do_name_search and name:
                self.msg_queue.put(("status", f"Searching platforms for name-based profiles: {name}"))
                self.msg_queue.put(("name_search_start", name))

                def on_name_result(r):
                    self.msg_queue.put(("name_search_result", r))

                name_results = search_name(name, known_username=username, on_result=on_name_result)
                report["targets"]["name_search"] = {"value": name, "results": name_results}
                self.msg_queue.put(("name_search_finished", None))

            if name or username or domain:
                self.msg_queue.put(("status", "Generating search dorks"))
                report["targets"]["dorks"] = generate_dorks(
                    name=name, username=username, domain=domain
                )

            correlations = build_correlations(report)
            if correlations:
                report["correlations"] = correlations

            self.msg_queue.put(("done", report))
        except Exception as e:
            self.msg_queue.put(("error", str(e)))

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                if kind == "status":
                    self.status_label.config(text=payload)
                elif kind == "domain_progress":
                    stage, total = payload
                    if str(self.progress["mode"]) != "determinate":
                        self.progress.stop()
                        self.progress.config(mode="determinate", maximum=total, value=stage)
                    else:
                        self.progress.config(value=stage)
                elif kind == "domain_progress_done":
                    # back to the spinner for whatevers left, files, pastes, dorks
                    self.progress.config(mode="indeterminate")
                    self.progress.start(12)
                elif kind == "username_start":
                    self._write(f"USERNAME: {payload}\n", "heading")
                    self._username_heading_written = True
                elif kind == "username_result":
                    self._username_total += 1
                    if payload["exists"]:
                        self._username_found_count += 1
                        tier = confidence_tier(payload)
                        tier_tag = {"green": "hit", "yellow": "caution", "red": "breach"}[tier]
                        self._write("  [+] ", tier_tag)
                        self._write(f"{payload['site']}: ", tier_tag)
                        self._insert_link(payload["url"], payload["url"], style_tag=tier_tag)
                        if payload.get("name_match") == "exact":
                            self._write("  (name matched)", "muted")
                        elif payload.get("name_match") == "partial":
                            self._write("  (name partially matched)", "muted")
                        elif payload.get("name_match") == "none":
                            self._write("  (name not found on page)", "muted")
                        self._write("\n")
                        if tier == "green":
                            self._green_hits.append((payload["site"], payload["url"]))
                    elif payload.get("inconclusive"):
                        self._username_skipped_count += 1
                    self.status_label.config(
                        text=f"Checking username... {self._username_total}/{len(SITES)}"
                    )
                elif kind == "username_finished":
                    tail = f"  ({self._username_skipped_count} more behind a login wall, can't verify)" if self._username_skipped_count else ""
                    self._write(
                        f"  ({self._username_found_count}/{self._username_total} sites matched){tail}\n\n",
                        "muted",
                    )
                elif kind == "name_search_start":
                    self._write(f"NAME-BASED SEARCH: {payload}\n", "heading")
                    self._write("  (guessed usernames from the name, verify these before trusting them)\n", "muted")
                    self._name_search_found_count = 0
                elif kind == "name_search_result":
                    self._name_search_found_count += 1
                    tier = confidence_tier(payload)
                    tier_tag = {"green": "hit", "yellow": "caution", "red": "breach"}[tier]
                    self._write("  [+] ", tier_tag)
                    self._write(f"{payload['site']} (as '{payload['matched_candidate']}'): ", tier_tag)
                    self._insert_link(payload["url"], payload["url"], style_tag=tier_tag)
                    if payload.get("name_match") == "exact":
                        self._write("  (name confirmed)", "muted")
                    elif payload.get("name_match") == "partial":
                        self._write("  (name partially confirmed)", "muted")
                    if payload.get("username_match") == "found":
                        self._write("  (links known username!)", "hit")
                    self._write("\n")
                    if tier == "green":
                        self._green_hits.append((f"{payload['site']} (as '{payload['matched_candidate']}')", payload["url"]))
                    self.status_label.config(text=f"Name-based search... {self._name_search_found_count} lead(s) so far")
                elif kind == "name_search_finished":
                    self._write(f"  ({self._name_search_found_count} lead(s) found)\n\n", "muted")
                elif kind == "done":
                    self._on_scan_done(payload)
                elif kind == "error":
                    self._on_scan_error(payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _on_scan_done(self, report):
        self.report = report
        self.progress.stop()
        self.progress.config(mode="determinate", maximum=100, value=0)
        self.status_label.config(text="Done")
        self.run_btn.config(state="normal")
        self._set_report_actions("normal")
        if not report.get("targets", {}).get("wayback", {}).get("results", {}).get("snapshots"):
            self.view_menu.entryconfig("Timeline", state="disabled")
        self._render_rest_of_report(report)

    def _on_scan_error(self, error):
        self.progress.stop()
        self.progress.config(mode="determinate", maximum=100, value=0)
        self.status_label.config(text="Error")
        self.run_btn.config(state="normal")
        self._write(f"[!] Scan failed: {error}\n", "breach")


    def _clear_output(self):
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.config(state="disabled")
        self._link_counter = 0

    def _insert_link(self, text, url, style_tag="link"):
        tag_name = f"linkclick_{self._link_counter}"
        self._link_counter += 1
        self.output.config(state="normal")
        self.output.insert("end", text, (style_tag, "underline", tag_name))
        self.output.tag_bind(tag_name, "<Button-1>", lambda e, u=url: webbrowser.open(u))
        self.output.tag_bind(tag_name, "<Enter>", lambda e: self.output.config(cursor="hand2"))
        self.output.tag_bind(tag_name, "<Leave>", lambda e: self.output.config(cursor=""))
        self.output.config(state="disabled")

    def _write(self, text, tag=None):
        self.output.config(state="normal")
        if tag:
            self.output.insert("end", text, tag)
        else:
            self.output.insert("end", text)
        self.output.config(state="disabled")
        self.output.see("end")

    def _render_rest_of_report(self, report):
        """everything except usernames, those already streamed in while the scan ran."""
        targets = report["targets"]

        if "email" in targets:
            value = targets["email"]["value"]
            result = targets["email"]["results"]
            self._write(f"EMAIL: {value}\n", "heading")
            if result.get("error"):
                self._write(f"  [!] {result['error']}\n\n", "muted")
            elif result.get("breached"):
                for b in result["breaches"]:
                    self._write(f"  [+] {b}\n", "breach")
                self._write(f"  (via {result.get('source', '?')})\n\n", "muted")
            else:
                self._write(f"  No breaches found (via {result.get('source', '?')}).\n\n", "muted")

        if "phone" in targets:
            value = targets["phone"]["value"]
            result = targets["phone"]["results"]
            self._write(f"PHONE: {value}\n", "heading")
            if result.get("error"):
                self._write(f"  [!] {result['error']}\n\n", "muted")
            elif result.get("valid"):
                for label, key in (("Country", "country"), ("Location", "location"),
                                    ("Carrier", "carrier"), ("Line type", "line_type")):
                    if result.get(key):
                        self._write(f"  {label}: {result[key]}\n", "hit")
                self._write(f"  (via {result.get('source', '?')})\n\n", "muted")
            else:
                self._write("  Not a valid/resolvable number.\n\n", "muted")

        if "domain_info" in targets:
            whois = targets["domain_info"]["whois"]
            dns = targets["domain_info"]["dns"]
            self._write("DOMAIN INFO\n", "heading")
            if whois.get("error"):
                self._write(f"  [!] WHOIS: {whois['error']}\n", "muted")
            else:
                self._write(f"  Registrar: {whois.get('registrar')}\n")
                self._write(f"  Created: {whois.get('creation_date')}\n")
                self._write(f"  Org: {whois.get('org')}\n")
            for rtype, values in dns.items():
                if values:
                    self._write(f"  {rtype}: {', '.join(values[:3])}\n", "muted")
            self._write("\n")

        if "subdomains" in targets:
            result = targets["subdomains"]
            self._write("SUBDOMAINS\n", "heading")
            if result.get("error"):
                self._write(f"  [!] {result['error']}\n\n", "muted")
            else:
                subs = result["subdomains"]
                self._write(f"  Found {len(subs)} subdomain(s)\n", "muted")
                for s in subs[:20]:
                    self._write(f"  - {s}\n", "hit")
                self._write("\n")

        if "wayback" in targets:
            result = targets["wayback"]["results"]
            self._write("WAYBACK SNAPSHOTS\n", "heading")
            if result.get("error"):
                self._write(f"  [!] {result['error']}\n\n", "muted")
            else:
                snaps = result["snapshots"]
                self._write(f"  Found {len(snaps)} snapshot(s)\n", "muted")
                for s in snaps[:15]:
                    self._write("  - ", "muted")
                    self._insert_link(s["date"], s["url"], style_tag="hit")
                    self._write("\n")
                self._write("\n")

        if "exif" in targets:
            result = targets["exif"]["results"]
            self._write(f"EXIF: {targets['exif']['value']}\n", "heading")
            if result.get("error"):
                self._write(f"  [!] {result['error']}\n\n", "muted")
            elif not result.get("has_data"):
                self._write("  No EXIF data found.\n\n", "muted")
            else:
                for k, v in result["tags"].items():
                    self._write(f"  {k}: {v}\n")
                if result.get("gps"):
                    gps = result["gps"]
                    self._write(f"  GPS: {gps['latitude']}, {gps['longitude']} -> ", "hit")
                    self._insert_link("View on map", gps["maps_url"], style_tag="hit")
                    self._write("\n")
                self._write("\n")

        if "document" in targets:
            result = targets["document"]["results"]
            self._write(f"DOCUMENT: {targets['document']['value']}\n", "heading")
            if result.get("error"):
                self._write(f"  [!] {result['error']}\n\n", "muted")
            elif not result.get("fields"):
                self._write("  No metadata fields found.\n\n", "muted")
            else:
                for k, v in result["fields"].items():
                    self._write(f"  {k}: {v}\n")
                self._write("\n")

        if "pastes" in targets:
            value = targets["pastes"]["value"]
            result = targets["pastes"]["results"]
            self._write(f"PASTE MENTIONS: {value}\n", "heading")
            if result.get("error"):
                self._write(f"  [!] {result['error']}\n\n", "muted")
            elif result.get("found"):
                for p in result["pastes"]:
                    self._write("  [+] ", "breach")
                    self._write(f"{p.get('date', 'unknown date')}: ", "breach")
                    if p.get("url"):
                        self._insert_link(p["url"], p["url"], style_tag="breach")
                    self._write("\n")
                self._write("\n")
            else:
                self._write("  No paste mentions found.\n\n", "muted")

        if "dorks" in targets:
            self._write("SUGGESTED SEARCH QUERIES  (click to run)\n", "heading")
            for d in targets["dorks"]:
                self._write("  ")
                search_url = "https://www.google.com/search?q=" + urllib.parse.quote(d)
                self._insert_link(d, search_url, style_tag="link")
                self._write("\n")
            self._write("\n")

        if report.get("correlations"):
            self._write("CROSS-CHECK NOTES\n", "heading")
            for note in report["correlations"]:
                self._write(f"  * {note}\n", "hit")
            self._write("\n")

        if self._green_hits:
            self._write(f"HIGHEST-CONFIDENCE MATCHES ({len(self._green_hits)})\n", "heading")
            for label, url in self._green_hits:
                self._write("  [+] ", "hit")
                self._write(f"{label}: ", "hit")
                self._insert_link(url, url, style_tag="hit")
                self._write("\n")
            self._write("\n")


    def _view_graph(self):
        if not self.report:
            return
        label = (
            self.entries["username"].get().strip()
            or self.entries["name"].get().strip()
            or self.entries["domain"].get().strip()
            or "target"
        )
        svg = build_graph_svg(self.report, target_label=label)
        if not svg:
            messagebox.showinfo("Recon Tool", "Not enough data yet to build a graph.")
            return

        html = (
            f"<!DOCTYPE html><html><body style='margin:0;background:{BG};'>"
            f"{svg}</body></html>"
        )
        # as_uri gets the windows drive letter and backslashes right, an f string doesnt
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".html", delete=False, encoding="utf-8"
        )
        tmp.write(html)
        tmp.close()
        webbrowser.open(Path(tmp.name).as_uri())

    def _view_timeline(self):
        if not self.report:
            return
        wayback = self.report.get("targets", {}).get("wayback", {})
        snapshots = wayback.get("results", {}).get("snapshots", [])
        domain = wayback.get("value") or self.entries["domain"].get().strip() or "target"

        svg = build_timeline_svg(snapshots, domain=domain)
        if not svg:
            messagebox.showinfo("Recon Tool", "No Wayback snapshots to build a timeline from.")
            return

        html = (
            f"<!DOCTYPE html><html><body style='margin:0;background:{BG};'>"
            f"{svg}</body></html>"
        )
        # as_uri gets the windows drive letter and backslashes right, an f string doesnt
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".html", delete=False, encoding="utf-8"
        )
        tmp.write(html)
        tmp.close()
        webbrowser.open(Path(tmp.name).as_uri())


    def _save_json(self):
        if not self.report:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("JSON", "*.json")]
        )
        if path:
            with open(path, "w") as f:
                json.dump(self.report, f, indent=2)
            messagebox.showinfo("Recon Tool", f"Saved to {path}")

    def _save_html(self):
        if not self.report:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".html", filetypes=[("HTML", "*.html")]
        )
        if path:
            with open(path, "w") as f:
                f.write(generate_html_report(self.report))
            messagebox.showinfo("Recon Tool", f"Saved to {path}")

    def _save_pdf(self):
        if not self.report:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf", filetypes=[("PDF", "*.pdf")]
        )
        if path:
            generate_pdf_report(self.report, path)
            messagebox.showinfo("Recon Tool", f"Saved to {path}")


    def _open_settings(self):
        current = read_config()

        win = tk.Toplevel(self.root)
        win.title("Settings")
        win.configure(bg=BG)
        win.geometry("500x400")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        pad = tk.Frame(win, bg=BG, padx=14, pady=12)
        pad.pack(fill="both", expand=True)

        self._section_label(pad, "API keys (optional)")
        tk.Label(
            pad, text="Leave blank to use the free/offline fallback for each lookup.",
            bg=BG, fg=MUTED, font=FONT_SUB, wraplength=400, justify="left",
        ).pack(anchor="w", pady=(0, 10))

        key_frame = tk.Frame(pad, bg=BG)
        key_frame.pack(fill="x")
        key_frame.columnconfigure(1, weight=1)

        show_var = tk.BooleanVar(value=False)

        def _entry_row(row, label_text, initial_value):
            tk.Label(key_frame, text=label_text, bg=BG, fg=TEXT, font=FONT, width=13, anchor="w").grid(
                row=row, column=0, sticky="w", pady=5
            )
            entry = tk.Entry(
                key_frame, bg=PANEL, fg=TEXT, insertbackground=TEXT, font=FONT,
                relief="flat", highlightthickness=1, highlightbackground=BORDER,
                highlightcolor=ACCENT, show="*",
            )
            entry.insert(0, initial_value or "")
            entry.grid(row=row, column=1, sticky="ew", padx=(8, 0), pady=3, ipady=3)
            return entry

        hibp_entry = _entry_row(0, "HIBP key", current.get("hibp_api_key", ""))
        numverify_entry = _entry_row(1, "NumVerify key", current.get("numverify_api_key", ""))

        def _toggle_show():
            char = "" if show_var.get() else "*"
            hibp_entry.config(show=char)
            numverify_entry.config(show=char)

        tk.Checkbutton(
            pad, text="Show keys", variable=show_var, command=_toggle_show,
            bg=BG, fg=MUTED, selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
            font=FONT_SUB, anchor="w", highlightthickness=0, borderwidth=0,
        ).pack(anchor="w", pady=(6, 0))

        tk.Label(
            pad, text=f"Saved to: {get_config_path()}",
            bg=BG, fg=MUTED, font=FONT_SUB, wraplength=440, justify="left",
        ).pack(anchor="w", pady=(4, 0))

        tk.Frame(pad, bg=BORDER, height=1).pack(fill="x", pady=16)

        self._section_label(pad, "Cache")
        cache_row = tk.Frame(pad, bg=BG)
        cache_row.pack(fill="x")

        cache_status = tk.Label(cache_row, text="", bg=BG, fg=MUTED, font=FONT_SUB)

        def _clear_cache():
            cache_clear()
            cache_status.config(text="Cache cleared.", fg=GREEN)

        self._ghost_button(cache_row, "Clear cache now", _clear_cache).pack(side="left")
        cache_status.pack(side="left", padx=(10, 0))

        btn_row = tk.Frame(pad, bg=BG)
        btn_row.pack(fill="x", side="bottom", pady=(16, 0))

        status_label = tk.Label(btn_row, text="", bg=BG, fg=GREEN, font=FONT_SUB)
        status_label.pack(side="left")

        def _save():
            write_config({
                "hibp_api_key": hibp_entry.get().strip(),
                "numverify_api_key": numverify_entry.get().strip(),
            })
            status_label.config(text="Saved.")

        tk.Button(
            btn_row, text="Save", command=_save,
            bg=ACCENT, fg=ACCENT_TEXT, font=FONT_BOLD, relief="flat", padx=14, pady=4,
            activebackground=ACCENT_HOVER, borderwidth=0, highlightthickness=0,
        ).pack(side="right")

        self._ghost_button(btn_row, "Close", win.destroy).pack(side="right", padx=(0, 8))


def main():
    root = tk.Tk()
    _init_fonts()
    _init_ttk_style()
    ReconGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
