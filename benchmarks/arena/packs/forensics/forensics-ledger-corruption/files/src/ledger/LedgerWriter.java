package ledger;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.zip.CRC32;

/**
 * Appends ledger records to a text stream, one per line:
 *
 *   seq,account,delta,balance_after,crc
 *
 * seq counts records from 1, delta is the signed amount in cents, balance_after is the account balance after
 * applying the transfer, and crc is the CRC-32 of the text "seq,account,delta,balance_after" as 8 lowercase hex
 * digits. A second stream receives a line per record saying which write path produced it.
 */
public final class LedgerWriter {
    public static final int ROTATE_EVERY = 500;

    private final Appendable out;
    private final Appendable log;
    private final Map<String, Long> balances = new HashMap<>();
    private long seq = 0;

    public LedgerWriter(Appendable out, Appendable log) {
        this.out = out;
        this.log = log;
    }

    /** Write path 1: a single transfer. */
    public void append(String account, long delta) {
        write("append", account, delta, Long.toString(delta), true);
    }

    /** Write path 2: several transfers submitted together. */
    public void appendBatch(List<Txn> txns) {
        for (Txn t : txns) {
            write("batch_append", t.account(), t.delta(), packBatch(t.delta()), true);
        }
    }

    /** Write path 3: settlement transfers, which may be very large. */
    public void settle(String account, long delta) {
        write("settle", account, delta, Long.toString(unsplit(split(delta))), true);
    }

    /** Write path 4: a rotation marker (account _ROTATE_, delta 0), also written automatically every ROTATE_EVERY records. */
    public void rotate() {
        write("rotate", "_ROTATE_", 0, "0", false);
        note("INFO rotate seq=" + seq);
    }

    // Batch records use the compact 16-bit wire form for the delta, widened back to text.
    private static String packBatch(long delta) {
        int packed = (int) (delta & 0xFFFF);
        return Integer.toString((short) packed);
    }

    // Settlement deltas travel as two 32-bit halves.
    private static long[] split(long v) {
        return new long[] {v >> 32, v & 0xFFFFFFFFL};
    }

    private static long unsplit(long[] halves) {
        return (halves[0] << 32) | (halves[1] & 0xFFFFFFFFL);
    }

    private void write(String path, String account, long trueDelta, String writtenDelta, boolean autoRotate) {
        seq++;
        long balance = balances.merge(account, trueDelta, Long::sum);
        String body = seq + "," + account + "," + writtenDelta + "," + balance;
        emit(out, body + "," + crc(body) + "\n");
        note("seq=" + seq + " path=" + path);
        if (seq % 997 == 0) {
            note("WARN slow flush seq=" + seq + " ms=" + (100 + seq % 50));
        }
        if (autoRotate && seq % ROTATE_EVERY == 0) {
            rotate();
        }
    }

    private void note(String line) {
        emit(log, line + "\n");
    }

    private static void emit(Appendable to, String text) {
        try {
            to.append(text);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    static String crc(String body) {
        CRC32 c = new CRC32();
        c.update(body.getBytes(StandardCharsets.UTF_8));
        return String.format("%08x", c.getValue());
    }
}
