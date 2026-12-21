"""Builds the self-contained Windows folder that the installer ships: Deciplain plus its own Python.

    python packaging/windows/build_bundle.py SOURCE_TREE OUT_DIR [--python-zip PATH]

Runs on Windows or Linux (pip fetches the Windows wheels either way). SOURCE_TREE needs the built interface
(frontend/dist), as in a release tree. OUT_DIR receives:

    OUT_DIR/Deciplain/runtime/   the official Python embeddable package (python.org), checked against a pinned SHA-256,
                                 with the Python packages from requirements.txt in runtime/Lib/site-packages
    OUT_DIR/Deciplain/app/       the application (packaging/common/stage_app.py)
    OUT_DIR/Deciplain/Deciplain.ico

Users never install Python themselves: the Start-menu entry runs runtime/pythonw.exe. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))

import make_icons  # noqa: E402
import stage_app  # noqa: E402

PYTHON_VERSION = "3.13.17"
PYTHON_TAG = "313"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
# SHA-256 of the file above, downloaded from python.org over HTTPS on 20 December 2026. A different file is refused.
PYTHON_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"

# The interpreter's search path inside the bundle. `import site` lets packages' .pth files work; the user's own
# site-packages and PYTHON* variables are ignored because the launcher runs Python with -I.
PTH = f"""python{PYTHON_TAG}.zip
.
Lib\\site-packages
..\\app
import site
"""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_python(cache: Path, given: Path | None) -> Path:
    zpath = given or cache / f"python-{PYTHON_VERSION}-embed-amd64.zip"
    if not zpath.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        print(f"downloading {PYTHON_URL}")
        with urllib.request.urlopen(PYTHON_URL, timeout=120) as r, zpath.open("wb") as fh:
            shutil.copyfileobj(r, fh)
    digest = _sha256(zpath)
    if digest != PYTHON_SHA256:
        raise SystemExit(f"{zpath.name}: SHA-256 {digest} does not match the pinned {PYTHON_SHA256}")
    return zpath


def install_packages(requirements: Path, target: Path) -> None:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--quiet",
           "--only-binary=:all:", "--platform", "win_amd64", "--python-version", PYTHON_VERSION.rsplit(".", 1)[0],
           "--implementation", "cp", "--target", str(target), "-r", str(requirements)]
    subprocess.run(cmd, check=True)  # each package's license and metadata stay in its *.dist-info folder
    bin_dir = target / "bin"
    if bin_dir.is_dir():  # console scripts generated for the build machine; Deciplain never uses them
        shutil.rmtree(bin_dir)


def build(src: Path, out: Path, python_zip: Path | None) -> Path:
    root = out / "Deciplain"
    if root.exists():
        raise SystemExit(f"{root} already exists; give a new OUT_DIR.")
    runtime = root / "runtime"
    runtime.mkdir(parents=True)
    with zipfile.ZipFile(fetch_python(out.parent / ".cache", python_zip)) as z:
        z.extractall(runtime)
    (runtime / f"python{PYTHON_TAG}._pth").write_text(PTH, encoding="ascii", newline="\r\n")
    site = runtime / "Lib" / "site-packages"
    site.mkdir(parents=True)
    install_packages(src / "requirements.txt", site)
    stage_app.stage(src, root / "app")
    (root / "Deciplain.ico").write_bytes(make_icons.build_ico())
    version = (src / "VERSION").read_text(encoding="utf-8").strip()
    (root / "BUILD-INFO.txt").write_text(
        f"Deciplain {version}\r\nPython {PYTHON_VERSION} (python.org embeddable package, SHA-256 {PYTHON_SHA256})\r\n",
        encoding="utf-8")
    return root


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source_tree")
    ap.add_argument("out_dir")
    ap.add_argument("--python-zip", help="use this copy of the embeddable package instead of downloading it")
    a = ap.parse_args()
    root = build(Path(a.source_tree), Path(a.out_dir).resolve(), Path(a.python_zip) if a.python_zip else None)
    print(f"built {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
