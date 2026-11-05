from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
APP_NAME = "字幕生成器"
RELEASE_DIR = ROOT / "release" / APP_NAME


def main() -> int:
    print("[1/6] Cleaning old build files...")
    for path in (ROOT / "build", ROOT / "dist", ROOT / "release"):
        if path.exists():
            shutil.rmtree(path)
    spec = ROOT / f"{APP_NAME}.spec"
    if spec.exists():
        spec.unlink()

    print("[2/6] Installing PyInstaller if needed...")
    run([sys.executable, "-m", "pip", "install", "pyinstaller"])

    print("[3/6] Building executable...")
    run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconsole",
            "--clean",
            "--name",
            APP_NAME,
            "--distpath",
            str(ROOT / "release"),
            "--workpath",
            str(ROOT / "build"),
            "--add-data",
            "config;config",
            "--add-data",
            "README.md;.",
            "--add-data",
            "README_使用说明.txt;.",
            "--collect-submodules",
            "PySide6",
            "--collect-submodules",
            "faster_whisper",
            "--collect-submodules",
            "ctranslate2",
            "--hidden-import",
            "PySide6.QtCore",
            "--hidden-import",
            "PySide6.QtGui",
            "--hidden-import",
            "PySide6.QtWidgets",
            "launcher.py",
        ]
    )

    print("[4/6] Preparing portable folders...")
    for name in ("config", "output", "debug", "logs"):
        (RELEASE_DIR / name).mkdir(parents=True, exist_ok=True)

    print("[5/6] Copying editable files...")
    copy_tree(ROOT / "config", RELEASE_DIR / "config")
    shutil.copy2(ROOT / "README_使用说明.txt", RELEASE_DIR / "README_使用说明.txt")

    print("[6/6] Verifying release...")
    expected = [
        RELEASE_DIR / f"{APP_NAME}.exe",
        RELEASE_DIR / "config" / "terms.yaml",
        RELEASE_DIR / "config" / "anchors.yaml",
        RELEASE_DIR / "output",
        RELEASE_DIR / "debug",
        RELEASE_DIR / "logs",
        RELEASE_DIR / "README_使用说明.txt",
    ]
    missing = [path for path in expected if not path.exists()]
    if missing:
        print("Release verification failed. Missing:")
        for path in missing:
            print(f"  {path}")
        return 1

    print()
    print("Build completed:")
    print(RELEASE_DIR / f"{APP_NAME}.exe")
    return 0


def run(command: list[str]) -> None:
    subprocess.run(command, cwd=ROOT, check=True)


def copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


if __name__ == "__main__":
    raise SystemExit(main())
