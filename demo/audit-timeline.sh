#!/usr/bin/env bash
# 離線整理已保存的 Kubernetes audit JSONL；不連 cluster、不修改原始檔。
# 用法：bash demo/audit-timeline.sh <案件目錄> > <新的輸出檔.tsv>
set -euo pipefail
if [[ "$#" != 1 ]]; then
  echo '用法：bash demo/audit-timeline.sh <案件目錄>' >&2
  exit 1
fi
command -v jq >/dev/null
shopt -s nullglob
files=("$1"/audit-*.jsonl)
if [[ "${#files[@]}" == 0 ]]; then
  echo '沒有找到 audit-*.jsonl。' >&2
  exit 1
fi
# 只列完成階段，依 auditID 去重，避免把同一請求的多個 stage 算成多次操作。
# 沒有 ResponseComplete 的請求不會出現在此表；原始資料仍需保留檢查。
jq -r -s '
  [.[] | select(.stage == "ResponseComplete")]
  | unique_by(.auditID)
  | sort_by(.requestReceivedTimestamp)
  | (["utc","auditID","user","verb","namespace","resource","subresource","name","httpCode"] | @tsv),
    (.[] | [.requestReceivedTimestamp,.auditID,.user.username,.verb,
      .objectRef.namespace,.objectRef.resource,.objectRef.subresource,
      .objectRef.name,.responseStatus.code] | @tsv)
' "${files[@]}"
