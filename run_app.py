"""Create or reuse a compatible Python 3.10-3.15 environment and launch the app.

Run from the extracted project directory (or inside any active Python 3.10+ venv):
    python3 run_app.py          # macOS / Linux
    py -3 run_app.py            # Windows

Flags:
    --check      Verify/prepare the environment and dependencies without opening the GUI.
    --reinstall  Force reinstalling dependencies from requirements.txt.
    --upgrade    Upgrade pip and reinstall dependencies from requirements.txt.
    --isolated   Ignore an active virtual environment and use the local .venv folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
APP = ROOT / "auto_charting_app.py"
REQUIREMENTS = ROOT / "requirements.txt"
VENV_DIR = ROOT / ".venv"
STAMP_FILENAME = ".auto_charting_deps.json"
MIN_PYTHON = (3, 10)
MAX_PYTHON = (3, 16)  # exclusive; PySide6 currently does not support 3.16
PREFERRED_VERSIONS = ("3.12", "3.13", "3.11", "3.14", "3.15", "3.10")
REQUIRED_MODULES = (
    "PySide6",
    "pandas",
    "openpyxl",
    "xlrd",
    "numpy",
    "matplotlib",
    "rapidfuzz",
    "pptx",
    "PIL",
)


def python_version(command: list[str]) -> tuple[int, int] | None:
    """Return the interpreter's major/minor version, or None if unusable."""
    try:
        result = subprocess.run(
            command + ["-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        major, minor = result.stdout.strip().split(".", maxsplit=1)
        return int(major), int(minor)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def is_supported(version: tuple[int, int] | None) -> bool:
    return version is not None and MIN_PYTHON <= version < MAX_PYTHON


def in_active_virtualenv() -> bool:
    """Return True when running inside an already-activated venv/conda/uv environment."""
    return (
        sys.prefix != getattr(sys, "base_prefix", sys.prefix)
        or bool(os.environ.get("VIRTUAL_ENV"))
        or bool(os.environ.get("CONDA_PREFIX"))
    )


def _is_windows_store_stub(path: str) -> bool:
    return os.name == "nt" and "windowsapps" in path.casefold()


def find_supported_python() -> list[str] | None:
    """Prefer the running Python if supported, then search installed 3.10-3.15 versions."""
    candidates: list[list[str]] = [[sys.executable]]

    for version in PREFERRED_VERSIONS:
        for name in (f"python{version}", f"python{version.replace('.', '')}"):
            path = shutil.which(name)
            if path and not _is_windows_store_stub(path):
                candidates.append([path])

    if os.name == "nt":
        launcher = shutil.which("py")
        if launcher:
            for version in PREFERRED_VERSIONS:
                candidates.append([launcher, f"-{version}"])
    elif sys.platform == "darwin":
        for version in PREFERRED_VERSIONS:
            for prefix in (
                f"/opt/homebrew/bin/python{version}",
                f"/usr/local/bin/python{version}",
                f"/Library/Frameworks/Python.framework/Versions/{version}/bin/python{version}",
                f"/Library/Frameworks/Python.framework/Versions/{version}/bin/python3",
            ):
                if Path(prefix).is_file():
                    candidates.append([prefix])

    seen: set[tuple[str, ...]] = set()
    for candidate in candidates:
        key = tuple(candidate)
        if key in seen:
            continue
        seen.add(key)
        if is_supported(python_version(candidate)):
            return candidate
    return None


def venv_python(venv_dir: Path = VENV_DIR) -> Path:
    return venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _remove_tree(path: Path) -> None:
    """Remove a directory tree cleanly, clearing read-only attributes on Windows."""
    def _handle_readonly(func, target, _exc_info):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    shutil.rmtree(path, onerror=_handle_readonly)


def _requirements_hash(req_path: Path | None = None) -> str:
    target = req_path if req_path is not None else REQUIREMENTS
    return hashlib.sha256(target.read_bytes()).hexdigest()


def _stamp_path(python_exe: Path) -> Path:
    # Store inside the environment prefix (<venv>/.auto_charting_deps.json)
    return python_exe.resolve().parent.parent / STAMP_FILENAME


def _imports_ready(python_cmd: list[str]) -> bool:
    code = "; ".join(f"import {mod}" for mod in REQUIRED_MODULES)
    try:
        subprocess.run(
            python_cmd + ["-c", code],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def dependencies_ready(python_cmd: list[str], py_ver: tuple[int, int], stamp_file: Path) -> bool:
    """Return True if requirements hash matches the stamp and core imports succeed."""
    if not stamp_file.is_file():
        return False
    try:
        data = json.loads(stamp_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if data.get("requirements_sha256") != _requirements_hash():
        return False
    if list(data.get("python_version", [])) != list(py_ver):
        return False
    return _imports_ready(python_cmd)


def write_dependency_stamp(py_ver: tuple[int, int], stamp_file: Path) -> None:
    payload = {
        "requirements_sha256": _requirements_hash(),
        "python_version": list(py_ver),
    }
    try:
        stamp_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except OSError:
        pass


def ensure_environment(*, isolated: bool = False, reinstall: bool = False, upgrade: bool = False) -> tuple[list[str], tuple[int, int], Path] | None:
    """Locate or create a compatible Python environment and return (cmd, version, stamp_path)."""
    if not isolated and in_active_virtualenv():
        current_ver = (int(sys.version_info[0]), int(sys.version_info[1]))
        if is_supported(current_ver):
            env_root = Path(sys.prefix)
            return [sys.executable], current_ver, env_root / STAMP_FILENAME

    base_python = find_supported_python()
    if base_python is None:
        print(
            "This app requires Python 3.10-3.15 because its Qt dependency does not "
            "support Python 3.16 yet. Install Python 3.12 (recommended) or 3.10-3.15, "
            "then run this command again.",
            file=sys.stderr,
        )
        return None

    py_path = venv_python()
    existing_ver = python_version([str(py_path)]) if py_path.is_file() else None
    if not is_supported(existing_ver):
        if VENV_DIR.exists():
            print("Replacing the existing virtual environment with a compatible Python...")
            _remove_tree(VENV_DIR)
        base_ver = python_version(base_python)
        ver_str = ".".join(map(str, base_ver)) if base_ver else "3.x"
        print(f"Creating an isolated environment with Python {ver_str}...")
        try:
            subprocess.run(base_python + ["-m", "venv", str(VENV_DIR)], cwd=ROOT, check=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"Could not create the virtual environment: {exc}", file=sys.stderr)
            return None
        existing_ver = python_version([str(py_path)]) or base_ver

    if existing_ver is None:
        return None
    return [str(py_path)], existing_ver, VENV_DIR / STAMP_FILENAME


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Launch Auto Chart - test new UI.")
    parser.add_argument("--check", action="store_true", help="Verify environment and dependencies without opening the UI.")
    parser.add_argument("--reinstall", action="store_true", help="Reinstall dependencies from requirements.txt.")
    parser.add_argument("--upgrade", action="store_true", help="Upgrade pip and reinstall dependencies.")
    parser.add_argument("--isolated", action="store_true", help="Always use local .venv even inside an active virtualenv.")
    return parser.parse_args(argv)


def _has_pip(python_cmd: list[str]) -> bool:
    try:
        subprocess.run(
            python_cmd + ["-m", "pip", "--version"],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _install_dependencies(python_cmd: list[str], *, upgrade: bool = False) -> None:
    """Install requirements via pip (bootstrapping ensurepip if needed) or uv."""
    if not _has_pip(python_cmd):
        subprocess.run(
            python_cmd + ["-m", "ensurepip", "--upgrade"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    if _has_pip(python_cmd):
        if upgrade:
            subprocess.run(
                python_cmd + ["-m", "pip", "install", "--disable-pip-version-check", "--upgrade", "pip"],
                cwd=ROOT,
                check=True,
            )
        subprocess.run(
            python_cmd + ["-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary", "-r", str(REQUIREMENTS)],
            cwd=ROOT,
            check=True,
        )
        return

    uv_exe = shutil.which("uv")
    if uv_exe:
        cmd = [uv_exe, "pip", "install", "--python", python_cmd[0]]
        if upgrade:
            cmd.append("--upgrade")
        cmd.extend(["-r", str(REQUIREMENTS)])
        subprocess.run(cmd, cwd=ROOT, check=True)
        return

    raise subprocess.CalledProcessError(1, python_cmd + ["-m", "pip"])


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not APP.is_file() or not REQUIREMENTS.is_file():
        print(
            "Could not find app files. Extract the project ZIP and run this script "
            "from the folder containing run_app.py.",
            file=sys.stderr,
        )
        return 2

    env = ensure_environment(isolated=args.isolated, reinstall=args.reinstall, upgrade=args.upgrade)
    if env is None:
        return 2
    python_cmd, py_ver, stamp_file = env

    ready = not args.reinstall and not args.upgrade and dependencies_ready(python_cmd, py_ver, stamp_file)
    if not ready and not args.reinstall and not args.upgrade and _imports_ready(python_cmd):
        write_dependency_stamp(py_ver, stamp_file)
        ready = True

    if not ready:
        print("Installing app dependencies (first run requires Internet)...")
        try:
            _install_dependencies(python_cmd, upgrade=args.upgrade)
            if not _imports_ready(python_cmd):
                print("Dependencies installed, but core module verification failed.", file=sys.stderr)
                return 1
            write_dependency_stamp(py_ver, stamp_file)
        except subprocess.CalledProcessError as exc:
            print(
                "Dependency installation failed. Confirm you have Internet access, "
                "then rerun this command. Python 3.12 is recommended.",
                file=sys.stderr,
            )
            return exc.returncode or 1
    else:
        print(f"Environment ready (Python {py_ver[0]}.{py_ver[1]}).")

    if args.check:
        print("Environment check passed.")
        return 0

    print("Starting Auto Chart - test new UI...")
    try:
        return subprocess.run(python_cmd + [str(APP)], cwd=ROOT, check=False).returncode
    except OSError as exc:
        print(f"Could not start the app: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
