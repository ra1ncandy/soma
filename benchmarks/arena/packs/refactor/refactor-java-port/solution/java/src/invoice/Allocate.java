package invoice;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

/** Largest-remainder allocation with Python's floor semantics for negative totals. */
final class Allocate {
    private Allocate() {}

    static long[] allocate(long total, long[] ratios) {
        long s = 0;
        for (long r : ratios) s += r;
        int n = ratios.length;
        long[] base = new long[n];
        long[] rem = new long[n];
        long sum = 0;
        for (int i = 0; i < n; i++) {
            base[i] = Math.floorDiv(total * ratios[i], s);
            rem[i] = Math.floorMod(total * ratios[i], s);
            sum += base[i];
        }
        long left = total - sum;
        List<Integer> order = new ArrayList<>();
        for (int i = 0; i < n; i++) order.add(i);
        order.sort(Comparator.<Integer>comparingLong(i -> -rem[i]).thenComparingInt(i -> i));
        for (int k = 0; k < left && k < n; k++) base[order.get(k)]++;
        return base;
    }
}
