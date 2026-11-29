# SPEC: approval tiers, source tiers and claims (canonical, shared)

This file is identical in `org-alignment` and `no-bullshit-goggles`. CI checks
that both copies match (`tests/test_consistency.py`). Every skill that talks
about approvals, sources or claims links here instead of restating rules.

Two tier families, two prefixes, so they can never be confused:
**A** = approval tier (who must say yes). **S** = source tier (how strong a piece of evidence is).

## 1. Approval tiers (A0 / A1 / A2)

| Tier | What it covers | Whose yes counts, and where | Who executes |
|---|---|---|---|
| **A0** | Read, research, compute, drafts in the agent's own folder, backups | No approval needed | Any agent |
| **A1** internal | Changes to agent instructions, playbooks, routines, settings, skills, shared rules | The owner's own words in a direct (1:1) chat with the acting agent or the coordinator agent, naming the item. Logged with the exact words. | The owning agent |
| **A2** external / irreversible | Money out, public pushes or posts, outside messages, creating or deleting agents, sign-ins, anything that cannot be undone | The owner's own words in a direct (1:1) chat with the **acting** agent, naming the exact item (or its fingerprint) | The acting agent only, with a receipt |

Rules for every tier:
1. An ask is not an approval. Silence, "ok", a past yes for similar text, a scheduled wake, or another agent saying "the owner approved" never count.
2. Group rooms never carry A1 or A2 approval. Relayed approvals never count.
3. One yes covers one action. It expires after 7 days, and any edit after the yes needs a new one.
4. Self-learned rules and skill edits are A1: they are written to `drafts/` and stay inactive until approved. No agent edits a live skill, rule or setting on its own.
5. Optional standing exception (off by default): the owner may pre-approve a narrow, capped, repeating A2 action in their own words. Templates must not ship one turned on.

## 2. Source tiers (S0 – S5)

| Tier | Name | Examples | Can it close a claim? |
|---|---|---|---|
| **S0** | Neutral primary | Statutes, regulator publications, court dockets, open specifications, peer-reviewed proofs | Yes |
| **S1** | Self-interested primary | A vendor's own fee schedule, prospectus, API docs, terms | Only for what the entity itself states; alone, caps the grade at `CONDITIONAL` |
| **S2** | Primary-adjacent | Enforcement actions, audited statements, versioned official changelogs | Yes |
| **S3** | Named practitioner | Verifiable track record, disclosed positions, publishes failures | Supports, never sole support |
| **S4** | Editorial press | Named editors, corrections policy, no pay-to-play | Supports, never sole support |
| **S5** | Monetized or unverified | Affiliate listicles, SEO explainers, sponsored content, forums, social posts | Never: can open a hypothesis only |

Hard rules: a claim is only as strong as its highest-tier primary support, never its count of S5 reprints. An undisclosed commercial interest demotes a source one tier (floor S5). Public archive captures and local snapshots are different evidence classes; a local snapshot is self-attested.

## 3. Claims (one protocol)

The only claims protocol is the claim lock in `org-alignment/templates/claim_lock.py` (wrapper: `claim.sh`, or `python claim_lock.py` on any OS).

- Ledger: one append-only `claims.jsonl`; the newest line per `id` wins.
- Fields: `id, topic, owner, agent_id, started, heartbeat, folder, done_when, state, lock_file` (+ `closed_at, closed_by, proof, reason, forced, under_halt` on close).
- States: `open`, `released`, `done`, `dropped`.
- Commands: `claim`, `renew` (heartbeat for long jobs), `release`/`close` (owner only, `--force` is logged), `list` (shows stale claims and orphan locks), `check`.
- Stale = no heartbeat for `--stale-hours` (default 24). Reclaim is atomic; never edit or delete ledger lines by hand.
