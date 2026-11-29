# Order export cleaner: specification

`python3 etl.py <input.csv> <outdir>` reads a raw order export and writes `clean.csv`,
`rejects.csv` and `summary.json` into `<outdir>` (created if missing).

## Input

UTF-8 CSV, possibly with a byte order mark, CRLF or LF record ends, standard quoting (fields may
contain commas, doubled quotes and line breaks). Header:

    order_id,customer_email,order_date,amount,currency,status,items,country,notes

`notes` is free text and is ignored. Data records are numbered 1, 2, 3, ... in file order (a record
is one CSV record, however many physical lines it spans; the header is not a record).

## Validation, per record

Checks are applied in this order and the FIRST failing one gives the reject reason:

1. `bad_email`: customer_email is stripped of surrounding whitespace and lower-cased; it must match
   `^[^@\s]+@[^@\s]+\.[^@\s]+$`.
2. `bad_date`: order_date (stripped) is one of `YYYY-MM-DD`, `D.M.YYYY` (1 or 2 digit day and
   month), or `D Mon YYYY` (English three-letter month, any case). It must be a real calendar date
   (29.02.2023 and 31 Apr 2024 are invalid). Output form is ISO `YYYY-MM-DD`.
3. `bad_country`: country (stripped, upper-cased) must be two ASCII letters.
4. `bad_amount`: amount is parsed with the conventions of the record's COUNTRY, not its currency.
   Countries DE, FR, ES, IT, NL, AT, BE use `.` as thousands separator and `,` as decimal
   separator; every other country uses `,` thousands and `.` decimal. Thousands separators are
   optional, but if present they must group exactly three digits (`1.234,56`, `1234,56` and
   `12.345,5` are fine for DE; `1.23` is not a thousands grouping in DE, it is invalid). Any
   number of decimals is allowed after the decimal separator. A leading or trailing currency symbol
   among `$ € £` and spaces around it are ignored. A negative amount is written `-123.45` or
   `(123.45)`. Anything else is invalid. The value is converted EXACTLY (no binary floats) to
   integer cents, rounding half away from zero (12.345 -> 1235, -12.345 -> -1235, 0.005 -> 1).
5. `bad_currency`: currency (stripped, upper-cased) must be EUR, USD or GBP.
6. `bad_status`: status (stripped, lower-cased) must be one of paid, complete, completed, refunded,
   pending, cancelled; `complete` and `completed` are normalised to `paid`.
7. `bad_items`: items is `SKU:QTY;SKU:QTY;...` (SKU made of letters, digits, `_` or `-`; QTY a whole
   number of at least 1; empty pieces between or after `;` are ignored, at least one piece must
   remain). total_qty is the sum of the quantities.

## Output

- `clean.csv`: header `order_id,customer_email,order_date,amount_cents,currency,status,total_qty,country`;
  order_id is stripped and upper-cased, country and currency upper-cased, email normalised as
  above, status normalised. Rows with the same order_id (after normalisation) that PASSED
  validation are duplicates: only the LAST one in file order survives. A record that fails
  validation never takes part in de-duplication. Rows are sorted by order_date then order_id
  (plain string comparison). LF line endings, UTF-8, no BOM.
- `rejects.csv`: header `record,order_id,reason`; one row per rejected record in file order with
  its record number, its order_id stripped (original case) and its reason code.
- `summary.json`: object with integer keys `read` (data records), `clean` (rows in clean.csv),
  `rejected`, `duplicates_dropped`, and `paid_revenue_cents` (sum of amount_cents over clean rows
  whose status is `paid`).

`data/orders_raw.csv` is a small sample input.
