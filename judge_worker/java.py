"""Optional Java 17 adapter for a self-contained WASI javac/java distribution."""
from pathlib import Path
from tempfile import TemporaryDirectory

from .compiled import PROGRAM_LIMIT, WasiProcess, directory_size
from .sandbox import Result


class JavaSandbox:
    def __init__(self, toolchain: Path):
        self.lib = toolchain / "lib"
        if not self.lib.is_dir() or self.lib.is_symlink():
            raise ValueError("The Java WASI distribution needs a regular lib/ directory.")
        self.compiler = WasiProcess(toolchain / "javac.wasm")
        self.runtime = WasiProcess(toolchain / "java.wasm")

    def run(self, source, stdin, seconds, memory):
        if not 0.1 <= seconds <= 10 or not 16 <= memory <= 512:
            return Result("internal error")
        with TemporaryDirectory(prefix="aypc-java-") as name:
            work = Path(name)
            classes = work / "classes"
            classes.mkdir()
            (work / "Main.java").write_text(source, encoding="utf-8")
            lib = (self.lib, "/lib", False)
            compiled = self.compiler.run(
                ["javac", "-proc:none", "--release", "17", "-encoding", "UTF-8",
                 "-d", "/work/classes", "/work/Main.java"],
                "", 22, 768, (lib, (work, "/work", True)), work)
            if compiled.status != "ok":
                if compiled.status == "runtime error":
                    compiled.status = "compilation error"
                return compiled
            main = classes / "Main.class"
            if (classes.is_symlink() or main.is_symlink() or not main.is_file()
                    or directory_size(classes) > PROGRAM_LIMIT):
                return Result("compilation error", stderr="Missing Main.class or oversized class files.")
            with main.open("rb") as stream:
                header = stream.read(8)
            if header != bytes.fromhex("cafebabe 0000 003d"):
                return Result("internal error", stderr="Expected Java 17 bytecode.")
            return self.runtime.run(["java", "-cp", "/classes", "Main"], stdin, seconds, memory,
                                    (lib, (classes, "/classes", False)))

    def check(self):
        source = """
import java.util.Scanner;
public class Main {
    record Pair(int a, int b) {}
    public static void main(String[] args) {
        var in = new Scanner(System.in);
        var pair = new Pair(in.nextInt(), in.nextInt());
        System.out.println(pair.a() + pair.b());
    }
}
"""
        result = self.run(source, "31 11\n", 5, 256)
        if result.status != "ok" or result.stdout != "42\n":
            raise RuntimeError(f"Java 17 WASI check failed ({result.status}): {result.stderr[-500:]}")
        if self.run("public class Main {", "", 5, 256).status != "compilation error":
            raise RuntimeError("Java compiler accepted invalid source.")
