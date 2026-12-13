import queue
import re
import subprocess
import threading
import tkinter as tk
from collections import Counter
from functools import partial
from itertools import islice
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .common import artifact, file_hash
from .indexing import source_index
from .isolation import blender_executable
from .library import find_models
from .pipeline import run

_TITLE = "Unity → Blender"
_POLL_MS = 120
_EVENT_BATCH = 40
_ROW_BATCH = 100
_STABLE_ID = re.compile(r"[0-9a-f]{24}")


def _input_issues(index):
    diagnostics = index.get("input_diagnostics", ())
    errors = index.get("errors", ())
    if not errors or not diagnostics:
        return diagnostics or errors
    # Unity intake can report the same read failure in both lists. Keep its code.
    reported = {(row["source"], row["reason"]) for row in diagnostics}
    rows = list(diagnostics)
    rows.extend(error for error in errors if (error["source"], error["reason"]) not in reported)
    return rows


def _summary(library, index):
    counts = [f"{key} {count}" for key, count in index["summary"].items()]
    if library:
        counts.insert(0, f"Бэлэн загвар {index['summary'].get('READY', 0)}")
    if diagnostics := _input_issues(index):
        counts.append(f"INPUT {len(diagnostics)}")
    if errors := index.get("errors"):
        counts.append(f"Эхийг уншихад {len(errors)} алдаа гарлаа.")
    elif not library and not index["entries"]:
        counts.append("Тохирох загвар олдсонгүй.")
    if recovery := index.get("recovery"):
        counts.append(f"RECOVERY {recovery['status']}")
    if index.get("cache_hit"):
        counts.append("Кэш ашиглав")
    return " · ".join(counts) + (f"   |   {library}" if library else "")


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
        variant = entry.get("variant", {})
        identity = f"{variant['kind']} · {variant['image_count']} зураг · {entry['id'][:12]}" if variant else None
        if variant and variant.get("mapped_image_count") is not None:
            identity = (f"{variant['kind']} · {variant['mapped_image_count']}/{variant['image_count']} зураг холбосон"
                        f" · {entry['id'][:12]}")
        alternatives = entry.get("related_variants", []) + entry.get("held_variants", [])
        related = f"{len(alternatives)} холбоотой хувилбар" if alternatives else None
        for material in entry.get("material_approximations", []):
            reasons.extend(f"{slot} → {error}" for slot, error in material.get("unretained_texture_slots", {}).items())
        details = " · ".join(dict.fromkeys(filter(None, [identity, related, entry.get("file"), *reasons])))
        yield (entry["name"], entry["status"], details), entry
    for diagnostic in _input_issues(index):
        source = diagnostic["source"]
        details = f"{diagnostic['reason']} · {diagnostic.get('code', 'Унших алдаа')}"
        yield (source, "INPUT", details), {
            "name": source, "status": "INPUT", "reasons": [details], "report": "asset_index.json",
        }
    if recovery := index.get("recovery"):
        details = f"{recovery['status']} · {recovery['reason']} · {recovery['code']}"
        report = "HOLD/assetstudio-recovery.json"
        if error := recovery.get("report_error"):
            details = f"{details} · {error}"
            report = "asset_index.json"
        yield ("AssetStudioMod", "RECOVERY", details), {"report": report}


_SLOT_LABELS = {
    "mapped": "Холбосон", "retained_only": "Хадгалсан, холбоогүй",
    "unresolved": "Холбоос дутуу", "unsupported": "Дэмжихгүй", "ignored_obsolete": "Хуучин суваг",
}


def _stable_id(value):
    return isinstance(value, str) and _STABLE_ID.fullmatch(value) is not None


def _native_asset(entry):
    return (entry is not None and entry.get("source", {}).get("class") == "GameObject"
            and _stable_id(entry.get("id")))


def diagnostic_rows(entry):
    """Actionable issues only: match evidence, never display names or shared geometry."""
    if not _native_asset(entry):
        return
    for issue in entry.get("renderer_slot_errors", []):
        renderer, material = issue.get("renderer_id"), issue.get("material_id")
        index, error = issue.get("slot_index"), issue.get("error")
        if (not _stable_id(renderer) or (material is not None and not _stable_id(material))
                or type(index) is not int or index < 0 or not error):
            continue
        path = issue.get("renderer_path")
        label = f"{path} · {renderer}" if path else renderer
        yield ("renderer", renderer, index, material, error), (
            f"{label} · материалын байрлал {index} ({material or 'ID байхгүй'}) · {error}"
        )
    for slot in entry.get("texture_slots", []):
        material, channel, texture = slot.get("material_id"), slot.get("slot"), slot.get("texture_id")
        if not _stable_id(material) or not channel or (texture is not None and not _stable_id(texture)):
            continue
        label = f"{slot.get('material') or 'Материал'} · {material} · {channel}"
        if missing := slot.get("missing_uv_renderers"):
            uv = slot.get("uv_map")
            for renderer in missing:
                if _stable_id(renderer) and uv and texture:
                    yield ("uv", renderer, material, channel, texture, uv), (
                        f"{label} · {renderer} · {uv} дутуу · {texture}"
                    )
            continue
        state = slot.get("result")
        if state not in {"unresolved", "unsupported", "retained_only"}:
            continue
        pointer = slot.get("pointer") or {}
        file_id, path_id = pointer.get("file_id"), pointer.get("path_id")
        if texture is None and (type(file_id) is not int or type(path_id) is not int):
            continue
        binding = texture or (file_id, path_id)
        error = slot.get("error") or slot.get("material_error")
        state_label = _SLOT_LABELS[state]
        binding_label = texture or f"FileID {file_id}, PathID {path_id}"
        yield ("texture", material, channel, binding, state, error), (
            f"{label} · {binding_label} · {state_label}" + (f" · {error}" if error else "")
        )


def diagnostic_text(entry):
    lines = [entry.get("name", ""), entry.get("status", ""), entry.get("id", ""),
             entry.get("source", {}).get("file", ""), *entry.get("container", []),
             *entry.get("reasons", []), *entry.get("preview_reasons", [])]
    if origin := entry.get("static_preview"):
        lines.append(f"Эх загварын ID · {origin['source_id']}")
    if uid := entry.get("static_preview_id"):
        lines.append(f"Статик ноорог · {uid}")
    if error := entry.get("static_preview_error"):
        lines.append(f"Статик ноорог үүсээгүй · {error}")
    for issue in entry.get("renderer_slot_errors", []):
        lines.append(f"{issue.get('renderer_path') or issue['renderer_id']} · материалын байрлал "
                     f"{issue['slot_index']} · {issue['error']}")
    for issue in entry.get("reference_issues", []):
        pointer = issue["pointer"]
        lines.append(f"{issue['code']} · {issue.get('relation', '')} · FileID {pointer['file_id']} "
                     f"PathID {pointer['path_id']} · {issue.get('authored_external', '')}")
    for material in entry.get("material_approximations", []):
        lines.append(f"{material['material']} · {material['shader']}")
        lines.extend(material.get("reasons", []))
    for match in entry.get("owner_matches", []):
        lines.append(f"{match.get('renderer_path')} · {match['slot_index']} · "
                     f"{match['name']} · {match.get('texture_slot', '')}")
    for slot in entry.get("texture_slots", []):
        route = " → ".join(v for v in (slot.get("uv_map"), slot.get("texture"), slot["slot"],
                                       ", ".join(slot.get("targets", []))) if v)
        state = _SLOT_LABELS.get(slot["result"], slot["result"])
        lines.append(" · ".join(filter(None, (slot["material"], route, state, slot.get("texture_id")
                                                or str(slot["pointer"]), slot.get("error") or slot.get("material_error")))))
    if entry.get("static_preview_id"):
        lines.append("Статик нооргийг сонгож, орхисон хэсгүүдийг шалгана уу.")
    if entry.get("reference_issues"):
        lines.append("Холбогдох эх файлтай хавтсыг сонгоод дахин хайна уу.")
    for action in dict.fromkeys(row["next_check"] for row in entry.get("diagnostics", [])):
        lines.append(f"Дараагийн шалгалт · {action}")
    for match in entry.get("related_variants", []) + entry.get("held_variants", []):
        lines.append(f"{match['kind']} · {match['status']} · {match['name']} · {match['id']} · " + " ".join(match["container"]))
    return "\n".join(dict.fromkeys(filter(None, lines)))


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
        self.static_preview = tk.BooleanVar()
        self.lookup_source = None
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
        ttk.Checkbutton(controls, text="Материалын ноорог", variable=self.material_preview).pack(side="left")
        ttk.Checkbutton(controls, text="Статик ноорог", variable=self.static_preview).pack(side="left", padx=6)
        self.open_button = ttk.Button(controls, text="Гаралтын хавтас", state="disabled", command=self.open_folder)
        self.open_button.pack(side="right")

        discovery = ttk.Frame(self)
        discovery.grid(row=9, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        ttk.Button(discovery, text="Хувилбар хайх", command=self.discover).pack(side="left")
        ttk.Button(discovery, text="Материал, зураг ашигласан моделууд",
                   command=lambda: self.discover(owners=True)).pack(side="left", padx=6)
        ttk.Button(discovery, text="Сонгосныг хөрвүүлэх", command=self.convert_selection).pack(side="left")
        ttk.Button(discovery, text="Сонгосныг дахин шалгах",
                   command=lambda: self.convert_selection(rebuild=True)).pack(side="left", padx=6)
        ttk.Button(discovery, text="Дэлгэрэнгүй", command=self.show_details).pack(side="left")

        panel = ttk.Frame(self)
        panel.grid(row=7, column=0, columnspan=4, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(panel, columns=("name", "status", "info"), show="headings", selectmode="extended")
        for key, title, width in (("name", "Asset", 185), ("status", "Төлөв", 75), ("info", "Файл эсвэл тайлбар", 420)):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, stretch=(key == "info"))
        self.tree.heading("status", command=self.group_status)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(panel, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", self.open_selection)
        self.tree.bind("<Return>", self.open_selection)
        self.tree.bind("<Control-c>", self.copy_details)
        self.tree.bind("<Control-Return>", lambda _: self.convert_selection())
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

    def discover(self, owners=False):
        if self.running:
            return
        source, query = self.source.get().strip(), self.only.get().strip()
        if not source or (owners and not query):
            messagebox.showinfo(_TITLE, "Эх файл сонгоно. Материал эсвэл зураг хайх нэрийг шүүлтэд бичнэ.", parent=self.root)
            return

        source_files = self.source_files.get().strip() or None
        static_preview = self.static_preview.get()
        material_preview = self.material_preview.get()

        def lookup(progress):
            progress("Source index · UnityPy")
            index = source_index(
                source, owners=query if owners else None, material_preview=material_preview,
                source_files=source_files, cache_db=self.database, static_preview=static_preview,
            )
            if not owners:
                index["entries"] = find_models(index["entries"], query)
                index["summary"] = dict(Counter(entry["status"] for entry in index["entries"]))
            return None, index

        self.lookup_source = source
        self.submit(lookup)

    def selected_entry(self):
        selected = self.tree.selection()
        return self.entries.get(selected[0]) if selected else None

    def group_status(self):
        if self.running:
            return
        order = ("READY", "PREVIEW", "SOURCE_PASS", "HOLD", "FILE", "INDEXED", "INPUT", "RECOVERY")
        ranks = {value: i for i, value in enumerate(order)}
        rows = sorted(self.tree.get_children(), key=lambda row: ranks.get(self.tree.set(row, "status"), len(order)))
        self.tree.set_children("", *rows)

    def select_diagnostic_assets(self, entry, key):
        if (self.running or self.source.get().strip() != self.lookup_source
                or not any(item is entry for item in self.entries.values())
                or not any(issue == key for issue, _ in diagnostic_rows(entry))):
            self.status.set("Одоогийн жагсаалтаас тайлбарыг дахин нээнэ үү.")
            return False
        rows = [row for row, item in self.entries.items()
                if any(issue == key for issue, _ in diagnostic_rows(item))]
        self.tree.selection_set(*rows)
        self.tree.focus(rows[0])
        self.tree.see(rows[0])
        count = len({self.entries[row]["id"] for row in rows})
        self.status.set(f"Одоогийн жагсаалтаас {count} загвар сонголоо. Сонгосныг дахин шалгах товчийг дарна уу.")
        return True

    def convert_selection(self, *, rebuild=False):
        if self.running:
            return
        entries = [self.entries.get(row) for row in self.tree.selection()]
        if not entries or not all(_native_asset(entry) for entry in entries):
            self.status.set("Хөрвүүлэх Unity загвараа жагсаалтаас сонгоно уу.")
            return
        if self.source.get().strip() != self.lookup_source:
            messagebox.showinfo(_TITLE, "Эх файл солигдсон. Хувилбараа дахин хайна уу.", parent=self.root)
            return
        if any(e.get("static_preview") for e in entries) and not self.static_preview.get():
            self.status.set("Сонгосон нооргийг хөрвүүлэхийн тулд Статик ноорог сонголтыг идэвхжүүлнэ үү.")
            return
        self.start(asset_id=list(dict.fromkeys(e["id"] for e in entries)), rebuild=rebuild)

    def show_details(self):
        entry = self.selected_entry()
        if not entry:
            return
        details = tk.Toplevel(self.root)
        details.title(entry.get("name", _TITLE))
        if self.library and entry.get("preview"):
            try:
                path = artifact(self.library, entry["preview"])
                if file_hash(path) == entry.get("preview_sha256"):
                    details.thumbnail = tk.PhotoImage(file=path)
                    ttk.Label(details, image=details.thumbnail).pack()
            except (OSError, ValueError, tk.TclError):
                pass
        view = tk.Text(details, width=100, height=20, wrap="word")
        view.pack(expand=True, fill="both")
        text = diagnostic_text(entry)
        view.insert("1.0", text)
        view.configure(state="disabled")
        if rows := dict(diagnostic_rows(entry)):
            actions = ttk.Frame(details)
            actions.pack(fill="x", padx=6, pady=(6, 0))
            ttk.Label(actions, text="Renderer / материалын асуудал").pack(anchor="w")
            issues = ttk.Combobox(actions, values=list(rows.values()), state="readonly")
            issues.current(0)
            issues.pack(side="left", fill="x", expand=True)
            keys = tuple(rows)

            def select_issue():
                selected = issues.current()
                if selected >= 0 and self.select_diagnostic_assets(entry, keys[selected]):
                    details.destroy()
                    self.tree.focus_set()

            ttk.Button(actions, text="Хамаарах загваруудыг сонгох", command=select_issue).pack(side="right", padx=(6, 0))
        ttk.Button(details, text="Тайлбар хуулах", command=lambda: self.copy_details(text=text)).pack(pady=6)
        details.bind("<Escape>", lambda _: details.destroy())
        view.focus_set()

    def copy_details(self, event=None, *, text=None):
        if text is None and (entry := self.selected_entry()):
            text = diagnostic_text(entry)
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.status.set("Сонгосон загварын тайлбарыг хууллаа.")
        return "break"

    def start(self, *, asset_id=None, rebuild=False):
        if self.running:
            return
        if rebuild and not asset_id:
            self.status.set("Дахин шалгах Unity загвараа жагсаалтаас сонгоно уу.")
            return
        source, output, note = (item.get().strip() for item in (self.source, self.output, self.note))
        if not source or not output or not note:
            messagebox.showinfo(_TITLE, "Эх файл, гаралт болон зөвшөөрлийн тэмдэглэлээ оруул.", parent=self.root)
            return
        convert = partial(
            run, source, output, self.database, note,
            only=(self.only.get().strip() or None) if asset_id is None else None,
            asset_id=asset_id, rebuild=rebuild,
            recovery=self.recovery.get() if asset_id is None else False,
            material_preview=self.material_preview.get(),
            static_preview=self.static_preview.get(),
            source_files=self.source_files.get().strip() or None,
        )
        self.lookup_source = source
        self.submit(convert)

    def submit(self, convert):
        if self.running:
            return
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
            self.open_button.configure(state="normal" if self.library else "disabled")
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
        if not selected:
            return
        if not self.library:
            self.show_details()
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
