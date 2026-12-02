# OpenShift DFIR Lab

第一次做 OpenShift 容器鑑識，可以從 A 的公開樣本開始。Checkpoint 是 runtime 在某一時點保存的容器狀態。這個 Lab 用教學 TAR 練習核對檔案、建立分析副本，再用 `checkpointctl` 查看舊 Pod 的程序與監聽 socket，並和其他證據一起重建時間線。

| 路徑 | 需要什麼 |
|---|---|
| [A. 離線分析](#a-離線分析) | 使用 repo 內的公開樣本，無需叢集或 kubeconfig。第一次安裝分析工具需要網路。 |
| [B. OCP 案件採證與封存](docs/openshift-evidence.md) | 在獲准操作的 OCP 測試叢集保存 Pod 狀態、容器日誌和 Events，按需納入 audit 和已取得的 checkpoint，最後建立案件封存並核對 SHA-256。 |
| [B-進階. 從叢集匯出容器 checkpoint](docs/openshift-checkpoint-collection.md) | 需要從叢集保存容器當下的程序、開啟的檔案或 socket 時，才在 B 的基礎採證後接著做。由平台管理員核准臨時權限，建立、匯出並驗證 checkpoint，再納入 B 的案件封存。 |
| [C. OCP 修正與驗收](docs/openshift-remediation.md) | 獨立的叢集演練。建立測試 app、保存舊 Pod 狀態、修正 Deployment 並驗收新 Pod。 |
| [即時取證核對表](docs/review-checklist.md) | 對照 B 與 B-進階的操作文件做桌面演練，有叢集後再逐項實測。 |
| [第一輪採證與交接清單](docs/first-response-checklist.md) | 用公開樣本練習整理觀察、證據缺口和交接摘要，也可用於正式事件。 |

手邊沒有分析工具時，可先做[純時間線合成練習](#選做純時間線合成練習)。已有自己的 checkpoint TAR 時，可在本機走[自備封存分析](docs/checkpoint-analysis.md)。完整公開文件索引見 [docs/README.md](docs/README.md)。

## Repo 結構

| 目錄 | 用途 |
|---|---|
| `demo/` | 離線分析與時間線腳本，以及 C 演練用的測試 app 和部署檔。 |
| `docs/` | 使用說明、權限/RBAC 注意事項、證據保全清單、流程圖與附件索引。 |
| `sample/` | 公開、去識別化的離線 Input；不是使用者自己 cluster 的採集結果。詳細用途見 [`docs/sample-evidence.md`](docs/sample-evidence.md)。 |
| `.tools/` | 執行時由安裝腳本建立的本機工具目錄。 |

做離線 Lab 時，從 `sample/poc/` 與 `demo/run-lab.sh` 開始。對自己的叢集採證時，先做 [B. OCP 案件採證與封存](docs/openshift-evidence.md)。需要從叢集匯出容器 checkpoint 時，在完成 B 的基礎採證後、建立案件封存前，接著做 [B-進階. 從叢集匯出容器 checkpoint](docs/openshift-checkpoint-collection.md)。

若測試叢集還沒有可採證的 Pod，從 C 的步驟 1 和 2 建立測試 app。保留 C 的終端，用另一個 Bash 終端做 B，再回 C 的步驟 3 驗證新 Pod。只要練習修正，也可直接做完 C。 [C 的測試工作負載](docs/openshift-remediation.md#1-確認叢集與部署)

## 流程圖

- [Checkpoint API 資料流（可互動 HTML）](docs/assets/checkpoint-api-flow.html)
- [Checkpoint API 資料流（PNG）](docs/assets/checkpoint-api-flow.png)

這張圖以原 PoC 的 4.20.46 為例，說明 API server、kubelet、CRI-O、checkpoint TAR 與分析副本之間的資料流。4.20.48 實測的授權快取與 timeout 注意事項見 B-進階。 [Checkpoint API 與撤權驗證](docs/openshift-checkpoint-collection.md#3-呼叫-raw-checkpoint-api)

## A 離線分析

### 1. 下載並安裝

在 GitHub 使用 **Code → Download ZIP** 下載並解壓縮，或用 **Code** 選單中的 URL 執行 `git clone`。在終端切換到有這份 README 的目錄。準備 Bash、Python 3.8+、jq、`diff`、`cmp`、`sha256sum` 或 `shasum`，以及 Go 1.26.0 以上。macOS、Linux 與 Windows 的 WSL 可用 Bash。在 macOS 已使用 Homebrew 時，可執行 `brew install python jq go`。Linux 或 WSL 可用發行版的套件管理器安裝 Python 及 jq，再確認 Go 達到所需版本。[Go 安裝文件](https://go.dev/doc/install)

從 repo 根目錄貼上：

```bash
bash demo/install-checkpointctl.sh && bash demo/run-lab.sh
```

第一段把 `checkpointctl` v1.7.0 安裝到 repo 的 `.tools/bin/`。第二段核對九份檔案的 SHA-256，複製 TAR，再使用 `checkpointctl` 讀取副本。最後產出兩份 TSV，核對八筆觀察與 [預期時間線](docs/expected-poc-timeline.tsv)。畫面會顯示暫存輸出目錄及「離線 Lab 通過」。記下該目錄，裡面有後續步驟會用到的 `inspect.txt` 和 `inspect.json`。已安裝相同版本且可從 PATH 執行時，可直接跑 `bash demo/run-lab.sh`。

### 2. 看懂 checkpointctl 指令

自動流程執行的核心指令如下。想逐步觀察工具輸出時，從 repo 根目錄貼上。前一步的 checksum 驗證應已通過。

```bash
export PATH="$PWD/.tools/bin:$PATH"
REVIEW="$(mktemp -d)"
cp sample/poc/checkpoint.tar "$REVIEW/checkpoint.tar"
checkpointctl show "$REVIEW/checkpoint.tar"
checkpointctl inspect --ps-tree --files --sockets --metadata "$REVIEW/checkpoint.tar"
```

- `show` 快速辨識容器、runtime 和封存大小。完整的 container ID 請看 `inspect`。
- `--ps-tree` 顯示程序。找容器內的 PID 1 `python3`。
- `--files --sockets` 顯示檔案描述符（FD）和 socket。FD 是程序用來操作已開啟檔案或 socket 的編號。找 FD 3 `INETSK.33` 與 `TCP (LISTEN) 0.0.0.0:8080`。這描述擷取時的監聽狀態。若要判斷歷史連線或外部可達性，還需要流量記錄或探測。
- `--metadata` 顯示 namespace、Pod 名稱、Pod UID。自動流程另外輸出 `inspect.json`，供腳本核對這些欄位。

### 3. 跨來源驗證

API audit 記的是誰向叢集 API 做了什麼。Kubernetes Events 記的是排程、啟動等物件狀態變化。應用日誌則記錄測試 app 自己做過的操作。

| 找什麼 | 怎麼交叉比對 |
|---|---|
| 舊 Pod 的身分 | 把 `inspect` 的 Pod UID 和 container ID 對照 [pod-before.json](sample/poc/pod-before.json)。再用同一個 Pod UID 找 [Events](sample/poc/events.json) 的排程紀錄。 |
| API 操作與應用事件 | 在 `poc-audit-timeline.tsv` 找 `poc-audit-017`，再看 [原始 stage 節錄](sample/poc/audit-pods.jsonl) 和 [應用日誌](sample/poc/application.jsonl)。`101` 紀錄串流切換。應用事件才記下合成 marker。 |
| 替換是否成功 | 用 [pod-after.json](sample/poc/pod-after.json) 核對新 UID 與 `Ready=True`，再看 [replacement-status.json](sample/poc/replacement-status.json) 的 `marker_sha256: null` 和 `artifact_exists: false`。 |

打開自動流程輸出的 `poc-timeline.tsv`，沿每列最後一欄查證據。想自己核對時間欄位與 audit stage，再跑 [PoC 跨來源練習](docs/poc-evidence.md)。

### 封存與附件從哪來

原 PoC 的測試 app 收到 `POST /incident` 後，自己產生一段隨機 marker，寫入自身程序的記憶體，並把 marker 的 SHA-256 記進應用日誌與事件回應。公開 Lab 可以查看這兩項證據：

- **核對 marker 的 SHA-256**。在 [應用日誌 `application.jsonl`](sample/poc/application.jsonl) 找 `synthetic_incident`，把該筆的 `marker_sha256` 與 [應用事件 `incident.json`](sample/poc/incident.json) 的同名欄位比對。
- **查看原 PoC 的記憶體命中結果**。在 [公開摘要 `checkpoint-summary.json`](sample/poc/checkpoint-summary.json) 找 `marker_hash_matches: true`。這個欄位是原 PoC 當時在私有分析環境執行 `correlate-offline.py` 後留下的摘要結果。這支歷史腳本沒有放進公開 Lab，也不會由目前的安裝或分析指令自動產生。公開 Lab 提供的是結果和下方的位址換算實例，讓你知道當時如何從原始 checkpoint 找到 marker。 [原 PoC 位址換算實例](docs/checkpoint-analysis.md#原-poc-實例從記憶體-marker-對回-pid-1-的-虛擬位址)

[checkpoint.tar](sample/poc/checkpoint.tar) 是依原 PoC 觀察重建的**合成教學封存**。它保留可由 `checkpointctl` 解析的 CRIU 程序、FD、socket 與合成 metadata。原始容器記憶體、可寫層、環境變數與叢集設定留在公開套件之外，因此這份 TAR 無法用來重做原 PoC 的記憶體搜尋或還原容器。 [封存來源與重建方式](docs/checkpoint-analysis.md#公開封存的來源與重建)

`sample/poc/` 的 JSON／JSONL 其餘檔案是原 PoC 的實測節錄，保留時間及可交叉比對的欄位，並使用一致代稱。原 PoC 叢集已拆除。`sample/` 第一層另有 [純時間線合成練習](#選做純時間線合成練習)。

公開樣本與簡報佐證的界線、以及每個附件對應的分析目的，見[素材對照表](docs/evidence-map.md)。完整原始叢集案件不在公開 repo；使用者不需要它也能完成本 Lab。

## 常見問題

| 現象 | 處理方式 |
|---|---|
| 找不到 Go 或 checkpointctl | 先確認 `go version`，再跑安裝腳本。第一次建置需要可連 Go module proxy 和 checksum DB。 |
| 找不到 `sample/poc/checkpoint.tar` 或 SHA-256 不符 | 回到 repo 根目錄確認檔案完整，並重新取得出錯的樣本。 |
| Audit 表比原 JSONL 短 | 只列 `ResponseComplete` 並依 `auditID` 去重。實務若只看到 `ResponseStarted`，回查原始 audit 與收集範圍。 |
| 自備 checkpoint 的 `--ps-tree-cmd` 報 `not page-aligned` | 先看基本程序樹與 FD/socket，再核對來源的頁面大小。[分析自己的 checkpoint](docs/checkpoint-analysis.md) |
| 新 Pod Ready，但客戶端仍無法連線 | 分別驗證 Service、EndpointSlice、Route 和實際請求。[OCP 修正與驗收](docs/openshift-remediation.md) |

## 選做純時間線合成練習

用 `sample/` 第一層的合成 JSON 練習 audit 去重與證據關聯，預期產出六筆觀察。這個練習可在安裝 `checkpointctl` 前執行。

```bash
LEGACY_REVIEW="$(mktemp -d)"
bash demo/audit-timeline.sh sample > "$LEGACY_REVIEW/audit.tsv"
python3 demo/cluster-timeline.py sample "$LEGACY_REVIEW/audit.tsv" > "$LEGACY_REVIEW/timeline.tsv"
diff -u docs/expected-timeline.tsv "$LEGACY_REVIEW/timeline.tsv"
cat "$LEGACY_REVIEW/timeline.tsv"
```
