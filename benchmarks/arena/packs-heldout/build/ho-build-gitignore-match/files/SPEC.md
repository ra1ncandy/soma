# ignorecheck.py - specification

`ignorecheck.py` decides which paths a `.gitignore`-style rules file ignores. It never touches the
file system: every path is judged from its text alone.

## Command line

    python3 ignorecheck.py [-v] RULES_FILE

Paths are read from standard input, one per line, and the verdicts are written to standard output
in the same order.

* Exactly one positional argument (RULES_FILE) and at most one option (`-v`, which must come first)
  are accepted. Anything else prints `usage: ignorecheck.py [-v] RULES_FILE < paths` to standard
  error and exits with status 2 (nothing is read from standard input).
* If RULES_FILE cannot be read, print `ignorecheck: cannot read RULES_FILE` (with the argument
  exactly as given) to standard error and exit with status 1.
* All input and output is UTF-8 whatever the locale; a character means one Unicode code point.
  Standard input is split at `\n`; the last line need not end in a newline. Empty lines are skipped.
  Nothing else is stripped from a path (a `\r` stays part of it).
* Exit status is 0, or 3 if at least one input path was invalid (see below), after all paths have
  been answered.

## Paths

A path is relative and uses `/` as separator, e.g. `src/app/main.c`. A path that ends in `/` names a
directory (`build/`); any other path names a file. A path is *invalid* if it starts with `/`, or if
any of its components is empty (`a//b`) or is exactly `.` or `..`. (The single trailing `/` of a
directory is not an empty component.)

## Output

One line per non-empty input line, fields separated by a TAB:

    STATUS TAB PATH                      (without -v)
    STATUS TAB PATH TAB WHY              (with -v)

STATUS is `ignored`, `included` or `invalid`. PATH is the input line unchanged. WHY is
`LINENO:TEXT` where LINENO is the 1-based line number in RULES_FILE of the rule that decided the
verdict and TEXT is that line of the rules file (with a trailing `\r` removed, otherwise exactly as
read - not the processed pattern); WHY is `-` when no rule decided (an `included` path that no rule
matched, and every `invalid` path).

## Rules file

The file is split at `\n`. Line numbers start at 1. A single trailing `\r` is removed from each line
first. Each line is processed as follows; a line that is skipped is not a rule, but still counts for
line numbers.

1. An empty line, or a line whose first character is `#`, is skipped.
2. Trailing spaces (U+0020 only, not tabs) are removed, unless the space is escaped by a backslash.
   `\` escapes the character after it, so in `a\\ ` the backslash is escaped and the final space is
   removed, while in `a\ ` the space is kept. If nothing is left, the line is skipped.
3. If the pattern starts with `!`, the rule is a *negation* and that `!` is removed. (To match a
   name that begins with `!` or `#`, escape it: `\!x`, `\#x`.) If nothing is left, the line is
   skipped.
4. If the pattern ends in `/` (a `/` that is not itself escaped), that single `/` is removed and the
   rule applies to directories only. If nothing is left, the line is skipped.
5. If the pattern still contains a `/` anywhere, it is *anchored*: it is matched against the whole
   path, relative to the top. A leading `/` is removed (it only serves to anchor; if nothing is
   left, the line is skipped). A pattern with no
   `/` is matched against the last component of the path only, so it applies at any depth.

A pattern that cannot be completed - it ends in a single unescaped `\`, or it contains a `[` that
is never closed by `]` - is a rule that never matches anything.

### Pattern syntax

Matching is case-sensitive.

* `?` matches any one character except `/`.
* `*` matches any run of characters (possibly none) except `/`.
* `[...]` matches one character except `/` from a set. If the first character after `[` is `!` or
  `^` the set is negated (it then matches any character except `/` and those listed). A `]` that
  comes first in the set (after the optional `!`/`^`) is an ordinary member; otherwise `]` ends the
  set. Members are single characters or ranges `a-z` (inclusive, by code point; a range whose
  start is after its end matches nothing; a `-` that is first or last in the set is an ordinary
  member). `\` inside a set escapes the next character. `[:alpha:]` style classes are not
  supported: `[:` is just a set that contains `:`.
* `\` followed by any character matches that character literally.
* Two or more `*` in a row form a *double star* when they are a complete component of the
  pattern, i.e. preceded by the start of the pattern or by a `/` and followed by a `/` or by the end
  of the pattern. A double star followed by `/` (`**/`) matches zero or more whole directory
  components (so `a/**/b` matches `a/b` and `a/x/y/b`, and `**/b` matches `b` and `x/b`). A double
  star at the end of the pattern (`a/**`) matches everything below `a`, one or more characters, but
  not `a` itself; a pattern that is only `**` matches every path. Any other run of `*` behaves like
  a single `*`.
* Every other character matches itself.

## Deciding a path

Let the path have components c1/c2/.../cn (a trailing `/` marks cn as a directory; every earlier
component is a directory).

1. For i = 1 to n-1, in this order, judge the directory c1/.../ci (as a directory) with the rules
   below. The first one that comes out *ignored* decides the whole path: the verdict is `ignored`
   and the deciding rule is the one that ignored that directory. (A file inside an ignored
   directory can never be brought back by a negation.)
2. Otherwise judge the path itself.

To judge a path P (directory or not): look at the rules from the last line of the file to the first
and take the first rule that matches P; a directory-only rule matches only directories. If that rule
is a negation, P is `included`, otherwise `ignored`; the rule is the deciding rule. If no rule
matches P, P is `included` with no deciding rule. (If step 1 found no ignored directory but some
directory was un-ignored by a negation, that does not matter for the verdict of the path itself:
only the path's own judgement counts.)

An unanchored pattern is matched against the last component of the path being judged (for the
directory c1/.../ci that is ci); an anchored pattern against its whole text without the trailing `/`.
