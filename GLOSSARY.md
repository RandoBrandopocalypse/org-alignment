# Glossary

| Term | Meaning |
|---|---|
| **Owner** | The human the agents work for. |
| **Agent / seat / bot** | One AI agent with its own instructions and lane. |
| **Lane** | The area of work an agent owns (for example calendar or purchases). |
| **Coordinator / chief of staff** | The agent that routes work and names owners when a lane is unclear. |
| **Trainer agent** | The agent that drafts rule and skill changes for the owner to approve. |
| **1:1** | A direct chat between the owner and one agent. |
| **Room** | A group chat with several agents. Approvals never count there. |
| **A0 / A1 / A2** | Approval tiers: no approval / internal change / external or irreversible. See [SPEC.md](SPEC.md). |
| **S0 – S5** | Source tiers, from neutral primary (S0) to monetized or unverified (S5). See [SPEC.md](SPEC.md). |
| **Charter** | The 7-field, ≤150-word description of one agent (`templates/CHARTER.template.txt`). |
| **CORE / CORE pin** | The shared rule file every agent reads first, pinned by its hash. |
| **PLAYBOOK** | An agent's longer how-to file, also pinned by hash. |
| **HALT** | A file in `<ORG_ROOT>/desk/` whose presence stops all writes (releases still allowed). |
| **Claim** | A lock on a piece of work, made with `claim_lock.py`. See [SPEC.md](SPEC.md#3-claims-one-protocol). |
| **Heartbeat / renew** | Updating a claim's timestamp so a long job isn't treated as stale. |
| **Stale claim** | A claim with no heartbeat for 24 hours; the next claim may reclaim it. |
| **Orphan lock** | A lock file with no matching open claim (left by a crash). `list` shows it; the next claim recovers it. |
| **Ask ledger** | `asks.jsonl`: one row per open question to the owner, one owner per question. |
| **DELETE-READY** | A flag on an agent the owner plans to remove. |
| **`<ORG_ROOT>`** | The shared org folder. Folder keys in claims are resolved relative to it. |
| **Exclusive lock file (`O_EXCL`)** | A file the operating system refuses to create if it already exists, so only one agent can hold a claim. |
| **Torn line** | A half-written line at the end of a log file, left by a crash. The lock tool skips it instead of failing. |
