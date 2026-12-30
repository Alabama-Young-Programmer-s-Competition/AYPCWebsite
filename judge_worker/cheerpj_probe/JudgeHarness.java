import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.lang.reflect.InvocationTargetException;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import javax.tools.ToolProvider;

/** Runs only the known fixture in a disposable CheerpJ demo session. */
public class JudgeHarness {
    private static final Path OUTPUT = Path.of("/files");

    public static void main(String[] args) throws Exception {
        var compiler = ToolProvider.getSystemJavaCompiler();
        var diagnostics = new ByteArrayOutputStream();
        var classes = Files.createTempDirectory("aypc-classes");
        int exit = compiler.run(null, null, diagnostics,
                "-proc:none", "-encoding", "UTF-8", "-d", classes.toString(), "/str/Main.java");
        if (exit != 0) {
            result("compilation error", "", diagnostics.toString(StandardCharsets.UTF_8));
            return;
        }
        var status = "ok";
        var stdout = new ByteArrayOutputStream();
        var stderr = new ByteArrayOutputStream();
        var originalIn = System.in;
        var originalOut = System.out;
        var originalErr = System.err;
        try (var loader = new URLClassLoader(new URL[]{classes.toUri().toURL()},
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
        result(status, stdout.toString(StandardCharsets.UTF_8), stderr.toString(StandardCharsets.UTF_8));
    }

    private static void result(String status, String stdout, String stderr) throws Exception {
        Files.writeString(OUTPUT.resolve("stdout"), stdout);
        Files.writeString(OUTPUT.resolve("stderr"), stderr);
        Files.writeString(OUTPUT.resolve("status"), status);
    }
}
