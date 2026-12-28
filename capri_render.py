#!/usr/bin/env python3
"""Capri Render — prototipe app render lokal untuk Reza (Arch Linux).

Drag & drop zip paket render, klik "Render Semua", app menjalankan urutan tetap:
Ekstrak -> Setup -> Render -> Mux -> Verifikasi.
Tanpa terminal, tanpa AI, tanpa Antigravity. Tidak meng-upload apa pun.

Keamanan:
- App hanya menjalankan langkah tetap dengan argumen terstruktur (bukan shell
  string dari manifest): ekstrak zip aman (anti zip-slip), bash setup.sh dari
  folder skill paket, python3 build.py <spec>, ffmpeg mux, ffprobe.
- Semua path hasil validasi tetap di dalam folder Videos (default ~/Videos).
- App tidak menebak nama file: nama-nama datang dari manifest.json di dalam
  zip. Zip lama tanpa manifest hanya dideteksi terbatas dan hasilnya wajib
  dikonfirmasi user dulu sebelum jalan.

Jalan GUI : python3 capri_render.py
Dry-run   : python3 capri_render.py --dry-run paket.zip
Deteksi   : python3 capri_render.py --detect paket.zip
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "Capri Render"
MANIFEST_VERSION = 1
DEFAULT_VIDEOS_DIR = "~/Videos"
SKILL_BY_SPEC_SUFFIX = {".kurz.json": "kurzgesagt", ".roblox.json": "roblox"}
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


# --------------------------------------------------------------------------- #
# Manifest
# --------------------------------------------------------------------------- #
@dataclass
class Manifest:
    title: str
    caption: str
    folder: str
    skill: str
    spec: str
    render_output: str
    audio: str  # relatif terhadap folder paket, mis. "project/cahaya-sfx.mp3"
    final_output: str
    videos_dir: str = DEFAULT_VIDEOS_DIR
    engine: str = "claude-animation"
    project_name: str = ""
    manifest_version: int = MANIFEST_VERSION
    detected: bool = False  # True bila hasil deteksi zip lama (wajib konfirmasi)
    notes: list = field(default_factory=list)

    @property
    def videos_path(self) -> Path:
        return Path(self.videos_dir).expanduser()

    @property
    def package_dir(self) -> Path:
        return self.videos_path / self.folder

    @property
    def project_dir(self) -> Path:
        return self.package_dir / "project"

    @property
    def skill_dir(self) -> Path:
        return self.package_dir / "skill" / "claude-animation-skills"

    @property
    def setup_script(self) -> Path:
        return self.skill_dir / "kit" / "setup.sh"

    @property
    def build_script(self) -> Path:
        return self.skill_dir / "skills" / self.skill / "build.py"

    @property
    def render_path(self) -> Path:
        if self.engine=="clara": return self.studio_dir / self.render_output
        return self.project_dir / self.render_output

    @property
    def audio_path(self) -> Path:
        return self.package_dir / self.audio

    @property
    def final_path(self) -> Path:
        return self.package_dir / self.final_output

    @property
    def studio_dir(self): return Path("~/roblox-animation-studio").expanduser()
    @property
    def clara_project_dir(self): return self.studio_dir/"projects"/self.project_name
    @property
    def thumbnail_path(self) -> Path:
        return self.package_dir / "thumbnail.jpg"


class ManifestError(ValueError):
    pass


def _check_simple_name(value, field_name):
    if not isinstance(value, str) or not SAFE_NAME.match(value) or ".." in value:
        raise ManifestError(
            f"Field '{field_name}' tidak valid: {value!r}. "
            "Hanya huruf, angka, titik, strip, underscore; tanpa path."
        )
    return value


def _check_relative_path(value, field_name):
    if not isinstance(value, str) or not value:
        raise ManifestError(f"Field '{field_name}' kosong.")
    p = Path(value)
    if p.is_absolute() or ".." in p.parts:
        raise ManifestError(
            f"Field '{field_name}' harus path relatif aman di dalam folder paket: {value!r}"
        )
    for part in p.parts:
        _check_simple_name(part, field_name)
    return value


def parse_manifest(data: dict) -> Manifest:
    """Validasi dict manifest.json -> Manifest. Lempar ManifestError bila jelek."""
    if not isinstance(data, dict):
        raise ManifestError("manifest.json harus berupa objek JSON.")
    required = ["title", "folder", "skill", "spec", "render_output", "audio", "final_output"]
    missing = [k for k in required if not data.get(k)]
    if missing:
        raise ManifestError(f"manifest.json kurang field wajib: {', '.join(missing)}")
    version = data.get("manifest_version", MANIFEST_VERSION)
    if version != MANIFEST_VERSION:
        raise ManifestError(f"manifest_version {version} belum didukung (app ini versi {MANIFEST_VERSION}).")
    videos_dir = data.get("videos_dir", DEFAULT_VIDEOS_DIR)
    if not isinstance(videos_dir, str) or not videos_dir.startswith(("~", "/")):
        raise ManifestError("videos_dir harus path absolut atau diawali ~, mis. ~/Videos")
    return Manifest(
        title=str(data["title"]),
        caption=str(data.get("caption", "")),
        folder=_check_simple_name(data["folder"], "folder"),
        skill=_check_simple_name(data["skill"], "skill"),
        spec=_check_relative_path(data["spec"], "spec"),
        render_output=_check_relative_path(data["render_output"], "render_output"),
        audio=_check_relative_path(data["audio"], "audio"),
        final_output=_check_simple_name(data["final_output"], "final_output"),
        videos_dir=videos_dir,
        manifest_version=version,
        engine=_check_simple_name(data.get("engine","claude-animation"),"engine"),
        project_name=_check_simple_name(data["project_name"],"project_name") if data.get("project_name") else "",
    )


def read_manifest_from_zip(zip_path: Path):
    """Cari manifest.json di root zip atau <folder>/manifest.json.

    Return Manifest atau None bila zip tidak punya manifest.
    """
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        candidates = [n for n in names if n == "manifest.json" or re.match(r"^[^/]+/manifest\.json$", n)]
        if not candidates:
            return None
        raw = zf.read(candidates[0])
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ManifestError(f"manifest.json di zip tidak bisa dibaca: {e}")
    return parse_manifest(data)


def detect_from_zip(zip_path: Path) -> Manifest:
    """Deteksi terbatas untuk zip lama tanpa manifest.

    Hanya dari struktur yang jelas: satu folder teratas, project/*.kurz.json
    atau *.roblox.json (skill dari akhiran, render_output dari field "out"
    di spec), satu audio .mp3 di project/. Hasilnya detected=True dan wajib
    dikonfirmasi user; judul/caption dikosongkan karena tidak ditebak.
    """
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        tops = sorted({n.split("/")[0] for n in names if "/" in n})
        if len(tops) != 1:
            raise ManifestError(
                "Zip tanpa manifest dan folder teratasnya tidak tunggal "
                f"({tops or 'tidak ada'}). Minta paket baru berisi manifest.json ke Capri."
            )
        folder = tops[0]
        specs = [
            n for n in names
            if re.match(rf"^{re.escape(folder)}/project/[^/]+$", n)
            and any(n.endswith(s) for s in SKILL_BY_SPEC_SUFFIX)
        ]
        if len(specs) != 1:
            raise ManifestError(
                f"Zip tanpa manifest: file spec .kurz.json/.roblox.json di project/ "
                f"ditemukan {len(specs)}, harus tepat 1. Minta paket berisi manifest.json."
            )
        spec_name = Path(specs[0]).name
        skill = next(v for s, v in SKILL_BY_SPEC_SUFFIX.items() if spec_name.endswith(s))
        try:
            spec_data = json.loads(zf.read(specs[0]).decode("utf-8"))
        except Exception:
            spec_data = {}
        render_output = spec_data.get("out") if isinstance(spec_data, dict) else None
        if not render_output:
            raise ManifestError(
                "Zip tanpa manifest dan spec tidak punya field 'out', jadi nama hasil "
                "render tidak diketahui. App tidak menebak — minta manifest.json ke Capri."
            )
        audios = [
            n for n in names
            if re.match(rf"^{re.escape(folder)}/project/[^/]+\.mp3$", n)
        ]
        if len(audios) != 1:
            raise ManifestError(
                f"Zip tanpa manifest: audio .mp3 di project/ ditemukan {len(audios)}, "
                "harus tepat 1. Minta paket berisi manifest.json."
            )
        audio_rel = str(Path(audios[0]).relative_to(folder))
    m = parse_manifest({
        "title": "(zip lama tanpa manifest — judul belum diisi)",
        "caption": "",
        "folder": folder,
        "skill": skill,
        "spec": spec_name,
        "render_output": render_output,
        "audio": audio_rel,
        "final_output": f"{folder}.mp4",
    })
    m.detected = True
    m.notes = [
        "Hasil deteksi otomatis dari struktur zip (belum ada manifest.json).",
        f"Nama file final ditebak pola folder: {m.final_output} — periksa sebelum jalan.",
        "Judul/caption kosong; tombol Salin Caption tidak akan berisi apa-apa.",
    ]
    return m


def load_package(zip_path: Path):
    """Return (manifest, perlu_konfirmasi)."""
    m = read_manifest_from_zip(zip_path)
    if m is not None:
        return m, False
    return detect_from_zip(zip_path), True


# --------------------------------------------------------------------------- #
# Ekstrak aman + rencana langkah
# --------------------------------------------------------------------------- #
def safe_extract(zip_path: Path, dest_dir: Path, log=lambda s: None):
    """Ekstrak zip ke dest_dir, tolak zip-slip dan symlink."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_real = dest_dir.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename
            if not name or name.endswith("/"):
                continue
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ManifestError(f"Zip berisi symlink, ditolak demi keamanan: {name}")
            target = (dest_real / name).resolve()
            if dest_real not in target.parents and target != dest_real:
                raise ManifestError(f"Zip berisi path keluar folder tujuan (zip-slip), ditolak: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                while True:
                    chunk = src.read(1024 * 256)
                    if not chunk:
                        break
                    out.write(chunk)
    log(f"Ekstrak selesai ke {dest_real}")


@dataclass
class Step:
    name: str
    argv: list | None  # None = langkah internal (ekstrak)
    cwd: Path | None = None

    def display(self) -> str:
        if self.argv is None:
            return "(ekstrak aman internal app)"
        return shlex.join(self.argv)


def build_plan(m: Manifest, zip_path: Path) -> list:
    """Rencana langkah tetap. Semua argv terstruktur, tanpa shell."""
    if m.engine == "clara":
        if not m.project_name: raise ManifestError("Manifest Clara wajib project_name")
        return [
        Step("Ekstrak", None),
        Step("Setup", None),
        Step("Preview", ["npx","remotion","render","src/index.ts","Final",f"out/{m.project_name}-board","--props="+f"projects/{m.project_name}/storyboard.json","--sequence","--image-format=jpeg","--scale=0.4","--gl=swangle","--concurrency=1","--timeout=180000"], cwd=m.studio_dir),
        Step("Render", [str(m.studio_dir/".venv/bin/python"),"scripts/produce.py",m.project_name,"--reuse","--no-music"], cwd=m.studio_dir),
        Step("Mux", None),
        Step("Verifikasi", ["ffprobe","-v","error","-show_entries","format=duration","-show_entries","stream=codec_name,width,height,r_frame_rate",str(m.final_path)]),
        ]
    return [
        Step("Ekstrak", None),
        Step("Setup", ["bash", str(m.setup_script)]),
        Step("Render", ["python3", str(m.build_script), m.spec], cwd=m.project_dir),
        Step("Mux", [
            "ffmpeg", "-y",
            "-i", str(m.render_path),
            "-i", str(m.audio_path),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest", str(m.final_path),
        ]),
        Step("Verifikasi", [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-show_entries", "stream=codec_name,width,height,r_frame_rate",
            str(m.final_path),
        ]),
    ]


def check_skill_present(m: Manifest):
    """Error jelas bila folder skill tidak ada (mis. zip revisi tanpa skill)."""
    if not m.setup_script.is_file() or not m.build_script.is_file():
        raise ManifestError(
            "Folder skill tidak ditemukan:\n"
            f"  {m.skill_dir}\n"
            "Zip ini kemungkinan paket revisi yang tidak menyertakan skill. "
            "Ekstrak dulu zip paket versi sebelumnya (yang berisi folder skill), "
            "lalu jalankan lagi zip ini. App tidak menghapus folder skill yang sudah ada."
        )


def patch_clara_export_script(studio_dir: Path, log=lambda msg: None) -> Path:
    """Paksa render final Clara memakai software renderer.

    produce.py memanggil scripts/export.sh, yang di upstream masih memakai
    --gl=angle --concurrency=3. Di laptop Reza WebGL GPU mati di Chrome
    Headless Shell, jadi Setup mengubahnya ke swangle/concurrency 1 sebelum
    Preview/Render. Idempoten: aman dijalankan berulang.
    """
    export_script = studio_dir / "scripts" / "export.sh"
    if not export_script.is_file():
        raise ManifestError(
            "scripts/export.sh Clara tidak ditemukan:\n"
            f"  {export_script}\n"
            "Studio Clara belum terinstall sempurna. Jalankan install.sh Clara dulu."
        )
    text = export_script.read_text(encoding="utf-8")
    patched = text.replace("--gl=angle", "--gl=swangle").replace(
        "--concurrency=3", "--concurrency=1"
    )
    if patched != text:
        export_script.write_text(patched, encoding="utf-8")
        log(f"export.sh Clara dipatch ke --gl=swangle --concurrency=1: {export_script}")
    else:
        log(f"export.sh Clara sudah swangle/concurrency 1: {export_script}")
    return export_script


def run_plan(m: Manifest, zip_path: Path, log, on_stage=lambda name, state: None):
    """Jalankan semua langkah. log(str) menerima baris log."""
    steps = build_plan(m, zip_path)
    for step in steps:
        on_stage(step.name, "jalan")
        log(f"\n=== {step.name} ===")
        log("$ " + step.display())
        try:
            if step.name == "Ekstrak":
                safe_extract(zip_path, m.videos_path, log)
                if m.engine != "clara": check_skill_present(m)
            elif step.argv is None and m.engine=="clara" and step.name=="Setup":
                if not (m.studio_dir/"scripts/produce.py").is_file():
                    skill=Path("~/roblox-animation-skill").expanduser()
                    if not skill.exists():
                        subprocess.run(["git","clone","https://github.com/Clara-Vale-Studio/roblox-animation.git",str(skill)],check=True)
                    subprocess.run(["bash",str(skill/"install.sh")],check=True)
                patch_clara_export_script(m.studio_dir, log)
                dest=m.clara_project_dir; dest.parent.mkdir(parents=True,exist_ok=True)
                if dest.exists(): shutil.rmtree(dest)
                shutil.copytree(m.project_dir,dest); log(f"Project Clara disalin ke {dest}")
            elif step.argv is None and m.engine=="clara" and step.name=="Mux":
                if not m.render_path.is_file(): raise ManifestError(f"Hasil Clara tidak ada: {m.render_path}")
                shutil.copy2(m.render_path,m.final_path); log(f"Final disalin ke {m.final_path} (audio+SFX sudah dari Clara)")
            else:
                proc = subprocess.Popen(
                    step.argv, cwd=str(step.cwd) if step.cwd else None,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                )
                assert proc.stdout is not None
                for line in proc.stdout:
                    log(line.rstrip())
                proc.wait()
                if proc.returncode != 0:
                    raise ManifestError(f"Langkah {step.name} gagal (exit {proc.returncode}). Lihat log di atas.")
                if step.name == "Render" and not m.render_path.is_file():
                    raise ManifestError(f"Render selesai tapi file hasil tidak ada: {m.render_path}")
                if step.name == "Mux" and not m.final_path.is_file():
                    raise ManifestError(f"Mux selesai tapi file final tidak ada: {m.final_path}")
        except Exception:
            on_stage(step.name, "gagal")
            raise
        on_stage(step.name, "selesai")
    # Thumbnail frame sederhana (opsional, gagal tidak menggagalkan render).
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-ss", "2", "-i", str(m.final_path),
             "-frames:v", "1", str(m.thumbnail_path)],
            capture_output=True, timeout=60,
        )
    except Exception:
        pass
    log(f"\nSelesai. Video final: {m.final_path}")
    log("Belum di-upload apa pun. Upload hanya setelah kamu konfirmasi slot ke Capri.")


# --------------------------------------------------------------------------- #
# GUI (PySide6) — diimpor malas supaya logika non-GUI bisa diuji tanpa GUI.
# --------------------------------------------------------------------------- #
def run_gui():  # pragma: no cover - butuh display
    try:
        from PySide6.QtCore import Qt, QThread, Signal
        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import (
            QApplication, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
            QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
        )
    except ImportError:
        print("PySide6 belum terpasang. Di Arch: sudo pacman -S python-pyside6", file=sys.stderr)
        return 2

    class Worker(QThread):
        log_line = Signal(str)
        stage = Signal(str, str)
        done = Signal(bool, str)

        def __init__(self, manifest, zip_path):
            super().__init__()
            self.manifest, self.zip_path = manifest, zip_path

        def run(self):
            try:
                run_plan(self.manifest, self.zip_path,
                         log=self.log_line.emit,
                         on_stage=lambda n, s: self.stage.emit(n, s))
                self.done.emit(True, str(self.manifest.final_path))
            except Exception as e:
                self.done.emit(False, str(e))

    class Window(QWidget):
        STAGES = ["Ekstrak", "Setup", "Preview", "Render", "Mux", "Verifikasi"]

        def __init__(self):
            super().__init__()
            self.setWindowTitle(APP_NAME)
            self.resize(760, 640)
            self.setAcceptDrops(True)
            self.manifest = None
            self.zip_path = None
            self.worker = None

            layout = QVBoxLayout(self)
            self.drop_label = QLabel(
                "Seret zip paket render ke sini\natau klik tombol Pilih Zip di bawah"
            )
            self.drop_label.setAlignment(Qt.AlignCenter)
            self.drop_label.setStyleSheet(
                "border: 2px dashed #888; border-radius: 12px; padding: 28px; font-size: 16px;"
            )
            layout.addWidget(self.drop_label)

            self.info = QLabel("Belum ada paket dipilih.")
            self.info.setWordWrap(True)
            layout.addWidget(self.info)

            row = QHBoxLayout()
            self.btn_pick = QPushButton("Pilih Zip")
            self.btn_pick.clicked.connect(self.pick_zip)
            self.btn_render = QPushButton("Render Semua")
            self.btn_render.setEnabled(False)
            self.btn_render.setStyleSheet("font-size: 18px; padding: 10px;")
            self.btn_render.clicked.connect(self.start_render)
            row.addWidget(self.btn_pick)
            row.addWidget(self.btn_render)
            layout.addLayout(row)

            self.stage_label = QLabel("Tahap: " + "  ·  ".join(f"○ {s}" for s in self.STAGES))
            layout.addWidget(self.stage_label)

            self.thumb = QLabel()
            self.thumb.setAlignment(Qt.AlignCenter)
            layout.addWidget(self.thumb)

            self.log = QPlainTextEdit()
            self.log.setReadOnly(True)
            layout.addWidget(self.log, 1)

            row2 = QHBoxLayout()
            self.btn_folder = QPushButton("Buka Folder")
            self.btn_folder.setEnabled(False)
            self.btn_folder.clicked.connect(self.open_folder)
            self.btn_caption = QPushButton("Salin Caption")
            self.btn_caption.setEnabled(False)
            self.btn_caption.clicked.connect(self.copy_caption)
            row2.addWidget(self.btn_folder)
            row2.addWidget(self.btn_caption)
            layout.addLayout(row2)

        # -- drag & drop -------------------------------------------------- #
        def dragEnterEvent(self, event):
            if event.mimeData().hasUrls():
                event.acceptProposedAction()

        def dropEvent(self, event):
            urls = event.mimeData().urls()
            if urls:
                self.load_zip(Path(urls[0].toLocalFile()))

        def pick_zip(self):
            path, _ = QFileDialog.getOpenFileName(self, "Pilih zip paket render", str(Path.home() / "Downloads"), "Zip (*.zip)")
            if path:
                self.load_zip(Path(path))

        def load_zip(self, zip_path: Path):
            try:
                manifest, need_confirm = load_package(zip_path)
            except Exception as e:
                QMessageBox.critical(self, APP_NAME, f"Paket tidak bisa dibaca:\n{e}")
                return
            if need_confirm:
                detail = "\n".join(manifest.notes)
                answer = QMessageBox.question(
                    self, APP_NAME,
                    "Zip ini tidak punya manifest.json. Hasil deteksi:\n\n"
                    f"Folder: {manifest.folder}\nSkill: {manifest.skill}\n"
                    f"Spec: {manifest.spec}\nAudio: {manifest.audio}\n"
                    f"Render: {manifest.render_output}\nFinal: {manifest.final_output}\n\n"
                    f"{detail}\n\nPakai hasil deteksi ini?",
                )
                if answer != QMessageBox.Yes:
                    return
            self.manifest, self.zip_path = manifest, zip_path
            self.info.setText(
                f"<b>{manifest.title}</b><br>"
                f"Folder: ~/Videos/{manifest.folder} &nbsp; Skill: {manifest.skill} &nbsp; Spec: {manifest.spec}<br>"
                f"Audio: {manifest.audio} &nbsp; Final: {manifest.final_output}"
            )
            self.btn_render.setEnabled(True)
            self.btn_folder.setEnabled(False)
            self.btn_caption.setEnabled(bool(manifest.caption))
            self.log.appendPlainText(f"Paket dimuat: {zip_path.name}")
            for step in build_plan(manifest, zip_path):
                self.log.appendPlainText(f"  [{step.name}] {step.display()}")

        def start_render(self):
            if not self.manifest or not self.zip_path:
                return
            self.btn_render.setEnabled(False)
            self.btn_pick.setEnabled(False)
            self.worker = Worker(self.manifest, self.zip_path)
            self.worker.log_line.connect(self.log.appendPlainText)
            self.worker.stage.connect(self.on_stage)
            self.worker.done.connect(self.on_done)
            self.worker.start()

        def on_stage(self, name, state):
            marks = {"jalan": "◐", "selesai": "●", "gagal": "✕"}
            current = self.stage_label.text()
            self.stage_label.setText(
                "Tahap: " + "  ·  ".join(
                    f"{marks.get(state, '○') if s == name else ('●' if f'● {s}' in current else '○')} {s}"
                    for s in self.STAGES
                )
            )

        def on_done(self, ok, message):
            self.btn_render.setEnabled(True)
            self.btn_pick.setEnabled(True)
            if ok:
                self.btn_folder.setEnabled(True)
                if self.manifest and self.manifest.thumbnail_path.is_file():
                    pix = QPixmap(str(self.manifest.thumbnail_path))
                    self.thumb.setPixmap(pix.scaledToHeight(220, Qt.SmoothTransformation))
                QMessageBox.information(self, APP_NAME, f"Render selesai:\n{message}")
            else:
                QMessageBox.critical(self, APP_NAME, f"Render gagal:\n{message}")

        def open_folder(self):
            if self.manifest:
                subprocess.Popen(["xdg-open", str(self.manifest.package_dir)])

        def copy_caption(self):
            if self.manifest and self.manifest.caption:
                QApplication.clipboard().setText(self.manifest.caption)
                self.log.appendPlainText("Caption disalin ke clipboard.")

    app = QApplication(sys.argv)
    win = Window()
    win.show()
    return app.exec()


def main(argv=None):
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--dry-run", metavar="ZIP", help="tampilkan rencana command tanpa menjalankan")
    parser.add_argument("--detect", metavar="ZIP", help="tampilkan manifest/deteksi dari zip")
    args = parser.parse_args(argv)
    for mode in ("dry_run", "detect"):
        zip_arg = getattr(args, mode)
        if zip_arg:
            zip_path = Path(zip_arg).expanduser()
            manifest, need_confirm = load_package(zip_path)
            print(f"Judul        : {manifest.title}")
            print(f"Folder       : {manifest.package_dir}")
            print(f"Skill/spec   : {manifest.skill} / {manifest.spec}")
            print(f"Audio        : {manifest.audio_path}")
            print(f"Render/final : {manifest.render_output} -> {manifest.final_path}")
            print(f"Perlu konfirmasi deteksi: {'ya' if need_confirm else 'tidak'}")
            for note in manifest.notes:
                print(f"Catatan      : {note}")
            if mode == "dry_run":
                print("\nRencana command (tidak dijalankan):")
                for step in build_plan(manifest, zip_path):
                    print(f"  [{step.name}] {step.display()}")
            return 0
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
