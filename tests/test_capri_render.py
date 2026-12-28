"""Unit test logika non-GUI Capri Render. Jalan: python3 -m pytest tests/ -q
atau tanpa pytest: python3 tests/test_capri_render.py
"""
import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import capri_render as cr

LANGIT_MANIFEST = {
    "manifest_version": 1,
    "title": "Kenapa Langit Biru, Padahal Udara Tidak Berwarna? ☀️",
    "caption": "Langit biru dan senja merah ternyata fenomena yang sama 👀 #ilmubasic #sains #faktaunik #kenapabisagitu #shorts",
    "folder": "kenapa_langit_biru",
    "skill": "kurzgesagt",
    "spec": "langit.kurz.json",
    "render_output": "kenapa-langit-biru-kurz.mp4",
    "audio": "project/cahaya-sfx.mp3",
    "final_output": "kenapa-langit-biru.mp4",
    "videos_dir": "~/Videos",
}


def make_zip(files: dict) -> Path:
    tmp = Path(tempfile.mkdtemp()) / "paket.zip"
    with zipfile.ZipFile(tmp, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return tmp


def test_parse_manifest_ok():
    m = cr.parse_manifest(LANGIT_MANIFEST)
    assert m.folder == "kenapa_langit_biru"
    assert m.skill == "kurzgesagt"
    assert str(m.final_path).endswith("Videos/kenapa_langit_biru/kenapa-langit-biru.mp4")
    assert str(m.audio_path).endswith("kenapa_langit_biru/project/cahaya-sfx.mp3")


def test_parse_manifest_rejects_path_traversal():
    bad = dict(LANGIT_MANIFEST, folder="../jahat")
    try:
        cr.parse_manifest(bad)
        raise AssertionError("harusnya ditolak")
    except cr.ManifestError:
        pass
    bad2 = dict(LANGIT_MANIFEST, audio="../../etc/passwd")
    try:
        cr.parse_manifest(bad2)
        raise AssertionError("harusnya ditolak")
    except cr.ManifestError:
        pass


def test_read_manifest_from_zip():
    z = make_zip({
        "kenapa_langit_biru/manifest.json": json.dumps(LANGIT_MANIFEST),
        "kenapa_langit_biru/project/langit.kurz.json": "{}",
    })
    m, need_confirm = cr.load_package(z)
    assert not need_confirm
    assert m.title.startswith("Kenapa Langit Biru")


def test_detect_zip_tanpa_manifest():
    z = make_zip({
        "kenapa_langit_biru/project/langit.kurz.json": json.dumps({"out": "kenapa-langit-biru-kurz.mp4"}),
        "kenapa_langit_biru/project/cahaya-sfx.mp3": b"fake",
    })
    m, need_confirm = cr.load_package(z)
    assert need_confirm and m.detected
    assert m.skill == "kurzgesagt"
    assert m.spec == "langit.kurz.json"
    assert m.render_output == "kenapa-langit-biru-kurz.mp4"
    assert m.audio == "project/cahaya-sfx.mp3"


def test_detect_gagal_bila_audio_ambigu():
    z = make_zip({
        "folder/project/a.roblox.json": json.dumps({"out": "a.mp4"}),
        "folder/project/satu.mp3": b"x",
        "folder/project/dua.mp3": b"x",
    })
    try:
        cr.load_package(z)
        raise AssertionError("harusnya gagal, audio ambigu")
    except cr.ManifestError:
        pass


def test_safe_extract_tolak_zip_slip():
    z = make_zip({"../keluar.txt": "jahat", "aman/ok.txt": "ok"})
    dest = Path(tempfile.mkdtemp()) / "Videos"
    try:
        cr.safe_extract(z, dest)
        raise AssertionError("zip-slip harusnya ditolak")
    except cr.ManifestError:
        pass
    assert not (dest.parent / "keluar.txt").exists()


def test_safe_extract_normal():
    z = make_zip({"kenapa_langit_biru/project/langit.kurz.json": "{}"})
    dest = Path(tempfile.mkdtemp()) / "Videos"
    cr.safe_extract(z, dest)
    assert (dest / "kenapa_langit_biru/project/langit.kurz.json").is_file()


def test_build_plan_argv_terstruktur():
    m = cr.parse_manifest(LANGIT_MANIFEST)
    plan = cr.build_plan(m, Path("/tmp/paket.zip"))
    assert [s.name for s in plan] == ["Ekstrak", "Setup", "Render", "Mux", "Verifikasi"]
    render = plan[2]
    assert render.argv[0] == "python3"
    assert render.argv[1].endswith("skills/kurzgesagt/build.py")
    assert render.argv[2] == "langit.kurz.json"
    mux = plan[3]
    assert mux.argv[0] == "ffmpeg" and "-shortest" in mux.argv
    # Tidak ada shell string: semua argv list of str.
    for s in plan:
        if s.argv is not None:
            assert all(isinstance(a, str) for a in s.argv)


def test_check_skill_hilang_error_jelas():
    data = dict(LANGIT_MANIFEST, videos_dir=tempfile.mkdtemp())
    m = cr.parse_manifest(data)
    try:
        cr.check_skill_present(m)
        raise AssertionError("harusnya error skill tidak ditemukan")
    except cr.ManifestError as e:
        assert "Folder skill tidak ditemukan" in str(e)


def test_clara_plan():
    m=cr.parse_manifest({"title":"Bayangan","folder":"bayangan-clara","skill":"roblox-animation-clara","spec":"project/storyboard.json","render_output":"out/bayangan.mp4","audio":"project/bayangan.mp3","final_output":"bayangan-terlambat.mp4","engine":"clara","project_name":"bayangan"})
    plan=cr.build_plan(m,Path("/tmp/x.zip")); assert [s.name for s in plan]==["Ekstrak","Setup","Preview","Render","Mux","Verifikasi"]
    assert "produce.py" in " ".join(plan[3].argv)
    assert "--gl=swangle" in plan[2].argv and "--concurrency=1" in plan[2].argv

def test_patch_clara_export_script_swangle():
    studio = Path(tempfile.mkdtemp())
    scripts = studio / "scripts"; scripts.mkdir()
    export = scripts / "export.sh"
    export.write_text("npx remotion render --gl=angle --concurrency=3\n", encoding="utf-8")
    logs = []
    cr.patch_clara_export_script(studio, logs.append)
    text = export.read_text(encoding="utf-8")
    assert "--gl=swangle" in text and "--gl=angle" not in text.replace("--gl=swangle", "")
    assert "--concurrency=1" in text and "--concurrency=3" not in text
    # Idempoten: jalan kedua tidak mengubah isi lagi.
    cr.patch_clara_export_script(studio, logs.append)
    assert export.read_text(encoding="utf-8") == text

if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"LULUS {name}")
        except Exception as e:
            failed += 1
            print(f"GAGAL {name}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} test lulus")
    raise SystemExit(1 if failed else 0)
