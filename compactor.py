import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import subprocess
import threading
import os
import json
from datetime import datetime
from pathlib import Path


QUALITY_PRESETS = {
    "Alta (menor compressão)":  {"crf": "18", "preset": "slow"},
    "Média (recomendado)":      {"crf": "23", "preset": "medium"},
    "Baixa (maior compressão)": {"crf": "28", "preset": "fast"},
}

CONFIG_FILE = Path(__file__).parent / "config.json"

BG       = "#1e1e2e"
BG_LIST  = "#181825"
BG_ROW_A = "#181825"
BG_ROW_B = "#1e1e2e"
FG       = "#cdd6f4"
FG_DIM   = "#6c7086"
ACCENT   = "#89b4fa"
GREEN    = "#a6e3a1"
BG_HDR   = "#11111b"


def load_config():
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text())
        except Exception:
            pass
    return {}


def save_config(data):
    CONFIG_FILE.write_text(json.dumps(data))


def get_file_size_mb(path):
    try:
        return os.path.getsize(path) / (1024 * 1024)
    except Exception:
        return 0


def get_mtime(path):
    try:
        return os.path.getmtime(path)
    except Exception:
        return 0


def get_duration_seconds(path):
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, timeout=10
        )
        return float(result.stdout.strip())
    except Exception:
        return 0


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Compactador MP4")
        self.geometry("940x640")
        self.minsize(750, 500)
        self.configure(bg=BG)

        self.cfg = load_config()
        # each entry: {"path": Path, "var": BooleanVar, "size": float, "mtime": float, "size_lbl": Label}
        self.files = []
        self.sort_col = "mtime"
        self.sort_asc = False       # most recent first by default
        self.cancel_flag = threading.Event()
        self.proc = None

        self._build_ui()

    # ─── UI ───────────────────────────────────────────────────────────────

    def _build_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("TButton", background="#313244", foreground=FG,
                        borderwidth=0, focusthickness=0, padding=6)
        style.map("TButton",
                  background=[("active", "#45475a"), ("pressed", "#585b70")])
        style.configure("Accent.TButton", background=ACCENT, foreground=BG, padding=6)
        style.map("Accent.TButton",
                  background=[("active", "#74c7ec"), ("pressed", "#89dceb")])
        style.configure("TCheckbutton", background=BG_LIST, foreground=FG)
        style.map("TCheckbutton", background=[("active", "#313244")])
        style.configure("TCombobox", fieldbackground="#313244",
                        background="#313244", foreground=FG, selectbackground="#45475a")
        style.configure("Horizontal.TProgressbar", troughcolor="#313244",
                        background=ACCENT, thickness=8)

        # ── Top bar
        top = ttk.Frame(self, padding=(12, 10, 12, 6))
        top.pack(fill="x")

        ttk.Label(top, text="Diretório:").pack(side="left")
        self.dir_var = tk.StringVar(value=self.cfg.get("last_dir", ""))
        ttk.Entry(top, textvariable=self.dir_var, width=55).pack(side="left", padx=6)
        ttk.Button(top, text="Procurar…", command=self._pick_dir).pack(side="left")
        ttk.Button(top, text="↺ Escanear", command=self._scan).pack(side="left", padx=6)

        # ── Options row
        opts = ttk.Frame(self, padding=(12, 0, 12, 6))
        opts.pack(fill="x")

        ttk.Label(opts, text="Qualidade:").pack(side="left")
        self.quality_var = tk.StringVar(value=self.cfg.get("quality", "Média (recomendado)"))
        ttk.Combobox(opts, textvariable=self.quality_var,
                     values=list(QUALITY_PRESETS.keys()), state="readonly",
                     width=26).pack(side="left", padx=6)

        ttk.Label(opts, text="  Sufixo de saída:").pack(side="left")
        self.suffix_var = tk.StringVar(value=self.cfg.get("suffix", "_compactado"))
        ttk.Entry(opts, textvariable=self.suffix_var, width=18).pack(side="left", padx=4)

        self.overwrite_var = tk.BooleanVar(value=self.cfg.get("overwrite", False))
        ttk.Checkbutton(opts, text="Sobrescrever originais",
                        variable=self.overwrite_var).pack(side="left", padx=12)

        # ── File list header buttons
        hdr_outer = ttk.Frame(self, padding=(12, 4, 12, 0))
        hdr_outer.pack(fill="x")

        ttk.Button(hdr_outer, text="✔ Todos", command=self._select_all).pack(side="left")
        ttk.Button(hdr_outer, text="✘ Nenhum", command=self._select_none).pack(side="left", padx=4)
        self.count_label = ttk.Label(hdr_outer, text="")
        self.count_label.pack(side="left", padx=8)

        # ── Column headers (clickable)
        col_frame = tk.Frame(self, bg=BG_HDR, pady=4)
        col_frame.pack(fill="x", padx=12)

        # checkbox placeholder
        tk.Label(col_frame, width=3, bg=BG_HDR).pack(side="left")

        self._col_btn("Arquivo", "name", col_frame, width=42)
        self._col_btn("Tamanho", "size", col_frame, width=10)
        self._col_btn("Modificado em", "mtime", col_frame, width=18)

        # ── Scrollable file list
        list_frame = ttk.Frame(self, padding=(12, 0, 12, 4))
        list_frame.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(list_frame, bg=BG_LIST, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.canvas.yview)
        self.scroll_frame = tk.Frame(self.canvas, bg=BG_LIST)

        self.scroll_frame.bind("<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.scroll_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.bind_all("<MouseWheel>",
            lambda e: self.canvas.yview_scroll(-1 * (e.delta // 120), "units"))

        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        # ── Bottom bar
        bottom = ttk.Frame(self, padding=(12, 6, 12, 10))
        bottom.pack(fill="x")

        self.compress_btn = ttk.Button(bottom, text="⚡ Compactar selecionados",
                                       style="Accent.TButton", command=self._start)
        self.compress_btn.pack(side="left")
        self.cancel_btn = ttk.Button(bottom, text="✕ Cancelar", command=self._cancel,
                                     state="disabled")
        self.cancel_btn.pack(side="left", padx=8)

        self.progress_bar = ttk.Progressbar(bottom, length=200,
                                            style="Horizontal.TProgressbar")
        self.progress_bar.pack(side="left", padx=8)

        self.status_label = ttk.Label(bottom, text="Aguardando…")
        self.status_label.pack(side="left", padx=4)

        # ── Log area
        log_frame = ttk.Frame(self, padding=(12, 0, 12, 10))
        log_frame.pack(fill="x")
        self.log = tk.Text(log_frame, height=5, bg="#11111b", fg="#a6adc8",
                           font=("Consolas", 9), state="disabled", wrap="word",
                           borderwidth=0)
        self.log.pack(fill="x")

        if self.dir_var.get():
            self._scan()

    def _col_btn(self, label, col_key, parent, width):
        btn = tk.Button(
            parent, text=label, bg=BG_HDR, fg=FG, font=("Segoe UI", 9, "bold"),
            borderwidth=0, activebackground="#313244", activeforeground=FG,
            cursor="hand2", anchor="w", width=width,
            command=lambda k=col_key: self._sort_by(k)
        )
        btn.pack(side="left", padx=(0, 2))
        setattr(self, f"_hdr_{col_key}", btn)

    # ─── Actions ──────────────────────────────────────────────────────────

    def _pick_dir(self):
        d = filedialog.askdirectory(initialdir=self.dir_var.get() or "/")
        if d:
            self.dir_var.set(d)
            self._scan()

    def _scan(self):
        directory = self.dir_var.get().strip()
        if not directory or not os.path.isdir(directory):
            messagebox.showerror("Erro", "Diretório inválido.")
            return

        self.files.clear()
        mp4s = list(Path(directory).glob("*.mp4")) + list(Path(directory).glob("*.MP4"))
        seen, unique = set(), []
        for p in mp4s:
            if p.name.lower() not in seen:
                seen.add(p.name.lower())
                unique.append(p)

        for path in unique:
            self.files.append({
                "path": path,
                "var": tk.BooleanVar(value=True),
                "size": get_file_size_mb(path),
                "mtime": get_mtime(path),
                "size_lbl": None,
            })

        self._render_list()
        self.count_label.config(text=f"{len(self.files)} arquivo(s) encontrado(s)")
        self._log(f"Escaneado: {directory} → {len(self.files)} MP4(s)")

    def _sort_by(self, col_key):
        if self.sort_col == col_key:
            self.sort_asc = not self.sort_asc
        else:
            self.sort_col = col_key
            self.sort_asc = True
        self._render_list()

    def _render_list(self):
        # preserve checkbox states across re-renders
        for w in self.scroll_frame.winfo_children():
            w.destroy()

        reverse = not self.sort_asc
        if self.sort_col == "name":
            key = lambda f: f["path"].name.lower()
        elif self.sort_col == "size":
            key = lambda f: f["size"]
        else:
            key = lambda f: f["mtime"]

        sorted_files = sorted(self.files, key=key, reverse=reverse)

        # update header arrows
        for col in ("name", "size", "mtime"):
            btn = getattr(self, f"_hdr_{col}", None)
            if btn is None:
                continue
            labels = {"name": "Arquivo", "size": "Tamanho", "mtime": "Modificado em"}
            arrow = (" ↑" if self.sort_asc else " ↓") if col == self.sort_col else ""
            btn.config(text=labels[col] + arrow)

        for i, entry in enumerate(sorted_files):
            bg = BG_ROW_A if i % 2 == 0 else BG_ROW_B
            row = tk.Frame(self.scroll_frame, bg=bg)
            row.pack(fill="x", pady=0)

            cb = tk.Checkbutton(row, variable=entry["var"], bg=bg,
                                activebackground="#313244", selectcolor="#313244",
                                fg=FG, activeforeground=FG, borderwidth=0)
            cb.pack(side="left")

            tk.Label(row, text=entry["path"].name, bg=bg, fg=FG,
                     font=("Segoe UI", 10), anchor="w", width=42).pack(side="left")

            size_lbl = tk.Label(row, text=f"{entry['size']:.1f} MB", bg=bg,
                                fg=FG_DIM, font=("Segoe UI", 9), width=10, anchor="e")
            size_lbl.pack(side="left")
            entry["size_lbl"] = size_lbl

            mtime_str = datetime.fromtimestamp(entry["mtime"]).strftime("%d/%m/%Y %H:%M")
            tk.Label(row, text=mtime_str, bg=bg, fg=FG_DIM,
                     font=("Segoe UI", 9), width=18, anchor="e").pack(side="left")

        # reset scroll to top after re-render
        self.canvas.yview_moveto(0)

    def _select_all(self):
        for f in self.files:
            f["var"].set(True)

    def _select_none(self):
        for f in self.files:
            f["var"].set(False)

    # ─── Compression ──────────────────────────────────────────────────────

    def _start(self):
        selected = [f for f in self.files if f["var"].get()]
        if not selected:
            messagebox.showinfo("Atenção", "Nenhum arquivo selecionado.")
            return

        self._save_prefs()
        self.cancel_flag.clear()
        self.compress_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        threading.Thread(target=self._compress_all, args=(selected,), daemon=True).start()

    def _cancel(self):
        self.cancel_flag.set()
        if self.proc:
            try:
                self.proc.terminate()
            except Exception:
                pass
        self._log("Cancelado pelo usuário.")

    def _compress_all(self, selected):
        preset = QUALITY_PRESETS[self.quality_var.get()]
        suffix = self.suffix_var.get() or "_compactado"
        overwrite = self.overwrite_var.get()
        total = len(selected)

        for i, entry in enumerate(selected, 1):
            if self.cancel_flag.is_set():
                break

            path = entry["path"]
            self._status(f"[{i}/{total}] {path.name}")
            self._log(f"\n▶ Compactando: {path.name}")
            self.progress_bar["value"] = 0

            if overwrite:
                out_path = path
                tmp_path = path.with_suffix(".tmp.mp4")
            else:
                out_path = path.with_stem(path.stem + suffix)
                tmp_path = out_path

            duration = get_duration_seconds(str(path))
            orig_size = get_file_size_mb(path)

            cmd = [
                "ffmpeg", "-y",
                "-i", str(path),
                "-c:v", "libx264",
                "-crf", preset["crf"],
                "-preset", preset["preset"],
                "-c:a", "aac", "-b:a", "128k",
                "-movflags", "+faststart",
                "-progress", "pipe:1",
                "-nostats",
                str(tmp_path),
            ]

            try:
                self.proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, bufsize=1
                )
                for line in self.proc.stdout:
                    if self.cancel_flag.is_set():
                        self.proc.terminate()
                        break
                    if line.startswith("out_time_ms="):
                        try:
                            ms = int(line.split("=")[1].strip())
                            elapsed_s = ms / 1_000_000
                            if duration > 0:
                                pct = min(100, elapsed_s / duration * 100)
                                self.progress_bar["value"] = pct
                        except ValueError:
                            pass

                self.proc.wait()

                if self.proc.returncode == 0 and not self.cancel_flag.is_set():
                    if overwrite:
                        os.replace(tmp_path, out_path)
                    new_size = get_file_size_mb(out_path)
                    ratio = (1 - new_size / orig_size) * 100 if orig_size else 0
                    self._log(
                        f"  ✔ {orig_size:.1f} MB → {new_size:.1f} MB "
                        f"(redução: {ratio:.0f}%)"
                    )
                    size_lbl = entry["size_lbl"]
                    if size_lbl:
                        self.after(0, size_lbl.config,
                                   {"text": f"{new_size:.1f} MB ✔", "fg": GREEN})
                else:
                    if overwrite and tmp_path.exists():
                        tmp_path.unlink(missing_ok=True)
                    self._log("  ✘ Falha ou cancelado.")

            except FileNotFoundError:
                self._log("  ✘ ffmpeg não encontrado. Instale e adicione ao PATH.")
                self.after(0, lambda: messagebox.showerror(
                    "Erro", "ffmpeg não encontrado.\nInstale em https://ffmpeg.org e adicione ao PATH."))
                break

        self.progress_bar["value"] = 0
        self._status("Concluído.")
        self.after(0, self.compress_btn.config, {"state": "normal"})
        self.after(0, self.cancel_btn.config, {"state": "disabled"})

    # ─── Helpers ──────────────────────────────────────────────────────────

    def _status(self, msg):
        self.after(0, self.status_label.config, {"text": msg})

    def _log(self, msg):
        def _do():
            self.log.config(state="normal")
            self.log.insert("end", msg + "\n")
            self.log.see("end")
            self.log.config(state="disabled")
        self.after(0, _do)

    def _save_prefs(self):
        self.cfg.update({
            "last_dir": self.dir_var.get(),
            "quality": self.quality_var.get(),
            "suffix": self.suffix_var.get(),
            "overwrite": self.overwrite_var.get(),
        })
        save_config(self.cfg)


if __name__ == "__main__":
    app = App()
    app.mainloop()
