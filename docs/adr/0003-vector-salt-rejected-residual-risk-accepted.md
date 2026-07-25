# ADR 0003: "User Specific Vector Salt" Rejected, Residual Risk Accepted

**Status:** Accepted (replaces a previously rejected proposal)

## Context
The category taxonomy in this system is fixed and enumerable (for example "Tier 1 Financial App", and so on. It has to be fixed for the AI Agent to behave consistently). This makes the `vault_vectors` table vulnerable to a dictionary or model inversion attack: an attacker who steals this table can embed every candidate category label using the same public embedding model, then run a cosine similarity comparison against the stolen vectors, reconstructing the taxonomy without needing to invert any single vector individually.

An earlier proposal to close this gap was **"User Specific Vector Salt"**, appending a unique per user string to the category text before embedding (`embed(category + "|" + user_salt)`).

## Decision
The vector salt proposal is **rejected**. Reasons:
1. The salt is stored in a table (`vault_keys`) inside the same database as `vault_vectors`. The relevant threat model is a full database dump or service role key compromise. In that scenario the attacker automatically has access to the salt as well, so it provides no real protection.
2. The analogy to "password hashing salt" is flawed. Password salt is safe to expose because hash functions are one way. An embedding model is not a one way function. It is designed specifically to preserve semantic closeness, so appending a token to the input does not cryptographically hide anything.
3. Even without knowing the exact salt value, **structural analysis** still succeeds. Because the salt is identical across all of one user's entries, the relative distances between categories are preserved. An attacker can cluster the vectors and match the pattern of distances between clusters to the pattern of distances in the public taxonomy, without inverting any individual vector.

Instead, this risk is **explicitly accepted as a residual risk**, mitigated through operational controls rather than cryptographic ones:
- `vault_vectors` is accessed backend only, never through a direct query from the client (RLS plus internal service role scope).
- Every access to this table is logged in `access_audit_log`. Anomalous bulk read patterns trigger an alert.
- Supabase's built in encryption at rest serves as the last line of defense against physical or disk level compromise.

## Consequences
- (+) No false sense of security from a mitigation that does not actually close the gap.
- (+) The threat model is documented honestly for future security audits.
- (-) In the event of a full database compromise, the user's category taxonomy can be reconstructed. This is not a bug, it is a known and documented limitation.
- Revisit trigger for the future: if practical searchable or homomorphic encryption becomes available at `pgvector` scale, this ADR should be reevaluated.