package invoice;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.HashSet;
import java.util.regex.Pattern;

/** Input format; see py/invoice/parser.py. */
final class Parser {
    private Parser() {}

    private static final Set<String> KEYS =
            Set.of("invoice", "customer", "currency", "date", "terms", "tax", "line", "split");
    private static final Pattern QTY = Pattern.compile("-?\\d+(\\.\\d+)?");
    private static final Pattern CURRENCY = Pattern.compile("[A-Z]{3}");
    private static final Pattern RATIO = Pattern.compile("[1-9]\\d*");

    private record Numbered(int lineno, String text) {}

    private static Invoice.Line parseItem(String value, int lineno) throws InputError {
        String[] raw = value.split("\\|", -1);
        String[] parts = new String[raw.length];
        for (int i = 0; i < raw.length; i++) parts[i] = raw[i].strip();
        if (parts.length < 3 || parts.length > 5) throw new InputError("line " + lineno + ": a line needs 3 to 5 fields");
        String desc = parts[0];
        String qty = parts[1];
        String unit = parts[2];
        if (desc.isEmpty()) throw new InputError("line " + lineno + ": empty description");
        if (!QTY.matcher(qty).matches()) throw new InputError("line " + lineno + ": bad quantity " + Py.repr(qty));
        BigDecimal unitPrice;
        try {
            unitPrice = Money.parseAmount(unit);
        } catch (InputError e) {
            throw new InputError("line " + lineno + ": bad unit price " + Py.repr(unit));
        }
        BigDecimal discount = BigDecimal.ZERO;
        if (parts.length >= 4 && !parts[3].isEmpty()) {
            try {
                discount = Rates.parsePercent(parts[3]);
            } catch (InputError e) {
                throw new InputError("line " + lineno + ": bad discount " + Py.repr(parts[3]));
            }
            if (discount.compareTo(BigDecimal.ONE) > 0) throw new InputError("line " + lineno + ": discount over 100%");
        }
        BigDecimal tax = null;
        if (parts.length == 5) {
            if (!parts[4].startsWith("tax=")) {
                throw new InputError("line " + lineno + ": unknown option " + Py.repr(parts[4]));
            }
            String rate = parts[4].substring(4);
            try {
                tax = Rates.parsePercent(rate);
            } catch (InputError e) {
                throw new InputError("line " + lineno + ": bad tax " + Py.repr(rate));
            }
        }
        Invoice.Line line = new Invoice.Line();
        line.desc = desc.substring(0, Math.min(24, desc.length()));
        line.qty = new BigDecimal(qty);
        line.unit = unitPrice;
        line.discount = discount;
        line.taxRate = tax;
        return line;
    }

    private static void apply(Invoice inv, String key, String value, List<Numbered> items, int lineno) throws InputError {
        switch (key) {
            case "invoice" -> inv.id = value;
            case "customer" -> inv.customer = value;
            case "currency" -> {
                if (!CURRENCY.matcher(value).matches()) throw new InputError("bad currency " + Py.repr(value));
                inv.currency = value;
            }
            case "date" -> inv.date = Dates.parse(value);
            case "terms" -> {
                inv.termsText = value;
                inv.terms = Dates.parseTerms(value);
            }
            case "tax" -> inv.taxRate = Rates.parsePercent(value);
            case "split" -> {
                String[] parts = value.split("/", -1);
                boolean ok = parts.length >= 2 && parts.length <= 12;
                if (ok) {
                    for (String p : parts) {
                        if (!RATIO.matcher(p.strip()).matches()) ok = false;
                    }
                }
                if (!ok) throw new InputError("bad split " + Py.repr(value));
                inv.split = new long[parts.length];
                for (int i = 0; i < parts.length; i++) inv.split[i] = Long.parseLong(parts[i].strip());
            }
            default -> items.add(new Numbered(lineno, value));
        }
    }

    static List<Invoice> parse(String text) throws InputError {
        List<List<Numbered>> blocks = new ArrayList<>();
        blocks.add(new ArrayList<>());
        String[] raw = text.split("\n", -1);
        for (int i = 0; i < raw.length; i++) {
            String line = raw[i].strip();
            if (line.equals("---")) {
                blocks.add(new ArrayList<>());
            } else if (!line.isEmpty() && !line.startsWith("#")) {
                blocks.get(blocks.size() - 1).add(new Numbered(i + 1, line));
            }
        }
        blocks.removeIf(List::isEmpty);
        if (blocks.isEmpty()) throw new InputError("no invoices");
        List<Invoice> invoices = new ArrayList<>();
        int k = 0;
        for (List<Numbered> block : blocks) {
            k++;
            Invoice inv = new Invoice();
            inv.number = k;
            Set<String> seen = new HashSet<>();
            List<Numbered> items = new ArrayList<>();
            for (Numbered nl : block) {
                int colon = nl.text().indexOf(':');
                String key = (colon < 0 ? nl.text() : nl.text().substring(0, colon)).strip();
                String value = colon < 0 ? "" : nl.text().substring(colon + 1).strip();
                if (colon < 0 || !KEYS.contains(key)) {
                    throw new InputError("line " + nl.lineno() + ": unknown key " + Py.repr(key));
                }
                if (!key.equals("line") && seen.contains(key)) {
                    throw new InputError("line " + nl.lineno() + ": duplicate " + key);
                }
                seen.add(key);
                try {
                    apply(inv, key, value, items, nl.lineno());
                } catch (InputError e) {
                    throw new InputError("line " + nl.lineno() + ": " + e.getMessage());
                }
            }
            if (inv.customer == null) throw new InputError("invoice " + k + ": missing customer");
            if (inv.currency == null) throw new InputError("invoice " + k + ": missing currency");
            if (inv.date == null) throw new InputError("invoice " + k + ": missing date");
            if (items.isEmpty()) throw new InputError("invoice " + k + ": no lines");
            for (Numbered it : items) inv.lines.add(parseItem(it.text(), it.lineno()));
            for (Invoice.Line line : inv.lines) {
                if (line.taxRate == null) line.taxRate = inv.taxRate;
            }
            if (inv.id == null) inv.id = String.format("INV-%03d", k);
            invoices.add(inv);
        }
        return invoices;
    }
}
