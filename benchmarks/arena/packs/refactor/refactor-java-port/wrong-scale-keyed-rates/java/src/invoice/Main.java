package invoice;

import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;

/** python3 -m invoice, in Java: reads stdin, writes UTF-8 to stdout; status 2 on input errors. */
public final class Main {
    public static void main(String[] args) throws IOException {
        String data = new String(System.in.readAllBytes(), StandardCharsets.UTF_8);
        String text;
        try {
            text = Render.renderAll(Parser.parse(data));
        } catch (InputError e) {
            PrintStream err = new PrintStream(new FileOutputStream(FileDescriptor.err), true, StandardCharsets.UTF_8);
            err.print("error: " + e.getMessage() + "\n");
            err.flush();
            System.exit(2);
            return;
        }
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), false, StandardCharsets.UTF_8);
        out.print(text);
        out.flush();
    }
}
