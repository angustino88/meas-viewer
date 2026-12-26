# Security review

A review of Meadas as it stands at commit `c83f76a`. It covers the backend API,
the frontend, the container/infra setup, and the dependency tree. It records what
was checked, what holds up, and what was worth tightening. The findings describe
that commit; all five have been fixed since, see below.

## What was done about the findings

| # | Fix |
|---|-----|
| 1 | `orjson` is gone. There was no fixed release to pin, so `backend/app/core/json.py` uses the serializer of `pydantic-core`, which was there already. The answers are the same byte for byte. |
| 2 | `backend/app/parsers/mdf_formula.py` calculates the formulas of MDF files with an allowlist of syntax tree nodes. asammdf no longer gives any text of a file to `numexpr`, and a test fails if a new version does. |
| 3 | `/api/docs` and `/api/openapi.json` only exist with `API_DOCS=true`, for development. |
| 4 | HSTS for one year, on port 443 only and not for `localhost`: it is valid for all ports of a host name, so it could lock out other tools on the same host. |
| 5 | `.github/workflows/audit.yml` runs `pip-audit` and `npm audit` when dependencies change, on `main`, and every week. |

Corrections to finding 2, found while fixing it: `sympy` is not installed, so its
`lambdify` could not be reached. But the failure was worse than described: when
`numexpr` refused a formula, such as `ln(X)`, asammdf returned the **raw** values, and
they were shown as physical ones. A formula that is not supported now shows no values
and says so. No exploit of `numexpr` 2.14.2 was found or tried.

Of the minor points, the README and `.env.example` now recommend the object ID for
`ADMINS`. `style-src 'unsafe-inline'` stays, because `react-resizable-panels` adds a
`<style>` element at runtime. So does the relaxed check of company certificates.

Dependabot alerts are a setting of the repository, which only its administrators can
switch on.

The headline: the application's own code is in good shape. Authentication,
authorization, input validation and CSRF are done correctly and consistently,
which is the hard part. The residual risk sits one layer down, in third-party
parsing and serialization libraries, plus a few transport-level hardening gaps.

## What holds up well

- **Deny-by-default routing.** Every `/api/v1` router is mounted behind
  `Depends(same_origin)` and `Depends(current_user)` (`backend/app/main.py`), so
  a newly added endpoint cannot ship public by accident.
- **Microsoft Entra token verification** (`backend/app/services/auth.py`) is
  careful: RS256 only, audience + issuer + `tid` checked, a required-claims
  list, an `iat` maximum age, and a single-use nonce (`LoginNonce` with a unique
  constraint). Session tokens are stored only as SHA-256 hashes.
- **Cookies** are `HttpOnly`, `SameSite=strict`, `Secure`, scoped to `/api`.
- **Authorization** (`backend/app/services/workspaces.py`, `Access`) is rebuilt
  per request, checks the system role *and* the workspace role, and returns an
  identical 404 for "does not exist" and "not shared with you" so nothing leaks.
- **SQL / DuckDB**: every query read is parameterized; trace-filter SQL is
  assembled only from validated internal identifiers, and the frame data-pattern
  is constrained by a `^...$` schema pattern.
- **File handling**: storage paths are server-generated; ZIP entry names are
  never used as filesystem paths (zip-slip safe), with Deflate64 size caps and
  magic-byte signature checks. ODX/CDD parsing runs in a separate process with
  `RLIMIT_AS` and a timeout.
- **The in-house formula and checksum DSLs** (`backend/app/processing/formula.py`,
  `frame_formula.py`) are AST-allowlist interpreters with step and length limits
  and no `eval`.
- **ffmpeg** is invoked with `-protocol_whitelist file,pipe` and `-nostdin`, so
  an uploaded container cannot reference external files.
- **Frontend**: no `dangerouslySetInnerHTML` / `eval`, strict CSP, uploaded
  files downloaded as `application/octet-stream`, feedback images validated by
  magic bytes.

## Endpoint layer

Checked specifically, and confirmed sound:

- **Authentication.** All `/api/v1` endpoints require `current_user`. The only
  app-level routes outside that are the `auth` router (login/config/logout, which
  must be pre-auth, and still enforce `same_origin`) and `/api/health`
  (returns only `{"status":"ok"}`). No v1 router skips the dependency.
- **Authorization / IDOR.** Every endpoint taking a resource ID in its path
  resolves it through an access-checking helper (`ready_measurement`,
  `editable_measurement`, `find_measurement`, `workspaces.find`,
  `find_database`, `find_kept` / `both_files`, `find_picture`, `_find`,
  `_editable`). Nested IDs (`bookmark_id`, `attachment_id`, `signal_id`,
  `video_id`) are re-verified to belong to the parent resource before use. No
  IDOR found.
- **Input validation.** Every request body is a Pydantic model with explicit
  fields, `max_length` on strings, regex patterns on structured values, and
  bounded lists. The `**body.model_dump()` spreads target typed schemas into
  functions with explicit keyword parameters — not mass assignment.
- **CSRF / CORS.** No `CORSMiddleware` (browsers allow same-origin credentialed
  calls only); `same_origin` compares `Origin` netloc against `Host` for all
  state-changing methods; the cookie is `SameSite=strict`. Three independent
  layers.
- **Resource exhaustion.** Heavy reads are bounded by the `Desk`/`Room` memory
  governor and shared-answer dedup; AI by a semaphore and a role gate; storage
  by per-role quotas and disk-room checks. Expensive work is authenticated-only.

## Findings worth acting on

### 1. `orjson 3.13.0` — multiple open CVEs (highest priority)

`pip-audit` against `backend/requirements.lock` reports PYSEC-2026-4403/4404/
4405/4406. The ones that matter here are the **heap buffer overflows in
`orjson.dumps()`** (nested arrays; strings followed by numbers), which can crash
the process, disclose data from an earlier request, or worse. The app serializes
attacker-influenced content through `orjson.dumps`:
`backend/app/api/v1/signals.py` (`OPT_SERIALIZE_NUMPY` over signal data derived
from uploaded recordings), and `displays.py` / `search.py` (user-saved content).
The `loads()` hash-collision and use-after-free issues are lower risk here —
only `dumps` is used.

These are recent advisories and a fixed PyPI release may not exist yet. Action:
pin to the fixed version as soon as it publishes, and track it actively until
then.

### 2. Uploaded MDF/MF4 conversions reach a library expression evaluator

`backend/app/parsers/mdf.py` calls `MDF.select(...)` without `raw=True`, so
asammdf applies a recording's embedded channel conversions. For formula and
algebraic conversion types, asammdf passes the file's embedded conversion string
to `numexpr.evaluate` (an `eval`-based engine behind a regex sanitizer with a
history of bypasses) and, on failure, to `sympy.lambdify`. A field inside an
untrusted uploaded file therefore flows into a general expression evaluator in a
worker — unlike the app's own formula DSL, which is safely sandboxed. This is a
defense-in-depth gap: the one untrusted-input path not held to the standard of
the rest of the codebase.

Options, by effort: read channels with `raw=True` and apply the numeric
conversions the app actually supports itself; or run MF4/MDF parsing in the same
kind of resource-limited subprocess already used for ODX; or, at minimum, pin
asammdf and numexpr tightly and track their advisories.

### 3. OpenAPI schema and Swagger UI served unauthenticated

`backend/app/main.py` sets `docs_url="/api/docs"` and
`openapi_url="/api/openapi.json"` on the `FastAPI()` app, mounting them outside
the router dependencies. Anyone who can reach the server, without logging in,
can pull the full API surface. No secrets or live data are exposed, but it is
free reconnaissance of every route and schema for an internal tool. Close it by
setting `docs_url=None, openapi_url=None` in production, or by gating them behind
`current_user`. Low severity.

### 4. No HSTS header

`infra/nginx/https.conf` redirects HTTP to HTTPS but sends no
`Strict-Transport-Security`. Add, on the HTTPS server, e.g.
`add_header Strict-Transport-Security "max-age=63072000" always;` so a downgrade
or MITM cannot strip TLS after the first visit.

### 5. Dependency scanning not wired in

Dependabot security updates are disabled on the repository (secret scanning and
push protection are on). Given finding 1, adding `pip-audit` and `npm audit`
steps to CI — or enabling Dependabot — would have surfaced the orjson CVEs
automatically. `npm audit` is currently clean for both `frontend` and
`docs/manual`.

## Minor / optional

- CSP uses `style-src 'self' 'unsafe-inline'`. Low risk given no HTML-injection
  sinks; droppable if inline styles move to classes.
- The company-CA path deliberately clears `VERIFY_X509_STRICT`
  (`backend/app/core/tls.py`); signatures, dates and hostnames are still
  verified. A conscious trade-off, noted only for completeness.
- `ADMINS` can be matched by username; the code also accepts the stable object
  ID, which is the safer option to recommend in the README.

## Summary

| # | Finding | Severity | Area |
|---|---------|----------|------|
| 1 | `orjson 3.13.0` dumps heap overflows | High | Dependency |
| 2 | Uploaded MDF conversions reach numexpr/sympy | Medium | Dependency / input |
| 3 | OpenAPI/docs served unauthenticated | Low | Endpoint |
| 4 | No HSTS header | Low | Transport |
| 5 | No dependency scanning in CI | Low | Process |

The doors are locked — authN, authZ, validation and CSRF are correct. The
exposure is in the libraries the doors hand work off to, and in a few
transport-level details.
