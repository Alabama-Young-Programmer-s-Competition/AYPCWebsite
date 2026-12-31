"""C and C++ compilation in pinned WASI compiler modules, then isolated WASI execution."""
from collections import OrderedDict
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread, Timer
from time import monotonic

import wasmtime

from . import legacy_wasi
from .sandbox import Capture, Result, STDERR_LIMIT, STDOUT_LIMIT

WORK_LIMIT = 64 * 1024 * 1024
PROGRAM_LIMIT = 16 * 1024 * 1024


def directory_size(root: Path) -> int:
    total = 0
    for path in root.rglob("*"):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except OSError:
            return WORK_LIMIT + 1
    return total


class WasiProcess:
    """Instantiate one trusted or compiled module with only explicit WASI mounts."""

    def __init__(self, module: Path):
        if not module.is_file() or module.is_symlink():
            raise ValueError(f"Missing regular WASI module: {module}")
        config = wasmtime.Config()
        config.epoch_interruption = True
        self.engine = wasmtime.Engine(config)
        self.module = wasmtime.Module.from_file(self.engine, str(module))
        self.legacy = any(i.module == "wasi_unstable" for i in self.module.imports)
        self.linker = wasmtime.Linker(self.engine)
        self.linker.define_wasi()

    def run(self, argv, stdin, seconds, memory, mounts=(), work=None):
        stdout, stderr = Capture(STDOUT_LIMIT), Capture(STDERR_LIMIT)
        wasi = wasmtime.WasiConfig()
        wasi.argv = list(argv)
        wasi.stdout_custom = stdout.write
        wasi.stderr_custom = stderr.write
        for host_path, guest_path, mutable in mounts:
            wasi.preopen_dir(str(host_path), guest_path, fs_mutable=mutable)
        store = wasmtime.Store(self.engine)
        store.set_limits(memory_size=memory * 1024 * 1024)
        store.set_epoch_deadline(1)
        stop = Event()
        reason = []
        monitor = None
        if work is not None:
            def watch_work():
                while not stop.wait(0.05):
                    if directory_size(work) > WORK_LIMIT:
                        reason.append("work directory limit")
                        self.engine.increment_epoch()
                        return

            monitor = Thread(target=watch_work, daemon=True)
            monitor.start()
        with TemporaryDirectory(prefix="aypc-stdin-") as input_dir:
            input_path = Path(input_dir) / "stdin"
            input_path.write_bytes(stdin.encode("utf-8"))
            wasi.stdin_file = str(input_path)
            store.set_wasi(wasi)
            started = monotonic()
            timer = Timer(seconds, self.engine.increment_epoch)
            timer.start()
            try:
                if self.legacy:
                    instance = legacy_wasi.instantiate(self.engine, store, self.module)
                else:
                    instance = self.linker.instantiate(store, self.module)
                instance.exports(store)["_start"](store)
                status = "ok"
            except wasmtime.ExitTrap as error:
                status = "ok" if error.code == 0 else "runtime error"
            except wasmtime.Trap as error:
                status = ("work limit" if reason else "timeout") if error.trap_code == wasmtime.TrapCode.INTERRUPT else "runtime error"
            except wasmtime.WasmtimeError:
                status = "internal error"
            finally:
                timer.cancel()
                timer.join()
                stop.set()
                if monitor is not None:
                    monitor.join()
        if stdout.overflow or stderr.overflow:
            status = "output limit"
        message = "Guest work files exceeded the sandbox limit." if status == "work limit" else stderr.text()
        if status == "output limit":
            message = "Standard output or standard error exceeded the limit."
        return Result(status, stdout.text(), message, min(monotonic() - started, 30))


class CFamilySandbox:
    """C17/C++17 toolchain. clang and wasm-ld themselves must be WASI modules."""

    def __init__(self, toolchain: Path):
        self.toolchain = toolchain.resolve()
        clang = self.toolchain / "clang.wasm"
        linker = self.toolchain / "wasm-ld.wasm"
        self.sysroot = self.toolchain / "sys"
        if not self.sysroot.is_dir() or self.sysroot.is_symlink():
            raise ValueError("The WASI LLVM directory must contain a regular sys/ directory.")
        with clang.open("rb") as stream:
            self.wapm = file_digest(stream, "sha256").hexdigest() == (
                "310e582869203573dbbb7a06d8d5e8f9b457261f3b488bf2a37de85d227450ab"
            )
        self.clang = WasiProcess(clang)
        self.linker = WasiProcess(linker)
        # Worker jobs run serially. Cache compiled modules only and never share a guest Store.
        self.cache = OrderedDict()
        self.cache_bytes = 0

    def run(self, source, stdin, seconds, memory, language="c"):
        if language not in ("c", "cpp"):
            return Result("internal error")
        if not 0.1 <= seconds <= 10 or not 16 <= memory <= 512:
            return Result("internal error")
        source_bytes = source.encode("utf-8")
        if len(source_bytes) > 65536:
            return Result("compilation error", stderr="Source exceeds the size limit.")
        key = language, sha256(source_bytes).digest()
        cached = self.cache.get(key)
        if cached is None:
            compiled = self.compile(source, language)
            if isinstance(compiled, Result):
                return compiled
            program, size = compiled
            self.cache[key] = (program, size)
            self.cache_bytes += size
            while len(self.cache) > 8 or self.cache_bytes > 16 * 1024 * 1024:
                _, (_, removed_size) = self.cache.popitem(last=False)
                self.cache_bytes -= removed_size
        else:
            self.cache.move_to_end(key)
            program, _ = cached
        return program.run(["/main.wasm"], stdin, seconds, memory)

    def compile(self, source, language):
        with TemporaryDirectory(prefix="aypc-compile-") as name:
            work = Path(name)
            source_path = work / ("main.cpp" if language == "cpp" else "main.c")
            source_path.write_text(source, encoding="utf-8")
            object_path, wasm_path = work / "main.o", work / "main.wasm"
            standard = "c++17" if language == "cpp" else "c17"
            compiler_args = [
                "/toolchain/clang.wasm", "-cc1", "-triple", "wasm32-unknown-wasi",
                "-isysroot", "/sys",
                "-std=" + standard,
            ]
            if language == "cpp":
                compiler_args += ["-x", "c++"]
                if (self.sysroot / "include/c++/v1").is_dir():
                    compiler_args += ["-internal-isystem", "/sys/include/c++/v1"]
                if not any((self.sysroot / directory / "bits/stdc++.h").is_file()
                           for directory in ("include", "include/c++/v1")):
                    header = Path(__file__).with_name("stdcxx.h")
                    (work / "bits").mkdir()
                    (work / "bits/stdc++.h").write_bytes(header.read_bytes())
                    compiler_args += ["-internal-isystem", "/work"]
            if self.wapm:
                # The WAPM sysroot lacks Clang's resource headers. Its prebuilt
                # algorithm templates also require compiler-rt, absent here.
                (work / "compat.h").write_text(
                    "#ifndef __cplusplus\ntypedef __WCHAR_TYPE__ wchar_t;\n#endif\n"
                    "typedef __WINT_TYPE__ wint_t;\n"
                    "typedef struct { long long x; long double y; } max_align_t;\n"
                    "typedef __builtin_va_list va_list;\n", encoding="ascii")
                compiler_args += ["-include", "/work/compat.h"]
                if language == "cpp":
                    compiler_args += ["-D_LIBCPP_DISABLE_EXTERN_TEMPLATE"]
            compiler_args += ["-internal-isystem", "/sys/include", "-ferror-limit", "5",
                              "-emit-obj", "-o", "/work/main.o", "/work/" + source_path.name]
            compile_result = self.clang.run(compiler_args, "", 22, 768,
                                            ((self.sysroot, "/sys", False), (work, "/work", True)), work)
            if compile_result.status != "ok":
                compile_result.status = "compilation error" if compile_result.status == "runtime error" else compile_result.status
                return compile_result
            if not object_path.is_file() or object_path.is_symlink() or object_path.stat().st_size > PROGRAM_LIMIT:
                return Result("compilation error", stderr="Compiler output was missing or exceeded its size limit.")
            libs = self.sysroot / "lib/wasm32-wasi"
            crt = libs / "crt1.o"
            if not crt.is_file():
                return Result("internal error", stderr="WASI sysroot is missing lib/wasm32-wasi/crt1.o.")
            link_args = ["/toolchain/wasm-ld.wasm", "-L/sys/lib/wasm32-wasi", "/sys/lib/wasm32-wasi/crt1.o",
                         "/work/main.o"]
            if language == "cpp":
                link_args += ["-lc++", "-lc++abi"]
            link_args += ["-lc", "-o", "/work/main.wasm"]
            link_result = self.linker.run(link_args, "", 12, 768,
                                          ((self.sysroot, "/sys", False), (work, "/work", True)), work)
            if link_result.status != "ok":
                link_result.status = "compilation error" if link_result.status == "runtime error" else link_result.status
                return link_result
            if not wasm_path.is_file() or wasm_path.is_symlink() or wasm_path.stat().st_size > PROGRAM_LIMIT:
                return Result("compilation error", stderr="Linked program was missing or exceeded its size limit.")
            return WasiProcess(wasm_path), wasm_path.stat().st_size

    def check(self, language):
        if language == "c":
            source = r"""
#include <stdio.h>
#include <stdlib.h>
_Static_assert(__STDC_VERSION__ == 201710L, "C17 required");
int main(void) {
    int a, b;
    if (getenv("PATH") || fopen("/work/main.c", "r")) return 2;
    if (scanf("%d%d", &a, &b) != 2) return 1;
    printf("%d\n", a + b);
    return 0;
}
"""
        elif language == "cpp":
            source = r"""
#include <bits/stdc++.h>
static_assert(__cplusplus == 201703L);
int main() {
    std::vector<int> a(2);
    if (!(std::cin >> a[0] >> a[1])) return 1;
    std::sort(a.begin(), a.end());
    if (a[0] != 11) return 2;
    std::cout << a[0] + a[1] << "\n";
}
"""
        else:
            raise ValueError("Only C17 and C++17 are supported by this toolchain.")
        result = self.run(source, "31 11\n", 3, 128, language)
        if result.status != "ok" or result.stdout != "42\n":
            raise RuntimeError(f"{language} WASI self-check failed ({result.status}): {result.stderr[-500:]}")
        broken = self.run("int main( {", "", 3, 128, language)
        if broken.status != "compilation error":
            raise RuntimeError(f"{language} compiler did not reject the invalid-source self-check.")
