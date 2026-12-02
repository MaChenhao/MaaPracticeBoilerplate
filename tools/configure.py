"""One-command environment bootstrap for MaaFramework projects (stdlib only).

Run from project root:
    python3 configure.py           # macOS / Linux
    python configure.py            # Windows

Also imported by tools/install.py (`from configure import configure_ocr_model`).
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OCR_URL = "https://download.maafw.xyz/MaaCommonAssets/OCR/ppocr_v6/ppocr_v6-small.zip"
DEFAULT_OCR_CACHE_NAME = "ppocr_v6-small"
REQUIRED_OCR_FILES = ("det.onnx", "rec.onnx", "keys.txt")
SHARED_DEP_SUBDIRS = ("bin", "share")


def _has_ocr_files(directory: Path) -> bool:
    return directory.is_dir() and all((directory / name).is_file() for name in REQUIRED_OCR_FILES)


def _download_file(url: str, dest: Path, timeout: float = 60.0) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "MaaConfigure/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    dest_root = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        for info in infos:
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError(f"Refusing to extract symlink from archive: {info.filename!r}")
            target = (dest_root / info.filename).resolve()
            if not target.is_relative_to(dest_root):
                raise ValueError(f"Unsafe zip member path outside target directory: {info.filename!r}")
        zf.extractall(dest_root)


def _find_ocr_root(extract_dir: Path) -> Path:
    if _has_ocr_files(extract_dir):
        return extract_dir
    candidates = sorted(
        (p for p in extract_dir.rglob("*") if p.is_dir()),
        key=lambda p: (len(p.parts), str(p)),
    )
    for candidate in candidates:
        if _has_ocr_files(candidate):
            return candidate
    raise ValueError(
        f"Downloaded archive does not contain required OCR files: {', '.join(REQUIRED_OCR_FILES)}"
    )


def _copy_dir_contents(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, dirs_exist_ok=True)


def _populate_cache(src: Path, cache_dir: Path) -> bool:
    parent = cache_dir.parent
    tmp_dir: Path | None = None
    try:
        parent.mkdir(parents=True, exist_ok=True)
        tmp_dir = Path(tempfile.mkdtemp(prefix=f".{cache_dir.name}.", dir=parent))
        shutil.copytree(src, tmp_dir, dirs_exist_ok=True)
        if cache_dir.exists():
            shutil.copytree(tmp_dir, cache_dir, dirs_exist_ok=True)
            shutil.rmtree(tmp_dir, ignore_errors=True)
        else:
            os.replace(tmp_dir, cache_dir)
        return True
    except OSError as exc:
        if tmp_dir is not None and tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        print(f"Note: could not cache OCR model at {cache_dir} ({exc}); continuing without cache.")
        return False


def configure_ocr_model(
    ocr_dir: Path | str | None = None,
    *,
    ocr_url: str = DEFAULT_OCR_URL,
    cache_dir: Path | str | None = None,
    project_root: Path | None = None,
    env: Mapping[str, str] | None = None,
    downloader: Callable[[str, Path], None] | None = None,
) -> Path:
    """Ensure assets/resource/model/ocr contains det.onnx, rec.onnx, and keys.txt."""
    root = Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
    target = root / "assets" / "resource" / "model" / "ocr"

    if _has_ocr_files(target):
        print(f"Found existing OCR model at {target}.")
        return target

    env_map = os.environ if env is None else env
    explicit = ocr_dir if ocr_dir is not None else env_map.get("MAA_OCR_DIR", "").strip()
    if explicit:
        src = Path(explicit).expanduser().resolve()
        if not _has_ocr_files(src):
            raise FileNotFoundError(
                f"Specified OCR directory {src} does not contain required files: {', '.join(REQUIRED_OCR_FILES)}"
            )
        _copy_dir_contents(src, target)
        print(f"Copied OCR model from {src} to {target}.")
        return target

    cache = Path(cache_dir).resolve() if cache_dir is not None else root.parent / DEFAULT_OCR_CACHE_NAME
    if _has_ocr_files(cache):
        _copy_dir_contents(cache, target)
        print(f"Copied OCR model from shared cache {cache} to {target}.")
        return target

    fetch = _download_file if downloader is None else downloader
    print(f"Downloading OCR model from {ocr_url}...")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        zip_path = tmp_path / "ocr.zip"
        extract_dir = tmp_path / "extracted"
        extract_dir.mkdir()
        fetch(ocr_url, zip_path)
        _safe_extract_zip(zip_path, extract_dir)
        ocr_src = _find_ocr_root(extract_dir)
        if _populate_cache(ocr_src, cache):
            print(f"Cached OCR model at {cache}.")
        _copy_dir_contents(ocr_src, target)

    print(f"Installed OCR model to {target}.")
    return target


def configure_deps(project_root: Path | None = None) -> list[Path]:
    """Symlink shared <maa>/deps/{bin,share} into deps/ without touching tracked deps/tools/."""
    root = Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
    shared_deps = root.parent / "deps"
    if not shared_deps.is_dir():
        return []

    linked: list[Path] = []
    deps_dir = root / "deps"
    deps_dir.mkdir(parents=True, exist_ok=True)

    for sub in SHARED_DEP_SUBDIRS:
        src = shared_deps / sub
        dst = deps_dir / sub
        if not src.exists():
            continue
        if dst.exists() or dst.is_symlink():
            linked.append(dst)
            continue
        try:
            rel_src = os.path.relpath(src, dst.parent)
            os.symlink(rel_src, dst, target_is_directory=True)
            linked.append(dst)
            print(f"deps/{sub} symlink configured.")
        except OSError as exc:
            print(
                f"Warning: could not symlink deps/{sub} ({exc}). "
                f'On Windows without Developer Mode, run: mklink /J "{dst}" "{src}"'
            )
    return linked


def configure_agent(project_root: Path | None = None) -> Path | None:
    """Create relative symlink assets/agent -> ../agent if missing."""
    root = Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
    agent_dir = root / "agent"
    agent_target = root / "assets" / "agent"
    if not agent_dir.is_dir():
        return None
    if agent_target.exists() or agent_target.is_symlink():
        return agent_target
    try:
        rel_src = os.path.relpath(agent_dir, agent_target.parent)
        os.symlink(rel_src, agent_target, target_is_directory=True)
        print("assets/agent symlink configured.")
        return agent_target
    except OSError as exc:
        print(
            f"Warning: could not symlink assets/agent ({exc}). "
            f'On Windows without Developer Mode, run: mklink /J "{agent_target}" "{agent_dir}"'
        )
        return None


def configure_config(project_root: Path | None = None) -> Path | None:
    """Copy default assets/config/maa_option.json to config/maa_option.json if missing."""
    root = Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
    config_dir = root / "config"
    config_target = config_dir / "maa_option.json"
    template_config = root / "assets" / "config" / "maa_option.json"
    if config_target.exists():
        return config_target
    if not template_config.exists():
        return None
    try:
        config_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(template_config, config_target)
        print("config/maa_option.json configured.")
        return config_target
    except OSError as exc:
        print(f"Warning: failed to copy default config ({exc}).")
        return None


def check_runtime() -> bool:
    """Check whether MaaFw (`maa`) is importable in the active Python environment."""
    installed = importlib.util.find_spec("maa") is not None
    if not installed:
        print("Note: MaaFw is not installed in this Python. Install it with: python -m pip install MaaFw")
    return installed


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="configure.py",
        description="Configure local environment (deps links, agent link, default config, and OCR model).",
    )
    parser.add_argument(
        "--ocr-dir",
        type=Path,
        default=None,
        help="local directory containing det.onnx, rec.onnx, and keys.txt (overrides MAA_OCR_DIR)",
    )
    parser.add_argument(
        "--ocr-url",
        default=DEFAULT_OCR_URL,
        help=f"archive URL to download when local OCR cache is absent (default: {DEFAULT_OCR_URL})",
    )
    parser.add_argument(
        "--skip-ocr",
        action="store_true",
        help="skip OCR model setup",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    root = args.project_root.resolve() if args.project_root is not None else PROJECT_ROOT

    configure_deps(project_root=root)
    configure_agent(project_root=root)
    configure_config(project_root=root)

    if not args.skip_ocr:
        try:
            configure_ocr_model(
                ocr_dir=args.ocr_dir,
                ocr_url=args.ocr_url,
                project_root=root,
            )
        except (OSError, ValueError, urllib.error.URLError, zipfile.BadZipFile) as exc:
            print(f"Error configuring OCR model: {exc}", file=sys.stderr)
            print(
                "You can pass --ocr-dir <path>, set MAA_OCR_DIR, or manually extract "
                f"{args.ocr_url} into assets/resource/model/ocr/.",
                file=sys.stderr,
            )
            return 1

    check_runtime()
    print("Configuration finished.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
