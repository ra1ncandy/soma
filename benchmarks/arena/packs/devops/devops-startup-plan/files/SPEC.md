# plan.py: dependency-ordered startup plan

Usage: `python3 plan.py UNITDIR TARGET` prints a plan on stdout. Exit status: 0 plan printed, 2 error
(missing unit or conflict), 3 ordering cycle, 64 usage (wrong argument count or UNITDIR not a directory).
Messages on stderr are free; the grader compares stdout exactly and the exit status.

## Unit files

UNITDIR holds one regular file per unit; the unit name is the file name (`db.service`,
`network.target`, ...). Sub-directories are ignored, except `<unit name>.d/` next to a unit file: the
`*.conf` files in it (ordinary string order of the file names) are read after the unit file, as if
appended to it. A `.d` directory without its unit file is ignored.

Format: INI-like. Blank lines and lines starting with `#` or `;` (after stripping whitespace) are ignored.
`[Name]` lines start a section; a file may contain several sections of the same name. Only `Key=value` lines
inside a `[Unit]` section matter; everything else (other sections such as `[Service]` and `[Install]`,
other keys) is ignored. Whitespace around the key and the value is stripped. Recognised keys, all
case-sensitive: `Requires`, `Wants`, `After`, `Before`, `Conflicts`. The value is a whitespace-separated
list of unit names. A key may appear many times, also across the unit file and its drop-ins: the lists
accumulate in reading order. An assignment with an empty value (`After=`) clears everything the key
had accumulated so far (assignments read later start a new list).

## Plan

1. Target. If TARGET is not a unit: print `ERROR missing unit <TARGET>` and exit 2.
2. Activation set: TARGET, plus, transitively, every unit named by `Requires` or `Wants` of a unit in
   the set. `After`, `Before` and `Conflicts` never add units. A name without a unit file is missing: it is
   not added; for `Wants` this yields a warning line, for `Requires` an error.
3. Output starts with one line per warning, sorted by (unit, missing name):
   `WARN <unit> wants missing unit <name>` (for units in the set, whether or not the plan succeeds later).
4. If any `Requires` of a unit in the set names a missing unit: print, sorted by (unit, name),
   `ERROR <unit> requires missing unit <name>` and exit 2.
5. Conflicts: if `a` lists `b` in `Conflicts` (or the other way round) and both are in the set, print
   `ERROR conflict <a> <b>` with a < b in ordinary string order, one line per pair, sorted; exit 2.
6. Ordering edges, between units of the set only (names outside it are ignored; a unit ordered
   against itself is ignored): `X After=Y` means Y starts before X; `X Before=Y` means X starts before Y.
   `Requires` and `Wants` do NOT order anything by themselves.
7. Cycles: if the ordering edges contain a cycle, print one line `CYCLE <names>` for every strongly
   connected component with two or more units (the names of its units in ordinary string order,
   separated by single spaces), the lines sorted by that text, and exit 3. No plan lines.
8. Otherwise print the plan as batches of units that can start together: batch 1 is every unit of the
   set that has to wait for nobody; batch k+1 is every remaining unit all of whose predecessors are in
   batches 1..k. One line per batch: `<k>: <names>` with names in ordinary string order separated by single
   spaces. Exit 0.

Check order: step 1, then 2-3, then 4, then 5, then 7, then 8; the first failing step ends the run (the WARN
lines of step 3 are printed before the error lines of steps 4, 5 and 7).

`samples/` holds two example unit directories with their expected output and exit status.
