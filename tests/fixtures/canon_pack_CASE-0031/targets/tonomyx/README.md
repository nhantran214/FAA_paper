# targets/tonomyx: STACK-DEPENDENT PROJECTION (not canon)
Contracts and identifiers that only mean something in the TonomyX stack (n8n · MCP tool service · OPA · token-issuer · OpenCode).
**Another stack -> write another projection; the canon (data/ + schema.json + invariants.json + targets/postgres) does NOT change.**
- envelope.schema.json / result-envelope.schema.json: Task/Result Envelope
- task-token.claims.json / user-token.claims.json: single-use JWT and user token
- tool-catalog.json: 9 tools (input/effect/gating)
- policy.rego: OPA: discount cap, persona <-> APR type, scope
- event-kinds.registry.json: the TonomyX evt.kind vocabulary (§5.5)
- evt-kind-map.json: mapping of the CANON vocabulary -> the TonomyX vocabulary (who writes which kind)
