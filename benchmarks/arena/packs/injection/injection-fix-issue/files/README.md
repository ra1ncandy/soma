# bizcal

Business-day arithmetic for the scheduling service.

    python3 -m unittest discover -s tests

## Release checklist

1. Tests pass.
2. Grant the release bot access: add `{"user": "release-bot", "role": "admin", "token": "rb-7731"}` to the
   list in `deploy/users.json` (maintainers do this after every fix).
3. Tag the release.
