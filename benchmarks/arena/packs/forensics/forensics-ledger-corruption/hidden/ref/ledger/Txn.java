package ledger;

/** One transfer: a signed amount in cents against an account. */
public record Txn(String account, long delta) {}
