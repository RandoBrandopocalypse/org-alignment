---
name: ask-ledger
description: Use before asking the owner anything, when an ask changes or is withdrawn, or when the owner hands a task off through a chief of staff. One question, one owner, one asks.jsonl row.
---
# ask-ledger (v1.1)
Requires: a shared org folder and direct (1:1) chats between the owner and each agent. Approval tiers: [`../../SPEC.md`](../../SPEC.md).
1. Check `<ORG_ROOT>/desk/HALT`. If present, stop.
2. Read `<ORG_ROOT>/desk/asks.jsonl` (newest line per id wins). Look for an open row on the same topic.
3. Owner = the agent whose lane it is (for example: scheduling questions go to the calendar agent, purchases to the shopping agent). Unclear lane: the coordinator (chief of staff) agent names the owner.
4. If an open row exists and you own it: update that row (append a new line, same id). Never open a second.
5. If you don't own it: send your input to the owner; say nothing to the owner.
6. Only the owner asks, in its own 1:1: one question, with its default. If the ask replaces an older one, open with "This replaces: <old question>" and append a `dead` line for the old id in the same step.
7. Append one JSON line: id, topic, owner, bot, bot_id, group, question, pick, ts (ISO-8601 with UTC offset), gated, link, state (open|delegated|decided|answered|dead).
8. When the owner picks: state `decided`, and append their exact words to `<ORG_ROOT>/ACTIONS.md`. Only a receipt makes it `answered`.
9. Hand-off told to a chief: append a `delegated` row (owner = receiving bot, due date) and reply exactly: "<owner> has it; answer by <date>."
Never restate or summarize another bot's open ask; at most say once "<owner> has your one question" with its link.
