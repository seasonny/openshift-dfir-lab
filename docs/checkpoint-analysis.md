# 選做｜解析自己的容器 checkpoint

使用已獲授權、由平台管理者匯出至受管分析機的測試容器 checkpoint，並取得來源紀錄的 SHA-256。Kubelet 提供 checkpoint API，容器 runtime 與 CRIU 產出封存。分析機上的 checkpointctl 讀取封存，Go CRIT 解碼其中的 CRIU 結構。原始封存可能含有應用記憶體、憑證與可寫層內容，請存放於受管位置。[Kubernetes Checkpoint API](https://kubernetes.io/docs/reference/node/kubelet-checkpoint-api/)

## 安裝分析工具

需 Go 1.26.0 或更新版本。第一次建置需能下載 Go modules。macOS 若 Go 啟用 CGO 且找不到 clang，執行 `xcrun --find clang` 確認 Apple Command Line Tools。執行檔預設放在 repo 內的 `.tools/bin/`，由 Git 忽略。 [Go 安裝文件](https://go.dev/doc/install) · [checkpointctl 原始碼](https://github.com/checkpoint-restore/checkpointctl) · [Go CRIT 原始碼](https://github.com/checkpoint-restore/go-criu#crit)

```bash
mkdir -p .tools/bin
GOBIN="$PWD/.tools/bin" go install github.com/checkpoint-restore/checkpointctl@v1.7.0
GOBIN="$PWD/.tools/bin" go install github.com/checkpoint-restore/go-criu/v8/crit/cmd@v8.5.0
mv .tools/bin/cmd .tools/bin/crit-go
export PATH="$PWD/.tools/bin:$PATH"
command -v checkpointctl crit-go
```

若下載時出現 `lookup proxy.golang.org: no such host`，請在可連 Go module proxy 的環境先完成建置。換終端後重新設定 PATH。Go CRIT 安裝時的名稱是 `cmd`，上面的 `mv` 會將它改名。

## 核對並分析副本

在 Bash 直接貼上下列指令，依提示輸入已獲授權的本機 TAR 路徑和來源方另行提供的 SHA-256。核對成功後才會設定 `$REVIEW`。以下使用受管分析機的私人暫存空間，請留存來源 hash、匯出時間與存取紀錄。

```bash
verify_checkpoint_copy() {
  local source expected_sha256 review
  unset REVIEW
  IFS= read -er -p 'Checkpoint TAR 路徑 ' source || return 1
  IFS= read -r -p '來源方提供的 SHA-256 ' expected_sha256 || return 1
  [[ -f "$source" && "$expected_sha256" =~ ^[[:xdigit:]]{64}$ ]] || {
    printf '請確認 TAR 路徑和 64 位 SHA-256。\n' >&2; return 1;
  }
  umask 077
  review="$(mktemp -d)" || return 1
  cp "$source" "$review/checkpoint.tar" || return 1
  (
    cd "$review" || exit 1
    if command -v sha256sum >/dev/null; then
      printf '%s  checkpoint.tar\n' "$expected_sha256" | sha256sum -c -
    else
      printf '%s  checkpoint.tar\n' "$expected_sha256" | shasum -a 256 -c -
    fi
  ) || return 1
  REVIEW="$review"
  printf '已核對的分析副本 %s\n' "$REVIEW"
}
verify_checkpoint_copy
```

checksum 顯示 `OK` 後，才解析副本。使用相符版本的工具處理可信來源封存。

```bash
if [[ -n "${REVIEW:-}" ]]; then
  checkpointctl show "$REVIEW/checkpoint.tar" &&
    checkpointctl inspect "$REVIEW/checkpoint.tar" --ps-tree --files --sockets
fi
```

辨識封存的容器名稱與識別欄位，與採集當下保存的 Pod UID、container ID 比對。用程序樹、FD 表與 socket 識別碼確認監聽歸屬。若要讀標準 CRIU 封存中的 PID、PPID 與 threads，可以從剛核對的副本取出程序樹，再用 Go CRIT 解碼。

```bash
if [[ -n "${REVIEW:-}" ]]; then
  tar -xOf "$REVIEW/checkpoint.tar" checkpoint/pstree.img > "$REVIEW/pstree.img" &&
    crit-go decode -i "$REVIEW/pstree.img"
fi
```

若 `--ps-tree-cmd` 回報 `not page-aligned`，先改用上面的基本旗標。來源的頁面大小可由 CRIU `mm-<PID>.img` 解碼後的 auxv `AT_PAGESZ`（type 6）核對。另留意架構、CRIU 格式、pages 壓縮以及增量 checkpoint 的父層。證據不足時把該欄位標成未驗證。這個流程以靜態解析為主。

## 原 PoC 實例：從記憶體 marker 對回 PID 1 的虛擬位址

原 PoC 的測試 app 收到 `POST /incident` 後，產生隨機 marker 並寫入自身程序的記憶體，將 marker 的 SHA-256 記入應用日誌與事件回應。採證後，原 PoC 在私有分析環境使用 `correlate-offline.py`，在原始 checkpoint 的分析副本上離線搜尋當時保存的位元組。這支歷史腳本沒有放進公開 Lab，下面保留它當時產生的數值和換算過程，供讀者理解結果。公開的 `sample/poc/checkpoint.tar` 無法重新執行這段搜尋。

1. **找到候選 marker 並核對 SHA-256**。腳本由 `pagemap-1.img` 的 `pages_id: 1` 找到 `pages-1.img`，搜尋符合 `DFIR_MEMORY_` 後接 48 個小寫十六進位字元的位元組。這次命中從檔案偏移 `0x32d0f0`（3,330,288 bytes）開始。對這段 marker 算出的 SHA-256 是 `c6083ada36c8ddfd99d6ec3a263b89fcfdfea523335cc19baa8d3a5de13e0f3c`，與 [應用事件紀錄 `incident.json`](../sample/poc/incident.json) 一致。這個 SHA-256 對應的是 marker 本身，封存檔的完整性由前面的 TAR 校驗確認。
2. **找出偏移所在的頁面區段**。`mm-1.img` 的 `AT_PAGESZ` 顯示來源每頁為 4,096 bytes。依 `pagemap-1.img` 的順序累加，命中區段之前有 811 頁，因此該區段在 `pages-1.img` 從 `811 × 4096 = 0x32b000` 開始。這筆映射有 3 頁，對應的虛擬起點是 `0x7fcfa4ad4000`。檔案偏移 `0x32d0f0` 落在這 3 頁內，距區段開頭 `0x20f0` bytes。
3. **換算並核對虛擬位址**。將區段內偏移加到虛擬起點，得到 `0x7fcfa4ad4000 + (0x32d0f0 - 0x32b000) = 0x7fcfa4ad60f0`。這個位址落在容器內 PID 1 當時的虛擬記憶體區域（VMA）`[0x7fcfa4a42000, 0x7fcfa4b42000)`。

公開 Lab 可用上面的數值重算位址，並在 [checkpoint 摘要](../sample/poc/checkpoint-summary.json) 查看原 PoC 的 `marker_hash_matches: true`。公開教學 TAR 未包含原始記憶體頁，兩份公開紀錄的 hash 比對方式見 [PoC 跨來源驗證](poc-evidence.md#2-自己比對應用日誌與事件的-marker-sha-256)。

## 公開封存的來源與重建

`sample/poc/checkpoint.tar` 由 repo 內的 [建置程式](../demo/build-public-checkpoint.py) 產生。程式只使用公開的舊 Pod 與摘要中的代稱和時間，加上明列的 CRIU 教學記錄。查看封存清單可見 `config.dump`、`spec.dump` 和七份 CRIU 結構。封存總表刻意只留最小靜態分析需要的資料。

要稽核產物來源，可在安裝上方的 Go CRIT 後，在 repo 根目錄重建。建置程式會覆寫 `sample/poc/checkpoint.tar`。若要保留下載時的 TAR，可先複製 repo 再重建。最後一行會用已發布的 checksum 逐檔驗證重建結果。

```bash
export PATH="$PWD/.tools/bin:$PATH"
python3 demo/build-public-checkpoint.py && (
  cd sample/poc || exit 1
  if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
  else
    shasum -a 256 -c SHA256SUMS
  fi
)
```
