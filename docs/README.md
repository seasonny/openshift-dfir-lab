# 文件索引

第一次使用，從 [A. 離線分析](../README.md#a-離線分析) 開始。公開樣本、跨來源練習和兩份清單都可以先在本機使用。B、B-進階和 C 的現場操作需要測試叢集。

從空白測試叢集跟做時，先做 C 的步驟 1–2 建立 Pod，在另一個 Bash 終端做 B 的基礎採證。若加做 B-進階，先匯出並核對舊容器的 checkpoint，再回 C 做步驟 3。確認證據已封存、節點 TAR 已依保管政策處理，最後才做 C 的 project 清理。只讀教材時，可從公開案例的 hash 比對開始，接著看手算位址。 [C 的部署步驟](openshift-remediation.md#1-確認叢集與部署) · [公開案例](poc-evidence.md#2-自己比對應用日誌與事件的-marker-sha-256) · [位址換算實例](checkpoint-analysis.md#原-poc-實例從記憶體-marker-對回-pid-1-的虛擬位址)

## 使用者操作

- [B. OCP 案件採證與封存](openshift-evidence.md)。對自己的叢集採證時從這裡開始。保存 Pod 狀態、容器日誌和 Events，按需納入 audit 和已取得的 checkpoint，最後建立案件封存並核對 SHA-256。
- [B-進階. 從叢集匯出容器 checkpoint](openshift-checkpoint-collection.md)。只有需要從叢集匯出容器 checkpoint 時，才在 B 的基礎採證後、建立案件封存前接著做。由平台管理員核准臨時權限，建立、匯出並驗證 checkpoint，再納入 B 的案件封存。
- [C. OCP 修正與驗收](openshift-remediation.md)。在獨立建立的測試工作負載上練習修正與驗收。
- [即時取證核對表](review-checklist.md)。對照 B 與 B-進階做桌面審查，並在實作時逐項記錄。
- [第一輪採證與交接清單](first-response-checklist.md)。練習整理證據、缺口和交接摘要，也可用於正式事件。

## 離線分析

- [PoC 跨來源證據](poc-evidence.md)。用公開節錄交叉比對 audit、應用日誌、Events 與 Pod 狀態，並查看原 PoC 的記憶體命中結果。
- [Checkpoint 分析](checkpoint-analysis.md)。使用 checkpointctl/CRIT 分析自己的核准封存，或直接閱讀[原 PoC 的位址換算實例](checkpoint-analysis.md#原-poc-實例從記憶體-marker-對回-pid-1-的虛擬位址)。
- [公開素材對照](evidence-map.md)：說明每份附件的用途與公開/非公開界線。
- [`sample/` 附件說明](sample-evidence.md)：逐一說明 JSON、JSONL、TAR 與 checksum 的來源和用途。

## 視覺說明

- [Checkpoint API 流程圖](assets/checkpoint-api-flow.html)
- [Checkpoint API 流程圖 PNG](assets/checkpoint-api-flow.png)
