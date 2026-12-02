# Lab 素材與簡報佐證的界線

本 repo 的 `sample/poc/` 是公開、去識別化的教學 Input，可直接搭配 `checkpointctl`、audit、應用 log、Events 與 Pod 前後狀態完成離線 Lab。

簡報使用的完整 PoC 原始案件不放在公開 repo。原始案件通常含有 API server URL、node 名稱/IP、provider ID、service-account audit 身分及較完整的 audit log；這些內容即使來自已銷毀的測試叢集，也不必要暴露給公開讀者。

| 目的 | 公開 Lab 使用 | 本機簡報佐證 |
|---|---|---|
| checkpoint 靜態分析 | `sample/poc/checkpoint.tar` | 原始案件的 checkpoint TAR，不公開上傳 |
| 記憶體 marker 命中 | `sample/poc/checkpoint-summary.json` 的歷史結果與位址換算實例 | 原始 checkpoint 的記憶體頁與原 PoC 自製腳本的分析輸出 |
| audit／時間線 | `sample/poc/audit-pods.jsonl`、`demo/audit-timeline.sh` | 三份 control-plane audit 原始節錄 |
| 應用事件 | `sample/poc/application.jsonl`、`incident.json` | 原始 `application.log` 與 `incident.json` |
| Pod／Events 關聯 | `pod-before.json`、`pod-after.json`、`events.json` | 原始案件的完整物件與採集紀錄 |

公開樣本足以完成 A 的離線練習。B 與 B-進階的現場操作使用讀者自己的 OCP 測試叢集。查閱公開記憶體命中後，可用原 PoC 的數值重算虛擬位址。 [A. 離線分析](../README.md#a-離線分析) · [原 PoC 位址換算實例](checkpoint-analysis.md#原-poc-實例從記憶體-marker-對回-pid-1-的虛擬位址)
