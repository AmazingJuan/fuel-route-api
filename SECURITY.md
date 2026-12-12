# Security policy

## Reporting a vulnerability

Please **do not open a public issue**. Report it privately through
[GitHub security advisories](https://github.com/AmazingJuan/spotter-fuel-route/security/advisories/new)
with steps to reproduce and the affected commit. You will get an acknowledgement within a few
days.

## What is in place

- Secrets only from the environment; production refuses to start without `DJANGO_SECRET_KEY`.
- Production settings: HTTPS redirect, HSTS, secure cookies, `X-Frame-Options: DENY`,
  `nosniff`; checked with `manage.py check --deploy` in CI.
- All input validated by serializers; problem+json errors without stack traces.
- Anonymous rate limiting on every API endpoint.
- The map page escapes user input (`json_script`, `textContent`) and loads Leaflet with
  Subresource Integrity.
- The container runs as a non-root user.
- CI runs `bandit` and `pip-audit` (locked runtime dependencies), and Dependabot keeps
  dependencies, actions and the base image up to date.
