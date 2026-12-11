"""Build a Windows executable, portable ZIP, and Inno Setup installer (.exe).

Run from the repository root on Windows:
    python build_windows_installer.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from app_icon import ensure_app_icons
from version import APP_AUTHOR, APP_DISPLAY_TITLE, APP_NAME, APP_SLUG, APP_VERSION, APP_VERSION_TAG

ENTRYPOINT = "auto_charting_app.py"

EXCLUDED_MODULES = [
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "tkinter",
    "pytest",
]


def run(command: list[str]) -> None:
    print("+", " ".join(command))
    subprocess.run(command, check=True)


def write_inno_setup_script(root: Path) -> Path:
    """Write a version-synchronized Inno Setup 6 script with EN / ZH / VI installer UI."""
    iss_dir = root / "installer"
    iss_dir.mkdir(parents=True, exist_ok=True)
    iss_path = iss_dir / "windows_installer.iss"
    content = f"""; Inno Setup script for {APP_DISPLAY_TITLE}
#define MyAppName "{APP_NAME}"
#define MyAppVersion "{APP_VERSION}"
#define MyAppPublisher "{APP_AUTHOR}"
#define MyAppExeName "{APP_NAME}.exe"
#define MyDistFolder "..\\dist\\{APP_DISPLAY_TITLE}"

[Setup]
AppId={{{{A7C93F8E-4B1D-4D9A-9E21-8F5D2A9C01B4}}}}
AppName={{#MyAppName}}
AppVersion={{#MyAppVersion}}
AppVerName={{#MyAppName}} v{{#MyAppVersion}}
AppPublisher={{#MyAppPublisher}}
DefaultDirName={{autopf}}\\{{#MyAppName}}
DefaultGroupName={{#MyAppName}}
DisableProgramGroupPage=yes
OutputDir=..\\dist
OutputBaseFilename={APP_SLUG}-{APP_VERSION_TAG}-Windows-Setup
SetupIconFile=..\\assets\\app_icon.ico
UninstallDisplayIcon={{app}}\\{{#MyAppExeName}}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\\ChineseSimplified.isl"
Name: "vietnamese"; MessagesFile: "compiler:Languages\\Vietnamese.isl"

[Tasks]
Name: "desktopicon"; Description: "{{cm:CreateDesktopIcon}}"; GroupDescription: "{{cm:AdditionalIcons}}"

[Files]
Source: "{{#MyDistFolder}}\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{{group}}\\{{#MyAppName}}"; Filename: "{{app}}\\{{#MyAppExeName}}"
Name: "{{autodesktop}}\\{{#MyAppName}}"; Filename: "{{app}}\\{{#MyAppExeName}}"; Tasks: desktopicon

[Run]
Filename: "{{app}}\\{{#MyAppExeName}}"; Description: "{{cm:LaunchProgram,{{#StringChange(MyAppName, '&', '&&')}}}}"; Flags: nowait postinstall skipifsilent
"""
    iss_path.write_text(content, encoding="utf-8")
    return iss_path


def find_iscc() -> str | None:
    found = shutil.which("ISCC") or shutil.which("iscc")
    if found:
        return found
    for candidate in (
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ):
        if candidate.exists():
            return str(candidate)
    return None


def main() -> int:
    root = Path(__file__).resolve().parent
    entrypoint = root / ENTRYPOINT
    if not entrypoint.exists():
        print(f"Missing entrypoint: {entrypoint}", file=sys.stderr)
        return 2

    icons = ensure_app_icons(root / "assets")
    iss_path = write_inno_setup_script(root)

    if sys.platform != "win32":
        print(f"Updated Inno Setup script: {iss_path}")
        print("Run this script on Windows (or via GitHub Actions workflow) to compile the .exe installer.")
        return 0

    python = sys.executable
    command = [
        python,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        APP_DISPLAY_TITLE,
        "--icon",
        str(icons["ico"]),
        "--add-data",
        f"{root / 'assets'};assets",
        "--hidden-import",
        "matplotlib.backends.backend_agg",
        "--hidden-import",
        "matplotlib.backends.backend_pdf",
        "--hidden-import",
        "openpyxl",
        "--hidden-import",
        "rapidfuzz",
        "--hidden-import",
        "pptx",
        "--collect-data",
        "pptx",
    ]
    for mod in EXCLUDED_MODULES:
        command.extend(["--exclude-module", mod])
    command.append(str(entrypoint))
    run(command)

    dist_dir = root / "dist" / APP_DISPLAY_TITLE
    built_exe = dist_dir / f"{APP_DISPLAY_TITLE}.exe"
    target_exe = dist_dir / f"{APP_NAME}.exe"
    if built_exe.exists() and built_exe != target_exe:
        shutil.move(str(built_exe), str(target_exe))

    # Build portable ZIP
    portable_base = root / "dist" / f"{APP_SLUG}-{APP_VERSION_TAG}-Windows-Portable"
    portable_zip = shutil.make_archive(str(portable_base), "zip", root_dir=root / "dist", base_dir=APP_DISPLAY_TITLE)
    print(f"Created Windows Portable ZIP: {portable_zip}")

    # Build Setup EXE via Inno Setup if available
    iscc = find_iscc()
    if iscc:
        run([iscc, str(iss_path)])
        setup_exe = root / "dist" / f"{APP_SLUG}-{APP_VERSION_TAG}-Windows-Setup.exe"
        print(f"Created Windows Setup Installer: {setup_exe}")
    else:
        print(f"Inno Setup (ISCC.exe) not found. Install Inno Setup 6 and compile: {iss_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
