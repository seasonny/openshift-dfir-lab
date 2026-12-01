#!/usr/bin/env python3
"""Join checkpointctl output with the public PoC excerpts."""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("review", type=Path)
    args = parser.parse_args()

    def load(filename):
        return json.loads((args.evidence / filename).read_text(encoding="utf-8"))

    old_pod = load("pod-before.json")
    old = old_pod["metadata"]
    new_pod = load("pod-after.json")
    new = new_pod["metadata"]
    container, = old_pod["status"]["containerStatuses"]
    checkpoint, = json.loads((args.review / "inspect.json").read_text(encoding="utf-8"))
    metadata = checkpoint["metadata"]
    require((metadata["kubernetes_namespace"], metadata["pod_name"],
             metadata["annotations"]["io.kubernetes.pod.uid"], checkpoint["id"]) ==
            (old["namespace"], old["name"], old["uid"], container["containerID"]),
            "Checkpoint 的 Pod 名稱、UID 或 container ID 與舊 Pod 不符。")
    require((checkpoint["process_tree"]["pid"], checkpoint["process_tree"]["command"]) ==
            (1, "python3"), "Checkpoint 的程序樹缺少預期的 PID 1。")
    require(any(entry["pid"] == 1 and any(item["fd"] == "INETSK 3" and
                                      item["path"] == "INETSK.33" for item in entry["open_files"])
                for entry in checkpoint["file_descriptors"]), "Checkpoint 缺少預期的 FD 3。")
    require(any(entry["pid"] == 1 and any(
        (item["protocol"], item["data"]["state"], item["data"]["src"], item["data"]["src_port"]) ==
        ("TCP", "LISTEN", "0.0.0.0", 8080) for item in entry["open_sockets"])
        for entry in checkpoint["sockets"]), "Checkpoint 缺少預期的 TCP 8080 監聽。")

    with (args.review / "poc-audit-timeline.tsv").open(encoding="utf-8", newline="") as stream:
        audit = list(csv.DictReader(stream, delimiter="\t"))
    require(len(audit) == 50, "PoC audit 預期有 50 筆完成的請求。")
    scheduled, = (event for event in load("events.json")["items"]
                  if event["reason"] == "Scheduled" and event["involvedObject"].get("uid") == old["uid"])
    logs = (args.evidence / "application.jsonl").read_text(encoding="utf-8").splitlines()
    application, = (event for event in map(json.loads, logs) if event["event"] == "synthetic_incident")
    incident = load("incident.json")
    require(application["pod"] == old["name"] and
            application["marker_sha256"] == incident["marker_sha256"],
            "應用日誌和事件紀錄的 marker SHA-256 不符。")
    replacement = load("replacement-status.json")
    ready, = (condition for condition in new_pod["status"]["conditions"] if condition["type"] == "Ready")
    require(old["uid"] != new["uid"] and ready["status"] == "True" and
            replacement["hostname"] == new["name"] and replacement["marker_sha256"] is None and
            replacement["artifact_exists"] is False, "Pod 替換驗收未通過。")

    timeline = [
        (scheduled["eventTime"], "Kubernetes Events", "舊 Pod 已排程", "events.json"),
        (application["time"], "應用日誌", "合成 marker SHA-256 與事件紀錄相符", "application.jsonl / incident.json"),
        (checkpoint["checkpointed"], "checkpointctl", "公開樣本對應舊 Pod。PID 1 的 FD 3 監聽 TCP 8080", "inspect.json"),
        (ready["lastTransitionTime"], "Pod 狀態", "新 UID，Ready=True", "pod-after.json"),
        (replacement["time"], "應用 /status", "新 Pod 已無合成 marker 與檔案", "replacement-status.json"),
    ]
    for row in audit:
        if (row["namespace"], row["name"]) == (old["namespace"], old["name"]) and (
                (row["verb"], row["subresource"], row["httpCode"]) in
                {("create", "exec", "101"), ("delete", "", "200")}):
            action = row["subresource"] or row["verb"]
            timeline.append((row["utc"], "API audit", f"{row['user']} 對舊 Pod {action} HTTP {row['httpCode']}",
                             row["auditID"]))
    print("UTC", "來源", "觀察", "證據索引", sep="\t")
    for entry in sorted(timeline, key=lambda item: datetime.fromisoformat(item[0].replace("Z", "+00:00"))):
        print(*entry, sep="\t")


if __name__ == "__main__":
    main()
