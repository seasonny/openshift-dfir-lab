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

## 2. 自己比對應用日誌與事件的 marker SHA-256

原 PoC 的測試 app 收到 `POST /incident` 後，自己產生隨機 marker 並寫入程序記憶體。App 把 marker 的 SHA-256 記進 [應用日誌](../sample/poc/application.jsonl) 的 `synthetic_incident`，同時在事件回應中傳回同一個值，由採集腳本存成 [應用事件紀錄](../sample/poc/incident.json)。

```bash
jq -c 'select(.event == "synthetic_incident" or .path == "/incident")' sample/poc/application.jsonl
jq -s -e '.[0].marker_sha256 as $recorded |
          ($recorded | type == "string") and
          any(.[1:][]; .event == "synthetic_incident" and .marker_sha256 == $recorded)' \
  sample/poc/incident.json sample/poc/application.jsonl
```

第二條指令應回傳 `true`，表示你親自確認了兩份公開紀錄中的 `marker_sha256` 相同。這一步比對的是已記錄的 SHA-256 值。

## 3. 查看原 PoC 的記憶體命中結果

```bash
jq '{checkpointed, pod_uid, container_id, namespace_pid, sockets, marker_hash_matches}' \
  sample/poc/checkpoint-summary.json
```

在 [公開摘要](../sample/poc/checkpoint-summary.json) 找 `marker_hash_matches: true`。這個欄位是原 PoC 當時在私有分析環境執行 `correlate-offline.py` 後留下的結果。這支歷史腳本沒有放進公開 Lab，公開 Lab 也不會自動產生它。當時它會搜尋原始 checkpoint 保存的記憶體頁，對候選 marker 計算 SHA-256，與 `incident.json` 的值比對，再用 CRIU 的頁面對應資料把檔案偏移換算成容器內 PID 1 的虛擬位址。

想用當時的數值重算命中位址，可接著看 [原 PoC 的位址換算實例](checkpoint-analysis.md#原-poc-實例從記憶體-marker-對回-pid-1-的虛擬位址)。

上面的 `jq` 指令只讀出已保存的判定。公開教學 TAR 未包含原始記憶體頁。若要在另一個案例練習這類離線記憶體鑑識，請使用[自己的核准封存](checkpoint-analysis.md)。

## 4. 對照 Kubernetes Events 與 Pod 狀態

```bash
jq -r '.items[] | [(.eventTime // .firstTimestamp), .involvedObject.kind,
        .involvedObject.name, (.involvedObject.uid // ""), .reason] | @tsv' sample/poc/events.json
jq -r '[.metadata.name, .metadata.uid, .status.containerStatuses[0].containerID] | @tsv' \
  sample/poc/pod-before.json sample/poc/pod-after.json

jq '[.status.conditions[] | select(.type == "Ready")]' sample/poc/pod-after.json
jq '{time, hostname, marker_sha256, artifact_exists}' sample/poc/replacement-status.json
```

| 觀察 | 到哪個檔案驗證 |
|---|---|
| 舊 Pod 已完成排程及啟動 | [Events](../sample/poc/events.json) 的 `Scheduled`、`Started`，以 involved object UID 對照 [舊 Pod](../sample/poc/pod-before.json)。這份 Events 在替換前擷取，驗收新 Pod 時看替換後的資料。 |
| 約 `09:05:12Z` 應用記錄合成事件 | 用步驟 2 比對 [應用日誌](../sample/poc/application.jsonl) 和 [應用事件紀錄](../sample/poc/incident.json) 的 `marker_sha256`。 |
| 約 `09:05:17Z` 擷取到舊 Pod 的程序狀態 | 用 [Checkpoint 摘要](../sample/poc/checkpoint-summary.json) 和你在 A 跑出的 `inspect.txt` 核對身分、程序與 socket。Pod UID 和 container ID 與舊 Pod 相符，PID 1 的 FD 3 是 TCP 8080 監聽。原 PoC 的記憶體命中結果見步驟 3。 |
| 約 `09:05:26Z` 收到操作者對舊 Pod 的刪除請求，替換後應用狀態已清除 | 對照 audit 的 `delete`、[新 Pod](../sample/poc/pod-after.json) 的 UID 和 `Ready=True`，以及 [替換結果](../sample/poc/replacement-status.json) 的 `marker_sha256: null` 和 `artifact_exists: false`。 |

作為驗收，試著說明 `09:05:57Z` 的第二筆 delete 指向哪個 Pod，以及為什麼要看 Pod 名稱、操作者與新 UID，才能把它放進正確的時間線。
