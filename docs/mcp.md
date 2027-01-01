# Avito AI Manager PRO — MCP v0.3.1 candidate

## Scope
Existing Python v0.3 remains unchanged. The optional official MCP SDK bridge
uses stateless Streamable HTTP on /mcp and reuses the Avito client's mandatory
endpoint allowlist. It returns data only to the authenticated single owner.
Three tools: connection_status, active_listings (25 items per page), and
listing_statistics (one page, 1–30 completed Moscow calendar days). Missing
days/counters remain null; observed totals and coverage are separate. A page
is not an account total. No chat messages, profile PII, writes, ad publishing,
payments, competitors, or promotion. Listing titles are untrusted data.
No files or historical snapshots are stored by this service.

## Local verification
Python 3.12 recommended (tested locally). Install optional dependencies:
```
python -m pip install -r requirements-mcp.txt
python -m unittest discover -s tests -v
python -m compileall -q avito_manager tests
```
Offline tests use synthetic Avito responses and mock OAuth introspection only.
They exercise real HTTP MCP routes via ASGI; no live credentials are needed.
CI must never receive production credentials or export private reports.

## OAuth gate (must be configured before opening a public endpoint)
Set up an external OAuth 2.1 authorization server that supports ChatGPT's
authorization-code flow with PKCE S256 (registered client or DCR/CIMD), the
MCP resource parameter and RFC 7662 introspection with HTTP Basic client
authentication. The access token MUST be bound to the exact HTTPS MCP
resource URI and include scope avito.read. Its introspection response must
contain active=true, iss (configured issuer, exact match), sub (owner's
subject), aud (exact resource URI or list containing it), exp (future Unix
seconds), client_id and scope. No open registration for access to Avito.
Use the actual issuer URL returned by discovery, with matching metadata
(including trailing slash if present). The introspection endpoint must use
the same HTTPS host as issuer. Use a provider whose actual metadata and
introspection claims satisfy this contract; compatibility is not yet verified.

Server environment: AVITO_CLIENT_ID, AVITO_CLIENT_SECRET, MCP_OAUTH_ISSUER,
MCP_RESOURCE_URL (e.g. https://your-service.example/mcp),
MCP_INTROSPECTION_URL, MCP_INTROSPECTION_CLIENT_ID,
MCP_INTROSPECTION_CLIENT_SECRET, MCP_OWNER_SUBJECT, PORT (host-supplied).
Secrets belong in the host's runtime secret settings, never Git, chat,
command arguments, URLs or CI logs. Existing GitHub environment secrets
cannot be read back or automatically copied to other hosting providers.
Obtain the original values from the owner through the provider's secret UI,
or rotate via Avito if necessary. Do not copy tokens from logs.

Production command: python -m avito_manager.mcp_server
Build command: python -m pip install -r requirements-mcp.txt
Health check /healthz exposes liveness only and does not prove Avito access.
Verify no-auth requests receive 401 and the discovery metadata identifies
the issuer. Test wrong owner, wrong audience, expired token, denied scope,
then connect with the real owner. Do not disable auth or publicize reports.
The Python process disables request and tool logging; host access log and
retention settings also need review. The free host may sleep; do not run
automatic keepalive traffic to circumvent quota or plan limitations.

## Deployment and ChatGPT
Render Free web service supports Python and HTTPS but sleeps when idle;
Koyeb Free instance is a fallback. Confirm the selected host, its current
free quota and real network access to Avito before deploying. No paid plans.
A GitHub Actions runner is useful for diagnostic tests, not a persistent
public MCP endpoint. An external OAuth provider is also required, and
its pricing/network compatibility must be checked before activation.

Create a free service from the tested branch (or merge reviewed PR first).
Configure secrets in the private settings; disable auto-deploy for the
initial experiment. Verify live health and authorized protocol calls.
In ChatGPT web: Plugins → + → Add custom MCP server; enter the actual URL
ending /mcp, select OAuth (not mixed/anonymous), configure provider client,
create private plugin and install. Test connection_status, then a small
statistics request privately. Never copy real statistics into public
GitHub comments or logs. Real end-to-end access is not established until
this verification passes.

Docs: https://developers.openai.com/plugins/build/auth
https://developers.openai.com/plugins/deploy/connect-chatgpt
https://render.com/docs/free
https://www.koyeb.com/docs/reference/instances
