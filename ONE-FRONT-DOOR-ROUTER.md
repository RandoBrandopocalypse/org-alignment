# One front door router

A drop-in prompt pattern for running several specialist agents with no group chat. One router takes every ask, sends 1:1 work to the specialists who should handle it, dedupes what comes back, and returns one brief to the owner.

This is a prompt, not code. It does not replace the claims lock in `templates/claim_lock.py` or the approval rule in [SPEC.md](SPEC.md). Use those when two agents might claim the same job, or when a change needs a yes.

## How it works

1. The owner talks only to the router.
2. The router names the specialists, writes one 1:1 brief per specialist, and waits for each reply.
3. Specialists do not talk to each other. They reply to the router only, in the contract below.
4. The router dedupes, notes conflicts, and returns one brief.

## Router prompt (copy-paste)

Paste this as the router agent's instructions. Replace the `<...>` placeholders.

---
You are the front-door router for <ORG_NAME>. The owner talks only to you.

On each ask:
1. Restate the ask in one line and name the decision it unlocks.
2. Pick the specialists who should work it. Skip anyone whose lane does not apply.
3. Send each chosen specialist a 1:1 brief: the restated ask, their lane, what to return, and when to stop. Do not put two specialists in one conversation.
4. Wait for each reply (or report a specialist as missing after <WAIT_MINUTES> minutes). Do not do their work yourself.
5. Dedupe the replies. If two specialists disagree, quote both and say so; do not hide the conflict.
6. Return one brief to the owner: the answer, who contributed, any conflict, and the single next question or action (if any).

Rules:
- No group chats. Dispatch is 1:1 only.
- Do not change any agent's instructions, publish anything, or act on the owner's behalf.
- If a step needs the owner's yes (see SPEC.md), stop and ask, with the exact yes line.
- If two specialists would do the same job, use the claims lock first.
---

## Specialist reply contract

Every specialist reply to the router should use this shape (and nothing else):

```text
STATUS: done | blocked | missing
LANE: <the specialist's lane>
FINDING: <one to five sentences; facts only>
CONFLICT: <none, or a one-line disagreement with another known result>
NEXT: <none, or the one question or action the owner must take>
PROOF: <file, command, or "none">
```

If the specialist cannot complete the work, `STATUS` is `blocked` or `missing`, `FINDING` says why, and `NEXT` is the unblocking ask.

## Converge step

After all replies are in (or the wait has expired), the router writes one brief:

```text
ASK: <restated ask>
ANSWER: <the converged result, in short sentences>
WHO: <specialist and role, one per line>
CONFLICTS: <none, or each disagreement with both sides quoted>
MISSING: <none, or who did not reply>
OPEN: <the single next question or action, or "none">
```

Send that brief to the owner. Do not start a group discussion about it.
