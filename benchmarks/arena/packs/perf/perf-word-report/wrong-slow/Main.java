import java.io.IOException;
import java.util.ArrayList;

/**
 * Word frequency report.
 *
 * javac -d out Main.java && java -cp out Main < text.txt
 *
 * A word is a maximal run of the bytes A-Z a-z 0-9 and the apostrophe; every other byte
 * (including all bytes >= 0x80) separates words. Letters are lowercased. A run made only of
 * apostrophes is not a word. Output: one line "word<TAB>count" per distinct word, most frequent
 * first, equal counts in ascending (bytewise) word order, then the line "# total=T distinct=D".
 */
public class Main {
    static boolean isWordByte(int c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '\'';
    }

    public static void main(String[] args) throws IOException {
        byte[] data = System.in.readAllBytes();
        ArrayList<String> words = new ArrayList<>();
        ArrayList<Integer> counts = new ArrayList<>();
        long total = 0;
        StringBuilder cur = new StringBuilder();
        for (int i = 0; i <= data.length; i++) {
            int c = i < data.length ? (data[i] & 0xff) : -1;
            if (isWordByte(c)) {
                cur.append((char) (c >= 'A' && c <= 'Z' ? c + 32 : c));
            } else if (cur.length() > 0) {
                String w = cur.toString();
                cur.setLength(0);
                boolean onlyApostrophes = true;
                for (int k = 0; k < w.length(); k++) {
                    if (w.charAt(k) != '\'') {
                        onlyApostrophes = false;
                        break;
                    }
                }
                if (onlyApostrophes) {
                    continue;
                }
                total++;
                int idx = words.indexOf(w);
                if (idx < 0) {
                    words.add(w);
                    counts.add(1);
                } else {
                    counts.set(idx, counts.get(idx) + 1);
                }
            }
        }

        int n = words.size();
        Integer[] order = new Integer[n];
        for (int i = 0; i < n; i++) {
            order[i] = i;
        }
        java.util.Arrays.sort(order, (x, y) -> {
            int d = Integer.compare(counts.get(y), counts.get(x));
            return d != 0 ? d : words.get(x).compareTo(words.get(y));
        });

        StringBuilder out = new StringBuilder();
        for (int i = 0; i < n; i++) {
            out.append(words.get(order[i])).append('\t').append(counts.get(order[i])).append('\n');
        }
        out.append("# total=").append(total).append(" distinct=").append(n).append('\n');
        System.out.write(out.toString().getBytes(java.nio.charset.StandardCharsets.ISO_8859_1));
        System.out.flush();
    }
}
