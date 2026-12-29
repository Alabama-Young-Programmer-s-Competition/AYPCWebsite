"""Install the pinned CPython WASI distribution for the organizer worker."""
import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import ZipFile

ARCHIVE_URL = "https://github.com/brettcannon/cpython-wasi-build/releases/download/v3.14.11/python-3.14.11-wasi_sdk-24.zip"
ARCHIVE_SHA256 = "b14b2a33a64ab8b48cc21ab0fcc87d6164de8b60edb174d75a031ccea5112a81"
RUNTIME = Path(__file__).with_name(".runtime")


def runtime_files(directory):
    modules = [path for path in directory.rglob("*.wasm")
               if path.name.startswith("python") and path.parent.name in ("bin", "lib-wasm")]
    if not modules:
        modules = [path for path in directory.rglob("python*.wasm") if "lib" not in path.relative_to(directory).parts]
    libraries = [path for path in directory.rglob("lib") if path.is_dir() and any(path.glob("python3*"))]
    if len(modules) != 1 or len(libraries) != 1:
        raise ValueError("Could not locate a single CPython WASI module and lib directory in the archive.")
    return modules[0], libraries[0]


def install():
    if RUNTIME.exists():
        return runtime_files(RUNTIME)
    with urlopen(ARCHIVE_URL, timeout=50) as response:
        payload = response.read(20_000_001)
    if hashlib.sha256(payload).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("The CPython archive checksum did not match. Nothing was installed.")
    with TemporaryDirectory(dir=RUNTIME.parent) as tmp:
        archive_root = Path(tmp) / "runtime"
        with ZipFile(io.BytesIO(payload)) as archive:
            archive.extractall(archive_root)
        runtime_files(archive_root)
        archive_root.rename(RUNTIME)
    return runtime_files(RUNTIME)


if __name__ == "__main__":
    try:
        install()
    except (URLError, OSError, ValueError) as error:
        raise SystemExit(f"Could not install CPython WASI: {error}") from None
    print(f"CPython WASI installed in {RUNTIME}.")
