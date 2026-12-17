# Security policy

## Supported versions

Security fixes go into the latest release. Upgrade with
`docker pull ghcr.io/lobojoel2003/checkoutclock:latest` or the newest wheels.

## Reporting a vulnerability

Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/lobojoel2003/Checkoutclock/security/advisories/new)
rather than a public issue. Include the version and build shown in the sidebar
(or returned by `/healthz`) and steps to reproduce.

## Deployment checklist

- Set `CHECKOUTCLOCK_SECRET_KEY` to a long random value; `checkoutclock check --deploy`
  fails while the trial key is in use.
- Serve over HTTPS and set `CHECKOUTCLOCK_HTTPS=1` (and `CHECKOUTCLOCK_BEHIND_PROXY=1`
  behind a TLS-terminating proxy).
- Limit `CHECKOUTCLOCK_ALLOWED_HOSTS` to your host name.
- Remove the demo user and `CHECKOUTCLOCK_SEED_DEMO` before loading real reports.

Checkoutclock stores title and license data only; it never needs patron records.
