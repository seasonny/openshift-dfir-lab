# C｜在 OpenShift 演練修正與驗收

這是獨立的修正演練，會新建測試 project 和單副本應用程式。Deployment 的 `DFIR_LAB_SEED=1` 會讓測試 app 在每個新容器啟動時建立合成 marker 和暫存檔。你會先查證並保存舊 Pod，再移除這個設定，觀察 Deployment 建立新 Pod。請從 repo 根目錄先執行 `bash`，在這個 Bash 終端逐段執行並核對預期結果。若要在修改前補做案件採證與封存，可在本頁步驟 2 後接 B。 [B. OCP 案件採證與封存](openshift-evidence.md)

## 1. 確認叢集與部署

準備與叢集相容的 `oc`、Python 3、jq。帳號需能建立測試 project，在其中建立 Deployment、ConfigMap、ServiceAccount 和 Service，更新 Deployment，查讀 Pod、Events、EndpointSlice，並執行 Pod logs 和 exec。若要自行清理，也需要刪除本次 project 的權限。Worker 必須能拉取 [workload.yaml](../demo/workload.yaml) 固定的公開 UBI Python 映像。新 project 只用於本次演練，Service 沒有公開 Route。 [OpenShift Deployment 文件](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/building_applications/deployments)

直接貼上整段。指令會從目前的 context 取得 API 和帳號。看到正確的測試叢集後輸入 `yes`，才會建立 project。想切換叢集時，先取消，再用 `oc config use-context` 切換後重貼。

```bash
set -euo pipefail
command -v oc python3 jq >/dev/null
CONTEXT="$(oc config current-context)"
POC_API="$(oc --context="$CONTEXT" whoami --show-server)"
lab_oc() { oc --context="$CONTEXT" --server="$POC_API" "$@"; }
LAB_USER="$(lab_oc whoami)"

NS="dfir-lab-$(date -u +%Y%m%d%H%M%S)"
{
  printf 'Context %s\nAPI %s\n帳號 %s\n測試 project %s\n' \
    "$CONTEXT" "$POC_API" "$LAB_USER" "$NS"
  if IFS= read -r -p '確認在這座測試叢集部署？輸入 yes 繼續 ' answer && [[ "$answer" == yes ]]; then
    lab_oc new-project "$NS"
    lab_oc -n "$NS" create configmap incident-app-code --from-file=app.py=demo/app.py
    lab_oc -n "$NS" apply -f demo/workload.yaml
    lab_oc -n "$NS" rollout status deployment/incident-app --timeout=180s
    lab_oc -n "$NS" get pods -l app=incident-app
  else
    printf '已取消部署。\n' >&2
    exit 1
  fi
}
```

應看到一個 `1/1 Running` Pod。若卡在 `Pending` 或 `ImagePullBackOff`，先查 `lab_oc -n "$NS" get events --sort-by=.lastTimestamp`。確認排程、映像存取及叢集架構後再繼續。若同名 project 已存在，等一秒並重新產生名稱。

`oc new-project` 會切換目前 project。下文的 `lab_oc` 仍使用部署前記下的 context 和 API，每次 workload 操作也都指定 `$NS`。

## 2. 先保存舊 Pod 證據

用 Python 查 Pod 內部的 `/status`。此查詢經 `oc exec` 執行，叢集 audit 若涵蓋該操作，會記錄你這次診斷請求。

```bash
umask 077
CASE="$(mktemp -d)"
printf '證據位置 %s\n' "$CASE"

lab_status() {
  lab_oc -n "$NS" exec "$1" -c app -- python3 -c \
    'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8080/status", timeout=5).read().decode())'
}
lab_single_pod() {
  lab_oc -n "$NS" get pods -l app=incident-app -o json |
    jq -er '[.items[] | select(.metadata.deletionTimestamp == null)] |
            if length == 1 then .[0].metadata.name else error("預期一個未終止 Pod") end'
}

OLD_POD="$(lab_single_pod)"
lab_oc -n "$NS" get deployment incident-app -o yaml > "$CASE/deployment-before.yaml"
lab_oc -n "$NS" get pod "$OLD_POD" -o json > "$CASE/pod-before.json"
lab_oc -n "$NS" logs "$OLD_POD" -c app --timestamps > "$CASE/application-before.log"
lab_status "$OLD_POD" > "$CASE/status-before.json"
jq -e --arg pod "$OLD_POD" \
  '.hostname == $pod and (.marker_sha256 | type == "string") and .artifact_exists == true' \
  "$CASE/status-before.json"
```

看 `deployment-before.yaml` 的 `DFIR_LAB_SEED`、`pod-before.json` 的 `metadata.uid` 和 `containerStatuses`、`application-before.log` 的 `synthetic_marker_seeded`。實際事件應依應變流程同步保存相關 audit、應用紀錄、映像 digest 與必要的採集證據，並記下 UTC 時間與來源。

本演練以固定 marker 示範來源設定在每個新容器啟動時如何生效。原 PoC 的日誌和摘要則來自 `POST /incident` 當下產生的隨機 marker。 [原 PoC 的 marker 比對](poc-evidence.md#2-自己比對應用日誌與事件的-marker-sha-256)

想把這個 Pod 用於 B 或 B-進階，請先停在這裡。執行下方 `printf`，把印出的三行設定貼到執行 B 的另一個 Bash 終端。保留本終端，等採證完成再回來修正。 [B 的基礎採證](openshift-evidence.md#1-指定目標並保存日誌與狀態)

```bash
printf 'CTX=%q\nNS=%q\nPOD=%q\n' "$CONTEXT" "$NS" "$OLD_POD"
```

## 3. 修正來源設定並驗收

移除測試 Deployment 的 seed 設定會改變 Pod template，觸發 rolling update。如果直接刪舊 Pod，原設定會讓下一個 Pod 再次建立 marker。在 GitOps 管理的環境，應先把同一項修正送進管理 Deployment 的來源 repo，再由正常發布流程套用。

```bash
lab_oc -n "$NS" set env deployment/incident-app DFIR_LAB_SEED-
lab_oc -n "$NS" rollout status deployment/incident-app --timeout=180s
lab_oc -n "$NS" wait --for=delete "pod/$OLD_POD" --timeout=120s

NEW_POD="$(lab_single_pod)"
lab_oc -n "$NS" get pod "$NEW_POD" -o json > "$CASE/pod-after.json"
lab_status "$NEW_POD" > "$CASE/status-after.json"

OLD_UID="$(jq -er .metadata.uid "$CASE/pod-before.json")"
jq -e --arg old "$OLD_UID" \
  '.metadata.uid != $old and any(.status.conditions[]; .type == "Ready" and .status == "True")' \
  "$CASE/pod-after.json"
jq -e --arg pod "$NEW_POD" \
  '.hostname == $pod and .marker_sha256 == null and .artifact_exists == false' \
  "$CASE/status-after.json"

lab_oc -n "$NS" get endpointslices -l kubernetes.io/service-name=incident-app -o json |
  jq -e --arg pod "$NEW_POD" \
    'any(.items[].endpoints[]?; .targetRef.name == $pod and .conditions.ready == true)'
```

三個驗收應一致通過。新 Pod 有新 UID 且 Ready。容器內的 `/status` 確認合成狀態清除，Service 的 EndpointSlice 列出新 Pod 為 ready endpoint。這兩項分別檢查容器本機回應與 Service 的端點清單。正式事件的實際用戶端驗收另見步驟 4。若最後一項短暫回傳 `false`，等幾秒後再查 EndpointSlice，確認 selector 與 readiness probe。

可再從測試 namespace 內透過 Service DNS 名稱發一個 HTTP 請求，練習區分「端點已就緒」和「請求真的抵達應用」。此例用新 Pod 當測試用戶端。

```bash
lab_oc -n "$NS" exec "$NEW_POD" -c app -- python3 -c \
  'from urllib.request import urlopen; print(urlopen("http://incident-app:8080/healthz", timeout=5).read().decode())' \
  > "$CASE/service-health-after.json"
jq -e '.status == "ok"' "$CASE/service-health-after.json"
```

## 4. 對照你自己的事件

- **保全與範圍**。先確認受影響的 namespace、工作負載及時間範圍。保留舊 UID、container ID、映像 digest、事件與日誌。依應變程序決定流量隔離、權限撤除和 checkpoint 採集的先後。
- **修正根因**。依證據處理配置錯誤、失陷憑證、過度授權或不可信的映像。把修正寫入實際管理這個工作負載的來源，正常發布到新 Pod。
- **驗收服務**。檢查 rollout、新 Pod UID、Service／EndpointSlice 和 Route。從實際用戶端做功能與交易測試，如果服務使用持久資料，再核對資料完整性及相容性。記下何時可恢復流量以及後續觀察的指標。

若有本輪 audit JSONL，將檔名設為 `audit-*.jsonl`，可在本機執行 `bash demo/audit-timeline.sh "$CASE" > "$CASE/audit-timeline.tsv"`。對照本輪 namespace、Pod 名、時間和請求的 actor。原始輸出與 checkpoint 依核准的證據保管流程保存。可用 [原 PoC 的公開證據](poc-evidence.md) 對照一次實測案例。

## 5. 清理本次測試 project

確認證據已保存、`NS` 是步驟 1 建立的測試 project，且可以刪除其中資源時，再執行。這個 project 若也用於 B-進階，先完成該輪節點 TAR 的保管或清理。 [B-進階的收尾](openshift-checkpoint-collection.md#6-收集-audit-並完成封存)

```bash
printf '準備清理測試 project %s\n' "$NS"
lab_oc delete project "$NS"
```

若目前的 context 還停在本輪測試 project，可以用 `oc config use-context "$CONTEXT"` 回到部署前的 context。
