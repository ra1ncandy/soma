import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import ledger.LedgerWriter;
import ledger.Txn;

/** Drives LedgerWriter through every path with awkward values; prints the ledger and the log. */
public class Check {
    static final long[] EDGE = {0, 1, -1, 32767, 32768, -32768, -32769, 65535, 65536, -65536, 65537, 70000, -70000,
        (1L << 31) - 1, 1L << 31, -(1L << 31), 1L << 32, (1L << 33) + 5, 1L << 40, -(1L << 40) - 3, 123456789012L};

    public static void main(String[] args) {
        Random r = new Random(99);
        StringBuilder out = new StringBuilder();
        StringBuilder log = new StringBuilder();
        LedgerWriter w = new LedgerWriter(out, log);
        int n = 0;
        while (n < 1700) {
            double k = r.nextDouble();
            if (k < 0.30) {
                w.append(acct(r), value(r));
                n++;
            } else if (k < 0.70) {
                List<Txn> batch = new ArrayList<>();
                int m = 1 + r.nextInt(9);
                for (int i = 0; i < m; i++) {
                    batch.add(new Txn(acct(r), value(r)));
                }
                w.appendBatch(batch);
                n += m;
            } else if (k < 0.95) {
                w.settle(acct(r), value(r));
                n++;
            } else {
                w.rotate();
                n++;
            }
        }
        w.appendBatch(new ArrayList<>());
        System.out.print(out);
        System.out.println("=====LOG=====");
        System.out.print(log);
    }

    static String acct(Random r) {
        return "A" + r.nextInt(12);
    }

    static long value(Random r) {
        double k = r.nextDouble();
        if (k < 0.35) {
            return EDGE[r.nextInt(EDGE.length)] * (r.nextBoolean() ? 1 : -1);
        }
        if (k < 0.6) {
            return r.nextLong() >> r.nextInt(60);
        }
        return r.nextInt(80_000) - 40_000;
    }
}
