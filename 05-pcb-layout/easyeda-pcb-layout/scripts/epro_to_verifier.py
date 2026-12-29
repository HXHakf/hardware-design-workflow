#!/usr/bin/env python3
"""将嘉立创 PCB 工程归档或 board-pack.json 转换为离线 2D/3D PCB 验证器。"""

from __future__ import annotations

import argparse
from hashlib import sha256
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
import zipfile

from epro_import import import_epro
from stackup import valid_count
from desktop_online import read_json, require
from render_verifier import render
from verifier_checks import power_nets


def classify_role(ref: str, value: str, nets: set[str] | None = None) -> tuple[str, float, float]:
    """返回 (role, z_mm, heat_mw)。"""
    r = ref.upper()
    v = (value or "").upper()
    ns = " ".join(sorted(nets or set())).upper()
    if any(k in v for k in ("ESP32", "NRF5", "NRF2", "BLE", "WIFI", "RTL87", "CC26")) or (
        r == "U1" and any(k in ns for k in ("BOOT", "RF", "ANT", "USB_D"))
    ):
        return "soc_rf", 2.4, 150.0
    if any(k in v for k in ("STM32", "GD32", "AT32", "RP2040", "CH32")):
        return "mcu", 1.4, 90.0
    if r.startswith("ANT") or "ANTENNA" in v:
        return "antenna", 1.0, 0.0
    if ("VBUS" in ns and "VBAT" in ns) or any(k in v for k in ("BQ24", "BQ25", "TP405", "ETA4", "IP23", "CN3")):
        return "charger", 1.0, 80.0
    if any(k in v for k in ("AMS1117", "ME62", "XC62", "HT73", "AP2112", "RT9013", "SGM20")):
        return "ldo", 1.0, 60.0
    if any(k in ns for k in ("TF_SW", "TF_FB", "SYS_IN")) or any(k in v for k in ("TPS", "SY8", "MP1", "MP2", "LM2", "JW5", "ETA3", "SGM6")):
        return "dcdc", 1.2, 80.0
    if r.startswith("L") and not r.startswith("LED"):
        return "inductor", 1.8, 0.0
    if r.startswith(("J", "CN", "CON", "USB")) or "TYPE-C" in v or "FPC" in v:
        return "connector", 2.2, 0.0
    if r.startswith(("SW", "KEY")) or "SWITCH" in v or "BUTTON" in v:
        return "button", 1.6, 0.0
    if r.startswith("LED") or "WS2812" in v or "LED" in v:
        return "led", 0.8, 10.0
    if r.startswith("MK") or ("MIC" in ns and r.startswith("U")) or "MIC" in v:
        return "microphone", 1.2, 5.0
    if r.startswith(("BT", "BAT")):
        return "battery", 3.0, 0.0
    if any(k in v for k in ("W25Q", "FLASH", "GD25")):
        return "flash", 1.0, 15.0
    if "IMU" in ns or any(k in v for k in ("BMI", "MPU", "LSM", "ICM")):
        return "imu", 1.0, 10.0
    if r.startswith("U"):
        return "other", 1.2, 60.0
    return "other", 0.6, 0.0


def classify_net(name: str) -> str:
    n = name.upper()
    if any(s in n for s in ("_GATE", "_EN", "_PG", "_FAULT")):
        return "misc"
    if any(k in n for k in ("_ADC", "_SENSE", "MIC", "AUD", "SPK")):
        return "analog"
    if any(k in n for k in ("RF", "ANT")):
        return "rf"
    if any(k in n for k in ("VCC", "VDD", "3V3", "5V", "VBUS", "VBAT", "SYS", "PWR", "BAT_", "TF_3V3")):
        return "power"
    if re.search(r"(^|_)(SW|LX|PH|BST)(_|$)", n):
        return "switch_node"
    if any(k in n for k in ("USB", "SDIO", "QSPI", "HS_")):
        return "high_speed"
    if any(k in n for k in ("CLK", "SCK", "XTAL", "OSC")):
        return "clock"
    if any(k in n for k in ("I2C", "SDA", "SCL", "SPI", "MOSI", "MISO", "UART", "TX", "RX", "I2S", "WS")):
        return "bus"
    return "misc"


def infer_voltage(net_name: str) -> float:
    n = net_name.upper()
    if "5V" in n or "VBUS" in n:
        return 5.0
    if "BAT" in n:
        return 3.7
    if "1V8" in n:
        return 1.8
    return 3.3


def pad_side_pos(px: float, py: float, rect: list[float], cx: float, cy: float) -> tuple[str, float]:
    x0, y0, x1, y1 = rect
    w = max(x1 - x0, 0.4)
    h = max(y1 - y0, 0.4)
    dx = (px - cx) / (w * 0.5)
    dy = (py - cy) / (h * 0.5)
    if abs(dx) < 0.2 and abs(dy) < 0.2:
        return "C", 0.5
    if abs(dx) >= abs(dy):
        side = "E" if dx >= 0 else "W"
        pos = max(0.0, min(1.0, (py - y0) / h))
    else:
        side = "N" if dy >= 0 else "S"
        pos = max(0.0, min(1.0, (px - x0) / w))
    return side, round(pos, 3)


def build_layout_project(pack: dict, name: str, verify_override: dict | None = None) -> dict:
    ground_name = (verify_override or {}).get("gnd_net", "GND")
    if not isinstance(ground_name, str) or not ground_name.strip():
        raise ValueError("gnd_net 需要非空网络名称")
    ground_upper = ground_name.upper()
    board_src = pack.get("board", {})
    raw_outline = board_src.get("outline") or []
    pts = [[round(float(x), 3), round(float(y), 3)] for x, y in raw_outline]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) >= 3:
        outline = {"type": "polygon", "points": pts}
    else:
        outline = {
            "type": "rect",
            "w": round(float(board_src.get("w") or 50.0), 3),
            "h": round(float(board_src.get("h") or 50.0), 3),
        }

    raw_layers_val = pack.get("layers")
    layers = len(raw_layers_val) if isinstance(raw_layers_val, list) else raw_layers_val
    if type(layers) is not int or (layers != 1 and not valid_count(layers)):
        raise ValueError("铜层数缺失或不支持，不能自动改成其他层数")
    raw_parts = pack.get("parts") or []
    two_sided = any(p.get("side") == "bottom" for p in raw_parts)

    nets_by_part: dict[str, set[str]] = defaultdict(set)
    for net in pack.get("nets") or []:
        nname = str(net.get("name") or "").strip()
        if not nname:
            continue
        for pad in net.get("pads") or []:
            nets_by_part[str(pad[0])].add(nname)

    part_meta: dict[str, dict] = {}
    for p in raw_parts:
        ref = str(p.get("ref") or "").strip()
        if not ref or ref in part_meta:
            continue
        rect = p.get("rect") or [p.get("x", 0) - 0.8, p.get("y", 0) - 0.4, p.get("x", 0) + 0.8, p.get("y", 0) + 0.4]
        w = max(0.4, round(abs(float(rect[2]) - float(rect[0])), 3))
        h = max(0.4, round(abs(float(rect[3]) - float(rect[1])), 3))
        role, z_mm, heat_mw = classify_role(ref, str(p.get("value") or ""), nets_by_part.get(ref))
        part_meta[ref] = {
            "ref": ref,
            "role": role,
            "label": str(p.get("value") or ref)[:28],
            "w": w,
            "h": h,
            "z": z_mm,
            "heat_mw": heat_mw,
            "rect": [float(v) for v in rect],
            "cx": float(p.get("x", (rect[0] + rect[2]) / 2)),
            "cy": float(p.get("y", (rect[1] + rect[3]) / 2)),
            "side": "bottom" if p.get("side") == "bottom" else "top",
        }

    # 按 (ref, net_name) 聚合真实焊盘，确保与 nets[].pins 严格 1:1 合法对应
    part_pins: dict[str, list[dict]] = defaultdict(list)
    part_pin_ids: dict[str, set[str]] = defaultdict(set)
    net_links: dict[str, list[list[str]]] = defaultdict(list)
    gnd_pin_by_part: dict[str, str] = {}

    for net in pack.get("nets") or []:
        nname = str(net.get("name") or "").strip()
        if not nname:
            continue
        pads_by_ref: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for pad in net.get("pads") or []:
            pref = str(pad[0])
            if pref in part_meta:
                pads_by_ref[pref].append((float(pad[3]), float(pad[4])))
        for pref, coords in pads_by_ref.items():
            pm = part_meta[pref]
            avg_x = sum(c[0] for c in coords) / len(coords)
            avg_y = sum(c[1] for c in coords) / len(coords)
            side, pos = pad_side_pos(avg_x, avg_y, pm["rect"], pm["cx"], pm["cy"])
            pid = nname
            if pid in part_pin_ids[pref]:
                continue
            part_pin_ids[pref].add(pid)
            pin_obj: dict = {"id": pid, "side": side, "count": len(coords)}
            if side != "C":
                pin_obj["pos"] = pos
            part_pins[pref].append(pin_obj)
            if nname.upper() == ground_upper:
                gnd_pin_by_part[pref] = pid
            else:
                net_links[nname].append([pref, pid])

    parts_out = []
    for ref, pm in part_meta.items():
        parts_out.append({
            "ref": ref,
            "role": pm["role"],
            "label": pm["label"],
            "w": pm["w"],
            "h": pm["h"],
            "z": pm["z"],
            "shape": "qfn" if pm["role"] in ("soc_rf", "mcu", "dcdc", "charger", "imu") else "chip",
            "pins": part_pins.get(ref, []),
            "sides": [pm["side"]],
            "locked": pm["role"] in ("connector", "button", "antenna"),
            "heat_mw": pm["heat_mw"],
            "placed": {
                "x": round(pm["cx"], 3),
                "y": round(pm["cy"], 3),
                "rot": 0,
                "side": pm["side"],
            },
        })

    nets_out = []
    for nname, links in net_links.items():
        if len(links) >= 2:
            nets_out.append({
                "name": nname,
                "class": classify_net(nname),
                "pins": links,
            })

    # 自动生成物理场验证器所需的电源起点与负载列表（结合 0Ω 选贴桥接、高边 PMOS 开关与供电口/外设口区分）
    def is_zero_ohm(val: str) -> bool:
        return bool(re.fullmatch(r"0(?:\.0+)?\s*(?:Ω|OHM|R)?", (val or "").strip().upper()))

    def is_power_input_conn(ref: str, val: str, net_name: str) -> bool:
        v = (val or "").upper()
        n = net_name.upper()
        if any(k in v for k in ("FPC", "SH-1.0", "TF-", "SD", "LCD", "EPD", "SPK")):
            return False
        return any(k in v for k in ("TYPE-C", "USB", "DC", "BAT", "MX1.25", "PH2.0", "XH2.54")) or n in ("VBUS", "VBAT", "5V_IN")

    def is_pmos_switch_source_for(ref: str, net_name: str) -> bool:
        if not ref.upper().startswith("Q"):
            return False
        p_nets = {x.upper() for x in nets_by_part.get(ref, set())}
        cur = net_name.upper()
        upstream = {"3V3_AON", "3V3", "VDD", "VCC", "SYS_IN", "VBUS", "VBAT", "VBAT_PROT"}
        return (cur not in upstream) and bool(p_nets & upstream)

    def zero_ohm_fed_by_reg(ref: str, net_name: str) -> bool:
        if not (ref.upper().startswith("R") and is_zero_ohm(part_meta[ref]["label"])):
            return False
        other_nets = [x for x in nets_by_part.get(ref, set()) if x != net_name and x.upper() != ground_upper]
        for onet in other_nets:
            for peer_ref, pnets in nets_by_part.items():
                if peer_ref != ref and onet in pnets and part_meta.get(peer_ref, {}).get("role") in ("dcdc", "ldo", "charger"):
                    return True
        return False

    sources = []
    loads = []
    seen_source_nets: set[str] = set()
    source_by_net: dict[str, str] = {}
    skip_intermediate = ("BAT_DRV", "BAT_OR_", "BAT_SW")
    power_nets = [
        n for n in nets_out
        if n["class"] == "power" and not any(n["name"].upper().startswith(p) for p in skip_intermediate)
    ]

    for n in power_nets:
        nname = n["name"]
        if nname in seen_source_nets:
            continue

        def src_priority(q: list[str]) -> tuple[int, str]:
            ref = q[0]
            pm = part_meta[ref]
            if pm["role"] in ("dcdc", "ldo", "charger") and nname.upper() not in ("SYS_IN", "VBUS", "VBAT", "VBAT_PROT"):
                return (0, ref)
            if zero_ohm_fed_by_reg(ref, nname):
                return (1, ref)
            if pm["role"] == "battery" or (pm["role"] == "connector" and is_power_input_conn(ref, pm["label"], nname)):
                return (2, ref)
            if is_pmos_switch_source_for(ref, nname):
                return (3, ref)
            if ref.upper().startswith("D") and nname.upper() == "SYS_IN":
                return (3, ref)
            if ref.upper().startswith("L"):
                return (4, ref)
            if ref.upper().startswith("U") and pm["role"] not in ("soc_rf", "mcu", "imu", "microphone"):
                return (5, ref)
            return (9, ref)

        ranked = sorted(n["pins"], key=src_priority)
        if ranked and src_priority(ranked[0])[0] < 9:
            s_ref, s_pin = ranked[0]
            src_obj: dict = {
                "net": nname,
                "part": s_ref,
                "pin": s_pin,
                "v": infer_voltage(nname),
            }
            if s_ref in gnd_pin_by_part:
                src_obj["gnd_pin"] = gnd_pin_by_part[s_ref]
            sources.append(src_obj)
            seen_source_nets.add(nname)
            source_by_net[nname] = s_ref

    seen_loads: set[tuple[str, str]] = set()
    for n in power_nets:
        nname = n["name"]
        if nname not in source_by_net:
            continue
        for l_ref, l_pin in n["pins"]:
            pm = part_meta[l_ref]
            if (l_ref, nname) in seen_loads:
                continue
            if source_by_net.get(nname) == l_ref:
                continue
            if l_ref not in gnd_pin_by_part:
                continue
            is_periph_conn = (l_ref.upper().startswith(("J", "P")) and not is_power_input_conn(l_ref, pm["label"], nname))
            if not (l_ref.startswith("U") or is_periph_conn or pm["role"] in ("soc_rf", "mcu", "led", "microphone", "flash", "imu")):
                continue
            seen_loads.add((l_ref, nname))
            is_rf = pm["role"] in ("soc_rf", "rf_module")
            loads.append({
                "part": l_ref,
                "pin": l_pin,
                "net": nname,
                "i_avg_ma": 40.0 if is_rf else (25.0 if is_periph_conn else (12.0 if l_ref.startswith("U") else 5.0)),
                "i_peak_ma": 350.0 if is_rf else (100.0 if is_periph_conn else (45.0 if l_ref.startswith("U") else 15.0)),
                "kind": "rf" if is_rf else "dc",
                **({"f_hz": 2400000000} if is_rf else {}),
            })
            if len(loads) >= 12:
                break
        if len(loads) >= 12:
            break

    verify_block = {
        "gnd_net": ground_name,
        "sources": sources[:8],
        "loads": loads,
        "env": {"ta_c": 25},
    }
    if verify_override:
        verify_block.update(verify_override)

    return {
        "version": 1,
        "name": name,
        "board": {
            "outline": outline,
            "layers": layers,
            "thickness": 1.6,
            "track": 0.15,
            "space": 0.15,
            "via_d": 0.45,
            "two_sided": two_sided,
            "holes": [],
            "keepouts": [],
            "mask": "green",
        },
        "parts": parts_out,
        "nets": nets_out,
        "satellites": [],
        "rules": [],
        "verify": verify_block,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path, help="含 .epru 的 .epro2 归档、.epru 或 board-pack.json")
    ap.add_argument("--pcb", help="归档里有多块 PCB 时，按唯一标题选一块")
    ap.add_argument("--name", help="验证页面标题（默认取输入文件名）")
    ap.add_argument("-o", "--out", type=Path, help="输出 *-verify.html 路径")
    ap.add_argument("--layout-out", type=Path, help="顺带保存转换后的 layout.json 路径")
    ap.add_argument("--copper", type=Path, help="可选：同版 PCB 的已核实栅格化铜皮数据包")
    ap.add_argument("--verify-json", type=Path, help="自定义 verify 块（sources/loads/env）JSON")
    args = ap.parse_args()

    src = args.input.resolve()
    try:
        board_bytes = src.read_bytes()
        if src.suffix.lower() == ".json":
            if args.pcb:
                ap.error("--pcb 仅适用于工程输入")
            pack = read_json(board_bytes)
        else:
            pack = import_epro(src, args.pcb, data=board_bytes)
        if (not isinstance(pack, dict) or not isinstance(pack.get("board"), dict)
                or not isinstance(pack.get("parts"), list) or not pack["parts"]
                or not isinstance(pack.get("nets"), list)):
            raise ValueError("输入需要包含板框、器件和网络的板级数据包")
        verify_bytes = args.verify_json.read_bytes() if args.verify_json else b"{}"
        verify_override = read_json(verify_bytes)
        if not isinstance(verify_override, dict):
            raise ValueError("--verify-json 需要 JSON 对象")
        explicit = bool(verify_override.get("sources") and verify_override.get("loads") and verify_override.get("gnd_net"))
        if not explicit:
            print("电源或负载使用推断值。请按实际电源树、焊盘和负载工况核对。", file=sys.stderr)

        project = build_layout_project(pack, args.name or src.stem, verify_override=verify_override)
        ev = project["evidence"] = {"boardSha256": sha256(board_bytes).hexdigest(), "pcb": args.pcb,
                                    "verifySha256": sha256(verify_bytes).hexdigest(),
                                    "power": "explicit" if explicit else "inferred"}
        if "inputs" in verify_override:
            pins = verify_override["inputs"]
            require(isinstance(pins, dict) and pins.get("boardSha256") == ev["boardSha256"]
                    and pins.get("pcb") == args.pcb, "verify.inputs.boardSha256 或所选 PCB 与源板不同")
        if explicit and not args.copper:
            power_nets(project)
        copper = args.copper.read_bytes() if args.copper else None
        if copper is not None:
            ev["copperSha256"] = sha256(copper).hexdigest()
        html = render(project, copper, source_pack=pack)
        out_html = args.out or src.with_name(f"{src.stem}-verify.html")
        out_html.parent.mkdir(parents=True, exist_ok=True)
        if args.layout_out:
            args.layout_out.parent.mkdir(parents=True, exist_ok=True)
            args.layout_out.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
        out_html.write_text(html, encoding="utf-8")
    except (OSError, ValueError, KeyError, AttributeError, TypeError, IndexError, zipfile.BadZipFile) as error:
        ap.exit(1, f"{error}\n")
    print(f"已生成 2D/3D PCB 验证器: {out_html} ({out_html.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
