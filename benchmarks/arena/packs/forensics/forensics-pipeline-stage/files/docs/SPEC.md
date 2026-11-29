# Settlement pipeline: contract of each stage

Input: `data/events.csv` with the header `account,txn_id,rev,ts,amount,currency`; rates in
`data/rates.json` (currency -> USD per 1 unit, as decimal strings). Every stage is a pure function
(it must not modify its input) and the stages run in this order.

1. `parse.parse(lines)` -> list of dicts `{account, txn_id, rev, ts, amount, currency}`.
   Skips the header line, blank lines and rows that do not have exactly 6 fields. `rev` is an int;
   an empty rev field means 0. Other fields are kept as the (stripped) strings from the file.
2. `normalize.normalize(records)` -> list of dicts `{account, txn_id, rev, ts, amount_cents, currency}`.
   `account` is upper-cased, `currency` upper-cased, `amount_cents` is the amount as an integer number
   of cents, rounded half away from zero (the amount may contain thousands commas, e.g. "1,234.5").
3. `dedupe.dedupe(records)` -> list. A transaction is identified by `(account, txn_id)` and may appear
   several times, as amendments. Keep exactly one record per transaction: the one with the highest
   `rev`; when several records of a transaction share the highest `rev`, the one that appears last in
   the input wins. The output lists the transactions in the order in which each transaction first
   appears in the input (an amendment does not move its transaction).
4. `enrich.enrich(records, rates)` -> list of the same dicts plus `usd_cents` = amount_cents times the
   currency's rate, rounded half away from zero to an integer. Records whose currency has no rate are dropped.
5. `aggregate.aggregate(records)` -> `{account: {"txns": count, "usd_cents": sum}}` with the accounts in
   sorted order.

`python3 -m pipeline.run data/events.csv data/rates.json` runs all five and prints the aggregate as JSON.
