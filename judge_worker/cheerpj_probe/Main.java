import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.net.URLClassLoader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import javax.tools.ToolProvider;

/** Trusted fixture only. Invokes the Java compiler and feeds stdin in the browser. */
public class Main {
    private static final String SOLUTION = """
        import java.util.Scanner;
        public class Solution {
            record Pair(int a, int b) {}
            public static void main(String[] args) {
                var in = new Scanner(System.in);
                var pair = new Pair(in.nextInt(), in.nextInt());
                System.out.println(pair.a() + pair.b());
            }
        }
        """;

    public static void main(String[] args) throws Exception {
        var compiler = ToolProvider.getSystemJavaCompiler();
        if (compiler == null) throw new IllegalStateException("javac API unavailable");

        var work = Files.createTempDirectory("aypc-probe");
        var source = work.resolve("Solution.java");
        Files.writeString(source, SOLUTION);
        var diagnostics = new ByteArrayOutputStream();
        var options = new String[]{"-proc:none", "-d", work.toString(), source.toString()};
        int compiled = compiler.run(null, null, diagnostics, options);
        if (compiled != 0) throw new IllegalStateException(diagnostics.toString(StandardCharsets.UTF_8));

        try (var loader = new URLClassLoader(new java.net.URL[]{work.toUri().toURL()},
                Main.class.getClassLoader())) {
            var main = loader.loadClass("Solution").getMethod("main", String[].class);
            runCase(main, "31 11\n", "42\n");
            runCase(main, "-5 8\n", "3\n");
        }

        Files.writeString(source, "public class Solution {");
        diagnostics.reset();
        if (compiler.run(null, null, diagnostics, options) == 0 || diagnostics.size() == 0) {
            throw new IllegalStateException("Expected a compiler error for invalid Java");
        }
        System.out.println("PASS: javac, two stdin/stdout cases, and invalid source rejection");
    }

    private static void runCase(java.lang.reflect.Method main, String input, String expected)
            throws Exception {
        var originalIn = System.in;
        var originalOut = System.out;
        var stdout = new ByteArrayOutputStream();
        try (var capture = new PrintStream(stdout, true, StandardCharsets.UTF_8)) {
            System.setIn(new ByteArrayInputStream(input.getBytes(StandardCharsets.UTF_8)));
            System.setOut(capture);
            main.invoke(null, (Object) new String[0]);
        } finally {
            System.setIn(originalIn);
            System.setOut(originalOut);
        }
        var actual = stdout.toString(StandardCharsets.UTF_8);
        if (!actual.equals(expected)) throw new IllegalStateException("Unexpected output: " + actual);
        System.out.println("PASS: " + input.strip() + " -> " + actual.strip());
    }
}
