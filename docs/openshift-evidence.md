# B｜在 OpenShift 保全證據

在自己獲准操作的測試叢集，先記錄時鐘、目標 Pod 與容器身分。優先保存可能因 Pod 替換、容器重啟、日誌輪替或 Events 保留期限而消失的資料。真正事件請按應變流程決定何時隔離與修正，並記下執行時間、操作者、理由與採集缺口。

## 1. 指定目標並保存日誌與狀態

需要 `oc` 及該 namespace 的讀取權限。在獨立 Bash 終端執行，將前三個值換成自己的 context、namespace 與 Pod，再確認 `oc whoami` 顯示的 API 和帳號。事件處理期間，保留這份採集目錄的路徑。

```bash
CTX='你的測試叢集 context'
NS='你的測試 namespace'
POD='要保存的 Pod 名稱'

oc --context="$CTX" whoami
oc --context="$CTX" whoami --show-server
oc --context="$CTX" -n "$NS" get pod "$POD" -o wide
```

確認目標正確後再貼上。日誌收集涵蓋各容器。若沒有上一次容器執行紀錄，`application-previous.log.stderr` 會保留診斷訊息。

```bash
umask 077
EVIDENCE="$(mktemp -d)"
mkdir "$EVIDENCE/captured"
CAPTURE="$EVIDENCE/captured"
printf '證據目錄 %s\n' "$CAPTURE"
cluster() { oc --context="$CTX" "$@"; }
workload() { cluster -n "$NS" "$@"; }

{
  date -u '+UTC %Y-%m-%dT%H:%M:%SZ'
  cluster whoami
  cluster whoami --show-server
  printf 'context=%s\nnamespace=%s\npod=%s\n' "$CTX" "$NS" "$POD"
} > "$CAPTURE/collection.txt"

capture() {
  local name="$1"
  shift
  if "$@" > "$CAPTURE/$name" 2> "$CAPTURE/$name.stderr"; then
    printf 'OK %s\n' "$name"
  else
    printf '請檢查 %s.stderr\n' "$name" >&2
  fi
}
capture pod-before.json workload get pod "$POD" -o json
capture application.log workload logs "$POD" --all-containers --prefix --timestamps
capture application-previous.log workload logs "$POD" --all-containers --prefix --timestamps --previous
capture events.json workload get events -o json
```

在 `pod-before.json` 找 `metadata.uid`、`spec.nodeName`、各容器的 `containerID`／`imageID` 和狀態。用 Pod UID 對照 Events 的 involved object，避免把同名的另一個 Pod 算進來。這些讀取是分次完成的。若中途發生替換，保留各次輸出與錯誤，記下擷取範圍。

## 2. 取得 audit 與易揮發的容器狀態

- **Audit**。找出覆蓋案例時間窗和各控制平面來源的紀錄。若已有集中式日誌，請由管理員依事件程序匯出所需範圍。可操作控制平面日誌的管理員亦可依官方指引，用 `oc adm node-logs <control-plane-node> --path=kube-apiserver/audit.log` 取得單一來源。需要涵蓋輪替前的時間時，另外確認歸檔日誌。保留節點或匯出來源、時間窗與採集權限。將適合解析的 JSONL 副本命名為 `audit-*.jsonl`。 [OpenShift audit log 文件](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/security_and_compliance/audit-log-view)
- **容器狀態**。若事件需要程序、FD、socket 或記憶體，先請叢集管理員確認該 OCP 版本、runtime、授權與預期擷取影響，再依支援流程在替換前匯出目標容器的 checkpoint。記下 Pod UID、container ID、UTC、封存來源、擷取人與來源 SHA-256。請在受管位置保存。Checkpoint 可包含憑證、記憶體和可寫層。 [Kubelet Checkpoint API](https://kubernetes.io/docs/reference/node/kubelet-checkpoint-api/)

請把獲准保留的 audit 與採集紀錄放進前一步的 `$CAPTURE`。若取得 checkpoint，將以下兩個值換成實際路徑和來源的 SHA-256。在複製前先核對來源，複製後再比對兩份檔案。

```bash
(
  set -euo pipefail
  CHECKPOINT='/path/to/approved/checkpoint.tar'
  SOURCE_SHA256='管理員記錄的來源 SHA-256'
  if command -v sha256sum >/dev/null; then
    actual="$(sha256sum "$CHECKPOINT")"
  else
    actual="$(shasum -a 256 "$CHECKPOINT")"
  fi
  test "${actual%% *}" = "$SOURCE_SHA256"
  cp "$CHECKPOINT" "$CAPTURE/checkpoint.tar"
  cmp "$CHECKPOINT" "$CAPTURE/checkpoint.tar"
  printf 'checkpoint source SHA-256=%s\n' "$SOURCE_SHA256" >> "$CAPTURE/collection.txt"
)
```

若沒有 checkpoint 或 audit，仍可封存已取得的資料，並把缺口記在 `collection.txt`。

## 3. 建立封存並核對副本

本機要有 Python 3 與 tar。先確認 `$CAPTURE` 只含這次採集檔案，再貼上。下列程式會為每份檔案及最外層 TAR 建 SHA-256；校驗清單和交接紀錄應一併保存。

```bash
(
  set -euo pipefail
  if command -v sha256sum >/dev/null; then
    sha=(sha256sum)
  else
    sha=(shasum -a 256)
  fi

  cd "$CAPTURE"
  python3 - <<'PY'
from hashlib import sha256
from pathlib import Path

entries = sorted(Path(".").iterdir())
for path in entries:
    if path.is_symlink() or not path.is_file() or any(char in path.name for char in "\\\r\n"):
        raise SystemExit(f"採集目錄只接受可校驗的普通檔案：{path.name!r}")
files = [path for path in entries if path.name != "SHA256SUMS"]
with Path("SHA256SUMS").open("w") as manifest:
    for path in files:
        digest = sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        manifest.write(f"{digest.hexdigest()}  {path.name}\n")
PY
  "${sha[@]}" -c SHA256SUMS
  cd "$EVIDENCE"
  COPYFILE_DISABLE=1 tar -cf case.tar -C "$EVIDENCE" captured
  "${sha[@]}" case.tar > case.tar.sha256
  "${sha[@]}" -c case.tar.sha256
  printf '案件封存 %s/case.tar\n' "$EVIDENCE"
)
```

移交時再次驗證外層 SHA-256，記下移交時間及保管人。已取得 checkpoint 時，可依[分析自己的 checkpoint](checkpoint-analysis.md)核對並分析副本，再把結果和 audit、日誌與 Events 放在同一條時間線。要練習實際修正和服務驗收，接著做 [C OCP 修正與驗收](openshift-remediation.md)。
