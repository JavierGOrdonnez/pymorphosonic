#!/usr/bin/env bash
# Restore the regenerated extended LUTs (T17qe, 2026-09-30) from the GitLab LFS
# store without git-lfs installed: SSH bootstrap -> JWT -> batch API download
# -> sha256 verified against vendor-manifest/lookups-generated-20260930.
set -euo pipefail
cd "$(dirname "$0")/.."

API=$(ssh -o BatchMode=yes git@git.speag.com git-lfs-authenticate ordonez/pymorphosonic.git download \
     | python3 -c 'import json,sys; print(json.load(sys.stdin)["href"])')
AUTH=$(ssh -o BatchMode=yes git@git.speag.com git-lfs-authenticate ordonez/pymorphosonic.git download \
     | python3 -c 'import json,sys; print(json.load(sys.stdin)["header"]["Authorization"])')

declare -A OID SIZE
OID[FHnode_lookups_32nm_500kHz_ext3500.pkl]=d248faf9c62c283f196bad754e9491dd3eeef465ced82a2a8d63f5ed365dfb15
SIZE[FHnode_lookups_32nm_500kHz_ext3500.pkl]=174604670
OID[SUseg_lookups_32nm_500kHz_ext3500.pkl]=e40e3a2e9533182bd45f4269f6c7bba638b2eb2e6dffa691360316deab5b31de
SIZE[SUseg_lookups_32nm_500kHz_ext3500.pkl]=81603419
OID[FHnode_lookups_16nm_500kHz_gen.pkl]=8b75be9ec439e13752bdd93c83549be4e44f2e9c27e0bf881d256256c4528a4f
SIZE[FHnode_lookups_16nm_500kHz_gen.pkl]=149284710

for name in "${!OID[@]}"; do
  oid=${OID[$name]}
  want=${SIZE[$name]}
  dst="vendor/lookups/generated/$name"
  if [[ -s "$dst" && $(wc -c < "$dst") -eq $want ]]; then
    echo "have  $name"; continue
  fi
  echo "fetch $name ($want bytes)"
  obj=$(curl -sS -H "Authorization: $AUTH" -H "Content-Type: application/vnd.git-lfs+json" \
    -d '{"operation":"download","transfers":["basic"],"objects":[{"oid":"'"$oid"'","size":'"$want"'}]}' \
    "$API/objects/batch")
  href=$(echo "$obj" | python3 -c 'import json,sys; print(json.load(sys.stdin)["objects"][0]["actions"]["download"]["href"])')
  objauth=$(echo "$obj" | python3 -c 'import json,sys; h=json.load(sys.stdin)["objects"][0]["actions"]["download"].get("header",{}); print(h.get("Authorization",""))')
  curl -sSL ${objauth:+-H "Authorization: $objauth"} -o "$dst" "$href"
  got=$(wc -c < "$dst"); have=$(sha256sum "$dst" | cut -d' ' -f1)
  if [[ "$got" != "$want" || "$have" != "$oid" ]]; then
    echo "MISMATCH $name: size $got/$want sha ${have:0:16}/..."; exit 1
  fi
  echo "verified $name sha256:$oid"
done
echo ALL_DONE
