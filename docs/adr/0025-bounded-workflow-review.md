# ADR 0025 Bounded local workflows and report review

Task 502 uses one LangGraph thread per controlled run with an in-memory checkpointer. A trusted service binds the owner and review role to the operator's MCP profile. A review decision identifies the exact checkpoint and immutable draft. This keeps pause and resume within one local process and uses the upstream supported interrupt API.

Durable checkpointers would require an encrypted storage boundary, reviewer identity persistence and revocation semantics. The in-process decision demonstrates review and resume with the governed synthetic corpus. Restart recovery and production identity integration remain future deployment concerns.
