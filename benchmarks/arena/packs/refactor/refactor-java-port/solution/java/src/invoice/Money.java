package invoice;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.regex.Pattern;

/** Money amounts: BigDecimal, half-even rounding. */
final class Money {
    private Money() {}

    private static final Pattern AMOUNT = Pattern.compile("-?(\\d+(\\.\\d*)?|\\.\\d+)");

    static String symbol(String currency) {
        switch (currency) {
            case "USD": return "$";
            case "EUR": return "€";
            case "GBP": return "£";
            case "JPY": return "¥";
            default: return null;
        }
    }

    static int places(String currency) {
        return currency.equals("JPY") ? 0 : 2;
    }

    static BigDecimal parseAmount(String text) throws InputError {
        String t = text.strip().replace(",", "");
        if (!AMOUNT.matcher(t).matches()) throw new InputError("bad amount " + Py.repr(text));
        return new BigDecimal(t);
    }

    static BigDecimal quantize(BigDecimal d, String currency) {
        return d.setScale(places(currency), RoundingMode.HALF_EVEN);
    }

    static String plain(BigDecimal d) {
        return d.signum() == 0 ? "0" : d.stripTrailingZeros().toPlainString();
    }

    private static String group(String digits) {
        StringBuilder sb = new StringBuilder();
        int first = digits.length() % 3;
        if (first > 0) sb.append(digits, 0, first);
        for (int i = first; i < digits.length(); i += 3) {
            if (sb.length() > 0) sb.append(',');
            sb.append(digits, i, i + 3);
        }
        return sb.toString();
    }

    static String format(BigDecimal d, String currency) {
        BigDecimal q = quantize(d, currency);
        String sign = q.signum() < 0 ? "-" : "";
        String text = q.abs().toPlainString();
        int dot = text.indexOf('.');
        String whole = dot < 0 ? text : text.substring(0, dot);
        String frac = dot < 0 ? "" : text.substring(dot + 1);
        String sym = symbol(currency);
        String prefix = sym != null ? sym : currency + " ";
        return sign + prefix + group(whole) + (frac.isEmpty() ? "" : "." + frac);
    }

    static long toMinor(BigDecimal d, String currency) {
        return quantize(d, currency).movePointRight(places(currency)).longValueExact();
    }

    static BigDecimal fromMinor(long n, String currency) {
        return BigDecimal.valueOf(n, places(currency));
    }
}
