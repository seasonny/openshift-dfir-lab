#!/usr/bin/env python3
"""Correlate the public lab fixtures and emit a UTC timeline."""
import argparse
import csv
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("audit_tsv", type=Path)
    args = parser.parse_args()

    def read(filename):
        return json.loads((args.sample / filename).read_text(encoding="utf-8"))

    before = read("pod-before.json")
    after = read("pod-after.json")
    incident = read("incident.json")
    checkpoint = read("checkpoint-summary.json")
    status = read("replacement-status.json")
    old = before["metadata"]
    new = after["metadata"]
    old_container = next(
        container["containerID"].split("://", 1)[-1]
        for container in before["status"]["containerStatuses"]
        if container["name"] == "app"
    )
    require(checkpoint["pod_uid"] == old["uid"] and checkpoint["container_id"] == old_container,
            "Checkpoint 的 Pod UID 或 container ID 與舊 Pod 不符。")
    marker_hash = sha256(bytes.fromhex(checkpoint["marker_bytes_hex"])).hexdigest()
    require(marker_hash == incident["marker_sha256"], "合成 marker SHA-256 不符。")
    process, = (item for item in checkpoint["process_tree"] if item["pid"] == 1)
    fd, = (item for item in checkpoint["fd_table"]
           if item["files_id"] == process["files_id"] and item["fd"] == 3)
    require(fd["type"] == "INETSK", "PID 1 的 FD 3 未指向 Internet socket。")
    socket, = (item for item in checkpoint["sockets"] if item["id"] == fd["id"])
    require((socket["protocol"], socket["state"], socket["port"]) == ("TCP", "LISTEN", 8080),
            "未找到預期的 TCP 8080 監聽。")
    ready, = (item for item in after["status"]["conditions"] if item["type"] == "Ready")
    require(new["namespace"] == old["namespace"] and new["uid"] != old["uid"]
            and ready["status"] == "True", "替換 Pod 的身分或 Ready 條件不符。")
    require(status["hostname"] == new["name"] and status["marker_sha256"] is None
            and status["artifact_exists"] is False, "替換 Pod 的應用狀態不符。")

    events = []
    with args.audit_tsv.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    for verb, subresource, code in (("create", "exec", "101"), ("delete", "", "200")):
        matches = [row for row in rows
                   if (row["namespace"], row["name"], row["resource"]) ==
                      (old["namespace"], old["name"], "pods")
                   and (row["verb"], row["subresource"], row["httpCode"]) ==
                       (verb, subresource, code)]
        require(len(matches) == 1, f"預期一筆舊 Pod 的 audit 記錄，操作為 {verb} {subresource}".strip())
        row = matches[0]
        action = subresource or verb
        events.append((row["utc"], "API audit",
                       f"{row['user']} 對舊 Pod {action} HTTP {code}", row["auditID"]))

    events.extend([
        (incident["time"], "應用事件", "合成 marker SHA-256 相符", "incident.json"),
        (checkpoint["time"], "Checkpoint 摘要",
         f"舊 Pod UID、container ID 相符。PID 1 的 FD 3 監聽 {socket['address']}:{socket['port']}",
         "checkpoint-summary.json"),
        (ready["lastTransitionTime"], "Pod 狀態", "新 UID，Ready=True", "pod-after.json"),
        (status["time"], "應用 /status", "新 Pod 已無合成 marker 與檔案", "replacement-status.json"),
    ])
    print("UTC", "來源", "觀察", "證據索引", sep="\t")
    for event in sorted(events, key=lambda item: datetime.fromisoformat(item[0].replace("Z", "+00:00"))):
        print(*event, sep="\t")


if __name__ == "__main__":
    main()
