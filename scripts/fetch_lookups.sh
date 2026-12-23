#!/bin/sh
# Fetch + verify lookup-table (LUT) blobs into vendor/lookups/{0.1.2,generated,22celsius}.
# Modes: (default: golden) | --generated  (T20wn generated tables) | --22celsius (22 C base LUTs)
#
# WHY THIS EXISTS (SPEC R6rg, VALIDATION.md layer-2):
#   HISTORICAL: the 22 reference .pkl tables (789 MB) were absent from the
#   upstream repo (PySONIC GitHub-LFS objects permanently MISSING); the only
#   surviving copy was recovered from image pymorphosonic:0.1.2@sha256:89c0ef71...
#   SINCE 2026-09-30 all 25 service blobs (22 golden + 3 generated) are tracked
#   IN THIS REPO via git-lfs, so a normal clone+smudge is the primary path.
#   This script is now an OPTIONAL tool: (1) re-verify a working copy against
#   the committed digests, (2) repopulate from the mirror store
#   (default remote below) if `git lfs pull` is unavailable. `docker build`
#   itself no longer depends on it.
#
# INTEGRITY CONTRACT (fail closed — never warn-and-continue, mirrors V6mw/V5gr):
#   Authoritative digests are COMMITTED IN THIS REPO — golden:
#   vendor-manifest/lookups-0.1.2.sha256; generated: entries[] (file,sha256)
#   of vendor-manifest/lookups-generated-20260930.manifest.json — NOT the
#   remote. Every listed file must be present after smudge and match its
#   sha256 exactly, or this script aborts non-zero and removes the partial tree.
#
# ACCESS:
#   Default remote: company GitLab LFS store (git.speag.com, SSH locally).
#   CI override (https + read_repository deploy token):
#     LOOKUPS_REPO_URL=https://deploy-token:<t>@git.speag.com/ordonez/pymorphosonic-lookups.git
#   Store relocated from private GitHub 2026-09-30 (old repo retired);
#   integrity never relied on the store — authoritative digests are COMMITTED
#   in THIS repo (V11yv/R6rg). Unreachable store => loud failure, gates honest.
set -eu  # POSIX: no pipefail (GitHub /bin/sh is dash)

MODE="golden"
case "${1:-}" in
  --generated) MODE="generated" ;;
  --22celsius) MODE="22celsius" ;;
esac

REPO_URL="${LOOKUPS_REPO_URL:-ssh://git@git.speag.com/ordonez/pymorphosonic-lookups.git}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
case "$MODE" in
  generated)
    SRC_SUBDIR="lookups/generated"
    MANIFEST_SRC="$ROOT/vendor-manifest/lookups-generated-20260930.manifest.json"
    DEST="$ROOT/vendor/lookups/generated"
    ;;
  22celsius)
    SRC_SUBDIR="lookups/22celsius"
    MANIFEST_SRC="$ROOT/vendor-manifest/lookups-22celsius.manifest.json"
    DEST="$ROOT/vendor/lookups/22celsius"
    ;;
  *)
    SRC_SUBDIR="lookups/0.1.2"                     # layout inside the blob repo
    MANIFEST_SRC="$ROOT/vendor-manifest/lookups-0.1.2.sha256"
    DEST="$ROOT/vendor/lookups/0.1.2"
    ;;
esac
[ -f "$MANIFEST_SRC" ] || { echo "FATAL: authoritative manifest missing: $MANIFEST_SRC"; exit 1; }
[ -n "$REPO_URL" ] || { echo "FATAL: no LOOKUPS_REPO_URL configured"; exit 1; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/lutblob.XXXXXX")"
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

echo ">> fetching $MODE LUT blobs (git-lfs smudge) from $REPO_URL"
git -c 'lfs.concurrenttransfers=4' clone --quiet --depth 1 "$REPO_URL" "$TMP/repo"

# Smudge runs during clone, but assert no pointer files survived (a missing LFS
# object yields a pointer, not an error) — a pointer would masquerade as a table.
if grep -q '^version https://git-lfs.github.com/spec/v1' "$TMP/repo/$SRC_SUBDIR"/*.pkl 2>/dev/null; then
    echo "FATAL: one or more .pkl are unresolved LFS pointers (objects missing remotely)"
    exit 1
fi

# Verify EVERY committed digest; reject unknown/extra tables too. Generated
# mode derives the sha256sum checklist from the committed JSON manifest here
# (authoritative copy stays in THIS repo, never the remote).
CHECKLIST="$TMP/checklist"
case "$MODE" in
  generated|22celsius)
    python3 -c "import json,sys; m=json.load(open('$MANIFEST_SRC')); sys.stdout.write(''.join('%s  %s\n' % (e['sha256'], e['file']) for e in m['entries']))" > "$CHECKLIST"
    ;;
  *)
    cp "$MANIFEST_SRC" "$CHECKLIST"
    ;;
esac
EXPECTED="$(wc -l < "$CHECKLIST" | tr -d ' ')"
GOT=0
( cd "$TMP/repo/$SRC_SUBDIR" && sha256sum -c "$CHECKLIST" ) || {
    echo "FATAL: digest verification failed against committed manifest ($MODE)"; exit 1; }
GOT="$(find "$TMP/repo/$SRC_SUBDIR" -maxdepth 1 -name '*.pkl' | wc -l | tr -d ' ')"
[ "$GOT" -eq "$EXPECTED" ] || {
    echo "FATAL: expected $EXPECTED $MODE tables, found $GOT"; exit 1; }

# Atomic-ish publish into vendor/ (only after full verification).
mkdir -p "$DEST"
find "$DEST" -maxdepth 1 -name '*.pkl' -delete
cp "$TMP/repo/$SRC_SUBDIR"/*.pkl "$DEST/"
echo "OK: $GOT $MODE tables verified against committed manifest -> $DEST"
