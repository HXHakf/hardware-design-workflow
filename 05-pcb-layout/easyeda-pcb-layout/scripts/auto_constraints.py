#!/usr/bin/env python3
"""从 EasyEDA board.json 自动生成 constraints.json（主器件角色 + 卫星去耦/电感/串阻/晶振归属），
用于 preview.py 生成带 2D/3D 卫星环绕效果的交互式布局规划器。纯 Python 3 标准库。
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys

MIL_TO_MM = 0.0254


def infer_primary_role(ref: str, value: str, nets: set[str], pad_count: int) -> str:
    r = ref.upper()
    v = (value or "").upper()
    ns = " ".join(sorted(nets)).upper()
    if any(k in v for k in ("ESP32", "NRF5", "NRF2", "BLE", "WIFI")) or (
        r == "U1" and pad_count >= 24 and any(k in ns for k in ("BOOT", "RF", "ANT", "USB_D"))
    ):
        return "soc_rf"
    if any(k in v for k in ("STM32", "GD32", "AT32", "RP2040")) or (r.startswith("U") and pad_count >= 32):
        return "mcu"
    if r.startswith("ANT") or "ANTENNA" in v:
        return "antenna"
    if "VBUS" in ns and ("VBAT" in ns or "BAT" in ns):
        return "charger"
    if any(k in ns for k in ("TF_SW", "TF_FB", "SYS_IN")) or any(k in v for k in ("TPS", "SY8", "MP1", "LM2")):
        return "dcdc"
    if any(k in v for k in ("AMS1117", "ME62", "XC62", "AP2112")):
        return "ldo"
    if "IMU" in ns or any(k in v for k in ("BMI", "MPU", "LSM", "ICM")):
        return "imu"
    if any(k in ns for k in ("MIC", "I2S")) and r.startswith("U"):
        return "microphone"
    if r.startswith(("J", "CN", "CON", "USB")):
        return "connector"
    if r.startswith(("SW", "KEY")):
        return "button"
    if r.startswith(("BT", "BAT")):
        return "battery"
    return "other"


def is_power_net(net: str) -> bool:
    n = net.upper()
    if any(s in n for s in ("_GATE", "_EN", "_PG", "_FAULT", "_ADC", "_SENSE", "SCL", "SDA")):
        return False
    return any(k in n for k in ("VCC", "VDD", "3V3", "5V", "VBUS", "VBAT", "SYS", "PWR"))


def infer_sat_kind(ref: str, net: str) -> str:
    r = ref.upper()
    n = net.upper()
    if r.startswith("L"):
        return "dcdc_inductor"
    if r.startswith("Y"):
        return "crystal"
    if r.startswith("D"):
        return "esd"
    if r.startswith("R"):
        if any(k in n for k in ("SCL", "SDA", "EN", "RST", "BOOT", "CC", "PU")):
            return "pull"
        return "series_r"
    if any(k in n for k in ("_SW", "_FB", "LX", "BST")):
        return "dcdc_cap"
    return "decoupling"


def build_constraints(board: dict, max_dist_mm: float = 15.0) -> dict:
    components = board.get("components") or []
    roles: dict[str, str] = {}
    primary_pads: dict[str, list[tuple[str, str, float, float]]] = {}
    primary_refs: set[str] = set()

    # 1. 识别主器件与唯一物理焊盘（board_model.py 要求 padNumber 在该器件上唯一）
    for c in components:
        ref = str(c.get("designator") or "").strip()
        if not ref:
            continue
        pads = c.get("pads") or []
        if ref.startswith(("U", "J", "SW", "ANT", "BT", "BAT")) and len(pads) >= 2:
            primary_refs.add(ref)
            nets = {str(p.get("net") or "") for p in pads if p.get("net")}
            roles[ref] = infer_primary_role(ref, str(c.get("value") or ""), nets, len(pads))
            cnt = Counter(str(p.get("padNumber") or "") for p in pads)
            uniq = []
            for p in pads:
                pn = str(p.get("padNumber") or "")
                net = str(p.get("net") or "").strip()
                if cnt[pn] == 1 and net and net.upper() not in ("GND", "AGND", "PGND"):
                    uniq.append((pn, net, float(p["x"]), float(p["y"])))
            primary_pads[ref] = uniq

    # 2. 为 2–4 脚无源/晶振匹配最近且同网的主器件焊盘
    satellites: dict[str, dict] = {}
    for c in components:
        ref = str(c.get("designator") or "").strip()
        if not ref or ref in primary_refs:
            continue
        if not ref.upper().startswith(("C", "R", "L", "Y", "D")):
            continue
        pads = c.get("pads") or []
        if not (2 <= len(pads) <= 4):
            continue
        cnt = Counter(str(p.get("padNumber") or "") for p in pads)
        cand_pins = [
            (str(p.get("padNumber") or ""), str(p.get("net") or "").strip(), float(p["x"]), float(p["y"]))
            for p in pads
            if cnt[str(p.get("padNumber") or "")] == 1
            and str(p.get("net") or "").strip()
            and str(p.get("net") or "").strip().upper() not in ("GND", "AGND", "PGND")
        ]
        if not cand_pins:
            continue

        best: tuple[float, str, str, str, str] | None = None
        for s_pad, s_net, sx, sy in cand_pins:
            for p_ref, p_list in primary_pads.items():
                for p_pad, p_net, px, py in p_list:
                    if p_net != s_net:
                        continue
                    dist_mm = math.hypot(sx - px, sy - py) * MIL_TO_MM
                    if dist_mm <= max_dist_mm and (best is None or dist_mm < best[0]):
                        best = (dist_mm, p_ref, p_pad, s_pad, s_net)

        if best is not None:
            dist_mm, p_ref, p_pad, s_pad, s_net = best
            satellites[ref] = {
                "parent": [p_ref, p_pad],
                "pad": s_pad,
                "kind": infer_sat_kind(ref, s_net),
                "maxDistanceMm": round(max(2.0, min(max_dist_mm, dist_mm + 1.0)), 1),
            }

    return {"roles": roles, "satellites": satellites}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("board", type=Path, help="easyeda pcb dump 导出的 board.json")
    ap.add_argument("-o", "--out", type=Path, required=True, help="输出 constraints.json 路径")
    ap.add_argument("--max-dist-mm", type=float, default=15.0, help="自动绑定卫星最大距离 mm（默认 15.0）")
    args = ap.parse_args()

    board = json.loads(args.board.read_text(encoding="utf-8"))
    cfg = build_constraints(board, max_dist_mm=args.max_dist_mm)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成 constraints.json: {args.out}（主器件角色 {len(cfg['roles'])} 个，自动卫星绑定 {len(cfg['satellites'])} 个）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
