#!/usr/bin/env bash
# Verify and replay the bundled training evidence without a cluster.
set -euo pipefail

repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo"

export PATH="$repo/.tools/bin:$PATH"
for tool in python3 jq checkpointctl; do
  if ! command -v "$tool" >/dev/null; then
    printf '找不到 %s。請先依 README 安裝。\n' "$tool" >&2
    exit 1
  fi
done
if command -v sha256sum >/dev/null; then
  checksum=(sha256sum -c)
elif command -v shasum >/dev/null; then
  checksum=(shasum -a 256 -c)
else
  echo '找不到 sha256sum 或 shasum。請先依 README 安裝。' >&2
  exit 1
fi

review="$(mktemp -d)"
printf '輸出目錄 %s\n' "$review"
echo '核對公開封存與 PoC 節錄'
(cd sample/poc && "${checksum[@]}" SHA256SUMS)
cp sample/poc/checkpoint.tar "$review/checkpoint.tar"
cmp sample/poc/checkpoint.tar "$review/checkpoint.tar"

checkpointctl show "$review/checkpoint.tar" > "$review/show.txt"
inspect_flags=(--ps-tree --files --sockets --metadata)
checkpointctl inspect "${inspect_flags[@]}" "$review/checkpoint.tar" > "$review/inspect.txt"
checkpointctl inspect "${inspect_flags[@]}" --format json "$review/checkpoint.tar" > "$review/inspect.json"
bash demo/audit-timeline.sh sample/poc > "$review/poc-audit-timeline.tsv"
python3 demo/poc-timeline.py sample/poc "$review" > "$review/poc-timeline.tsv"
diff -u docs/expected-poc-timeline.tsv "$review/poc-timeline.tsv"
cmp sample/poc/checkpoint.tar "$review/checkpoint.tar"
cat "$review/poc-timeline.tsv"
echo '離線 Lab 通過。請依 README 對照 checkpointctl 輸出與各項證據。'
