# OpenShift DFIR Lab

已經封存一個容器，接下來要怎麼看？這個 Lab 從核對 TAR、建立分析副本開始。你會用 `checkpointctl` 找到舊 Pod 的程序與監聽 socket，再拿 API audit、應用日誌、Kubernetes Events 和新舊 Pod 狀態重建時間線。

| 路徑 | 需要什麼 |
|---|---|
| [A 離線分析](#a-離線分析) | 下載這個 repo。第一次安裝分析工具需要網路，安裝後可離線完成。 |
| [B OCP 證據保全](docs/openshift-evidence.md) | 自己獲准操作的 OpenShift Container Platform 測試叢集。練習保存易揮發資料並建立封存。 |
| [C OCP 修正與驗收](docs/openshift-remediation.md) | 自己的測試叢集。練習先保全舊 Pod，再修正 Deployment 並驗收新 Pod。 |

## A 離線分析

### 1. 下載並安裝

在 GitHub 使用 **Code → Download ZIP** 下載並解壓縮，或用 **Code** 選單中的 URL 執行 `git clone`。在終端切換到有這份 README 的目錄。準備 Bash、Python 3.8+、jq、`diff`、`cmp`、`sha256sum` 或 `shasum`，以及 Go 1.26.0 以上。macOS、Linux 與 Windows 的 WSL 可用 Bash。在 macOS 已使用 Homebrew 時，可執行 `brew install python jq go`。Linux 或 WSL 可用發行版的套件管理器安裝 Python 及 jq，再確認 Go 達到所需版本。[Go 安裝文件](https://go.dev/doc/install)

從 repo 根目錄貼上：

```bash
bash demo/install-checkpointctl.sh && bash demo/run-lab.sh
```

第一段把固定版本的 `checkpointctl` 安裝到 repo 的 `.tools/bin/`。第二段核對九份檔案的 SHA-256，複製 TAR，再使用 `checkpointctl` 讀取副本。最後產出兩份 TSV，核對八筆觀察與 [預期時間線](docs/expected-poc-timeline.tsv)。畫面會顯示暫存輸出目錄及「離線 Lab 通過」。工具已安裝時，重跑 `bash demo/run-lab.sh` 即可。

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
- `--files --sockets` 顯示 FD 和 socket。找 FD 3 `INETSK.33` 與 `TCP (LISTEN) 0.0.0.0:8080`。這描述擷取時的監聽狀態。若要判斷歷史連線或外部可達性，還需要流量記錄或探測。
- `--metadata` 顯示 namespace、Pod 名稱、Pod UID。自動流程另外輸出 `inspect.json`，供腳本核對這些欄位。

### 3. 跨來源驗證

| 找什麼 | 怎麼交叉比對 |
|---|---|
| 舊 Pod 的身分 | 把 `inspect` 的 Pod UID 和 container ID 對照 [pod-before.json](sample/poc/pod-before.json)。再用同一個 Pod UID 找 [Events](sample/poc/events.json) 的排程紀錄。 |
| API 操作與應用事件 | 在 `poc-audit-timeline.tsv` 找 `poc-audit-017`，再看 [原始 stage 節錄](sample/poc/audit-pods.jsonl) 和 [應用日誌](sample/poc/application.jsonl)。`101` 紀錄串流切換。應用事件才記下合成 marker。 |
| 替換是否成功 | 用 [pod-after.json](sample/poc/pod-after.json) 核對新 UID 與 `Ready=True`，再看 [replacement-status.json](sample/poc/replacement-status.json) 的 `marker_sha256: null` 和 `artifact_exists: false`。 |

打開自動流程輸出的 `poc-timeline.tsv`，沿每列最後一欄查證據。想自己核對時間欄位與 audit stage，再跑 [PoC 跨來源練習](docs/poc-evidence.md)。

### 封存與附件從哪來

[checkpoint.tar](sample/poc/checkpoint.tar) 是依原 PoC 觀察重建的**合成教學封存**。它含可由 `checkpointctl` 解析的 CRIU 程序、FD、socket 與合成 metadata，適合靜態分析練習。原始容器記憶體、可寫層、環境變數與叢集設定留在公開套件之外。應用 marker 的 hash 從日誌與事件紀錄核對，原 PoC 記憶體的判讀保存在 [當時的摘要](sample/poc/checkpoint-summary.json)。這份教學 TAR 無法用來還原容器或重做記憶體搜尋。[封存來源與重建方式](docs/checkpoint-analysis.md#公開封存的來源與重建)

`sample/poc/` 的 JSON／JSONL 其餘檔案是原 PoC 的實測節錄，保留時間及可交叉比對的欄位，並使用一致代稱。原 PoC 叢集已拆除。`sample/` 第一層另有 [純時間線合成練習](#選做純時間線合成練習)。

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
