# soma-demo

A small C project: `src/core` and `src/util` become static libraries, `src/app` is the program.
Headers live in `include/<module>/`, the version header `gen/version.h` is generated from
`VERSION` by `tools/genver.sh`. Only the Makefile (and files under `mk/`) is yours to change.
