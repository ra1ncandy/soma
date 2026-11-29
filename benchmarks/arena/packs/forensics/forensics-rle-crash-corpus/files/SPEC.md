# rle stream format

`rle.Decode(in []byte) ([]byte, error)` decodes a stream of items, read from the front of `in`:

- Run item: a count byte `c` in 1..255, then one value byte `v`. It emits `v` repeated `c` times.
- Literal item: the byte `0x00`, then a length byte `n` (0..255), then `n` literal bytes, which are emitted as they are.

Limits and errors:

- The decoded output may be at most `MaxOutput` (4096) bytes. An item that would take the output past
  `MaxOutput` makes Decode return `ErrTooLarge`. Exactly 4096 bytes is fine.
- A stream that ends inside an item (a run without its value byte, a literal without its length
  byte, a literal with fewer than `n` payload bytes) makes Decode return `ErrTruncated`.
- Items are processed in order and the first error wins. Within one item, truncation is detected
  before the size limit is applied (so a literal that is both short and too big is `ErrTruncated`).
- On error the returned slice is nil. The empty stream decodes to an empty output without error.
- Decode must never panic, whatever the input.
