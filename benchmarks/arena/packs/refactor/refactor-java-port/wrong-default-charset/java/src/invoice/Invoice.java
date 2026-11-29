package invoice;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

/** One parsed invoice. */
final class Invoice {
    static final class Line {
        String desc;
        BigDecimal qty;
        BigDecimal unit;
        BigDecimal discount;
        BigDecimal taxRate; // null until the invoice default is applied
    }

    int number;
    String id;
    String customer;
    String currency;
    LocalDate date;
    String termsText = "net 30";
    Dates.Terms terms = new Dates.Terms("net", 30, 'd');
    BigDecimal taxRate = BigDecimal.ZERO;
    List<Line> lines = new ArrayList<>();
    long[] split;
}
