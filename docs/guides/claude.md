# AIR inside Claude

Connect the AIR MCP server to Claude and every screening decision
gets recorded, policy-gated, and provable - zero code for the person using
it. Field-tested end to end: covenant-gated rejections stop for explicit
human approval, and the audit trail exports as a signed, self-verifying
bundle.

Two ways to connect:

- **Local (Claude Desktop)**: `pip install "air-blackbox[mcp]"`, point your
  Desktop config at `air-blackbox-mcp`. Records stay on your machine.
- **Hosted (claude.ai custom connector)**: deploy the server behind a real
  domain ([deploy/mcp](../../deploy/mcp/README.md)) and add it as a custom
  connector. The server is an OAuth 2.1 resource server - verify tokens via
  your IdP's JWKS (WorkOS AuthKit, Auth0, Okta, Keycloak), RFC 7662
  introspection, or static tokens - and **every authenticated user gets an
  isolated tenant**: their own chain, their own Ed25519 receipt keys, their
  own evidence bundles. With auth enabled, a request that cannot be
  attributed to a subject is denied, never silently recorded into a shared
  chain.

Full setup + scripted demo (with fictional candidates):
[docs/guides/governed-recruiting-demo.md](governed-recruiting-demo.md).
Reproduce the whole flow in one command — screen, gate, approve, verify,
export, and a live tamper test — with
[`python demo/governed_screening_demo.py`](../../demo/governed_screening_demo.py),
or record the Claude Desktop version from
[demo/desktop-demo-shotlist.md](../../demo/desktop-demo-shotlist.md).
