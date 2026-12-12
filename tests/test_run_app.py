"""Tests for the cross-platform ZIP/venv launcher (run_app.py)."""
from __future__ import annotations

from pathlib import Path

import run_app


def test_is_supported_python_range():
    assert not run_app.is_supported(None)
    assert not run_app.is_supported((3, 9))
    assert run_app.is_supported((3, 10))
    assert run_app.is_supported((3, 12))
    assert run_app.is_supported((3, 15))
    assert not run_app.is_supported((3, 16))


def test_requirements_stamp_roundtrip_and_invalidation(tmp_path, monkeypatch):
    req = tmp_path / "requirements.txt"
    req.write_text("PySide6>=6.7,<7\npandas>=2.2,<4\n", encoding="utf-8")
    stamp = tmp_path / ".auto_charting_deps.json"
    monkeypatch.setattr(run_app, "REQUIREMENTS", req)
    monkeypatch.setattr(run_app, "_imports_ready", lambda _cmd: True)

    assert not run_app.dependencies_ready(["python"], (3, 12), stamp)
    run_app.write_dependency_stamp((3, 12), stamp)
    assert run_app.dependencies_ready(["python"], (3, 12), stamp)
    assert not run_app.dependencies_ready(["python"], (3, 13), stamp)

    req.write_text("PySide6>=6.7,<7\npandas>=2.2,<4\nPillow>=10.0\n", encoding="utf-8")
    assert not run_app.dependencies_ready(["python"], (3, 12), stamp)


def test_ensure_environment_uses_active_virtualenv(tmp_path, monkeypatch):
    monkeypatch.setattr(run_app, "in_active_virtualenv", lambda: True)
    monkeypatch.setattr(run_app.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(run_app.sys, "version_info", (3, 12, 0))

    env = run_app.ensure_environment(isolated=False)
    assert env is not None
    cmd, ver, stamp = env
    assert cmd == [run_app.sys.executable]
    assert ver == (3, 12)
    assert stamp == Path(tmp_path) / run_app.STAMP_FILENAME


def test_main_check_skips_pip_when_imports_already_ready(tmp_path, monkeypatch):
    app = tmp_path / "auto_charting_app.py"
    req = tmp_path / "requirements.txt"
    app.write_text("pass\n", encoding="utf-8")
    req.write_text("PySide6>=6.7,<7\n", encoding="utf-8")
    stamp = tmp_path / run_app.STAMP_FILENAME

    monkeypatch.setattr(run_app, "APP", app)
    monkeypatch.setattr(run_app, "REQUIREMENTS", req)
    monkeypatch.setattr(run_app, "ensure_environment", lambda **_kw: (["python"], (3, 12), stamp))
    monkeypatch.setattr(run_app, "_imports_ready", lambda _cmd: True)
    monkeypatch.setattr(
        run_app,
        "_install_dependencies",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("should not invoke pip when imports work")),
    )

    assert run_app.main(["--check"]) == 0
    assert stamp.is_file()
