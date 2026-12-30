import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.lang.reflect.InvocationTargetException;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Base64;
import javax.tools.ToolProvider;

/** Trusted fixtures and explicitly reviewed console programs only. */
public class JudgeHarness {
    private static final Path OUTPUT = Path.of("/files");

    private static final Path CLASSES = OUTPUT.resolve("aypc-classes");

    // Keep the capture bounded even if a program continues writing after overflow.
    private static final class Capture extends ByteArrayOutputStream {
        private boolean overflow;

        Capture(int limit) {
            super(limit);
        }

        @Override
        public synchronized void write(int value) {
            if (count == buf.length) overflow = true;
            else super.write(value);
        }

        @Override
        public synchronized void write(byte[] bytes, int offset, int length) {
            java.util.Objects.checkFromIndexSize(offset, length, bytes.length);
            int remaining = buf.length - count;
            if (length > remaining) overflow = true;
            super.write(bytes, offset, Math.min(length, remaining));
        }
    }

    public static void main(String[] args) throws Exception {
        switch (args[0]) {
            case "compile" -> compile();
            case "prepare" -> prepare();
            case "restore" -> restore();
            case "run" -> run();
            default -> throw new IllegalArgumentException("Unknown fixture phase");
        }
    }

    // Resolve common lazy runtime dependencies with a trusted class and fixed data only.
    public static final class Warmup {
        public static int sum() throws InterruptedException {
            // Exercise the timer path while the runtime can still fetch its dependencies.
            Thread.sleep(10);
            try (var scanner = new java.util.Scanner("2 3")) {
                return scanner.nextInt() + scanner.nextInt();
            }
        }
    }

    private static void prepare() throws Exception {
        // Each fixture gets a new browser profile. Never accept an old class or verdict.
        if (Files.exists(CLASSES) || Files.exists(OUTPUT.resolve("status"))) {
            throw new IllegalStateException("Java fixture storage was reused");
        }
        Files.createDirectory(CLASSES);
        try (var loader = new URLClassLoader(new URL[]{CLASSES.toUri().toURL()},
                     JudgeHarness.class.getClassLoader())) {
            var method = loader.loadClass("JudgeHarness$Warmup").getMethod("sum");
            if (!Integer.valueOf(5).equals(method.invoke(null))) {
                throw new IllegalStateException("Java runtime warmup failed");
            }
        }
        Base64.getDecoder().decode("AA==");
    }

    private static void restore() throws Exception {
        if (Files.exists(Path.of("/str/Main.java")) || Files.exists(Path.of("/str/stdin"))) {
            throw new IllegalStateException("Unexpected runner input");
        }
        var lines = Files.readAllLines(Path.of("/str/fixture-classes"));
        if (lines.isEmpty() || lines.size() > 64) throw new IllegalArgumentException("Invalid class count");
        for (String line : lines) {
            int separator = line.indexOf(':');
            String name = line.substring(0, separator);
            if (!name.matches("[A-Za-z_$][A-Za-z0-9_$]{0,159}[.]class")) {
                throw new IllegalArgumentException("Invalid class name");
            }
            byte[] bytes = Base64.getDecoder().decode(line.substring(separator + 1));
            Files.write(CLASSES.resolve(name), bytes, java.nio.file.StandardOpenOption.CREATE_NEW);
        }
    }

    private static void compile() throws Exception {
        prepare();
        var compiler = ToolProvider.getSystemJavaCompiler();
        var diagnostics = new Capture(8192);
        int exit = compiler.run(null, null, diagnostics,
                "-proc:none", "-encoding", "UTF-8", "-d", CLASSES.toString(), "/str/Main.java");
        if (diagnostics.overflow) result("output limit", "", "");
        else if (exit != 0) result("compilation error", "", diagnostics.toString(StandardCharsets.UTF_8));
        else {
            try (var list = Files.list(CLASSES)) {
                var names = list.limit(65).map(path -> path.getFileName().toString()).toList();
                Files.write(OUTPUT.resolve("class-names"), names);
            }
            result("compiled", "", "");
        }
    }

    private static void run() throws Exception {
        var status = "ok";
        var stdout = new Capture(65536);
        var stderr = new Capture(8192);
        var originalIn = System.in;
        var originalOut = System.out;
        var originalErr = System.err;
        try (var loader = new URLClassLoader(new URL[]{CLASSES.toUri().toURL()},
                     JudgeHarness.class.getClassLoader());
             var input = Files.newInputStream(Path.of("/str/stdin"));
             var captureOut = new PrintStream(stdout, true, StandardCharsets.UTF_8);
             var captureErr = new PrintStream(stderr, true, StandardCharsets.UTF_8)) {
            System.setIn(input);
            System.setOut(captureOut);
            System.setErr(captureErr);
            try {
                loader.loadClass("Main").getMethod("main", String[].class).invoke(null, (Object) new String[0]);
            } catch (InvocationTargetException error) {
                status = "runtime error";
                error.getCause().printStackTrace(captureErr);
            }
        } finally {
            System.setIn(originalIn);
            System.setOut(originalOut);
            System.setErr(originalErr);
        }
        if (stdout.overflow || stderr.overflow) {
            result("output limit", "", "");
            return;
        }
        result(status, stdout.toString(StandardCharsets.UTF_8), stderr.toString(StandardCharsets.UTF_8));
    }

    private static void result(String status, String stdout, String stderr) throws Exception {
        Files.writeString(OUTPUT.resolve("stdout"), stdout);
        Files.writeString(OUTPUT.resolve("stderr"), stderr);
        Files.writeString(OUTPUT.resolve("status"), status);
    }
}
