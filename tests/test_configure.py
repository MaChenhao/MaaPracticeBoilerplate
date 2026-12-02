"""Offline unit tests for tools/configure.py and root configure.py (stdlib only).

Run: python3 -m unittest tests/test_configure.py -v
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_CONFIGURE = REPO_ROOT / "tools" / "configure.py"


def _load_tools_configure():
    spec = importlib.util.spec_from_file_location("_test_tools_configure", TOOLS_CONFIGURE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


OCR_PAYLOAD = {
    "det.onnx": b"DET_BYTES",
    "rec.onnx": b"REC_BYTES",
    "keys.txt": b"a\nb\n",
}


def _write_ocr_files(directory: Path, files=OCR_PAYLOAD):
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (directory / name).write_bytes(content)


def _make_zip(dest: Path, entries: dict[str, bytes]):
    with zipfile.ZipFile(dest, "w") as zf:
        for arcname, content in entries.items():
            zf.writestr(arcname, content)


def _make_workspace(tmp: Path) -> Path:
    proj = tmp / "MaaDemo"
    (proj / "agent").mkdir(parents=True)
    (proj / "assets" / "config").mkdir(parents=True)
    (proj / "assets" / "config" / "maa_option.json").write_text('{"logging": true}\n', encoding="utf-8")
    (proj / "assets" / "resource" / "model").mkdir(parents=True)
    (proj / "deps" / "tools").mkdir(parents=True)
    (proj / "deps" / "tools" / "pipeline.schema.json").write_text('{"title": "schema"}\n', encoding="utf-8")
    return proj


class TestConfigure(unittest.TestCase):
    def setUp(self):
        self.cfg = _load_tools_configure()

    def test_ocr_already_complete_skips_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = _make_workspace(Path(tmp))
            target = proj / "assets" / "resource" / "model" / "ocr"
            _write_ocr_files(target)
            called = []

            def fail_download(url, dest):
                called.append((url, dest))
                raise AssertionError("downloader must not be called when OCR is complete")

            out = self.cfg.configure_ocr_model(project_root=proj, env={}, downloader=fail_download)
            self.assertEqual(out.resolve(), target.resolve())
            self.assertEqual(called, [])

    def test_ocr_partial_target_is_not_treated_as_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = _make_workspace(base)
            target = proj / "assets" / "resource" / "model" / "ocr"
            _write_ocr_files(target, {"det.onnx": b"OLD_PARTIAL"})
            cache = base / "ppocr_v6-small"
            _write_ocr_files(cache)

            self.cfg.configure_ocr_model(project_root=proj, env={})
            for name, content in OCR_PAYLOAD.items():
                self.assertEqual((target / name).read_bytes(), content)

    def test_ocr_explicit_dir_and_env_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = _make_workspace(base)
            custom = base / "custom_ocr"
            _write_ocr_files(custom)

            self.cfg.configure_ocr_model(project_root=proj, env={"MAA_OCR_DIR": str(custom)})
            target = proj / "assets" / "resource" / "model" / "ocr"
            for name, content in OCR_PAYLOAD.items():
                self.assertEqual((target / name).read_bytes(), content)

            # Incomplete explicit dir must fail loudly rather than silently succeeding
            proj2 = _make_workspace(base / "second")
            bad_dir = base / "incomplete_ocr"
            _write_ocr_files(bad_dir, {"det.onnx": b"ONLY_DET"})
            with self.assertRaises((FileNotFoundError, ValueError)):
                self.cfg.configure_ocr_model(ocr_dir=bad_dir, project_root=proj2, env={})
            self.assertNotEqual(
                self.cfg.main(["--ocr-dir", str(bad_dir), "--project-root", str(proj2)]), 0
            )

    def test_ocr_uses_sibling_cache_without_downloading_and_redownloads_partial_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = _make_workspace(base)
            cache = base / "ppocr_v6-small"
            _write_ocr_files(cache)
            downloads = []

            def fake_dl(url, dest):
                downloads.append(url)
                _make_zip(dest, OCR_PAYLOAD)

            self.cfg.configure_ocr_model(project_root=proj, env={}, downloader=fake_dl)
            self.assertEqual(downloads, [])
            self.assertEqual((proj / "assets" / "resource" / "model" / "ocr" / "keys.txt").read_bytes(), b"a\nb\n")

            # Partial cache missing keys.txt must trigger download
            (cache / "keys.txt").unlink()
            proj2 = _make_workspace(base / "p2")
            self.cfg.configure_ocr_model(
                project_root=proj2, cache_dir=cache, env={}, downloader=fake_dl
            )
            self.assertEqual(len(downloads), 1)
            self.assertTrue((cache / "keys.txt").is_file())
            self.assertTrue((proj2 / "assets" / "resource" / "model" / "ocr" / "keys.txt").is_file())

    def test_ocr_downloads_flat_and_nested_zip_and_populates_cache(self):
        for layout_name, entries in (
            ("flat", OCR_PAYLOAD),
            ("nested", {f"ppocr_v6-small/{k}": v for k, v in OCR_PAYLOAD.items()}),
        ):
            with self.subTest(layout=layout_name), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                proj = _make_workspace(base)
                seen_urls = []

                def fake_dl(url, dest, _entries=entries):
                    seen_urls.append(url)
                    _make_zip(dest, _entries)

                self.cfg.configure_ocr_model(project_root=proj, env={}, downloader=fake_dl)
                self.assertEqual(seen_urls, [self.cfg.DEFAULT_OCR_URL])
                cache = base / "ppocr_v6-small"
                target = proj / "assets" / "resource" / "model" / "ocr"
                for name, content in OCR_PAYLOAD.items():
                    self.assertEqual((cache / name).read_bytes(), content)
                    self.assertEqual((target / name).read_bytes(), content)

    def test_ocr_rejects_zip_slip(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = _make_workspace(base)
            evil_entries = dict(OCR_PAYLOAD)
            evil_entries["../escaped.txt"] = b"PWNED"

            def fake_dl(url, dest):
                _make_zip(dest, evil_entries)

            with self.assertRaises(ValueError):
                self.cfg.configure_ocr_model(project_root=proj, env={}, downloader=fake_dl)
            self.assertFalse((base / "escaped.txt").exists())

    def test_main_returns_1_on_corrupted_ocr_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = _make_workspace(base)

            def bad_download(url, dest):
                dest.write_bytes(b"<html>502 Bad Gateway</html>")

            with mock.patch.object(self.cfg, "_download_file", side_effect=bad_download):
                rc = self.cfg.main(["--project-root", str(proj)])

            self.assertEqual(rc, 1)
            self.assertFalse((proj / "assets" / "resource" / "model" / "ocr" / "det.onnx").exists())

    def test_ocr_falls_back_when_parent_cache_not_writable(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = _make_workspace(base)

            def fake_dl(url, dest):
                _make_zip(dest, OCR_PAYLOAD)

            base.chmod(0o555)
            try:
                self.cfg.configure_ocr_model(project_root=proj, env={}, downloader=fake_dl)
            finally:
                base.chmod(0o755)

            target = proj / "assets" / "resource" / "model" / "ocr"
            for name, content in OCR_PAYLOAD.items():
                self.assertEqual((target / name).read_bytes(), content)

    def test_configure_deps_links_bin_and_share_without_touching_schema_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = _make_workspace(base)
            (base / "deps" / "bin").mkdir(parents=True)
            (base / "deps" / "share" / "MaaAgentBinary").mkdir(parents=True)
            (base / "deps" / "bin" / "dummy.so").write_bytes(b"BIN")

            linked = self.cfg.configure_deps(project_root=proj)
            self.assertEqual({p.name for p in linked}, {"bin", "share"})
            self.assertTrue((proj / "deps" / "bin").is_symlink())
            self.assertTrue((proj / "deps" / "share").is_symlink())
            self.assertTrue((proj / "deps" / "bin" / "dummy.so").is_file())

            schema = proj / "deps" / "tools" / "pipeline.schema.json"
            self.assertTrue(schema.is_file())
            self.assertFalse(schema.is_symlink())
            self.assertEqual(schema.read_text(encoding="utf-8"), '{"title": "schema"}\n')
            self.assertFalse((proj / "tools" / "deps").exists())

    def test_symlink_oserror_degrades_gracefully(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = _make_workspace(base)
            (base / "deps" / "bin").mkdir(parents=True)

            with mock.patch.object(os, "symlink", side_effect=OSError("privilege not held")):
                rc = self.cfg.main(["--skip-ocr", "--project-root", str(proj)])

            self.assertEqual(rc, 0)
            self.assertTrue((proj / "config" / "maa_option.json").is_file())
            self.assertTrue((proj / "deps" / "tools" / "pipeline.schema.json").is_file())

    def test_root_configure_shim_and_tools_install_import(self):
        res_help = subprocess.run(
            [sys.executable, str(REPO_ROOT / "configure.py"), "--help"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_help.returncode, 0, res_help.stderr)
        self.assertIn("--ocr-dir", res_help.stdout)
        self.assertIn("--skip-ocr", res_help.stdout)

        res_import = subprocess.run(
            [
                sys.executable,
                "-c",
                "from configure import configure_ocr_model; assert callable(configure_ocr_model)",
            ],
            cwd=str(REPO_ROOT / "tools"),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_import.returncode, 0, res_import.stderr)


if __name__ == "__main__":
    unittest.main()
