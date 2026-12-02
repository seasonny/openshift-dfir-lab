# 即時叢集取證流程核對表

這份清單可先用來走讀採證步驟。無叢集時，可用公開 PoC 的資料練習身分核對、時間線與封存校驗。權限、節點匯出、替換和撤權等項目標為待實測。只做 B 基礎採證時，checkpoint 專屬項目可標為不適用。 [B. OCP 案件採證與封存](openshift-evidence.md) · [B-進階. 從叢集匯出容器 checkpoint](openshift-checkpoint-collection.md) · [PoC 跨來源驗證](poc-evidence.md)

## 執行前

- [ ] 已取得事件負責人同意，並確認只操作測試工作負載。
- [ ] 已保存 UTC 開始時間、API server、操作者、namespace、Pod UID、container ID、imageID 與 node。
- [ ] 若要匯出 checkpoint，已確認 `oc debug node` 的權限、SCC（Security Context Constraints）及節點可用性。若無法使用，請由平台管理員確認核准的採集方式。
- [ ] 若要匯出 checkpoint，已確認 API server 到 kubelet 的實際授權身分。`system:kube-apiserver` 是原 PoC 的身分，需按本輪叢集確認。
- [ ] 已確認控制平面是否對目前 context 可見。外部控制平面的 audit 已有管理端來源，或已列為待補。

## 採集與保全

- [ ] 先保存 Pod、Events、目前 log、`--previous` log（不存在時記為明確缺口），再做任何替換或修正。
- [ ] 若要匯出 checkpoint，先定義清理 trap，再建立只限目標 worker 的臨時 `nodes/checkpoint` 權限。
- [ ] 若曾給予臨時權限，已用 `SubjectAccessReview` 確認目標節點可用，並以另個 node 名核對權限範圍。
- [ ] 對照目標 Pod、容器與採集時間，驗證 raw API 回應的 TAR 路徑，再從節點匯出。
- [ ] 匯出前後在來源端取 SHA-256，複本再取一次並比對；保留 API response、RBAC manifest、stderr 與指令結果。
- [ ] 若本輪安排替換已做 checkpoint 的測試 Pod，先在分析副本跑 `checkpointctl`，核對身分與目前 Pod UID。

## 交叉比對與收尾

- [ ] 用 checkpoint metadata 的 Pod UID/container ID 對照 `pod-before.json`，不要只靠 Pod 名稱。
- [ ] 用 API audit、應用 log、Events、Pod 前後狀態和 checkpoint 結果建立 UTC 時間線；單一來源不能單獨證明因果。
- [ ] audit 摘錄要標明只涵蓋目前 `audit.log` 或指定時間窗；正式事件另保全輪替檔與集中式 backend。
- [ ] 若曾授權，在收尾 audit 匯出前撤回並核對本輪 ClusterRoleBinding 和 ClusterRole。節點 TAR 清理另按保管政策執行並記錄。
- [ ] 若本輪驗證端點撤權，已等待 kubelet 的允許快取過期，再保存對仍在的測試 Pod 取得的 `403`。
- [ ] 外層封存完成後，以獨立分析副本重跑並保存 hash manifest；不要覆寫原始案件目錄。

需要練習正式案件的採證分工與交接，可接著使用[第一輪採證與交接清單](first-response-checklist.md)。
