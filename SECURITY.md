# Security policy

## Supported versions

`agent-eval-harness` is in v0.1.x. Only the latest 0.1 patch release
receives security fixes during the v0.1 line.

| Version | Supported |
|---|---|
| 0.1.x   | yes (latest patch only) |
| < 0.1   | no  |

When v0.2 ships, v0.1 will continue to receive security fixes for one
minor release cycle, then go end-of-life.

## Reporting a vulnerability

Please do not file public GitHub issues for security problems.

Use **Report a vulnerability** on this repository's Security tab (GitHub private
vulnerability reporting). Include:

- The version (`aeh version`).
- A description of the issue and the impact you believe it has.
- Reproduction steps or a proof-of-concept if you have one.
- Whether you have already disclosed it elsewhere.

You should expect:

- An acknowledgement within 72 hours.
- A status update within 7 days, including whether we've reproduced the
  issue.
- A fix or mitigation plan within 30 days for issues we accept as
  vulnerabilities.

If you don't hear back in those windows, follow up. If you still don't
hear back, you are welcome to disclose publicly.

## What we treat as a vulnerability

- Remote code execution, SSRF, or other unauthenticated access to the
  host running the harness.
- Path traversal or arbitrary file read through any API endpoint.
- SQL injection into DuckDB (parameterized queries are the rule; any
  bypass is a bug).
- DoS that requires unprivileged network access and disproportionate
  resources.

## What we don't treat as a vulnerability in v0.1

- Lack of authentication on the API. v0.1 explicitly assumes a trusted
  network boundary; this is documented in
  [docs/deployment.md](docs/deployment.md). Auth is on the v0.2
  roadmap.
- Lack of multi-tenant isolation.
- LLM-judge prompts being prompt-injectable. Judges are by design
  reading user-supplied trace data; sanitize on your side if the judge
  output drives any downstream automation.

## Disclosure

Once a fix is shipped, we publish a brief advisory in the changelog
and a GitHub Security Advisory under the repository. Reporters are
credited unless they request otherwise.
