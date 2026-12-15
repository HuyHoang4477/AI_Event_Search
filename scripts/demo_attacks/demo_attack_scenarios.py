"""Generate safe, synthetic attack telemetry for an AES demo.

By default this only writes synthetic raw logs under samples/demo_attacks/generated.
Pass --ingest to append them through the normal AES mapping/pipeline path. It never
replaces ClickHouse partitions. Pass --score-ml (or legacy alias --score-network-ml)
to additionally run the 3 MITRE ML scorers (T1046, T1110, T1078) after ingest.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "samples" / "demo_attacks" / "generated"
UTC = dt.timezone.utc


def iso(value: dt.datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def make_auth(start: dt.datetime, run_id: str, count: int = 22) -> list[str]:
    rows = []
    for i in range(count):
        t = start + dt.timedelta(seconds=i * 2)
        rows.append(
            f"{iso(t)} demo-linux sshd[{24000 + i}]: Failed password for "
            f"demo-admin-{run_id} from 203.0.113.45 port {41000 + i} ssh2"
        )
    # 1 login thành công ngay sau chuỗi thử sai -> kích hoạt cả T1110 compromise & T1078
    t_ok = start + dt.timedelta(seconds=count * 2 + 2)
    rows.append(
        f"{iso(t_ok)} demo-linux sshd[{24000 + count}]: Accepted password for "
        f"demo-admin-{run_id} from 203.0.113.45 port {41000 + count} ssh2"
    )
    return rows


def make_windows_auth(start: dt.datetime, run_id: str, count: int = 22) -> list[str]:
    rows = []
    for i in range(count):
        t = start + dt.timedelta(seconds=i * 2)
        rows.append(json.dumps({
            "TimeCreated": iso(t), "EventCode": "4625", "Computer": "demo-windows-01",
            "TargetUserName": f"demo-admin-{run_id}", "TargetDomainName": "DEMO",
            "LogonType": "3", "IpAddress": "198.51.100.45", "IpPort": str(42000 + i),
            "SubStatus": "0xc000006a", "AuthenticationPackageName": "Negotiate",
            "ProcessName": "C:\\Windows\\System32\\svchost.exe",
        }, separators=(",", ":")))
    return rows


def make_network(start: dt.datetime, run_id: str, port_offset: int,
                 count: int = 60) -> list[str]:
    rows = []
    for i in range(count):
        # 60 distinct destination ports in one 30-second window, all blocked:
        # a synthetic port-scan shape for the Network shadow scorer.
        t = start + dt.timedelta(milliseconds=i * 300)
        rows.append(
            f"{t.astimezone().strftime('%b %d %H:%M:%S')} demo-fw filterlog[{30000 + i}]: "
            f"action=block interface=igb0 proto=tcp srcip=203.0.113.45 "
            f"srcport={43000 + i + port_offset} dstip=192.0.2.10 dstport={20 + i} "
            "tcpflags=S length=60"
        )
    return rows


def make_web(start: dt.datetime, run_id: str, count: int = 55) -> list[str]:
    rows = []
    for i in range(count):
        t = start + dt.timedelta(seconds=i)
        path = f"/demo-{run_id}/probe-{i:03d}"
        rows.append(
            f"203.0.113.45 - - [{t.astimezone().strftime('%d/%b/%Y:%H:%M:%S %z')}] "
            f'"GET {path} HTTP/1.1" 404 128 "-" "AES-Demo-Scanner/1.0"'
        )
    return rows


SCENARIOS = {
    "ssh": ("sshd_auth", "sshd_auth.yaml", make_auth),
    "windows": ("winsec_logon", "winsec_logon.yaml", make_windows_auth),
    "network": ("pfsense_fw", "pfsense_fw.yaml", make_network),
    "web": ("apache_access", "apache_access.yaml", make_web),
}


def write_scenarios(selected: list[str], start: dt.datetime) -> dict[str, Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    run_id = secrets.token_hex(3)
    run_tag = f"{start.strftime('%Y%m%dT%H%M%SZ')}_{run_id}"
    # Keep retries in the same minute idempotency-safe while preserving a realistic
    # spread of destination ports in the network-scan demo.
    port_offset = secrets.randbelow(1000)
    files = {}
    for name in selected:
        _source, _mapping, generator = SCENARIOS[name]
        path = OUT / f"{run_tag}_{name}.log"
        if name == "network":
            rows = generator(start, run_id, port_offset)
        elif name in {"ssh", "windows", "web"}:
            rows = generator(start, run_id)
        else:
            rows = generator(start)
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        files[name] = path
        print(f"[OK] {name}: {path.relative_to(ROOT)}")
    return files


def ingest_files(selected: list[str], files: dict[str, Path], tenant: str) -> None:
    # Imports after generation so `--help` and generate-only work without DB deps.
    from app.data import pipeline
    from app.data.mapping import spec
    from app.data.load import read_input

    client = pipeline.admin_client()
    try:
        for name in selected:
            source, mapping_name, _generator = SCENARIOS[name]
            mapping_path = ROOT / "mappings" / "sources" / mapping_name
            rule = spec.load(mapping_path)
            records = read_input(files[name], rule.parse.format)
            result = pipeline.ingest(
                rule=rule, data=records, tenant=tenant, client=client,
                input_label=f"demo:{name}:{files[name].name}",
                rule_text=mapping_path.read_text(encoding="utf-8"),
                year_hint=dt.datetime.now().year,
                replace_partitions=False, skip_existing=True,
                enforce_quality=False,
            )
            if result.error:
                raise RuntimeError(f"{name}: {result.error}")
            print(f"[INGEST] {source}: nhận {result.rows_out}, bỏ trùng "
                  f"{result.rows_skipped_duplicate}, không bóc được {result.rows_unparsed}")
    finally:
        client.close()


def score_ml_all(tenant: str, start: dt.datetime, end: dt.datetime,
                 techniques: str = "T1046,T1110,T1078") -> None:
    score_script = ROOT / "scripts" / "run_ml_shadow.py"
    env = os.environ.copy()
    env["ML_SHADOW_ENABLED"] = "true"
    cmd = [
        sys.executable, str(score_script),
        "--tenant", tenant,
        "--techniques", techniques,
        "--from", iso(start), "--to", iso(end),
        "--limit", "1000",
    ]
    print(f"[ML] Chạy bộ chấm điểm MITRE ML ({techniques}) theo cấu hình chế độ của tenant.")
    subprocess.run(cmd, cwd=ROOT, env=env, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", default="acme")
    parser.add_argument("--domains", default="ssh,windows,network,web",
                        help="Danh sách: ssh,windows,network,web")
    parser.add_argument("--ingest", action="store_true",
                        help="Append dữ liệu tổng hợp vào AES qua mapping hiện có")
    parser.add_argument("--score-ml", action="store_true",
                        help="Chạy bộ chấm điểm ML cho T1046, T1110, T1078 sau ingest")
    parser.add_argument("--score-network-ml", action="store_true",
                        help="Bí danh tương thích ngược của --score-ml")
    parser.add_argument("--start", type=str, default=None,
                        help="Thời điểm bắt đầu ISO-8601; mặc định là bây giờ UTC")
    args = parser.parse_args()
    selected = [x.strip() for x in args.domains.split(",") if x.strip()]
    unknown = sorted(set(selected) - set(SCENARIOS))
    if not selected or unknown:
        parser.error(f"domain không hợp lệ: {unknown or selected}; chọn {', '.join(SCENARIOS)}")
    run_ml = bool(args.score_ml or args.score_network_ml)
    if run_ml and not args.ingest:
        parser.error("--score-ml / --score-network-ml cần kèm --ingest")
    try:
        start = (dt.datetime.fromisoformat(args.start.replace("Z", "+00:00"))
                 if args.start else dt.datetime.now(UTC))
    except ValueError:
        parser.error("--start phải là thời điểm ISO-8601")
    if start.tzinfo is None:
        parser.error("--start cần timezone, ví dụ 2026-12-06T03:00:00Z")
    start = start.astimezone(UTC).replace(second=0, microsecond=0)
    # Randomize within the first 10 seconds so all 60 scan flows stay inside
    # one 60-second T1046 window, while separate demo runs produce fresh timestamps.
    start += dt.timedelta(seconds=secrets.randbelow(11))

    files = write_scenarios(selected, start)
    if args.ingest:
        ingest_files(selected, files, args.tenant)
    else:
        print("Chỉ tạo file log; chưa ghi dữ liệu vào AES. Thêm --ingest để nạp.")
    if run_ml:
        techs: list[str] = []
        if "network" in selected:
            techs.append("T1046")
        if "ssh" in selected or "windows" in selected:
            techs.extend(["T1110", "T1078"])
        if techs:
            score_ml_all(
                args.tenant,
                start - dt.timedelta(seconds=5),
                start + dt.timedelta(minutes=5),
                techniques=",".join(techs),
            )
    print("Lưu ý: sự kiện là dữ liệu mô phỏng, không phải phép đo chất lượng model.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
