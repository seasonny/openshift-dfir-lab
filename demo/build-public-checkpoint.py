#!/usr/bin/env python3
"""Build the public analysis fixture from literal CRIU records and public aliases."""
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

repo = Path(__file__).resolve().parent.parent
sample = repo / "sample" / "poc"
old_pod = json.loads((sample / "pod-before.json").read_text())
summary = json.loads((sample / "checkpoint-summary.json").read_text())
pod = old_pod["metadata"]
container_id = old_pod["status"]["containerStatuses"][0]["containerID"]
created = "2026-11-23T09:05:06.807607Z"
assert pod["uid"] == summary["pod_uid"] and container_id == summary["container_id"]

crit = shutil.which("crit-go")
if not crit:
    raise SystemExit("Install Go CRIT as described in docs/checkpoint-analysis.md and add .tools/bin to PATH.")

owner = dict(uid=0, euid=0, signum=0, pid_type=0, pid=0)
socket = {
    "id": 33, "ino": 100, "family": 2, "type": 1, "proto": 6, "state": 10,
    "src_port": 8080, "dst_port": 0, "flags": 0, "backlog": 1,
    "src_addr": [0], "dst_addr": [0], "fown": owner,
    "opts": {key: 0 for key in ("so_sndbuf", "so_rcvbuf", "so_snd_tmo_sec",
                               "so_snd_tmo_usec", "so_rcv_tmo_sec", "so_rcv_tmo_usec")},
}
records = {
    "inventory.img": ("INVENTORY", [{"img_version": 2, "fdinfo_per_id": True}]),
    "pstree.img": ("PSTREE", [{"pid": 1, "ppid": 0, "pgid": 1, "sid": 1, "threads": [1]}]),
    "core-1.img": ("CORE", [{"mtype": "X86_64", "tc": {
        "task_state": 1, "exit_code": 0, "personality": 0, "flags": 0,
        "blk_sigset": 0, "comm": "python3",
    }}]),
    "ids-1.img": ("IDS", [{"vm_id": 1, "files_id": 2, "fs_id": 1, "sighand_id": 1}]),
    "fdinfo-2.img": ("FDINFO", [{"id": 33, "flags": 0, "type": "INETSK", "fd": 3}]),
    "files.img": ("FILES", [
        {"type": "INETSK", "id": 33, "isk": socket},
        {"type": "REG", "id": 40, "reg": {"id": 40, "flags": 0, "pos": 0, "fown": owner, "name": "/"}},
    ]),
    "fs-1.img": ("FS", [{"cwd_id": 40, "root_id": 40}]),
}

members = {
    "config.dump": json.dumps({
        "id": container_id, "name": "app", "runtime": "crun",
        "rootfsImageName": "registry.example.invalid/dfir-lab/python",
        "createdTime": created, "checkpointedTime": summary["checkpointed"],
    }, sort_keys=True).encode(),
    "spec.dump": json.dumps({"annotations": {
        "io.container.manager": "cri-o",
        "io.kubernetes.cri-o.Metadata": '{"name":"app"}',
        "io.kubernetes.cri-o.Created": created,
        "io.kubernetes.pod.name": pod["name"],
        "io.kubernetes.pod.namespace": pod["namespace"],
        "io.kubernetes.pod.uid": pod["uid"],
        "org.openshift-dfir.lab": "public-analysis-fixture",
    }}, sort_keys=True).encode(),
}

with tempfile.TemporaryDirectory() as temporary:
    workspace = Path(temporary)
    for filename, (magic, entries) in records.items():
        image = workspace / filename
        source = image.with_suffix(".json")
        source.write_text(json.dumps({"magic": magic, "entries": entries}))
        subprocess.run([crit, "encode", "-i", str(source), "-o", str(image)], check=True)
        members["checkpoint/" + filename] = image.read_bytes()

with tarfile.open(sample / "checkpoint.tar", "w", format=tarfile.USTAR_FORMAT) as archive:
    directory = tarfile.TarInfo("checkpoint")
    directory.type = tarfile.DIRTYPE
    directory.mode = 0o755
    archive.addfile(directory)
    for name, content in sorted(members.items()):
        member = tarfile.TarInfo(name)
        member.size = len(content)
        member.mode = 0o644
        archive.addfile(member, io.BytesIO(content))
