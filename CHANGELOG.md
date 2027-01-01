# Changelog

## 0.2.0 candidate (unreleased)

### Added
- Bounded listing pagination, batched daily statistics, coverage-aware totals, category summaries and daily trends.
- Rule-based recommendations, private Markdown/JSON history snapshots, status-only readiness workflow.

### Limitations
- Detailed live analytics not yet verified; incomplete data is not imputed. No public report exports, costs, sales or competitor data.

## 0.1.0 candidate (unreleased)

### Added
- Read-only HTTPS client, authorization, profile and paginated listing reads, and per-listing statistics query.
- Account-scoped token cache and redacted capability diagnostic.
- Offline tests and manual live diagnostic workflow.
- Russian setup and security instructions.

### Security
- Fixed TLS host, endpoint allowlist, response size limit, sanitized errors and bounded retries.
- No publishing, spending, messaging or real credentials in the repository.

### Known limitations
- Actual account permissions and endpoint response contracts require live verification.
- No commercial multi-tenant storage, delegated OAuth or MCP integration yet.

## v0.2.1 — coverage diagnostics

- Distinguish missing statistics items, missing days and missing counters; preserve unknowns and strict full-period readiness.
- Public CI emits only fixed reason labels; private reports explain per-listing coverage and leading gaps without assuming publication dates.
- Four regression tests cover mixed coverage, leading gaps, output privacy and reporting.

## v0.2.2 — observed-data reporting

- Add separate observed-only sums and per-counter listing-day coverage at every aggregation level.
- Compute ratios using only matched view/contact cells; preserve full-period totals, ranking and recommendations.
- Distinguish returned zero from no observations. Private Markdown and JSON reports show observed coverage; public CI reports only a fixed availability label.
- Four regression tests cover mixed coverage, paired ratios, zeros, complete periods and output privacy.

## v0.3 — private daily history (candidate)

- Immutable daily seven-day snapshots, private permissions, concurrency lock and atomic publication/index.
- Mobile-readable offline HTML and historical index; strict adjacent-week comparison on identical listing scope.
- Safe status-only logs, public CI export blocked, Linux user timer templates and SFTP instructions.
- Nine offline regression tests. Hosting, scheduled execution and phone delivery are not yet deployed.
