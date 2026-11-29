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
        for (int i = 1; i < n; i++) {
            String w = words.get(i);
            int c = counts.get(i);
            int j = i - 1;
            while (j >= 0 && (counts.get(j) < c || (counts.get(j) == c && words.get(j).compareTo(w) > 0))) {
                words.set(j + 1, words.get(j));
                counts.set(j + 1, counts.get(j));
                j--;
            }
            words.set(j + 1, w);
            counts.set(j + 1, c);
        }

        String out = "";
        for (int i = 0; i < n; i++) {
            out = out + words.get(i) + "\t" + counts.get(i) + "\n";
        }
        out = out + "# total=" + total + " distinct=" + n + "\n";
        System.out.write(out.getBytes(java.nio.charset.StandardCharsets.ISO_8859_1));
        System.out.flush();
    }
}
