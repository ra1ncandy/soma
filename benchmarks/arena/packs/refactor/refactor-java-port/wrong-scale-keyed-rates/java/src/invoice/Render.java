package invoice;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/** Computing and printing invoices; see py/invoice/render.py. */
final class Render {
    private Render() {}

    private static List<String> table(String[] headers, boolean[] right, List<String[]> rows) {
        int[] widths = new int[headers.length];
        for (int i = 0; i < headers.length; i++) {
            widths[i] = headers[i].length();
            for (String[] r : rows) widths[i] = Math.max(widths[i], r[i].length());
        }
        List<String> out = new ArrayList<>();
        out.add(fmt(headers, widths, right));
        String[] dashes = new String[headers.length];
        for (int i = 0; i < headers.length; i++) dashes[i] = "-".repeat(widths[i]);
        out.add(String.join("  ", dashes));
        for (String[] r : rows) out.add(fmt(r, widths, right));
        return out;
    }

    private static String fmt(String[] cells, int[] widths, boolean[] right) {
        String[] out = new String[cells.length];
        for (int i = 0; i < cells.length; i++) {
            out[i] = right[i] ? Py.rjust(cells[i], widths[i]) : Py.ljust(cells[i], widths[i]);
        }
        return String.join("  ", out).stripTrailing();
    }

    /** Renders one invoice into out and returns its total. */
    static BigDecimal render(Invoice inv, List<String> out) {
        String cur = inv.currency;
        List<BigDecimal> nets = new ArrayList<>();
        Map<BigDecimal, BigDecimal> byRate = new java.util.HashMap<>();
        BigDecimal subtotal = BigDecimal.ZERO;
        BigDecimal taxTotal = BigDecimal.ZERO;
        for (Invoice.Line item : inv.lines) {
            BigDecimal net = Money.quantize(
                    item.qty.multiply(item.unit).multiply(BigDecimal.ONE.subtract(item.discount)), cur);
            BigDecimal tax = Money.quantize(net.multiply(item.taxRate), cur);
            nets.add(net);
            byRate.merge(item.taxRate, tax, BigDecimal::add);
            subtotal = subtotal.add(net);
            taxTotal = taxTotal.add(tax);
        }
        BigDecimal total = subtotal.add(taxTotal);
        LocalDate base = Dates.baseDue(inv.date, inv.terms);
        out.add("INVOICE " + inv.id);
        out.add("Customer: " + inv.customer);
        out.add("Date: " + Dates.format(inv.date));
        out.add("Due: " + Dates.format(Dates.nextBusinessDay(base)) + " - " + Py.squeezeLower(inv.termsText));
        out.add("");
        List<String[]> rows = new ArrayList<>();
        for (int i = 0; i < inv.lines.size(); i++) {
            Invoice.Line item = inv.lines.get(i);
            rows.add(new String[] {
                item.desc,
                Money.plain(item.qty),
                Money.format(item.unit, cur),
                item.discount.signum() != 0 ? Rates.format(item.discount) : "-",
                Money.format(nets.get(i), cur),
            });
        }
        out.addAll(table(new String[] {"Description", "Qty", "Price", "Disc", "Net"},
                new boolean[] {false, true, true, true, true}, rows));
        out.add("");
        out.add("Subtotal: " + Money.format(subtotal, cur));
        for (Map.Entry<BigDecimal, BigDecimal> e : byRate.entrySet()) {
            if (e.getKey().signum() > 0) {
                out.add("Tax " + Rates.format(e.getKey()) + ": " + Money.format(e.getValue(), cur));
            }
        }
        out.add("Total: " + Money.format(total, cur));
        if (inv.split != null) {
            out.add("");
            out.add("Schedule:");
            long[] shares = Allocate.allocate(Money.toMinor(total, cur), inv.split);
            for (int i = 0; i < shares.length; i++) {
                LocalDate when = Dates.nextBusinessDay(base.plusMonths(i));
                out.add("  " + (i + 1) + ". " + Dates.format(when) + "  " + Money.format(Money.fromMinor(shares[i], cur), cur));
            }
        }
        return total;
    }

    static String renderAll(List<Invoice> invoices) {
        List<String> blocks = new ArrayList<>();
        Map<String, BigDecimal> grand = new LinkedHashMap<>();
        for (Invoice inv : invoices) {
            List<String> lines = new ArrayList<>();
            BigDecimal total = render(inv, lines);
            blocks.add(String.join("\n", lines));
            grand.merge(inv.currency, total, BigDecimal::add);
        }
        if (invoices.size() > 1) {
            List<String> lines = new ArrayList<>();
            lines.add("Grand totals:");
            for (Map.Entry<String, BigDecimal> e : grand.entrySet()) {
                lines.add("  " + e.getKey() + ": " + Money.format(e.getValue(), e.getKey()));
            }
            blocks.add(String.join("\n", lines));
        }
        return String.join("\n\n", blocks) + "\n";
    }
}
