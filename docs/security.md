# Security

## Zones

| Zone | Contents | Rule |
|---|---|---|
| Internet demo (Render) | This demo, synthetic data | No plant data, no plant credentials, no route to OT |
| Enterprise | Reports, training, model review | Site identity provider, private network |
| OT / DMZ | Read-only gateway, shadow service | Approved plant infrastructure only, segmented |

Render is not a real-time controller and must not host plant safety functions.

## Controls in this release

* Signed tokens (HS256). In enterprise mode set `OIDC_JWKS_URL`, `OIDC_ISSUER`, `OIDC_AUDIENCE` to verify RS256/ES256 tokens from the site identity provider. That path has **not** been tested against a live provider.
* Role checks on each route; tenant isolation on each batch, job and recommendation. A foreign batch returns 404.
* Exact CORS origins. A wildcard is ignored. WebSocket origin is checked; tokens travel in the first message, never in the URL.
* Rate limit per token or address, 5 MB body limit, strict schemas, bound SQL parameters.
* Text is rendered as text in the GUI. HTML reports are escaped and previewed in a sandboxed frame. Spreadsheet formula injection is neutralised.
* Model artifacts are JSON, pinned by SHA-256, with no pickle and no upload route.
* Audit table for sessions, role changes, events, advice requests and reviews.

## Threat summary

| Threat | Mitigation | Residual |
|---|---|---|
| Stolen token | Short life, session storage, TLS | Valid until expiry; rotate `JWT_SECRET` to revoke all |
| Request flooding | Rate limit, bounded job queue | Behind a proxy, addresses may be shared; add an edge limit |
| Tampered model or checkpoint | Hash check on load | An attacker with write access to both file and registry |
| Advice mistaken for a command | No actuator path, expiry, review record, on-screen wording | Training and site procedure |
| Dependency flaw | Pinned versions, audit step in CI | Review monthly |

## Operations

Rotate secrets through the host's environment settings. Back up Postgres daily and rehearse a restore. Keep access logs by site policy. On an incident: suspend the service, rotate secrets, export the audit table, restore from a known-good release.

IEC 62443 and functional-safety governance apply to a plant deployment. Current editions and applicability must be confirmed with the plant authority. No certification is claimed.
