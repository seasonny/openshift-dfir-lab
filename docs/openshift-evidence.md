# B｜在 OpenShift 保全證據

在自己獲准操作的測試叢集，先記錄時鐘、目標 Pod 與容器身分。優先保存可能因 Pod 替換、容器重啟、日誌輪替或 Events 保留期限而消失的資料。真正事件請按應變流程決定何時隔離與修正，並記下執行時間、操作者、理由與採集缺口。

手邊只有公開樣本時，可先用 A 練習辨識證據，再用核對表走讀以下流程。 [A. 離線分析](../README.md#a-離線分析) · [即時取證核對表](review-checklist.md)

如果叢集剛建好、還沒有可採證的 Pod，可先做 C 的步驟 1 和 2，再貼上 C 印出的目標設定。做完基礎採證或 checkpoint 後，再回 C 的步驟 3 演練修正。 [建立測試工作負載](openshift-remediation.md#1-確認叢集與部署)

## 1. 指定目標並保存日誌與狀態

需要 `oc`、`jq` 及目標 namespace 的讀取權限。開一個新終端執行 `bash`。若從 C 接過來，先貼上 C 印出的三行。接著貼上整段指令。獨立執行 B 時，會使用目前的 context，並帶入目前的 namespace 作為預設。只有一個 Pod 時會先帶入該 Pod，有多個時會列出名稱供選擇。確認顯示的 API、帳號和 Pod 都正確，再輸入 `yes`。

```bash
select_evidence_target() {
  local context namespace pod api user default_namespace pods pod_info uid answer
  unset TARGET_UID
  command -v oc jq >/dev/null || return 1
  context="${CTX:-$(oc config current-context)}"
  [[ -n "$context" ]] || return 1
  api="$(oc --context="$context" whoami --show-server)" || return 1
  user="$(oc --context="$context" --server="$api" whoami)" || return 1
  printf 'Context %s\nAPI %s\n帳號 %s\n' "$context" "$api" "$user"

  namespace="${NS:-}"
  pod="${POD:-}"
  if [[ -z "$namespace" ]]; then
    default_namespace="$(oc --context="$context" config view --minify -o jsonpath='{.contexts[0].context.namespace}')" || return 1
    default_namespace="${default_namespace:-default}"
    IFS= read -r -p "採證 namespace [$default_namespace] " namespace || return 1
    namespace="${namespace:-$default_namespace}"
  fi
  if [[ -z "$pod" ]]; then
    pods="$(oc --context="$context" --server="$api" -n "$namespace" get pods -o json)" || return 1
    case "$(jq -r '.items | length' <<< "$pods")" in
      0) printf '此 namespace 沒有 Pod。可先做 C 的步驟 1 和 2。\n' >&2; return 1 ;;
      1) pod="$(jq -er '.items[0].metadata.name' <<< "$pods")" || return 1 ;;
      *) jq -r '.items[] | .metadata.name' <<< "$pods"
         IFS= read -r -p '請輸入要採證的 Pod 名稱 ' pod || return 1 ;;
    esac
  fi
  [[ -n "$pod" ]] || return 1
  pod_info="$(oc --context="$context" --server="$api" -n "$namespace" get pod -o json -- "$pod")" || return 1
  uid="$(jq -er '.metadata.uid' <<< "$pod_info")" || return 1
  jq -r '[.metadata.namespace, .metadata.name, .metadata.uid, (.spec.nodeName // "未排程")] | @tsv' <<< "$pod_info"
  IFS= read -r -p '確認是本輪測試 Pod，開始採證？輸入 yes 繼續 ' answer || return 1
  [[ "$answer" == yes ]] || { printf '已取消選擇。\n' >&2; return 1; }
  CTX="$context" API="$api" NS="$namespace" POD="$pod" TARGET_UID="$uid"
}
select_evidence_target
```

確認目標正確後再貼上。日誌收集涵蓋各容器。若沒有上一次容器執行紀錄，`application-previous.log.stderr` 會保留診斷訊息。

```bash
collect_evidence() {
  [[ -n "${TARGET_UID:-}" ]] || { printf '請先確認採證目標。\n' >&2; return 1; }
  umask 077
  EVIDENCE="$(mktemp -d)" || return 1
  mkdir "$EVIDENCE/captured" || return 1
  CAPTURE="$EVIDENCE/captured"
  printf '證據目錄 %s\n' "$CAPTURE"
  cluster() { oc --context="$CTX" --server="$API" "$@"; }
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
  jq -e --arg uid "$TARGET_UID" '.metadata.uid == $uid' "$CAPTURE/pod-before.json" >/dev/null || {
    printf '無法核對 Pod UID，請重新選擇目標。\n' >&2; return 1;
  }
  capture application.log workload logs "$POD" --all-containers --prefix --timestamps
  capture application-previous.log workload logs "$POD" --all-containers --prefix --timestamps --previous
  capture events.json workload get events -o json
}
collect_evidence
```

在 `pod-before.json` 找 `metadata.uid`、`spec.nodeName`、各容器的 `containerID`／`imageID` 和狀態。用 Pod UID 對照 Events 的 involved object，避免把同名的另一個 Pod 算進來。這些讀取是分次完成的。若中途發生替換，保留各次輸出與錯誤，記下擷取範圍。

若 previous log 的 stderr 顯示 `previous terminated container ... not found`，且目標容器的 `restartCount` 為 `0`，請記錄為目前沒有可讀的上一輪日誌。保留空的輸出檔和 stderr，供接手者核對。

## 2. 取得 audit 與易揮發的容器狀態

- **Audit**。找出覆蓋案例時間窗和各控制平面來源的紀錄。若已有集中式日誌，請由管理員依事件程序匯出所需範圍。可操作控制平面日誌的管理員亦可依官方指引，用 `oc adm node-logs <control-plane-node> --path=kube-apiserver/audit.log` 取得單一來源。需要涵蓋輪替前的時間時，另外確認歸檔日誌。保留節點或匯出來源、時間窗與採集權限。將適合解析的 JSONL 副本命名為 `audit-*.jsonl`。 [OpenShift audit log 文件](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/security_and_compliance/audit-log-view)
- **容器狀態**。若事件需要程序、FD、socket 或記憶體，先請叢集管理員確認該 OCP 版本、runtime、授權與預期擷取影響，再依支援流程在替換前匯出目標容器的 checkpoint。記下 Pod UID、container ID、UTC、封存來源、擷取人與來源 SHA-256。請在受管位置保存。Checkpoint 可包含憑證、記憶體和可寫層。 [Kubelet Checkpoint API](https://kubernetes.io/docs/reference/node/kubelet-checkpoint-api/)

若可讀取叢集基礎設施資訊，使用 `oc --context="$CTX" get infrastructure cluster -o jsonpath='{.status.controlPlaneTopology}{"\n"}'` 確認拓撲。看到 `External` 且 `oc get nodes` 只列 worker 時，請向管理控制平面的團隊或服務商取得 audit，或使用既有集中式日誌。4.20.48 的外部控制平面測試中，`oc adm node-logs --role=master --path=kube-apiserver/audit.log` 結束狀態為 0，但沒有任何輸出。實際核對來源與筆數，取不到時在 `collection.txt` 記下原因與待補來源。 [OpenShift 外部控制平面文件](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/hosted_control_planes/index)

Audit policy 決定 API server 記錄哪些請求、保存到什麼層級。若有權讀取設定，可用 `oc --context="$CTX" get apiserver cluster -o jsonpath='{.spec.audit.profile}{"\n"}'` 確認 profile。上述測試叢集回報 `Default`，沒有自訂 audit 規則。指令的空輸出只能說明從該 context 沒有取得日誌，還要分別核對 policy、來源及時間窗。 [OpenShift audit policy](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/security_and_compliance/audit-log-policy-config)

請把獲准保留的 audit 與採集紀錄放進前一步的 `$CAPTURE`。若取得 checkpoint，下方的收件區塊會在複製前核對來源 SHA-256，複製後再比對兩份檔案。

還需要從叢集建立並匯出 checkpoint 時，保留本終端並記下 `$CAPTURE` 的實際路徑。執行下方指令，把印出的設定貼到 B-進階的 Bash 終端。拿到本機 TAR 與來源 SHA-256 後，回到這裡收件，再進行步驟 3。 [B-進階. 從叢集匯出容器 checkpoint](openshift-checkpoint-collection.md)

```bash
if jq -e --arg uid "$TARGET_UID" '.metadata.uid == $uid' "$CAPTURE/pod-before.json" >/dev/null; then
  printf 'CTX=%q\nAPI=%q\nNS=%q\nPOD=%q\nTARGET_UID=%q\n' "$CTX" "$API" "$NS" "$POD" "$TARGET_UID"
fi
```

從 B-進階回來時，貼上匯出步驟印出的 `CHECKPOINT` 與 `SOURCE_SHA256` 兩行，跳過輸入提示，直接執行核對區塊。若 checkpoint 由管理員另行交付，貼上下列指令，依提示輸入 TAR 路徑和另行交付的 SHA-256。沒有 checkpoint 時直接跳到步驟 3。

```bash
{
  IFS= read -er -p 'Checkpoint TAR 路徑 ' CHECKPOINT &&
  IFS= read -r -p '管理員提供的來源 SHA-256 ' SOURCE_SHA256
}
```

```bash
(
  set -euo pipefail
  : "${CHECKPOINT:?先設定 checkpoint 的路徑}"
  : "${SOURCE_SHA256:?先設定來源 SHA-256}"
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
