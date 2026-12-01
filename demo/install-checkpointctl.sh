#!/usr/bin/env bash
set -euo pipefail

repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if ! command -v go >/dev/null; then
  echo '找不到 Go。請依 README 安裝 Go 1.26.0 或以上版本。' >&2
  exit 1
fi
mkdir -p "$repo/.tools/bin"
GOBIN="$repo/.tools/bin" go install github.com/checkpoint-restore/checkpointctl@v1.7.0
go version -m "$repo/.tools/bin/checkpointctl" | sed -n '1,4p'
