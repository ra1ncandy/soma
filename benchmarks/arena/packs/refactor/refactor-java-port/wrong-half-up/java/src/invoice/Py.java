package invoice;

import java.util.Locale;

/** Small helpers that reproduce Python string behaviour. */
final class Py {
    private Py() {}

    /** Python's repr() of a str. */
    static String repr(String s) {
        char quote = (s.indexOf('\'') >= 0 && s.indexOf('"') < 0) ? '"' : '\'';
        StringBuilder sb = new StringBuilder();
        sb.append(quote);
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c == quote || c == '\\') {
                sb.append('\\').append(c);
            } else if (c == '\n') {
                sb.append("\\n");
            } else if (c == '\r') {
                sb.append("\\r");
            } else if (c == '\t') {
                sb.append("\\t");
            } else if (c < 0x20 || c == 0x7f) {
                sb.append(String.format("\\x%02x", (int) c));
            } else {
                sb.append(c);
            }
        }
        return sb.append(quote).toString();
    }

    /** " ".join(text.lower().split()) */
    static String squeezeLower(String text) {
        String t = text.toLowerCase(Locale.ROOT).strip();
        return t.isEmpty() ? "" : String.join(" ", t.split("\\s+"));
    }

    static String rjust(String s, int w) {
        return " ".repeat(Math.max(0, w - s.length())) + s;
    }

    static String ljust(String s, int w) {
        return s + " ".repeat(Math.max(0, w - s.length()));
    }
}
