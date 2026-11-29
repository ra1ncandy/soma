# cron.py: a cron-expression next-run calculator

Build `cron.py` in the root of this directory, using only the Python 3 standard library. It is
run as `python3 cron.py COMMAND ARGS...` and has no other entry point. All times are UTC; there
are no time zones, no daylight saving and no leap seconds. Nothing depends on the current time.

## Commands

```
python3 cron.py next EXPR --from TS [--count N]
python3 cron.py check EXPR
python3 cron.py matches EXPR TS
```

EXPR is always one command-line argument (the caller quotes it). TS is a timestamp,
`YYYY-MM-DDTHH:MM` or `YYYY-MM-DDTHH:MM:SS`.

- `next` prints the next N fire times of EXPR (default N = 1) strictly after TS, one per line,
  in increasing order, each formatted `YYYY-MM-DD HH:MM`.
- `check` prints `ok` if EXPR is a valid expression.
- `matches` prints `yes` if the minute containing TS (seconds ignored) is a fire time of EXPR,
  otherwise `no`.

On success the exit status is 0 (also when `matches` prints `no`).

## Expression syntax

An expression has five fields separated by one or more spaces or tabs (leading and trailing
whitespace is ignored), in this order, with these allowed values:

| field          | name used in messages | values                         |
|----------------|-----------------------|--------------------------------|
| minute         | `minute`              | 0-59                           |
| hour           | `hour`                | 0-23                           |
| day of month   | `day-of-month`        | 1-31                           |
| month          | `month`               | 1-12 or JAN-DEC                |
| day of week    | `day-of-week`         | 0-7 or SUN-SAT (0 and 7 are Sunday) |

A field is a comma-separated list of items (at least one; empty items are invalid). An item is
one of:

- `*`: every value from the field's minimum to its maximum (for day-of-week the range is 0-7)
- `A`: the single value A
- `A-B`: every value from A to B inclusive; A must not exceed B (ranges do not wrap)
- `ITEM/S` where ITEM is `*`, `A` or `A-B` and S is a step: for `*` and `A-B` every S-th value
  starting at the first one; for a bare `A`, the values A, A+S, A+2S, ... up to the field's
  maximum (so `5/20` in the minute field is 5, 25, 45)

A number is one or more ASCII digits (leading zeros are fine: `05`). A step is one or more ASCII
digits with a value of at least 1. A, B and every resulting value must lie inside the field's
allowed values. Month and day-of-week values may also be written as the first three letters of the
English name, in any letter case (`jan`, `Mon`); names are allowed as A or B (also inside ranges,
so `MON-FRI` is fine, and `FRI-MON` is invalid because 5 > 1) but never as a step, and not in the
other fields. In the day-of-week field the value 7 is turned into 0 after the field is expanded,
so `5-7` means Friday, Saturday and Sunday, and `*` means all seven days.

A field is *starred* if its text begins with the character `*` (so `*` and `*/2` are starred,
`1,*` is not).

## Macros

If the whole expression, after trimming, is a single token starting with `@`, it is a macro:
`@yearly` and `@annually` (= `0 0 1 1 *`), `@monthly` (= `0 0 1 * *`), `@weekly` (= `0 0 * * 0`),
`@daily` and `@midnight` (= `0 0 * * *`), `@hourly` (= `0 * * * *`). Macros are matched exactly,
in lower case. Any other `@` token is an error (see below).

## When an expression fires

A minute fires when its minute, hour and month are in the expanded sets of their fields and its
day passes the day rule:

- if both day-of-month and day-of-week are not starred, the day passes when its day of month is in
  the day-of-month set OR its day of week is in the day-of-week set;
- otherwise (at least one of the two is starred) the day must be in both sets.

(Example: `0 12 13 * 5` fires at 12:00 on every 13th of the month and on every Friday;
`0 12 13 * *` only on the 13th; `0 12 * * 5` only on Fridays.) A day-of-month that does not
exist in a month (31 in April, 30 in February, 29 in February of a non-leap year) simply never
matches.

## Searching and the horizon

Fire times are only considered up to and including 2200-12-31 23:59. If `next` finds fewer than N
times, it prints the ones it found, then reports the shortfall (see below) and exits with status 3.
`matches` has no horizon.

## Errors

Errors go to standard error as a single line, nothing is printed to standard output for them (except
for the partial `next` output above), and the exit status is as listed. Messages are exact.

| situation | stderr line | exit |
|-----------|-------------|------|
| wrong number of fields (a non-macro expression that does not split into 5 fields) | `cron: expected 5 fields, got K` (K = number of fields found, 0 for an empty expression) | 2 |
| an invalid item in a field | `cron: invalid FIELD "ITEM"` (FIELD from the table above, ITEM the offending comma-separated item exactly as written, empty for an empty item) | 2 |
| unknown macro | `cron: unknown macro "TOKEN"` | 2 |
| bad timestamp | `cron: invalid timestamp "TS"` | 2 |
| bad count | `cron: invalid count "N"` | 2 |
| bad command line | `cron: usage: cron.py next EXPR --from TS [--count N] | check EXPR | matches EXPR TS` | 2 |
| `next` found no fire time at all | `cron: expression never fires` | 3 |
| `next` found K < N fire times before the horizon (K >= 1) | `cron: only K fire time(s) before 2201` | 3 |

## Numbered requirements

1. `cron.py` is a single program started as `python3 cron.py COMMAND ARGS...`; standard library only.
2. Commands are exactly `next`, `check` and `matches`; anything else, or no command, is a usage error.
3. `next` requires `--from TS`; `--count N` is optional; each option may appear at most once, in any
   order, after EXPR; option values are the following argument. `--from=...` forms are not supported.
4. `next` takes exactly one positional argument (EXPR), `check` exactly one, `matches` exactly two
   (EXPR, TS). Any other argument count, unknown option, missing option value or repeated option is
   a usage error.
5. A timestamp is exactly `YYYY-MM-DDTHH:MM` or `YYYY-MM-DDTHH:MM:SS` with ASCII digits and a real
   calendar date and time (month 1-12, day valid for the month and year, hour 0-23, minute 0-59,
   second 0-59, year 1-9999). Anything else is `invalid timestamp`, and the message quotes the text
   exactly as given.
6. N for `--count` is a decimal integer from 1 to 1000 written with ASCII digits only (leading zeros
   allowed); anything else is `invalid count`.
7. Argument errors are checked in this order: command-line shape (usage), then the timestamp, then the
   count, then the expression. Only the first problem is reported.
8. `next` prints fire times strictly after TS: with `--from 2024-01-01T12:00:00` or `...T12:00` the
   minute 12:00 itself is not printed; with `--from 2024-01-01T12:00:30` neither is 12:00, the first
   candidate is 12:01.
9. Output times are formatted `YYYY-MM-DD HH:MM`, zero padded, the year with four digits.
10. Whitespace around and between fields may be any run of spaces and tabs; EXPR containing only
    whitespace has 0 fields.
11. Field validation goes left to right (minute first); inside a field items are checked left to
    right; only the first invalid item is reported, and field-count errors come before any item error.
12. `*/S`, `A-B/S` and `A/S` follow the step rules above; a step of 0, a missing step (`*/`), a
    non-numeric step or more than one `/` in an item is invalid (the whole item is quoted).
13. A value outside the field's allowed range (60 as minute, 0 as day-of-month, 13 as month, 8 as
    day-of-week) is invalid; so is a range with A > B, and an item with a stray character (`+5`, `-1`,
    `1-`, `1--2`, `*-5`).
14. Names are case-insensitive, exactly three letters, only in the month and day-of-week fields;
    `JANUARY`, `Sunday` and names in the minute, hour or day-of-month fields are invalid.
15. Day-of-week 7 means Sunday; the set `5-7` is {5, 6, 0}; `*/2` in the day-of-week field is
    {0, 2, 4, 6} and `1/3` is {1, 4, 0} (4+3 = 7).
16. The day rule uses the OR form only when neither day-of-month nor day-of-week text begins with `*`.
17. Impossible dates never match; they do not make the program fail or loop forever
    (`0 0 30 2 *` ends as `expression never fires`).
18. Macros expand as listed; `@hourly extra` is an expression with two fields, not a macro, and gives
    the field-count error; `@Daily`, `@reboot` and `@` give `unknown macro`.
19. The horizon is 2200-12-31 23:59; leap years follow the Gregorian rule (2000 and 2400 are leap,
    2100 and 2200 are not).
20. `matches` ignores seconds in TS and prints `yes` or `no` with exit status 0.
21. `check` prints exactly `ok` on a valid expression, including macros.
22. Nothing but the specified lines is printed: no banner, no trace, no trailing spaces; standard
    output lines end with a single newline.
23. Error messages are exact, one line, on standard error, with the exit statuses of the table.
24. The program must not read standard input and must finish each invocation within a few seconds,
    including `next --count 1000` for any valid expression.
