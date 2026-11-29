# Configuration rules (normative)

`load({env, configDir, environ, argv})` in src/config.js builds the configuration from five layers.
Later layers win over earlier ones:

1. `defaults.json`
2. `config.<env>.json` (the environment file; `env` defaults to `NODE_ENV`, else `development`)
3. `local.json` (hand-written overrides on a particular machine; it beats the environment file)
4. environment variables
5. command-line flags

A missing file is an empty layer; a file that is not valid JSON makes `load` throw.

Merging: two plain objects are merged key by key, recursively. Anything else (numbers, strings,
booleans, null, arrays, or an object against a non-object) is replaced as a whole by the later
layer. In particular arrays are replaced, never merged element by element.

Environment variables: only names that start with `APP_` count. The rest of the name, lower-cased and
split on a DOUBLE underscore, is the path of the setting: `APP_DB__POOL__MAX` is `db.pool.max` and
`APP_LOG_LEVEL` is `log_level` (single underscores belong to the key). Names with an empty part are
ignored. Variables are applied in sorted order of their names. Values are strings that are converted:
the exact strings `true` and `false` become booleans, strings matching `-?digits` or `-?digits.digits`
become numbers, everything else stays a string.

Command line: `--set path.to.key=value` as two separate arguments (path is dot separated, the argument
is split at its first `=`); the value is converted like an environment value. Several `--set` flags
apply in order. A `--set` argument without an `=`, or with an empty path or path part, is ignored, and
so is anything else on the command line.

Setting a path (environment or command line) below a value that is not a plain object replaces that
value by an object; the environment and command-line settings are first collected into one object per
layer, which is then merged over the layers below it with the rule above.
