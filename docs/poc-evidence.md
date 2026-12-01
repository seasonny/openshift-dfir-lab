# 用原 PoC 證據再做一次

做完 [A 離線分析](../README.md#a-離線分析) 後，把 `inspect.txt` 或 `inspect.json` 放在手邊，用這組公開節錄重做交叉比對。資料來自同一輪 OpenShift 測試叢集的實測，保留原始時間、操作種類、HTTP 狀態與事件原因。使用者、namespace、Pod 名稱、UID、container ID 與 audit ID 使用一致的代稱，方便在檔案間對照。原始請求內容、來源位址、節點名、Events 自由文字及原始 checkpoint 未收錄。Checksum 核對的是教學 TAR 與公開節錄。

## 1. 核對檔案與 audit

從 repo 根目錄使用 Bash，沿用 A 的工具。

```bash
(
  cd sample/poc || exit 1
  if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
  else
    shasum -a 256 -c SHA256SUMS
  fi
)
```

九個檔案應顯示 `OK`，再繼續：

```bash
POC_REVIEW="$(mktemp -d)"
bash demo/audit-timeline.sh sample/poc > "$POC_REVIEW/audit-timeline.tsv"
wc -l "$POC_REVIEW/audit-timeline.tsv"
awk -F '\t' 'NR == 1 || $7 == "exec" || $4 == "delete"' "$POC_REVIEW/audit-timeline.tsv"
jq -r 'select(.auditID == "poc-audit-017") | [.stage, .stageTimestamp] | @tsv' \
  sample/poc/audit-pods.jsonl
```

應得到 51 行（標題加 50 筆請求）。[Audit JSONL](../sample/poc/audit-pods.jsonl) 共有 57 筆 stage 記錄。同一個 `poc-audit-017` 有 `ResponseStarted` 和 `ResponseComplete`，表格依 audit ID 只計一次。注意舊 Pod 約在 `09:05:12Z` 有兩個不同 audit ID，verb 分別是 `get` 和 `create`。兩筆 `101` 都只告訴你 API 的串流切換狀態，還要對照應用事件才能描述影響。表格時間使用請求收到的時間，JSONL 另保有各 stage 的時間。把 `poc-audit-017` 的兩個 stage 與應用事件並排看，應用事件發生在 `ResponseStarted` 與 `ResponseComplete` 之間。判讀這類串流操作時，要先確認每個時間欄位代表哪個階段。

## 2. 對照應用日誌、事件與 Pod

```bash
jq -c 'select(.event == "synthetic_incident" or .path == "/incident")' sample/poc/application.jsonl
jq -s -e '.[0].marker_sha256 as $recorded |
          any(.[1:][]; .event == "synthetic_incident" and .marker_sha256 == $recorded)' \
  sample/poc/incident.json sample/poc/application.jsonl

jq -r '.items[] | [(.eventTime // .firstTimestamp), .involvedObject.kind,
        .involvedObject.name, (.involvedObject.uid // ""), .reason] | @tsv' sample/poc/events.json
jq -r '[.metadata.name, .metadata.uid, .status.containerStatuses[0].containerID] | @tsv' \
  sample/poc/pod-before.json sample/poc/pod-after.json

jq '{checkpointed, pod_uid, container_id, namespace_pid, sockets, marker_hash_matches}' sample/poc/checkpoint-summary.json
jq '[.status.conditions[] | select(.type == "Ready")]' sample/poc/pod-after.json
jq '{time, hostname, marker_sha256, artifact_exists}' sample/poc/replacement-status.json
```

| 觀察 | 到哪個檔案驗證 |
|---|---|
| 舊 Pod 已完成排程及啟動 | [Events](../sample/poc/events.json) 的 `Scheduled`、`Started`，以 involved object UID 對照 [舊 Pod](../sample/poc/pod-before.json)。這份 Events 在替換前擷取，驗收新 Pod 時看替換後的資料。 |
| 約 `09:05:12Z` 應用記錄合成事件 | [應用日誌](../sample/poc/application.jsonl) 的 `synthetic_incident` 和 `POST /incident`。前者的 marker hash 與 [事件紀錄](../sample/poc/incident.json) 一致。 |
| 約 `09:05:17Z` 擷取到舊 Pod 的程序狀態 | [Checkpoint 摘要](../sample/poc/checkpoint-summary.json) 取自當時的解析結果。用這份摘要和你剛跑出的 `inspect.txt` 核對程序與 socket。Pod UID 與 container ID 都與舊 Pod 相符，PID 1 的 FD 3 是 TCP 8080 監聽，且有 marker 相符的紀錄。可用這份摘要核對觀察，若要重做原始記憶體解析，請使用[自己的核准封存](checkpoint-analysis.md)。 |
| 約 `09:05:26Z` 收到操作者對舊 Pod 的刪除請求，替換後應用狀態已清除 | 對照 audit 的 `delete`、[新 Pod](../sample/poc/pod-after.json) 的 UID 和 `Ready=True`，以及 [替換結果](../sample/poc/replacement-status.json) 的 `marker_sha256: null` 和 `artifact_exists: false`。 |

作為驗收，試著說明 `09:05:57Z` 的第二筆 delete 指向哪個 Pod，以及為什麼要看 Pod 名稱、操作者與新 UID，才能把它放進正確的時間線。
