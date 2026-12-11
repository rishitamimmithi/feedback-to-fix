#!/usr/bin/env bash
# Refuse to push secrets or private data. Installed as .git/hooks/pre-push; also runnable by hand.
set -u
bad=$(git ls-files | grep -E '(^|/)\.env$|\.db$|\.sqlite3?$|data/feedback/human/.*\.jsonl$|data/processed/.*human|^data/gold/|rater_map|nickname|llm_calls\.jsonl$|^chroma/|phase5_proposals_human|^regression_tests/human/')
# every commit, not just HEAD: a key deleted later is still in history
keys=$(git rev-list --all | xargs -r git grep -lE 'gsk_[A-Za-z0-9]{20,}' 2>/dev/null | head -5)
if [ -n "$bad$keys" ]; then
  echo "push blocked: private files or key-like strings are tracked:" >&2
  echo "$bad" "$keys" >&2
  exit 1
fi
# Anonymised human feedback may be committed (Rishita, 2026-12-11), but only consented items with pseudonyms
if git ls-files --error-unmatch data/feedback/human_anonymised/feedback.jsonl >/dev/null 2>&1; then
  py="${PUSH_CHECK_PYTHON:-.venv/bin/python}"; [ -x "$py" ] || py=python3   # override used by the tests
  if ! "$py" scripts/anonymise_feedback.py --verify-shared; then
    echo "push blocked: data/feedback/human_anonymised/feedback.jsonl has items that may not be shared" >&2
    exit 1
  fi
fi
echo "pre-push check: no .env, databases, human feedback or text derived from it, nickname maps or keys tracked"
