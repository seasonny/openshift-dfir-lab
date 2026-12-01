# 選做｜解析自己的容器 checkpoint

使用已獲授權、由平台管理者匯出至受管分析機的測試容器 checkpoint，並取得來源紀錄的 SHA-256。Kubelet 提供 checkpoint API，容器 runtime 與 CRIU 產出封存。分析機上的 checkpointctl 讀取封存，Go CRIT 解碼其中的 CRIU 結構。原始封存可能含有應用記憶體、憑證與可寫層內容，請存放於受管位置。[Kubernetes Checkpoint API](https://kubernetes.io/docs/reference/node/kubelet-checkpoint-api/)

## 安裝分析工具

需 Go 1.26.0 或更新版本。第一次建置需能下載 Go modules。macOS 若 Go 啟用 CGO 且找不到 clang，執行 `xcrun --find clang` 確認 Apple Command Line Tools。執行檔預設放在 repo 內的 `.tools/bin/`，由 Git 忽略。[Go 安裝文件](https://go.dev/doc/install) · [checkpointctl 原始碼](https://github.com/checkpoint-restore/checkpointctl) · [Go CRIT 原始碼](https://github.com/checkpoint-restore/go-criu/tree/v8.5.0/crit)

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

把前兩個值改成已獲授權的本機檔案和來源 SHA-256。以下使用受管分析機的私人暫存空間。依照保存規範選擇暫存位置，並留存來源 hash、匯出時間與存取紀錄。

```bash
SOURCE='/path/to/checkpoint.tar'
EXPECTED_SHA256='來源紀錄的 SHA-256'
umask 077
REVIEW="$(mktemp -d)"
cp "$SOURCE" "$REVIEW/checkpoint.tar"
(
  cd "$REVIEW" || exit 1
  if command -v sha256sum >/dev/null; then
    printf '%s  checkpoint.tar\n' "$EXPECTED_SHA256" | sha256sum -c -
  else
    printf '%s  checkpoint.tar\n' "$EXPECTED_SHA256" | shasum -a 256 -c -
  fi
)
```

checksum 顯示 `OK` 後，才解析副本。使用相符版本的工具處理可信來源封存。

```bash
checkpointctl show "$REVIEW/checkpoint.tar"
checkpointctl inspect "$REVIEW/checkpoint.tar" --ps-tree --files --sockets
```

辨識封存的容器名稱與識別欄位，與採集當下保存的 Pod UID、container ID 比對。用程序樹、FD 表與 socket 識別碼確認監聽歸屬。若你另有以核准流程取出的 `pstree.img`，可以用 Go CRIT 讀取其中的 PID、PPID 與 threads：

```bash
crit-go decode -i /path/to/pstree.img
```

若 `--ps-tree-cmd` 回報 `not page-aligned`，先改用上面的基本旗標。來源的頁面大小可由 CRIU `mm-<PID>.img` 解碼後的 auxv `AT_PAGESZ`（type 6）核對。另留意架構、CRIU 格式、pages 壓縮以及增量 checkpoint 的父層。證據不足時把該欄位標成未驗證。這個流程以靜態解析為主。


## 公開封存的來源與重建

`sample/poc/checkpoint.tar` 由 repo 內的 [建置程式](../demo/build-public-checkpoint.py) 產生。程式只使用公開的舊 Pod 與摘要中的代稱和時間，加上明列的 CRIU 教學記錄。查看封存清單可見 `config.dump`、`spec.dump` 和七份 CRIU 結構。封存總表刻意只留最小靜態分析需要的資料。

要稽核產物來源，可在安裝上方的 Go CRIT 後，在 repo 根目錄重建。最後一行會用已發布的 checksum 逐檔驗證重建結果。

```bash
export PATH="$PWD/.tools/bin:$PATH"
python3 demo/build-public-checkpoint.py
(cd sample/poc && shasum -a 256 -c SHA256SUMS)
```

Linux 只裝了 GNU coreutils 時，最後一行可替換成 `(cd sample/poc && sha256sum -c SHA256SUMS)`。
