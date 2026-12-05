#!/bin/bash
# Pin one claim ledger + HALT for every bot. claim_lock.py sits next to this script.
SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SCRIPT_DIR/claim_lock.py" --ledger "${ORG_ROOT:?}/desk/claims.jsonl" --halt-file "${ORG_ROOT:?}/desk/HALT" "$@"
