# INC-2291: checkout 502s in production

Since the early afternoon of 2024-05-02 (UTC) roughly one in twelve POST /checkout calls fails with a
502 from the gateway. Customers retry and usually succeed. Nothing was deployed to the gateway.

On-call notes so far:
- "The gateway timeout (2000 ms) looks too tight: orders can spend 1500 ms per payments attempt and
  retries once." (nobody has proven that is the cause)
- "Payments logs a steady trickle of card_declined, could that be it?"
- "There was a rolling restart of orders around 13:40."

Logs are in logs/, one file per service, timestamps are UTC.
