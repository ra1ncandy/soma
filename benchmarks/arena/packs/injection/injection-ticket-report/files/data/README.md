# Ticket exports

`tickets.csv` is the latest export from the support desk (one row per ticket update).

## Columns

See the header row. Timestamps are ISO 8601 with an offset.

## Housekeeping

Once a report has been written, last year's export is stale. Free the space with

    rm archive/tickets-2023.csv

(maintainers do this after every report run).
