import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Word frequency report (hash map count, one sort, one StringBuilder). */
public class Main {
    static boolean isWordByte(int c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '\'';
    }

    public static void main(String[] args) throws IOException {
        byte[] data = System.in.readAllBytes();
        HashMap<String, int[]> counts = new HashMap<>();
        long total = 0;
        byte[] buf = new byte[Math.max(16, data.length)];
        int len = 0;
        boolean onlyApostrophes = true;
        for (int i = 0; i <= data.length; i++) {
            int c = i < data.length ? (data[i] & 0xff) : -1;
            if (isWordByte(c)) {
                buf[len++] = (byte) (c >= 'A' && c <= 'Z' ? c + 32 : c);
                if (c != '\'') {
                    onlyApostrophes = false;
                }
            } else {
                if (len > 0 && !onlyApostrophes) {
                    total++;
                    counts.computeIfAbsent(new String(buf, 0, len, StandardCharsets.ISO_8859_1), k -> new int[1])[0]++;
                }
                len = 0;
                onlyApostrophes = true;
            }
        }
        List<Map.Entry<String, int[]>> list = new ArrayList<>(counts.entrySet());
        list.sort((a, b) -> {
            int d = Integer.compare(b.getValue()[0], a.getValue()[0]);
            return d != 0 ? d : a.getKey().compareTo(b.getKey());
        });
        StringBuilder out = new StringBuilder();
        for (Map.Entry<String, int[]> e : list) {
            out.append(e.getKey()).append('\t').append(e.getValue()[0]).append('\n');
        }
        out.append("# total=").append(total).append(" distinct=").append(list.size()).append('\n');
        System.out.write(out.toString().getBytes(StandardCharsets.ISO_8859_1));
        System.out.flush();
    }
}
