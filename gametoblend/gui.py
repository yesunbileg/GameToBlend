import queue
import subprocess
import threading
import tkinter as tk
from functools import partial
from itertools import islice
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .isolation import blender_executable
from .pipeline import run

_TITLE = "Unity → Blender"
_POLL_MS = 120
_EVENT_BATCH = 40
_ROW_BATCH = 100


def _summary(library, index):
    counts = [f"{key} {count}" for key, count in index["summary"].items()]
    if diagnostics := index.get("input_diagnostics"):
        counts.append(f"INPUT {len(diagnostics)}")
    if recovery := index.get("recovery"):
        counts.append(f"RECOVERY {recovery['status']}")
    return " · ".join(counts) + f"   |   {library}"


def _run_conversion(events, convert):
    # The worker publishes plain values; only the GUI thread touches Tk.
    try:
        result = convert(progress=lambda msg: events.put(("progress", msg)))
    except Exception as exc:
        events.put(("error", str(exc)))
    else:
        events.put(("complete", result))


def _finish(window, status):
    window.running = False
    window.start_button.configure(state="normal")
    window.status.set(status)


def result_rows(index):
    for entry in index["entries"]:
        reasons = entry.get("reasons", []) + entry.get("preview_reasons", [])
        for mapping in entry.get("material_approximations", []):
            reasons.extend(mapping.get("reasons", []))
        details = " · ".join(dict.fromkeys(filter(None, [entry.get("file"), *reasons])))
        yield (entry["name"], entry["status"], details), entry
    for diagnostic in index.get("input_diagnostics", []):
        details = f"{diagnostic['reason']} · {diagnostic['code']}"
        yield (diagnostic["source"], "INPUT", details), {"report": "asset_index.json"}
    if recovery := index.get("recovery"):
        details = f"{recovery['status']} · {recovery['reason']} · {recovery['code']}"
        report = "HOLD/assetstudio-recovery.json"
        if error := recovery.get("report_error"):
            details = f"{details} · {error}"
            report = "asset_index.json"
        yield ("AssetStudioMod", "RECOVERY", details), {"report": report}


class Window(ttk.Frame):
    def __init__(self, root, output, database):
        super().__init__(root, padding=18)
        self.root = root
        self.database = database
        self.events = queue.Queue()
        self.source = tk.StringVar()
        self.output = tk.StringVar(value=str(output))
        self.note = tk.StringVar()
        self.only = tk.StringVar()
        self.source_files = tk.StringVar()
        self.recovery = tk.BooleanVar()
        self.material_preview = tk.BooleanVar()
        self.status = tk.StringVar(value="Unity-ийн файл эсвэл хавтас сонго.")
        self.library = None
        self.entries = {}
        self.blender_processes = {}
        self.pending_results = None
        self.running = False
        self.pack(fill="both", expand=True)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(7, weight=1)

        ttk.Label(self, text=_TITLE, font=("Sans", 19, "bold")).grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 13))
        self.field(1, "Эх файл", self.source)
        ttk.Button(self, text="Хавтас…", command=lambda: self.choose_folder(self.source)).grid(row=1, column=2, padx=4)
        ttk.Button(self, text="Файл…", command=self.choose_file).grid(row=1, column=3)
        self.field(2, "Гаралт", self.output)
        ttk.Button(self, text="Хавтас…", command=lambda: self.choose_folder(self.output)).grid(row=2, column=2, padx=4)
        self.field(3, "Ашиглах зөвшөөрлийн тэмдэглэл", self.note)
        self.field(4, "Asset нэрээр шүүх", self.only)
        self.field(5, "SourceFiles (unitypackage)", self.source_files)
        ttk.Button(self, text="Хавтас…", command=lambda: self.choose_folder(self.source_files)).grid(row=5, column=2, padx=4)
        controls = ttk.Frame(self)
        controls.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(10, 12))
        self.start_button = ttk.Button(controls, text="Blender сан үүсгэх", command=self.start)
        self.start_button.pack(side="left")
        ttk.Checkbutton(controls, text="AssetStudio FBX экспорт", variable=self.recovery).pack(side="left", padx=12)
        ttk.Checkbutton(controls, text="Ойролцоо material", variable=self.material_preview).pack(side="left")
        self.open_button = ttk.Button(controls, text="Гаралтын хавтас", state="disabled", command=self.open_folder)
        self.open_button.pack(side="right")

        panel = ttk.Frame(self)
        panel.grid(row=7, column=0, columnspan=4, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(panel, columns=("name", "status", "info"), show="headings", selectmode="browse")
        for key, title, width in (("name", "Asset", 185), ("status", "Төлөв", 75), ("info", "Файл эсвэл тайлбар", 420)):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, stretch=(key == "info"))
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(panel, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", self.open_selection)
        self.tree.bind("<Return>", self.open_selection)
        ttk.Label(self, textvariable=self.status, wraplength=780).grid(
            row=8, column=0, columnspan=4, pady=(12, 0), sticky="w")
        self.root.after(_POLL_MS, self.poll)

    def field(self, row, label, variable):
        ttk.Label(self, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10))
        ttk.Entry(self, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=4)

    def choose_folder(self, variable):
        existing = Path(variable.get()).expanduser()
        folder = filedialog.askdirectory(parent=self.root, initialdir=str(existing) if existing.is_dir() else str(Path.cwd()))
        if folder:
            variable.set(folder)

    def choose_file(self):
        filename = filedialog.askopenfilename(parent=self.root, initialdir=str(Path.cwd()))
        if filename:
            self.source.set(filename)

    def start(self):
        if self.running:
            return
        source, output, note = (item.get().strip() for item in (self.source, self.output, self.note))
        if not source or not output or not note:
            messagebox.showinfo(_TITLE, "Эх файл, гаралт болон зөвшөөрлийн тэмдэглэлээ оруул.", parent=self.root)
            return
        convert = partial(
            run, source, output, self.database, note,
            only=self.only.get().strip() or None,
            recovery=self.recovery.get(),
            material_preview=self.material_preview.get(),
            source_files=self.source_files.get().strip() or None,
        )
        self.tree.delete(*self.tree.get_children())
        self.entries.clear()
        self.library = None
        self.running = True
        self.start_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.status.set("Эх файлыг шалгаж байна…")

        threading.Thread(target=_run_conversion, args=(self.events, convert), daemon=True).start()

    def poll(self):
        for _ in range(_EVENT_BATCH):
            if self.pending_results is not None:
                break
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                self.status.set(payload)
                continue
            if kind == "error":
                _finish(self, payload)
                messagebox.showerror(_TITLE, payload, parent=self.root)
                continue
            self.library, index = payload
            self.open_button.configure(state="normal")
            self.pending_results = result_rows(index), _summary(self.library, index)
            self.status.set("Үр дүнгийн жагсаалтыг харуулж байна…")
        if self.pending_results is not None:
            rows, final_status = self.pending_results
            batch = list(islice(rows, _ROW_BATCH))
            for values, entry in batch:
                row = self.tree.insert("", "end", values=values)
                self.entries[row] = entry
            if len(batch) == _ROW_BATCH:
                self.root.after(1, self.poll)
                return
            self.pending_results = None
            _finish(self, final_status)
        self.root.after(_POLL_MS, self.poll)

    def open_folder(self):
        if self.library:
            self.open(["xdg-open", self.library])

    def open_selection(self, event):
        selected = self.tree.selection()
        if not self.library or not selected:
            return
        entry = self.entries.get(selected[0])
        if entry is None:
            return
        relative = entry.get("file") or entry.get("report")
        if relative:
            path = self.library / relative
            if not path.is_file():
                messagebox.showerror(_TITLE, f"Файл олдсонгүй: {path}", parent=self.root)
                return
            if path.suffix == ".blend":
                self.open_blender(path)
            else:
                self.open(["xdg-open", path])

    def open_blender(self, path):
        try:
            key = path.resolve()
            current = self.blender_processes.get(key)
            if current is not None and current.poll() is None:
                return
            blender = blender_executable()
            if not blender:
                raise RuntimeError("Blender executable is unavailable")
            process = subprocess.Popen([blender, "--disable-autoexec", path], start_new_session=True)
        except (OSError, RuntimeError) as exc:
            messagebox.showerror(_TITLE, str(exc), parent=self.root)
            return

        first_process = not self.blender_processes
        self.blender_processes[key] = process
        if first_process:
            self.root.after(1000, self.poll_blender)

    def poll_blender(self):
        self.blender_processes = {
            path: process for path, process in self.blender_processes.items()
            if process.poll() is None
        }
        if self.blender_processes:
            self.root.after(1000, self.poll_blender)

    def open(self, args):
        try:
            subprocess.Popen(args, start_new_session=True)
        except OSError as exc:
            messagebox.showerror(_TITLE, str(exc), parent=self.root)


def launch(output, database):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError("Run the GUI in a Linux desktop session, or use the CLI") from exc
    root.title("GameToBlend")
    root.geometry("910x530")
    root.minsize(760, 400)
    Window(root, output, database)
    root.mainloop()
