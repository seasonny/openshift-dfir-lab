# B-進階｜在 OCP 建立 checkpoint 並保全證據

需要從叢集匯出容器 checkpoint 時，在 B 的基礎採證後接著做本頁。由平台管理員核准限定 worker 的臨時權限，呼叫 Checkpoint API、匯出並核對 TAR，趁目標 Pod 還在時用 `checkpointctl` 核對身分。完成後，將 checkpoint 與操作紀錄交回 B 封存。 [B. OCP 案件採證與封存](openshift-evidence.md)

這不是一般 namespace 使用者可以自行完成的操作。建立 `ClusterRole`、呼叫 Node proxy 和使用 `oc debug` 都需要平台管理員依組織流程核准。Checkpoint 可能包含程序記憶體、憑證和可寫層，請先確認保存範圍與存取控制。[Kubelet Checkpoint API](https://kubernetes.io/docs/reference/node/kubelet-checkpoint-api/)

## 先看懂請求鏈

這個流程的核心是透過 Kubernetes API 建立 checkpoint，不是先登入 worker 再在節點上執行 checkpoint 指令：

![Checkpoint API 資料流](assets/checkpoint-api-flow.png)

這張圖把 API server、Node proxy、kubelet、CRI-O／CRIU、worker 上的 TAR 和本機分析副本串在一起。可開啟[互動版流程圖](assets/checkpoint-api-flow.html)放大查看。圖中的 OCP 版本是原 PoC 的 4.20.46，請求鏈和本頁實測的 4.20.48 相同，實際授權和 timeout 仍以本輪輸出為準。

1. `oc create --raw` 把請求送到 API server 的 Node proxy，URL 指向目標 worker、namespace、Pod 和容器。
2. API server 先檢查操作者是否能使用 Node proxy，然後把請求轉送給該 worker 的 kubelet。
3. kubelet 再檢查被代理的身分是否有 `create nodes/checkpoint`，並要求 CRI-O／CRIU 在 worker 上建立 TAR。
4. `oc debug node/...` 只在建立成功後讀取 worker 上的 TAR、計算來源 hash 和複製檔案。它用於匯出與驗證，不是建立 checkpoint 的 API。
5. `checkpointctl` 在本機讀取複製出的 TAR，核對 Pod UID、container ID、程序、FD 和 socket。

因此會有兩層 RBAC。執行 `oc` 的帳號需要 API server 的 Node proxy 權限，API server 轉送的代理身分還需要指定 worker 的 `nodes/checkpoint` 權限。若第二層原本已獲授權，可以跳過臨時 `ClusterRole`，仍要保留授權查詢和操作紀錄。下面的長腳本把目標固定、UID 核對、兩層授權、API timeout、來源與副本 hash、撤權和交接紀錄放在一起，避免把另一個同名 Pod 或未核對的 TAR 帶進案件。

## 先確認範圍和權限

- 使用測試叢集、測試 namespace 和指定的單一工作負載節點。只有一個 worker 也能採 checkpoint。外部控制平面的 API audit 要另外從管理端取得。 [B 的 audit 採集](openshift-evidence.md#2-取得-audit-與易揮發的容器狀態)
- 平台管理員確認 OCP 版本、CRI-O、crun、CRIU 和 Checkpoint API 支援狀態。
- 平台管理員確認 API server proxy 使用的授權身分。原 PoC 使用 `system:kube-apiserver`，這不是可直接套用到所有環境的固定值。
- 已核准暫時的 `nodes/checkpoint` 權限和必要的 `oc debug` 權限。
- 已決定 evidence 目錄、操作者、UTC 時間和保存期限。
- 本機備妥 `oc`、`jq`、`sha256sum` 或 `shasum`，以及 `checkpointctl`。若尚未安裝 `checkpointctl`，可沿用 A 的安裝步驟。 [A 的工具安裝](../README.md#1-下載並安裝)

如果其中一項無法確認，先保存可取得的 Pod、log、Events 和 audit，將 checkpoint 列成證據缺口。不要用廣泛的 `cluster-admin` 取代未確認的最小權限設計。

## 1. 固定目標並保存現場

先依 B 的步驟 1 保存 Pod 與周邊證據，再複製 B 的步驟 2 印出的設定。本頁請另開終端，從 repo 根目錄執行 `bash` 後直接貼上。 [B 的基礎採證](openshift-evidence.md#1-指定目標並保存日誌與狀態) · [B 的目標交接](openshift-evidence.md#2-取得-audit-與易揮發的容器狀態)

下方指令會核對 Pod UID 是否和 B 相同，並另建 `$EVIDENCE` 保留 checkpoint 紀錄。只有一個容器時會自動選取，多容器時會列出名稱，請選擇本輪要採集的執行中容器。指令失敗會結束這層 Bash，回到原本的 shell。

```bash
set -euo pipefail
umask 077
: "${TARGET_UID:?請先貼上 B 印出的目標設定}"
test "$(oc --context="$CTX" whoami --show-server)" = "$API"
EVIDENCE="$(mktemp -d)"
printf 'Checkpoint 採集目錄 %s\n' "$EVIDENCE"
oc --context="$CTX" --server="$API" -n "$NS" get pod "$POD" -o json > "$EVIDENCE/pod-before.json"
NODE="$(jq -er '.spec.nodeName' "$EVIDENCE/pod-before.json")"
POD_UID="$(jq -er '.metadata.uid' "$EVIDENCE/pod-before.json")"
if [[ "$POD_UID" != "$TARGET_UID" ]]; then
  printf 'Pod UID 已變更，請回 B 重新採證。\n' >&2
  exit 1
fi
{
  if [[ "$(jq '.spec.containers | length' "$EVIDENCE/pod-before.json")" == 1 ]]; then
    CONTAINER="$(jq -er '.spec.containers[0].name' "$EVIDENCE/pod-before.json")"
  else
    jq -r '.spec.containers[].name' "$EVIDENCE/pod-before.json"
    IFS= read -r -p '要採集的容器名稱 ' CONTAINER
  fi
}
CONTAINER_ID="$(jq -er --arg name "$CONTAINER" \
  '.status.containerStatuses[] | select(.name == $name and .state.running != null) | .containerID' \
  "$EVIDENCE/pod-before.json")"
printf '已選取容器 %s\n' "$CONTAINER"
CHECKPOINT_URL="/api/v1/nodes/$NODE/proxy/checkpoint/$NS/$POD/$CONTAINER?timeout=60"
printf 'api=%s\nnamespace=%s\npod=%s\npod_uid=%s\nnode=%s\ncontainer_id=%s\n' \
  "$API" "$NS" "$POD" "$POD_UID" "$NODE" "$CONTAINER_ID" > "$EVIDENCE/target.txt"
```

後續的 checkpoint、audit、Events、log 和替換結果都要用 Pod UID、container ID 和 UTC 對回 `target.txt`。Pod 名稱本身不足以辨識一次執行。

若需確認節點支援狀態，平台管理員可在本輪測試 namespace 用下列指令查看。4.20.48 實測為 CRI-O 使用 `crun`、`enable_criu_support = true`、CRIU 3.19。不同環境請以實際輸出與平台支援政策為準。

```bash
oc --context="$CTX" -n "$NS" debug "node/$NODE" --quiet -- chroot /host sh -c '
  set -e
  criu --version
  crun --version | head -n 1
  crio status config | grep -E "default_runtime =|enable_criu_support ="
  df -h /var/lib/kubelet
' > "$EVIDENCE/runtime.txt" 2> "$EVIDENCE/runtime.stderr"
cat "$EVIDENCE/runtime.txt"
```

## 2. 建立限定 worker 的臨時權限

授權分兩段。你用 `oc` 呼叫 API server 時，API server 先檢查操作者的 Node proxy 權限。它轉送後，kubelet 再檢查代理身分是否有指定節點的 `create nodes/checkpoint` 權限。4.20.48 實測的 kubelet 拒絕訊息含 `user=system:kube-apiserver`。若本輪拿到的身分不同，請向平台管理員確認後才套用權限。 [Kubelet 授權屬性](https://kubernetes.io/docs/reference/access-authn-authz/kubelet-authn-authz/)

若尚未確定代理身分，可在授權前對本輪測試 Pod 發一次請求。若成功，在步驟 3 跳過「發送請求」直接核對回應路徑。若回 `403`，由管理員核對拒絕層級和 `user` 後再繼續。其他錯誤先排查原因。 [步驟 3 的 raw 請求](#3-呼叫-raw-checkpoint-api)

```bash
if oc --context="$CTX" --server="$API" --request-timeout=0 create --raw \
  "$CHECKPOINT_URL" -f /dev/null > "$EVIDENCE/baseline-response.json" \
  2> "$EVIDENCE/baseline.stderr"; then
  CHECKPOINT_RESPONSE="$EVIDENCE/baseline-response.json"
  printf '已建立 checkpoint，接著核對回應路徑。\n'
else
  cat "$EVIDENCE/baseline.stderr"
fi
```

這份 ClusterRole 將權限限在 `resourceNames` 指定的 node。若只有一個 worker，該 node 上各 namespace 的容器都在這項節點授權的範圍內。實際呼叫時仍須指定本輪 test namespace、Pod 和 container。

先用 `SubjectAccessReview` 查指定代理身分在指定 node 的授權。`oc auth can-i` 預設檢查目前操作者。貼上後，依提示輸入平台管理員確認的代理身分及群組。若管理員確認預設值正確，可以按 Enter 帶入。若代理身分已有這項權限，記錄來源後跳到步驟 3。只有 `allowed: false` 且需要臨時授權時，才繼續建立下方的 Role 和 Binding。

```bash
checkpoint_access() {
  jq -n --arg user "$SUBJECT_NAME" --arg groups "$SUBJECT_GROUPS" --arg node "$1" \
    '{apiVersion:"authorization.k8s.io/v1",kind:"SubjectAccessReview",
      spec:{user:$user,groups:[$groups | splits("[[:space:]]+") | select(length > 0)],
        resourceAttributes:{verb:"create",resource:"nodes",subresource:"checkpoint",name:$node}}}' |
    oc --context="$CTX" create -f - -o json
}
{
  IFS= read -r -p '管理員確認的代理身分 [system:kube-apiserver] ' SUBJECT_NAME
  SUBJECT_NAME="${SUBJECT_NAME:-system:kube-apiserver}"
  IFS= read -r -p '管理員確認的群組，空格分隔 [system:authenticated] ' SUBJECT_GROUPS
  SUBJECT_GROUPS="${SUBJECT_GROUPS:-system:authenticated}"
  checkpoint_access "$NODE" > "$EVIDENCE/access-before.json"
  jq '.status' "$EVIDENCE/access-before.json"
}
```

預設值是 PoC 在 `SubjectAccessReview` 帶入的身分和群組。以下使用本輪採集目錄的隨機尾碼，避免和其他演練的 RBAC 資源重名。

```bash
jq -e '.status.allowed == false and (.status.evaluationError // "") == ""' \
  "$EVIDENCE/access-before.json" >/dev/null
ROLE="dfir-checkpoint-$(basename "$EVIDENCE" | tr '[:upper:]' '[:lower:]')"
ROLE_CREATED=0
BINDING_CREATED=0
cleanup_checkpoint_rbac() {
  local result=0
  if (( BINDING_CREATED )); then
    if oc --context="$CTX" delete clusterrolebinding "$ROLE" --ignore-not-found; then
      BINDING_CREATED=0
    else
      result=1
    fi
  fi
  if (( ROLE_CREATED )); then
    if oc --context="$CTX" delete clusterrole "$ROLE" --ignore-not-found; then
      ROLE_CREATED=0
    else
      result=1
    fi
  fi
  return "$result"
}
trap 'cleanup_checkpoint_rbac >> "$EVIDENCE/rbac-cleanup.log" 2>&1 ||
  printf "撤權失敗，請管理員檢查 %s\n" "$EVIDENCE/rbac-cleanup.log" >&2' EXIT
trap 'exit 130' INT TERM

cat > "$EVIDENCE/checkpoint-role.yaml" <<EOF
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: ${ROLE}
rules:
- apiGroups: [""]
  resources: ["nodes/checkpoint"]
  resourceNames: ["${NODE}"]
  verbs: ["create"]
EOF

oc --context="$CTX" create clusterrolebinding "$ROLE" \
  --clusterrole="$ROLE" --user="$SUBJECT_NAME" \
  --dry-run=client -o yaml > "$EVIDENCE/checkpoint-binding.yaml"
oc --context="$CTX" create -f "$EVIDENCE/checkpoint-role.yaml"
ROLE_CREATED=1
oc --context="$CTX" create -f "$EVIDENCE/checkpoint-binding.yaml"
BINDING_CREATED=1
checkpoint_access "$NODE" > "$EVIDENCE/access-granted.json"
checkpoint_access 'dfir-nonexistent-node.invalid' > "$EVIDENCE/access-other-node.json"
jq -e '.status.allowed == true' "$EVIDENCE/access-granted.json"
jq -e '.status.allowed == false' "$EVIDENCE/access-other-node.json"
```

第二個檢查用不存在的 node 名驗證授權範圍，只有授權查詢，單一 worker 也能做。如果目標節點的授權剛建立，API server 的結果和 kubelet 快取可能暫時不同。保留錯誤，先核對拒絕的代理身分和 kubelet 的 `cacheUnauthorizedTTL`，有把握後再試。

## 3. 呼叫 raw Checkpoint API

若還沒有成功回應，先發送請求。若剛做過授權前的 `403` 測試，先等 kubelet 的 `cacheUnauthorizedTTL` 過期。下面的設定查詢可以先執行，以本輪實際值為準。

```bash
CHECKPOINT_RESPONSE="$EVIDENCE/checkpoint-response.json"
if ! oc --context="$CTX" --server="$API" --request-timeout=0 create --raw \
  "$CHECKPOINT_URL" -f /dev/null > "$CHECKPOINT_RESPONSE" \
  2> "$EVIDENCE/checkpoint.stderr"; then
  cat "$EVIDENCE/checkpoint.stderr"
fi
```

只有成功後才核對回應路徑，確定名稱、namespace 和容器都對應本輪目標。若確認可以重試，先把上一次的輸出和 stderr 另存，保留各次的時間與結果。

```bash
cat "$CHECKPOINT_RESPONSE"
CHECKPOINT_PATH="$(jq -er '.items | if length == 1 then .[0] else error("預期一個 checkpoint path") end' \
  "$CHECKPOINT_RESPONSE")"
case "$CHECKPOINT_PATH" in
  /var/lib/kubelet/checkpoints/checkpoint-"${POD}_${NS}-${CONTAINER}-"*.tar) ;;
  *) echo "非預期的 checkpoint path：$CHECKPOINT_PATH" >&2; exit 1 ;;
esac
test "${CHECKPOINT_PATH#/var/lib/kubelet/checkpoints/}" = "${CHECKPOINT_PATH##*/}"
```

保留 `checkpoint.stderr`。`403` 先看是哪一層拒絕，以及回報的 `user` 和 subresource。`404` 先檢查 URL 仍含 `?timeout=60`、這條 raw 指令仍用 `--request-timeout=0`。4.20.48 實測把一般的 `--request-timeout=90s` 套到 raw 請求就會回 `404`，恢復上方寫法後成功。Runtime 或 CRIU 錯誤則查 kubelet、CRI-O 和節點支援狀態。

若步驟 2 有建立臨時資源，拿到回應後即可撤權。後續匯出使用的是管理員的 `oc debug` 權限。

```bash
cleanup_checkpoint_rbac >> "$EVIDENCE/rbac-cleanup.log" 2>&1
REMAINING_BINDING="$(oc --context="$CTX" get clusterrolebinding "$ROLE" --ignore-not-found -o name)"
REMAINING_ROLE="$(oc --context="$CTX" get clusterrole "$ROLE" --ignore-not-found -o name)"
test -z "$REMAINING_BINDING"
test -z "$REMAINING_ROLE"
printf '本輪 ClusterRoleBinding 和 ClusterRole 已確認不存在\n' >> "$EVIDENCE/rbac-cleanup.log"
date -u '+%Y-%m-%dT%H:%M:%SZ' > "$EVIDENCE/rbac-revoked.utc"
checkpoint_access "$NODE" > "$EVIDENCE/access-revoked.json"
jq -e '.status.allowed == false' "$EVIDENCE/access-revoked.json"
```

`SubjectAccessReview` 已回 `false` 時，kubelet 仍可能沿用先前允許的結果。4.20.48 測試節點的 `cacheAuthorizedTTL` 為 5 分鐘，`cacheUnauthorizedTTL` 為 30 秒。平台管理員可用下面的指令核對本輪實際值。若要實測端點撤權，先等待本輪允許快取過期，再對仍存在的測試 Pod 驗證 `403`。立刻重試可能多產生一份 checkpoint TAR。 [Kubelet 快取設定](https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/#kubeletwebhookauthorization)

```bash
oc --context="$CTX" --server="$API" get --raw "/api/v1/nodes/$NODE/proxy/configz" |
  jq '.kubeletconfig.authorization.webhook'
```

## 4. 匯出並核對 checkpoint

`oc debug` 會在 worker 上建立暫時的高權限 debug Pod。平台管理員要先核准這個動作，並把操作者和時間記入 evidence。二進位 TAR 必須獨立重導：

```bash
oc --context="$CTX" -n "$NS" debug "node/$NODE" --quiet -- chroot /host sha256sum "$CHECKPOINT_PATH" \
  > "$EVIDENCE/source-before.txt" 2> "$EVIDENCE/source-before.stderr"
oc --context="$CTX" -n "$NS" debug "node/$NODE" --quiet -- chroot /host cat "$CHECKPOINT_PATH" \
  > "$EVIDENCE/checkpoint.tar" 2> "$EVIDENCE/export.stderr"
oc --context="$CTX" -n "$NS" debug "node/$NODE" --quiet -- chroot /host sha256sum "$CHECKPOINT_PATH" \
  > "$EVIDENCE/source-after.txt" 2> "$EVIDENCE/source-after.stderr"

BEFORE_SHA="$(awk 'NR == 1 {print $1}' "$EVIDENCE/source-before.txt")"
AFTER_SHA="$(awk 'NR == 1 {print $1}' "$EVIDENCE/source-after.txt")"
if command -v sha256sum >/dev/null; then
  LOCAL_SHA="$(sha256sum "$EVIDENCE/checkpoint.tar" | awk '{print $1}')"
else
  LOCAL_SHA="$(shasum -a 256 "$EVIDENCE/checkpoint.tar" | awk '{print $1}')"
fi
test -n "$BEFORE_SHA"
test "$BEFORE_SHA" = "$AFTER_SHA"
test "$BEFORE_SHA" = "$LOCAL_SHA"
printf 'checkpoint_sha256=%s\n' "$LOCAL_SHA" >> "$EVIDENCE/target.txt"
printf 'CHECKPOINT=%q\nSOURCE_SHA256=%q\n' "$EVIDENCE/checkpoint.tar" "$BEFORE_SHA"
```

記下最後兩行，步驟 6 回 B 時直接貼入原終端。這兩行使用 Bash 的引號格式，路徑含空格也可照貼。

在 Pod 還存在時完成第一次離線解析：

```bash
export PATH="$PWD/.tools/bin:$PATH"
checkpointctl show "$EVIDENCE/checkpoint.tar" | tee "$EVIDENCE/checkpoint-show.txt"
checkpointctl inspect --ps-tree --files --sockets --metadata \
  "$EVIDENCE/checkpoint.tar" | tee "$EVIDENCE/checkpoint-inspect.txt"
checkpointctl inspect --ps-tree --files --sockets --metadata --format json \
  "$EVIDENCE/checkpoint.tar" > "$EVIDENCE/checkpoint-inspect.json"
jq -e --arg uid "$POD_UID" --arg pod "$POD" --arg ns "$NS" --arg id "${CONTAINER_ID#*://}" \
  'length == 1 and (.[0] | .id == $id and .metadata.pod_name == $pod
    and .metadata.kubernetes_namespace == $ns
    and .metadata.annotations["io.kubernetes.pod.uid"] == $uid)' \
  "$EVIDENCE/checkpoint-inspect.json"
```

最後一條應回 `true`。Pod JSON 的容器 ID 可能帶有 `cri-o://` 前綴，`checkpointctl` 顯示的是前綴後的 ID。身分通過後再閱讀 PID、FD 和 socket，並與 application log、Events 和 audit 放入同一條時間線。這一步讀取 checkpoint 保存的狀態。

若目標是 C 建立的測試 app，可用 `status-before.json` 的 `marker_sha256` 核對記憶體頁裡找到的已知教學 marker。它是 app 啟動時載入的固定內容，可能在同一程序命中多次。想練習以頁面映射換算虛擬位址，可以先看原 PoC 的實數範例。 [原 PoC 位址換算實例](checkpoint-analysis.md#原-poc-實例從記憶體-marker-對回-pid-1-的虛擬位址)

## 5. 替換前再次確認現場

```bash
oc --context="$CTX" -n "$NS" get pod "$POD" -o json > "$EVIDENCE/pod-before-replacement.json"
jq -e --arg uid "$POD_UID" --arg container "$CONTAINER" --arg id "$CONTAINER_ID" \
  '.metadata.uid == $uid and
    any(.status.containerStatuses[]; .name == $container and .containerID == $id)' \
  "$EVIDENCE/pod-before-replacement.json"
```

若本輪安排替換同一個工作負載，先確認 checkpoint hash、`checkpointctl` 識別欄位和目前的 Pod UID、container ID 都相符。同一個 Pod 內的容器可能已重啟，所以也要核對 container ID。若這個 Pod 來自 C 的步驟 1 和 2，可回 C 的原終端從步驟 3 繼續。替換後保存新 Pod JSON、Ready condition、Service／EndpointSlice 和應用狀態，再用新舊 UID 對照 audit。 [C 的修正與驗收](openshift-remediation.md#3-修正來源設定並驗收)

## 6. 收集 audit 並完成封存

核對採集期間建立的臨時資源已移除，保存撤權結果及端點測試紀錄。由管理員依 OCP 版本和保存政策取得控制平面 audit，涵蓋事件、checkpoint 請求、匯出、撤權及本輪若有執行的替換。外部控制平面無法從 worker 取得這份 audit 時，請把待補來源記入 `collection.txt`。保留 Node proxy 和 RBAC 操作，並把來源、節點和時間窗一併記錄。 [B 的 audit 採集](openshift-evidence.md#2-取得-audit-與易揮發的容器狀態)

回到 B 的原終端，貼上步驟 4 印出的 `CHECKPOINT` 和 `SOURCE_SHA256`，再執行 B 步驟 2 的校驗收件。若採用本頁建立的專用採集目錄，確認其中的紀錄都獲准納入案件後，可貼上這段匯入 checkpoint 操作紀錄。檔名前綴保留來源，避免蓋掉 B 先前取得的 `pod-before.json`。Audit JSONL 請依 B 的規則另行收件。最後用 B 的步驟 3 建立逐檔 `SHA256SUMS` 和案件 TAR。 [B 的 checkpoint 收件步驟](openshift-evidence.md#2-取得-audit-與易揮發的容器狀態)

```bash
(
  set -euo pipefail
  CHECKPOINT_DIR="$(dirname "${CHECKPOINT:?先貼上匯出的 checkpoint 路徑}")"
  : "${CAPTURE:?請回到 B 的原終端}"
  for artifact in "$CHECKPOINT_DIR"/*; do
    case "${artifact##*/}" in
      checkpoint.tar|audit-*.jsonl) continue ;;
    esac
    if [[ -f "$artifact" && ! -L "$artifact" ]]; then
      destination="$CAPTURE/checkpoint-${artifact##*/}"
      if [[ -e "$destination" || -L "$destination" ]]; then
        cmp "$artifact" "$destination"
      else
        cp "$artifact" "$destination"
      fi
    fi
  done
)
```

封存與校驗完成後，依保管政策處理節點上的 TAR。若管理員核准清理，只針對本輪 API 回應已核對的路徑，並記錄處理結果。若本輪借用 C 的測試 project，先完成仍需該 namespace 的作業，再清理 project。 [C 的測試 project 清理](openshift-remediation.md#5-清理本次測試-project)

撤權、hash、時間窗或原始錯誤任一項缺失，都要在案件摘要中列為限制，不要標記成完整取證。
