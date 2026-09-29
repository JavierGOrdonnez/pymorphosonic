#!/bin/sh
# Fetch + verify the golden lookup-table (LUT) blobs into vendor/lookups/0.1.2.
#
# WHY THIS EXISTS (SPEC R6rg, VALIDATION.md layer-2):
#   The 22 reference .pkl tables (789 MB) are NOT in this repo and the upstream
#   PySONIC GitHub-LFS objects are permanently MISSING. The only surviving copy
#   was recovered from image pymorphosonic:0.1.2@sha256:89c0ef71... and vendored
#   to a dedicated Git-LFS repo (default below). This script materialises them
#   locally so `docker build` (which COPY's vendor/lookups/0.1.2) can succeed.
#
# INTEGRITY CONTRACT (fail closed — never warn-and-continue, mirrors V6mw/V5gr):
#   Authoritative digests are the COMMITTED manifest
#   vendor-manifest/lookups-0.1.2.sha256 in THIS repo — NOT the remote. Every
#   file listed there must be present after smudge and match its sha256 exactly,
#   or this script aborts non-zero and removes the partial tree.
#
# ACCESS:
#   The default remote is a PRIVATE repo, so a credential is required. Either:
#     * local: any git credential helper that can read the repo (gh auth works), or
#     * CI:    set env LOOKUPS_REPO_URL with an embedded read-only token, e.g.
#              https://x-access-token:${LOOKUPS_REPO_TOKEN}@github.com/<owner>/<repo>
#   Absent a token this script fails loudly (build/integration must stay gated).
set -eu  # POSIX: no pipefail (GitHub /bin/sh is dash)

REPO_URL="${LOOKUPS_REPO_URL:-https://github.com/JavierGOrdonnez/pymorphosonic-lookups.git}"
SRC_SUBDIR="lookups/0.1.2"                          # layout inside the blob repo
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MANIFEST="$ROOT/vendor-manifest/lookups-0.1.2.sha256"
DEST="$ROOT/vendor/lookups/0.1.2"
[ -f "$MANIFEST" ] || { echo "FATAL: authoritative digest manifest missing: $MANIFEST"; exit 1; }
[ -n "$REPO_URL" ] || { echo "FATAL: no LOOKUPS_REPO_URL configured"; exit 1; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/lutblob.XXXXXX")"
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

echo ">> fetching golden LUT blobs (git-lfs smudge) from $REPO_URL"
git -c 'lfs.concurrenttransfers=4' clone --quiet --depth 1 "$REPO_URL" "$TMP/repo"

# Smudge runs during clone, but assert no pointer files survived (a missing LFS
# object yields a pointer, not an error) — a pointer would masquerade as a table.
if grep -q '^version https://git-lfs.github.com/spec/v1' "$TMP/repo/$SRC_SUBDIR"/*.pkl 2>/dev/null; then
    echo "FATAL: one or more .pkl are unresolved LFS pointers (objects missing remotely)"
    exit 1
fi

# Verify EVERY committed digest; reject unknown/extra tables too.
EXPECTED="$(wc -l < "$MANIFEST" | tr -d ' ')"
GOT=0
( cd "$TMP/repo/$SRC_SUBDIR" && sha256sum -c "$MANIFEST" ) || {
    echo "FATAL: digest verification failed against $MANIFEST"; exit 1; }
GOT="$(find "$TMP/repo/$SRC_SUBDIR" -maxdepth 1 -name '*.pkl' | wc -l | tr -d ' ')"
[ "$GOT" -eq "$EXPECTED" ] || {
    echo "FATAL: expected $EXPECTED golden tables, found $GOT"; exit 1; }

# Atomic-ish publish into vendor/ (only after full verification).
mkdir -p "$DEST"
find "$DEST" -maxdepth 1 -name '*.pkl' -delete
cp "$TMP/repo/$SRC_SUBDIR"/*.pkl "$DEST/"
echo "OK: $GOT golden tables verified against committed manifest -> $DEST"
