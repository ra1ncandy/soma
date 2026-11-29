# gen.py: nginx-like configuration from an inventory

Usage: `python3 gen.py INVENTORY.json OUTDIR --env ENV`

## Inventory

```
{ "envs": ["dev", "staging", "prod"],
  "defaults": { <config> },
  "groups":   { "<group>": { "extends": "<other group>" (optional), <config> } },
  "services": [ { "name": "...", "group": "<group>" (optional), <config>,
                  "overrides": { "<env>": { <config> } } (optional) } ] }
```

`<config>` keys (all optional): `domains` (list of strings), `tls` (false/absent, true, or an object
with optional `cert`, `key`, `min_version`, `hsts`), `hosts` (list; each entry a string or an object
`{host, weight, backup, envs}`), `port` (integer), `balance`, `keepalive` (integer), `rate_limit`
(integer requests per second), `timeout` (integer seconds), `max_body` (string), `log` (`"off"` or
absent), `log_format` (string), `headers` (object name -> string value), `health` (a path string),
`locations` (list of `{path, proxy, root, cache_seconds}`), `maintenance` (boolean), `envs` (list of
environment names in which the service exists; default: all of the inventory's `envs`).

## Effective configuration of a service in environment ENV

1. Layers, lowest precedence first: `defaults`; the service's group chain, farthest ancestor first
   (following `extends`), ending with the service's own group; the service's own keys (everything
   except `name`, `group`, `overrides`); `overrides[ENV]` if present. `name`, `group`, `overrides` and
   `extends` are not config keys.
2. Layers are merged key by key. Two objects merge recursively. Any other value (string, number,
   boolean, list) replaces what was there; lists are never merged. A `null` value deletes the key,
   at any depth, also inside an object that replaces a non-object.
3. After merging, the placeholders `${env}` (the environment name) and `${name}` (the service name)
   are replaced in every string value (also inside lists and objects, not in keys).
4. Hosts: an entry that is a string `s` means `{host: s}`. An entry with `envs` is dropped unless ENV
   is listed. A `host` containing `{A..B}` (A and B decimal digit strings, A <= B, at most one such
   range) expands to one host per number from A to B inclusive, each number zero-padded to the width of
   A (`web-{08..11}.int` gives web-08, web-09, web-10, web-11). `weight` defaults to 1, `backup` to false.

## Which files are written

One file `OUTDIR/<name>.conf` per service whose effective `envs` contains ENV and that has at least one
host left. Other services produce no file and no error. On success OUTDIR (created if needed)
contains exactly those `.conf` files: other `*.conf` files already in OUTDIR are deleted, files with
other extensions are left alone.

Errors: print a message to stderr, exit 2, and change nothing in OUTDIR. They are: ENV not in `envs`;
a service with a missing or duplicate name; a service whose group or an `extends` ancestor does not
exist (checked for every service, enabled or not); and, for services that would produce a file: no
`port`, `tls` enabled but no domains, a location with `proxy: false` and no `root`.

## File layout

Whitespace and comments are free; the sequence of directives and blocks below is exact (the grader
parses the file and compares the tree in order). Arguments may be written bare or in double quotes.
In a file, in this order:

1. If `rate_limit` is set: `limit_req_zone $binary_remote_addr zone=<name>_rl:10m rate=<N>r/s;`
2. `upstream <name> { ... }` containing, in order: `least_conn;` if `balance` is `least_conn`, or
   `ip_hash;` if it is `ip_hash` (any other value: nothing); then one `server <host>:<port> weight=<W>;`
   per host (`... weight=<W> backup;` for backup hosts), ordered with non-backup hosts first and then
   by host name (ordinary string order); then `keepalive <N>;` if `keepalive` > 0.
3. If TLS is enabled (`tls` is true or an object, even an empty one): a redirect block
   `server { listen 80; server_name <domains>; return 301 https://<first domain>$request_uri; }`.
4. The main `server { ... }` block.

Domains: unless ENV is `prod`, every domain is prefixed with `<ENV>.` (`shop.example.com` becomes
`staging.shop.example.com`), except domains starting with `*.`, which are used unchanged. No domains at
all: `server_name _;`.

Main server block, in this order (items marked "if" appear only when the condition holds):
- `listen 443 ssl;` if TLS is enabled, otherwise `listen 80;`
- `server_name <domains>;`
- if TLS: `ssl_certificate <tls.cert or /etc/certs/<name>.pem>;`, `ssl_certificate_key <tls.key or
  /etc/certs/<name>.key>;`, `ssl_protocols TLSv1.3;` when `tls.min_version` is `"1.3"` and otherwise
  `ssl_protocols TLSv1.2 TLSv1.3;`; then, if `tls.hsts` is true,
  `add_header Strict-Transport-Security "max-age=31536000" always;`
- one `add_header <header name> "<value>";` per entry of `headers`, ordered by header name (ordinary string order)
- `client_max_body_size <max_body>;` if `max_body` is set
- `access_log off;` if `log` is `"off"`, otherwise `access_log /var/log/nginx/<name>.access.log;`
  with ` <log_format>` appended before the semicolon when `log_format` is set
- `limit_req zone=<name>_rl burst=<2 * rate_limit> nodelay;` if `rate_limit` is set and the service is not in maintenance
- if `maintenance` is true: `error_page 503 /maintenance.html;`, then `location = /maintenance.html { root /srv/maintenance; }`, then `location / { return 503; }`, and no other locations.
- otherwise the locations (default: one `{path: "/"}`), plus, if `health` is set, an extra location
  whose path is `"= " + health`. They are sorted by the length of the `path` string as written (the
  `"= "` prefix counts) descending, ties by path ascending. A `path` is split on spaces into the
  arguments of `location`. Inside a location:
  - health location: `return 200 "ok";` then `access_log off;`
  - proxied location (`proxy` absent or true): `proxy_pass http://<name>;`, `proxy_set_header Host $host;`,
    then `proxy_read_timeout <timeout>s;` if `timeout` is set
  - `proxy: false`: `root <root>;`
  - then, for both of the last two kinds, `expires <cache_seconds>s;` if `cache_seconds` > 0
