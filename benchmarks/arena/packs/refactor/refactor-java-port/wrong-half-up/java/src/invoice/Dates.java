package invoice;

import java.math.BigInteger;
import java.time.DateTimeException;
import java.time.LocalDate;
import java.time.temporal.TemporalAdjusters;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Dates, payment terms and business days. */
final class Dates {
    private Dates() {}

    private static final String[] WEEKDAYS = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"};
    private static final Pattern ISO = Pattern.compile("\\d{4}-\\d{2}-\\d{2}");
    private static final Pattern NET = Pattern.compile("net (\\d+)([dm]?)");
    private static final Pattern EOM = Pattern.compile("eom ?\\+ ?(\\d+)");

    /** kind is "net" or "eom"; unit is 'd' or 'm'. */
    record Terms(String kind, int n, char unit) {}

    static LocalDate parse(String text) throws InputError {
        String t = text.strip();
        if (!ISO.matcher(t).matches()) throw new InputError("bad date " + Py.repr(text));
        try {
            return LocalDate.parse(t);
        } catch (DateTimeException e) {
            throw new InputError("bad date " + Py.repr(text));
        }
    }

    static String format(LocalDate d) {
        return d + " (" + WEEKDAYS[d.getDayOfWeek().getValue() - 1] + ")";
    }

    static Terms parseTerms(String text) throws InputError {
        String t = Py.squeezeLower(text);
        String kind;
        String digits;
        char unit = 'd';
        Matcher m = NET.matcher(t);
        if (m.matches()) {
            kind = "net";
            digits = m.group(1);
            if (!m.group(2).isEmpty()) unit = m.group(2).charAt(0);
        } else if (t.equals("immediate")) {
            kind = "net";
            digits = "0";
        } else if (t.equals("eom")) {
            kind = "eom";
            digits = "0";
        } else {
            Matcher e = EOM.matcher(t);
            if (!e.matches()) throw new InputError("bad terms " + Py.repr(text));
            kind = "eom";
            digits = e.group(1);
        }
        BigInteger n = new BigInteger(digits);
        if (n.compareTo(BigInteger.valueOf(365)) > 0) throw new InputError("terms too long " + Py.repr(text));
        return new Terms(kind, n.intValue(), unit);
    }

    static LocalDate baseDue(LocalDate invoiceDate, Terms terms) {
        if (terms.kind().equals("eom")) {
            return invoiceDate.with(TemporalAdjusters.lastDayOfMonth()).plusDays(terms.n());
        }
        return terms.unit() == 'm' ? invoiceDate.plusMonths(terms.n()) : invoiceDate.plusDays(terms.n());
    }

    static LocalDate nextBusinessDay(LocalDate d) {
        int wd = d.getDayOfWeek().getValue() - 1;
        return wd >= 5 ? d.plusDays(7 - wd) : d;
    }
}
