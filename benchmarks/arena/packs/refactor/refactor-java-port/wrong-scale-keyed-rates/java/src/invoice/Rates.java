package invoice;

import java.math.BigDecimal;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Percentages. */
final class Rates {
    private Rates() {}

    private static final Pattern PERCENT = Pattern.compile("(\\d+(\\.\\d+)?)%");
    private static final BigDecimal HUNDRED = BigDecimal.valueOf(100);

    static BigDecimal parsePercent(String text) throws InputError {
        Matcher m = PERCENT.matcher(text.strip());
        if (!m.matches()) throw new InputError("bad percent " + Py.repr(text));
        return new BigDecimal(m.group(1)).divide(HUNDRED);
    }

    static String format(BigDecimal rate) {
        return Money.plain(rate.multiply(HUNDRED)) + "%";
    }
}
