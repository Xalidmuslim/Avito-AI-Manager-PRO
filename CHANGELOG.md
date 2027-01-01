# Changelog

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
