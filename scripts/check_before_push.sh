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
# Anonymised human feedback may be committed (Rishita, 2026-12-11), but only consented items with pseudonyms.
# Check every COMMITTED version of the shared folder (what a push sends), not the file on disk.
shared=data/feedback/human_anonymised
py="${PUSH_CHECK_PYTHON:-.venv/bin/python}"; [ -x "$py" ] || py=python3   # override used by the tests
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
for c in $(git rev-list --all -- "$shared"); do
  for f in $(git ls-tree -r --name-only "$c" -- "$shared"); do
    case "$f" in
      "$shared/feedback.jsonl"|"$shared/reviewed_by_hand.json") ;;
      *) echo "push blocked: unexpected file $f in commit $c (only feedback.jsonl and reviewed_by_hand.json)" >&2; exit 1 ;;
    esac
  done
  git cat-file -e "$c:$shared/feedback.jsonl" 2>/dev/null || continue
  git show "$c:$shared/feedback.jsonl" > "$tmp/feedback.jsonl"
  git show "$c:$shared/reviewed_by_hand.json" > "$tmp/reviewed.json" 2>/dev/null || echo '{}' > "$tmp/reviewed.json"
  if ! "$py" scripts/anonymise_feedback.py --verify-file "$tmp/feedback.jsonl" --reviewed-file "$tmp/reviewed.json"; then
    echo "push blocked: $shared/feedback.jsonl in commit $c has items that may not be shared" >&2
    exit 1
  fi
done
echo "pre-push check: no .env, databases, human feedback or text derived from it, nickname maps or keys tracked"
