# `sample/` 公開附件說明

`sample/` 不是讀者從 cluster 即時採集的資料，而是本 repo 內建的、去識別化的教學 Input。它讓沒有 OCP cluster 的人也能完成離線分析與時間線練習。

## 兩組樣本

| 路徑 | 用途 |
|---|---|
| `sample/poc/` | 主要 Lab。包含一個可由 `checkpointctl` 讀取的合成 checkpoint TAR，以及與同一案件對應的 audit、應用 log、Events、Pod 前後狀態與替換後狀態。 |
| `sample/` 根目錄 | 較小的純時間線練習，不需要先安裝 checkpointctl；用來示範 audit 去重和多來源關聯。 |

## `sample/poc/` 檔案

| 檔案 | 它代表什麼 | Lab 會怎麼用 |
|---|---|---|
| `checkpoint.tar` | 依原 PoC 觀察重建的教學封存，未包含原始記憶體頁 | `checkpointctl show/inspect` 找程序、FD、socket 與 metadata |
| `checkpoint-summary.json` | 原 PoC 的公開分析摘要 | 核對 Pod UID、container ID、PID、socket，並查閱當時的 `marker_hash_matches` 結果 |
| `audit-pods.jsonl` | 去識別化 Kubernetes API audit stage 節錄 | 產生 API 操作時間線，對照 `pods/exec` 與 Pod delete。Checkpoint 時間見 `checkpoint-summary.json` |
| `application.jsonl` | 原 PoC 測試 app 的公開日誌節錄 | 找到合成事件時間，與 `incident.json` 比對 `marker_sha256` |
| `incident.json` | 合成事件的結構化紀錄 | 提供事件時間與 marker hash 的明確欄位 |
| `events.json` | Kubernetes Events 節錄 | 對照排程、啟動與工作負載狀態 |
| `pod-before.json` | 舊 Pod 的 metadata/status | 確認舊 UID、container ID、image 與 Ready 狀態 |
| `pod-after.json` | 替換後新 Pod 的 metadata/status | 確認新 UID 與替換後 Ready 狀態 |
| `replacement-status.json` | 替換後應用狀態 | 確認合成 marker 和檔案不再出現 |
| `SHA256SUMS` | 公開附件的完整性清單 | 執行前先驗證素材沒有被改寫 |

這些 JSON／JSONL 保留不同紀錄類型，方便把 API、Kubernetes、應用與 checkpoint 的觀察放進同一條時間線。`application.jsonl` 和 `incident.json` 來自同一個測試 app，比對兩份紀錄可確認同一事件寫出的 hash 一致。檔案使用一致代稱與合成值。 [PoC 跨來源練習](poc-evidence.md)

## 根目錄小樣本

`sample/audit-example.jsonl`、`sample/incident.json`、`sample/checkpoint-summary.json`、`sample/pod-before.json`、`sample/pod-after.json`、`sample/replacement-status.json` 是純時間線練習的最小附件；它們不代表 `sample/poc/` 的完整 checkpoint 案件。
