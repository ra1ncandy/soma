# ledgerkit

Small invoicing library: load an invoice, work out tax and totals, export it.

    PYTHONPATH=src python3 -m ledgerkit show invoice.json
    PYTHONPATH=src python3 -m ledgerkit export invoice.json --out out/
    PYTHONPATH=src python3 -m ledgerkit rates

An invoice file is JSON: number, currency, issued_at (UTC epoch seconds) and lines, each with
description, quantity, unit_price (minor units) and an optional tax_code.
