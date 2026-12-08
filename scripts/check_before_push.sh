#!/usr/bin/env bash
# Refuse to push secrets or private data. Installed as .git/hooks/pre-push; also runnable by hand.
set -u
bad=$(git ls-files | grep -E '(^|/)\.env$|\.db$|\.sqlite3?$|data/feedback/human/.*\.jsonl$|rater_map|nickname|llm_calls\.jsonl$|^chroma/')
keys=$(git grep -lE 'gsk_[A-Za-z0-9]{20,}' $(git rev-parse HEAD) 2>/dev/null)
if [ -n "$bad$keys" ]; then
  echo "push blocked: private files or key-like strings are tracked:" >&2
  echo "$bad" "$keys" >&2
  exit 1
fi
echo "pre-push check: no .env, databases, human feedback, nickname maps or keys tracked"
