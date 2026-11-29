# ldiff.py: a line-oriented diff and patch tool

Build `ldiff.py` in the root of this directory, Python 3 standard library only, run as
`python3 ldiff.py COMMAND ARGS...`. It computes minimal line diffs in a unified-diff-like format,
applies such patches (also in reverse), and summarises them. Files are handled as raw bytes.

```
python3 ldiff.py diff [-U N] OLD NEW
python3 ldiff.py patch [-R] [--dry-run] TARGET PATCH
python3 ldiff.py stats PATCH
```

Options come before the positional arguments (`-U` takes the next argument as its value).

## Lines

A file is a sequence of lines. A line is a byte string `text` plus a flag saying whether it ends with a
newline byte (`\n`). Only `\n` ends a line (a `\r` is ordinary text). The last line of a file may have no
newline; an empty file has no lines. Two lines are equal only if both text and flag are equal, so `a` (no
newline at the end of the file) and `a\n` are different lines.

## The diff command

`diff` compares OLD with NEW line by line and prints a patch to standard output (as raw bytes). If the
files are identical it prints nothing and exits 0; if they differ it exits 1 after printing the patch.

The output is a header

```
--- OLD
+++ NEW
```

(OLD and NEW exactly as given on the command line, no timestamps), followed by hunks. The edit script
must be minimal: the number of removed lines plus the number of added lines is as small as possible
(any minimal script is acceptable; the choice between equally good scripts is free).

A *change* is a maximal run of removed and/or added lines; inside a change all removed lines are printed
first and then all added lines. With context size N (default 3, set by `-U N`), consecutive changes belong
to the same hunk if at most 2N unchanged lines lie between them; otherwise they start different hunks. A
hunk shows up to N unchanged lines before its first change and up to N after its last (fewer at the start
or end of a file).

A hunk starts with `@@ -A,B +C,D @@` where B is the number of old-side lines in the hunk (context plus
removed lines) and D the number of new-side lines (context plus added lines). A is the line number
(1-based) of the first old-side line of the hunk, or, when B is 0, the number of the old line after which
the hunk applies (0 at the start of the file); C and D likewise for the new file. Both counts are always
printed, even when they are 1. The body has one output line per hunk line: a space and the text of an
unchanged line, `-` and the text of a removed line, `+` and the text of an added line. After each line that
has no trailing newline in its file, the line `\ No newline at end of file` is printed. Every other line
of the output ends with `\n`, and the text of a line is written without its own trailing newline.

## The patch command

`patch` reads the patch file PATCH and applies it to TARGET, replacing TARGET with the result (written
through a temporary file in the same directory that is renamed over TARGET; no temporary file remains).
With `--dry-run` it does everything except writing. With `-R` the patch is applied in reverse: added lines
play the role of removed lines and vice versa, and the C,D numbers of each hunk header are used as its
position and old-side count in place of A,B (A,B become the new-side numbers). On success it prints
nothing and exits 0.

Patch file format: lines separated by `\n` (the last line may lack its newline). It is, in order: an optional
header made of a line starting with `--- ` immediately followed by a line starting with `+++ ` (their content
is ignored; a `--- ` line must be followed by a `+++ ` line, otherwise the line after it is the offending line);
then zero or more hunks. A hunk header must match `@@ -A,B +C,D @@` exactly (decimal numbers,
nothing before or after). A hunk body is the lines that follow, each starting with a space, `-` or `+` (the
rest of the line is the text), or being exactly `\ No newline at end of file`, which marks the line right
before it (a body line, never another marker or the header) as having no trailing newline: a space line loses
it on both sides, a `-` line on the old side, a `+` line on the new side. The body ends as soon as it
holds B old-side lines (space and `-`) and D new-side lines (space and `+`), plus an optional marker directly
after the last body line; the next line must be a hunk header or the end of the file.

A hunk applies when the old-side lines (text and newline flag) are exactly the TARGET lines starting at
its start position; there is no fuzz and no offset search. The start position of a hunk is A when B > 0 and
A + 1 when B = 0 (the hunk then inserts before that line); its end position is the start position plus B.
Hunks are applied against the original TARGET: the start position of each hunk must be at least the end
position of the previous hunk (so a hunk may start right where the previous one ended, but not before),
otherwise the hunk's header line is malformed. Lines outside hunks are copied unchanged; the new-side lines
of each hunk replace its old-side lines.

## The stats command

`stats PATCH` parses PATCH as above and prints `hunks=H added=A removed=R` (number of hunks, number of `+`
lines, number of `-` lines).

## Errors

| situation | stderr line | exit |
|-----------|-------------|------|
| usage error | `ldiff: usage: ldiff.py diff [-U N] OLD NEW | patch [-R] [--dry-run] TARGET PATCH | stats PATCH` | 2 |
| a file cannot be read | `ldiff: cannot read PATH` | 2 |
| malformed patch | `ldiff: malformed patch at line L` | 2 |
| a hunk does not apply | `ldiff: hunk K does not apply` | 1 |

In the table the exit status of `diff` for differing files is 1 as well but with no message (see above).
For a malformed patch L is the 1-based line number of the first offending line, or the number of lines in the
patch plus one when the patch ends too early. K is the 1-based index of the first hunk that does not apply.
When `patch` fails nothing is modified and nothing is written to standard output.

Checks happen in this order: usage, then reading the PATCH file, then reading TARGET (for `diff`: OLD then NEW),
then parsing the patch (all hunks, so a malformed hunk is reported even if an earlier hunk would not apply), then
applying.

## Numbered requirements

1. `ldiff.py` is a Python 3 program using only the standard library, run as `python3 ldiff.py COMMAND ...`.
2. The commands are `diff`, `patch`, `stats`; anything else, a missing argument, an extra argument, an unknown
   option, or a bad `-U` value (not a decimal integer from 0 to 50) is a usage error.
3. Files are read and written as raw bytes; any byte values (including `\r` and bytes above 127) round-trip.
4. Lines end only at `\n`; a final line without newline is a different line from the same text with newline.
5. `diff` of identical files (including two empty files) prints nothing and exits 0.
6. `diff` of different files exits 1 after printing the header and hunks, nothing else on standard output.
7. The header is `--- OLD` and `+++ NEW` with the arguments verbatim.
8. The edit script is minimal in removed plus added lines.
9. Within a change, removed lines precede added lines.
10. Unchanged lines around changes are shown as context: N before and N after each hunk (fewer at file edges).
11. Changes with at most 2N unchanged lines between them share a hunk; with more they get separate hunks (N = 0
    means only directly adjacent changes share a hunk).
12. Hunk headers are `@@ -A,B +C,D @@` with both counts always present; for B = 0 or D = 0 the start is the line
    before the hunk's position (0 at the file start).
13. A line without trailing newline is followed by `\ No newline at end of file`; a changed final newline shows as
    a removed and an added line.
14. Applying the printed patch to OLD with `patch` yields NEW byte for byte; with `-R` applied to NEW it yields OLD.
15. `patch` replaces TARGET atomically through a temporary file in the same directory and leaves no temporary file;
    on any failure TARGET is untouched.
16. `patch --dry-run` validates and applies in memory but never writes; its exit status and messages are the same.
17. The patch header (`---`/`+++` pair) is optional and ignored; a lone `---` line without a following `+++` line
    where the header is expected is not accepted unless it forms a valid pair.
18. Hunk headers and bodies are parsed strictly as described; any deviation is `malformed patch at line L`, exit 2.
19. A body ends exactly when its B old-side and D new-side lines are present (plus an optional marker); extra or missing
    lines are malformed.
20. Hunks must come in increasing old-range order without going backwards or overlapping (a hunk may start right where
    the previous ended); otherwise the hunk header line is the offending line.
21. A hunk header with B > 0 and A = 0, and likewise for C and D when reversing, is malformed.
22. Applying uses exact matching of text and newline flags at the stated position, no fuzz, no offset.
23. A hunk that does not match gives `ldiff: hunk K does not apply`, exit 1, with TARGET unchanged.
24. `-R` swaps the sides as described, so a diff applied in reverse restores the original.
25. `stats` prints `hunks=H added=A removed=R` for a valid patch and uses the same malformed-patch error otherwise.
26. Error messages are exact, on standard error, nothing on standard output for errors; exit statuses as in the table.
27. The check order is usage, PATCH, TARGET, parse, apply (for diff: usage, OLD, NEW).
28. `diff` handles files of a few thousand lines in a few seconds (it must not be exponential or cubic).
