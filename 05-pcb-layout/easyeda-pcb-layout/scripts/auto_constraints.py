#!/usr/bin/env python3
"""从原生 PCB 快照推测器件角色和近邻焊盘，供离线预览与人工复核。"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import json
import math
from pathlib import Path
import re

from board_model import MIL, fingerprint, project_from_dump
from desktop_online import read_json, require


def infer_primary_role(ref: str, value: str, nets: set[str], pad_count: int) -> str:
    """A designator is a hint. Prefer a known device family over an incidental shared net."""
    ref, value = ref.upper(), value.upper()
    if ref.startswith(("J", "CN", "CON", "USB")):
        return "connector"
    if ref.startswith(("SW", "KEY")):
        return "button"
    if ref.startswith(("BT", "BAT")):
        return "battery"
    if ref.startswith("ANT") or "ANTENNA" in value:
        return "antenna"
    for role, names in (
        ("soc_rf", ("ESP32", "NRF5", "NRF2", "BLE", "WIFI")),
        ("mcu", ("STM32", "GD32", "AT32", "RP2040")),
        ("ldo", ("AMS1117", "ME62", "XC62", "AP2112")),
        ("imu", ("BMI", "MPU6", "LSM", "ICM", "IMU")),
        ("microphone", ("INMP", "MICROPHONE", "SPH06", "ICS-43")),
        ("charger", ("TP405", "CHARGER")),
    ):
        if any(name in value for name in names):
            return role
    if any(switch_net(n) for n in nets):
        return "dcdc"
    if "VBUS" in nets and nets.intersection({"VBAT", "BAT"}):
        return "charger"
    if pad_count >= 32 and ref.startswith("U"):
        return "mcu"
    return "other"


def ground(name):
    return bool(re.fullmatch(r"(?:[A-Z0-9]*GND[A-Z0-9]*|[AD]?VSS[0-9]*|0V)(?:[_./-].*)?", name.upper()))


def switch_net(name):
    return bool(re.search(r"(?:^|[_./-])(?:SW|LX|PHASE)\d*(?:$|[_./-])", name.upper()))


def is_power_net(net: str) -> bool:
    name = net.upper()
    if re.search(r"(?:^|[_./-])(?:GATE|EN|PG|FAULT|ADC|SENSE|CTRL|FB|MON|DET)\d*(?:$|[_./-])", name):
        return False
    return bool(
        re.search(
            r"(?:^|[_./-])\+?(?:[AD]?VCC|[AD]?VDD|VBUS|VBAT|VIN|VOUT|SYS_IN|PWR|[0-9]+V[0-9]*)(?:$|[_./-])",
            name,
        )
    )


def infer_sat_kind(ref: str, net: str, value: str = "") -> str | None:
    """Exclude unlabelled signal capacitors, non-switch inductors and ordinary diodes."""
    code, name = ref[0].upper(), net.upper()
    crystal = any(tag in name for tag in ("XTAL", "XIN", "XOUT", "OSC_IN", "OSC_OUT"))
    if code == "L" and switch_net(name):
        return "dcdc_inductor"
    if code in ("X", "Y") and crystal:
        return "crystal"
    if code == "D" and re.search(r"ESD|TVS", value, re.I):
        return "esd"
    if code == "R" and not is_power_net(name):
        return "pull" if re.search(r"SCL|SDA|RST|BOOT|(?:^|_)EN$|CC[12]$", name) else "series_r"
    if code == "C":
        if crystal:
            return "xtal_load"
        if switch_net(name) or re.search(r"(?:^|_)(?:BST|BOOTSTRAP|FB)\d*$", name):
            return "dcdc_cap"
        if is_power_net(name):
            return "decoupling"
    return None


def suggest(board: dict, max_dist_mm: float = 15.0, *, base=None):
    """Return a preview config and a review record. Apply manual decisions first."""
    require(
        type(max_dist_mm) in (int, float) and 0 < max_dist_mm < math.inf, "搜索半径必须为正的有限毫米值"
    )
    require(
        isinstance(board, dict) and board.get("components") and not board.get("partial"),
        "需要完整的原生 PCB 器件和焊盘快照",
    )
    cfg = deepcopy(base) if base is not None else {}
    project = project_from_dump(board, cfg)
    roles, satellites = cfg.setdefault("roles", {}), cfg.setdefault("satellites", {})
    locked = {p["ref"] for p in project["parts"] if p["locked"]}
    protected = {v["parent"][0] for v in satellites.values()} | set(roles) | locked
    pads = defaultdict(list)
    rows = sorted(board["components"], key=lambda row: row["designator"])
    report = dict(
        sourceFingerprint=fingerprint(board),
        radiusMm=max_dist_mm,
        writeAuthorized=False,
        proposed={},
        unresolved={},
        inferredRoles={},
    )

    def named(value):
        return (
            isinstance(value, str)
            and value
            and value == value.strip()
            and value.isprintable()
            and value.upper() not in ("?", "UNKNOWN", "NULL", "NC", "N/C", "NO_CONNECT")
        )

    def endpoints(part):
        counts = Counter(p["padNumber"] for p in part["pads"])
        for pad in part["pads"]:
            key, net = pad["padNumber"], pad["net"]
            if (
                named(key)
                and counts[key] == 1
                and named(net)
                and not ground(net)
                and pad.get("primitiveId")
            ):
                yield pad

    def label(part):
        return " ".join(str(part.get(k) or "") for k in ("value", "device", "name"))

    for part in rows:
        ref = part["designator"]
        if ref in satellites or not (
            ref in protected or re.match(r"^(?:U|IC|J|CN|CON|USB|SW|KEY|ANT|BT|BAT)\d", ref, re.I)
        ):
            continue
        if ref not in roles and ref not in locked:
            nets = {p["net"].upper() for p in part["pads"] if named(p["net"])}
            role = infer_primary_role(ref, label(part), nets, len(part["pads"]))
            roles[ref] = report["inferredRoles"][ref] = role
        # Locked connectors and ICs can serve a passive, but never move as children.
        if ref in locked and ref not in roles and not re.match(r"^(?:U|IC|J|CN|CON|USB)\d", ref, re.I):
            continue
        for pin in endpoints(part):
            pads[pin["net"]].append((ref, pin))

    for part in rows:
        ref = part["designator"]
        if (
            ref in protected
            or ref in roles
            or ref in satellites
            or not re.match(r"^[CRLYXD]\d", ref, re.I)
        ):
            continue
        if not 2 <= len(part["pads"]) <= 4:
            report["unresolved"][ref] = "焊盘数量需人工核对"
            continue
        candidates = []
        for pin in endpoints(part):
            net = pin["net"]
            kind = infer_sat_kind(ref, net, label(part))
            if not kind:
                continue
            for parent, primary in pads.get(net, []):
                distance = math.hypot(pin["x"] - primary["x"], pin["y"] - primary["y"]) * MIL
                if distance <= max_dist_mm:
                    candidates.append(
                        (distance, parent, primary["padNumber"], pin["padNumber"], net, kind)
                    )
        if not candidates:
            report["unresolved"][ref] = "缺少半径内符合用途且编号唯一的同网焊盘"
            continue
        candidates.sort()
        distance, parent, primary_pin, pin_number, net, kind = candidates[0]
        if len(candidates) > 1 and math.isclose(distance, candidates[1][0], abs_tol=1e-6):
            report["unresolved"][ref] = "多个同网焊盘等距，需指定归属"
            continue
        # Search radius is not an electrical clearance or an approved maximum track length.
        rule = dict(parent=[parent, primary_pin], pad=pin_number, kind=kind)
        satellites[ref] = rule
        report["proposed"][ref] = dict(**rule, net=net, distanceMm=round(distance, 6))
    cfg["autoGeneratedFor"] = report["sourceFingerprint"]
    project_from_dump(board, cfg)
    return cfg, report


def build_constraints(board: dict, max_dist_mm: float = 15.0, *, base=None) -> dict:
    return suggest(board, max_dist_mm, base=base)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("-o", "--out", type=Path, required=True, help="新的约束文件")
    parser.add_argument("--base", type=Path, help="优先保留的人工约束")
    parser.add_argument("--max-dist-mm", type=float, default=15.0, help="搜索半径，单位 mm")
    args = parser.parse_args()
    try:
        board = read_json(args.board.read_bytes())
        base = read_json(args.base.read_bytes()) if args.base else None
        require(args.base is None or isinstance(base, dict), "人工约束必须是 JSON 对象")
        cfg, report = suggest(board, args.max_dist_mm, base=base)
        data = json.dumps(cfg, ensure_ascii=False, indent=2, allow_nan=False)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as output:
            output.write(data + "\n")
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError, OverflowError) as exc:
        parser.exit(1, f"约束生成失败 {exc}\n")


if __name__ == "__main__":
    main()
