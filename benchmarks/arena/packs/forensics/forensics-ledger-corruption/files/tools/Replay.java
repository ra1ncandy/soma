import java.io.FileWriter;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import ledger.LedgerWriter;
import ledger.Txn;

/**
 * Replays a deterministic stand-in for the production traffic through LedgerWriter.
 *
 *   javac -d out src/ledger/*.java tools/Replay.java && java -cp out Replay LEDGER_CSV WRITER_LOG
 */
public class Replay {
    public static void main(String[] args) throws IOException {
        Random r = new Random(7);
        try (FileWriter out = new FileWriter(args[0]); FileWriter log = new FileWriter(args[1])) {
            LedgerWriter w = new LedgerWriter(out, log);
            int records = 0;
            while (records < 6000) {
                double k = r.nextDouble();
                if (k < 0.70) {
                    w.append(acct(r), single(r));
                    records++;
                } else if (k < 0.92) {
                    List<Txn> batch = new ArrayList<>();
                    int n = 2 + r.nextInt(11);
                    for (int i = 0; i < n; i++) {
                        batch.add(new Txn(acct(r), batchDelta(r)));
                    }
                    w.appendBatch(batch);
                    records += n;
                } else {
                    w.settle(acct(r), (r.nextInt(2_000_000) - 1_000_000));
                    records++;
                }
            }
        }
    }

    static String acct(Random r) {
        return String.format("ACC-%04d", 1 + r.nextInt(40));
    }

    // Ordinary single transfers, with the occasional large one.
    static long single(Random r) {
        if (r.nextInt(30) == 0) {
            return r.nextInt(1_000_000) - 500_000;
        }
        return r.nextInt(10_000) - 5_000;
    }

    // Batches are mostly payroll-sized, with the occasional large transfer.
    static long batchDelta(Random r) {
        if (r.nextInt(45) == 0) {
            return (r.nextInt(400_000) - 200_000);
        }
        return r.nextInt(60_000) - 30_000;
    }
}
