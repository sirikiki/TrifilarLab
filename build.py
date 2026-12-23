"""Compile the native helper and build the Windows x64 portable application."""
import shutil
import struct
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
APP_NAME = "Trifilar Lab"


def main():
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        raise SystemExit("Building requires 64-bit Python on Windows.")
    gcc = shutil.which("gcc")
    if gcc is None:
        raise SystemExit("Install MinGW-w64 and add its bin directory to PATH.")
    target = subprocess.check_output([gcc, "-dumpmachine"], text=True).strip()
    if target != "x86_64-w64-mingw32":
        raise SystemExit(f"Use the x86_64-w64-mingw32 GCC compiler (found {target}).")

    output = ROOT / "dist" / APP_NAME
    if output.exists():
        raise SystemExit("Move the existing dist/Trifilar Lab folder before rebuilding.")

    native = ROOT / "native" / "depth_reprojection.dll"
    subprocess.run([
        gcc, "-O2", "-shared", "-static-libgcc", "-o", str(native),
        str(ROOT / "native" / "depth_reprojection.c"), "-lm",
    ], check=True, cwd=ROOT)

    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onedir", "--windowed", "--name", APP_NAME,
        "--icon", "source/app_icon.ico",
        "--add-data", "source/app_icon.ico:.",
        "--add-data", "source/translations.json:.",
        "--paths", "source", "source/main.py",
    ], check=True, cwd=ROOT)

    (output / "native").mkdir()
    shutil.copy2(native, output / "native" / native.name)
    shutil.copytree(ROOT / "THIRD_PARTY_LICENSES", output / "THIRD_PARTY_LICENSES")
    print(f"Portable application built in {output}")


if __name__ == "__main__":
    main()
