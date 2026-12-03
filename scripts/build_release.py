"""Build the standalone executable and publication archives on Windows x64."""
import hashlib
import importlib.metadata
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
OUT = ROOT / "release"
VERSION = "1.0.1"
SOURCE_FILES = [".gitignore", "README.md", "LICENSE", "RELEASE_NOTES.md", "ИНСТРУКЦИЯ.txt",
                "requirements-build.txt", "native.py", "graphics.py", "controls.py",
                "interface.py", "pulseclick.py"]


def main():
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        raise SystemExit("Для сборки нужен 64-разрядный Python под Windows.")
    BUILD.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    notices = BUILD / "licenses"
    notices.mkdir(exist_ok=True)
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python.txt")
    pkg = importlib.metadata.distribution("pyinstaller")
    copying = next(p for p in pkg.files if p.as_posix().endswith("licenses/COPYING.txt"))
    shutil.copyfile(pkg.locate_file(copying), notices / "PyInstaller.txt")
    shutil.copyfile(ROOT / "LICENSE", notices / "PulseClick.txt")
    # Optional stdlib hooks can otherwise pull OpenSSL and network/archive codecs
    # into this offline app. Its SVG loader only parses bundled local paths.
    unused = ("ssl", "_ssl", "_hashlib", "socket", "decimal", "bz2", "lzma", "unicodedata")
    exclusions = [item for name in unused for item in ("--exclude-module", name)]
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", *exclusions,
                    "--windowed", "--noupx", "--name", "PulseClick",
                    "--icon", str(ROOT / "assets/pulse.ico"),
                    "--version-file", str(ROOT / "assets/version.txt"),
                    "--add-data", f"{ROOT / 'assets/icons.svg'}:assets",
                    "--add-data", f"{notices}:licenses", "--specpath", str(BUILD),
                    "--workpath", str(BUILD / "work"), "--distpath", str(OUT),
                    str(ROOT / "pulseclick.py")], cwd=ROOT, check=True)
    exe = OUT / "PulseClick.exe"
    binary = OUT / f"PulseClick-{VERSION}-windows-x64.zip"
    source = OUT / f"PulseClick-{VERSION}-source.zip"
    with zipfile.ZipFile(binary, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(exe, exe.name)
        for name in ("ИНСТРУКЦИЯ.txt", "LICENSE"):
            archive.write(ROOT / name, name)
        for path in sorted(notices.glob("*.txt")):
            if path.name != "PulseClick.txt":
                archive.write(path, "licenses/" + path.name)
    with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as archive:
        paths = [ROOT / file for file in SOURCE_FILES]
        for directory in ("assets", "docs", "scripts", "tests"):
            paths.extend(p for p in (ROOT / directory).rglob("*")
                         if p.is_file() and "__pycache__" not in p.parts)
        for path in sorted(paths):
            archive.write(path, "PulseClick/" + path.relative_to(ROOT).as_posix())
    with (OUT / "SHA256SUMS.txt").open("w", encoding="ascii", newline="\n") as out:
        for path in (exe, binary, source):
            out.write(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")
    print(f"Готово: {OUT}")


if __name__ == "__main__":
    main()
