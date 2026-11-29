# kv: a crash-safe key-value store in one append-only file

Build the command-line tool `kv` in Go, standard library only, in the root of this directory
(`package main`, any number of .go files; `go.mod` is provided). The grader builds it with
`go build -o kv .` (offline, no module downloads) and runs `./kv ...` from a scratch directory.
Nothing may depend on the current time or on anything outside the DB file and its `.tmp` sibling.

## Invocation

```
kv DB set KEY VALUE        kv DB get KEY         kv DB del KEY
kv DB list [PREFIX]        kv DB batch           kv DB stats
kv DB compact              kv DB verify
```

DB is the path of the store file. KEY and VALUE are command-line arguments, taken as raw bytes.
A key is valid if it is 1 to 255 bytes long and contains no newline byte (0x0A). A value is any byte
string of at most 1048576 bytes (it may be empty). For `set`, a VALUE of exactly `-` means "read the
value from standard input, all of it, as is"; a value that is literally `-` therefore cannot be set.

## File format

All integers are unsigned, big-endian. The file is:

```
"KVL1\n"            5 magic bytes
record*             zero or more records
```

A record is `LEN(4) CRC(4) PAYLOAD(LEN)` where CRC is the CRC-32 (IEEE polynomial, the one of
`hash/crc32.ChecksumIEEE`) of PAYLOAD. A payload is one of:

```
'S' KLEN(4) KEY VLEN(4) VALUE          set
'D' KLEN(4) KEY                        delete
'B' N(4) OP*N                          batch: N operations, each an S or D payload as above
```

The last write wins: replaying the records in file order gives the store (S sets, D removes; a D of
a key that is absent is ignored; a batch applies its operations in order).

## Recovery

A record is *bad* if fewer than 8 bytes remain for its header, if LEN exceeds the bytes that remain,
if the CRC does not match, or if the payload is malformed (LEN is 0, the first byte is not S, D or B,
a length field runs past the payload, or bytes are left over after the last field or operation).
The store is the replay of the records before the first bad record; the first bad record and
everything after it is ignored and is called the *tail*. `valid` is the offset where the tail starts
(5 for a file with only the magic). A file that is empty or does not exist is an empty store with
valid = 0. A file of 1 to 4 bytes that is a prefix of the magic is also an empty store with valid = 0.
Any other file that does not start with the magic is not a kv file.

Read-only commands never modify the file. Every command that appends or compacts first discards the
tail: a write command first truncates the file to `valid` (or, when valid is 0, starts it over with
just the magic), then appends its record at the end and calls fsync before it exits.

## Commands

- `set KEY VALUE`: appends one S record. Prints nothing.
- `get KEY`: prints the value followed by one newline byte.
- `del KEY`: appends one D record if the key exists; if it does not, nothing is written at all.
- `list [PREFIX]`: prints, one per line, the keys that start with PREFIX (all keys if PREFIX is absent
  or empty), in ascending bytewise order.
- `batch`: reads standard input, one operation per line, and appends ONE B record containing all of
  them, in order. A line is `set KEY` (empty value), `set KEY VALUE` (VALUE is everything after the
  single space that follows KEY, spaces and all, possibly empty) or `del KEY`. The last line may lack its
  newline; a carriage return is an ordinary byte. Every line becomes exactly one operation, including a
  `del` of an absent key. If standard input contains no lines, nothing is written and the file is not
  created. If any line is invalid, nothing is written.
- `stats`: prints one line `keys=K records=R valid=V size=S` where K is the number of live keys, R the
  number of valid records (a batch counts as one) and S the size of the file in bytes (0 if it does not
  exist).
- `compact`: replaces the file with a fresh log holding exactly one S record per live key, in ascending
  bytewise key order, no D records, no batches, after the magic. It writes the new log to `DB.tmp`
  (the DB path with `.tmp` appended; an existing `DB.tmp` is overwritten), calls fsync on it, renames it
  over DB, and prints nothing. Compacting a missing or empty store creates DB containing only the magic.
  `DB.tmp` does not exist after a successful compaction.
- `verify`: if the file is a store without a tail (or missing or empty), prints `ok`. Otherwise prints
  `corrupt at offset X` on standard output, X being `valid` (use 0 for the 1 to 4 byte magic prefix),
  and exits with status 1.

Stale `DB.tmp` files (left by an interrupted compaction) are ignored by every command except
`compact`, which overwrites it.

## Errors

Messages go to standard error, one line, nothing on standard output; exit statuses as listed.

| situation | stderr | exit |
|-----------|--------|------|
| key not found (`get`, `del`) | `kv: key not found: KEY` | 1 |
| invalid key (any command that takes one, including `get` and `del`) | `kv: invalid key` | 2 |
| value too large (`set`, including from standard input) | `kv: value too large` | 2 |
| bad batch line number N (1-based, the first bad one) | `kv: batch line N: invalid operation` | 2 |
| DB is not a kv file | `kv: not a kv file` | 2 |
| wrong usage | `kv: usage: kv DB set KEY VALUE|get KEY|del KEY|list [PREFIX]|batch|stats|compact|verify` | 2 |

A batch line is invalid if its verb is not exactly `set` or `del`, if it has no key (an empty key, as in
`set  x`, or nothing after the verb), if a `del` line has anything after the key (`del a b`), or if its key or
value is invalid by the rules above. A key in a batch line therefore never contains a space. Checks happen in this order: usage, then key and value validity, then
the DB file ("not a kv file"), then key existence. For `batch` the order is usage, batch lines, DB file.

## Numbered requirements

1. The tool is Go, standard library only, builds with `go build -o kv .`, and is invoked as `./kv DB COMMAND ...`.
2. The first argument is DB, the second the command; anything else (unknown command, wrong number of
   arguments for the command, no command) is a usage error. `list` takes 0 or 1 arguments, `batch`,
   `stats`, `compact` and `verify` take none, `set` takes 2, `get` and `del` take 1.
3. A key is 1-255 bytes with no 0x0A; otherwise `invalid key`. This also applies to `get`, `del` and batch lines.
4. A value over 1048576 bytes is `value too large`; exactly 1048576 bytes is fine; the empty value is fine.
5. `set KEY -` reads the value from standard input; the size limit applies to what was read.
6. A new file starts with the magic `KVL1\n` followed by the first record; the file is created on the first
   write command only (never by a read-only command or an empty batch).
7. Each `set` appends exactly one record `LEN CRC PAYLOAD` with the S payload, byte for byte as specified.
8. Each effective `del` appends exactly one D record; `del` of an absent key appends nothing.
9. `get` prints the value bytes and one newline, exit 0; for a missing key `key not found`, exit 1.
10. `list` prints keys in ascending bytewise order, filtered by the prefix, one per line; nothing if there
    are none. A prefix that is the empty string lists every key.
11. A `batch` appends a single B record with one operation per input line, in order, and applies atomically:
    an invalid line anywhere means the file is left exactly as it was.
12. In a batch, `set K` has an empty value, `set K V W` has the value `V W`, and `del K` of an absent key
    still contributes a D operation.
13. A batch with zero lines writes nothing and does not create the file; exit 0.
14. Replaying uses last-write-wins; deleting an absent key during replay is ignored.
15. A bad record (truncated header, LEN beyond the file, CRC mismatch, malformed payload) and everything
    after it is ignored when reading, and the store is the prefix before it.
16. Read-only commands (`get`, `list`, `stats`, `verify`, and `del` of an absent key) never change the file.
17. Write commands first truncate the file to `valid` (or restart it with just the magic if valid is 0), then
    append; a corrupt tail therefore never survives a write.
18. A write command calls fsync on the file before exiting; `compact` fsyncs the temporary file before the
    rename.
19. `stats` prints `keys=K records=R valid=V size=S` exactly as defined.
20. `compact` writes the sorted live keys as S records to `DB.tmp`, renames it over DB, leaves no `DB.tmp`
    behind, and discards any tail; the result is byte-for-byte determined by the live keys and values.
21. A pre-existing `DB.tmp` does not affect any command except `compact`, which overwrites it.
22. `verify` prints `ok` for a clean store (including a missing or empty file) and `corrupt at offset X` with
    exit status 1 otherwise.
23. A file that is empty or a 1-4 byte prefix of the magic is an empty store; a file starting with anything
    else is `not a kv file` for every command (including read-only ones), exit 2.
24. Errors are written to standard error exactly as in the table, with the exit statuses shown, and
    nothing is written to standard output for them.
25. Checks run in the order: usage, key/value validity, DB file, key existence (for `batch`: usage, lines, DB file).
26. Empty values, binary values (all 256 byte values), and keys that share prefixes are all handled.
