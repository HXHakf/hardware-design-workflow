#!/usr/bin/env python3
# Based on donghuixin/low-power-iot-hardware-design, MIT, see power_budget.LICENSE.
"""低功耗设备功耗预算计算器。

用法:
    python power_budget.py config.json [--json]

由电池参数、常开负载和周期性事件计算:
  - 平均电流及各项占比（折算到电池侧）
  - 续航估算（计入可用系数与自放电）
  - 峰值电流在电池内阻与路径电阻上的压降是否会低于系统最低电压
  - 压降不足时所需的储能电容

事件电流是扣除常开基线后的负载侧增量。starts_ms 列出周期内每次开始的时间，
见 power-overlap-example.json。每个窗口按峰值包络估算，平均电量仍用 current_mA。
一个 event 代表同一负载的重复动作，多个可并发的负载应拆成不同事件。
"""
import argparse
from hashlib import sha256
import json
import math
import sys
from decimal import Decimal


def nonnegative(value, label, *, positive=False):
    if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
            or (positive and value == 0)):
        raise ValueError(f"{label} 需要有限的{'正数' if positive else '非负数'}")
    return value


def event_budget(events, period, reg, vnom, rows):
    """Sweep half-open windows, including the tail from the previous period."""
    cycle = Decimal(str(period)) * 1000
    changes = {}
    peaks, untimed = {}, []
    for i, ev in enumerate(events):
        name = ev["name"]
        current = nonnegative(ev["current_mA"], name)
        peak = nonnegative(ev.get("peak_mA", current), name)
        duration = nonnegative(ev["duration_ms"], name, positive=True)
        width = Decimal(str(duration))
        starts = ev.get("starts_ms")
        if starts is not None and not isinstance(starts, list):
            raise ValueError(f"{name} 的 starts_ms 需要数组")
        count = nonnegative(ev.get("count_per_period", len(starts) if starts is not None else 1), name)
        if peak < current or width > cycle or Decimal(str(count)) * width > cycle:
            raise ValueError(f"{name} 峰值小于平均电流或动作时间超过周期")
        avg = current * duration / 1000 * count / period
        rows.append((name, "事件", to_battery_side(avg, reg, vnom, light_load=False)))
        peaks[i] = peak
        if starts is None:
            if count and peak:
                untimed.append(i)
            continue
        if len(starts) != count:
            raise ValueError(f"{name} 的 starts_ms 次数与 count_per_period 不同")
        times = sorted(Decimal(str(nonnegative(t, name))) for t in starts)
        for j, t in enumerate(times):
            next_start = times[j+1] if j+1 < len(times) else times[0] + cycle
            if t >= cycle or t + width > next_start:
                raise ValueError(f"{name} 起点超出周期或同一事件与自己重叠")
            # Split a cross-period pulse for peak search only. Account for charge once.
            for left, right in ((t, min(cycle, t+width)), (Decimal(0), t+width-cycle)):
                if left < right:
                    changes.setdefault(left, []).append((i, 1))
                    changes.setdefault(right, []).append((i, -1))
    active, best, window, highest = set(), [], None, 0
    edges = sorted(changes)
    # The sweep cuts at zero only for accounting. Compare complete continuous
    # windows on a ring, leaving a crossing end time in the next period.
    first = None
    left = None
    last_ids = None
    for t, end in zip(edges, edges[1:]):
        for i, sign in sorted(changes[t], key=lambda item: item[1]):
            if sign < 0:
                active.discard(i)
            elif peaks[i]:
                active.add(i)
        ids = tuple(sorted(active))
        if ids != last_ids:
            left, last_ids = t, ids
        if not ids:
            continue
        if left == 0:
            first = ids, end
        elif end == cycle and first and first[0] == ids:
            end += first[1]
        total = math.fsum(peaks[i] for i in ids)
        if total > highest or (total == highest and window and end-left > window[1]-window[0]):
            best, highest, window = list(ids), total, (left, end)
    # Legacy events have unknown relative timing. Include them once in the upper bound.
    ids = best + untimed
    return {
        "event": " + ".join(events[i]["name"] for i in ids) or "-",
        "load_peak_mA": math.fsum(peaks[i] for i in ids),
        "window_ms": list(map(float, window)) if window and not untimed else None,
        "untimed": [events[i]["name"] for i in untimed],
        "model": "potential_overlap" if untimed else "scheduled_envelope",
    }


def to_battery_side(i_load_ma, reg, vbat, light_load):
    """把稳压器输出侧电流折算到电池侧（不含 Iq）。"""
    kind = reg.get("type", "none")
    if kind in ("none", "ldo"):
        return i_load_ma
    if kind == "switcher":
        eff = reg.get("efficiency_sleep" if light_load else "efficiency_active", 0.85)
        vout = reg["vout_V"]
        return i_load_ma * vout / (vbat * eff)
    raise ValueError(f"未知的 regulator.type: {kind}")


def compute(cfg):
    bat = cfg["battery"]
    reg = cfg.get("regulator", {"type": "none"})
    sysc = cfg.get("system", {})
    period = nonnegative(cfg["period_s"], "period_s", positive=True)
    vnom = nonnegative(bat["nominal_V"], "nominal_V", positive=True)
    v_eol = nonnegative(bat.get("eol_open_circuit_V", vnom), "eol_open_circuit_V", positive=True)
    if reg.get("type") == "switcher":
        nonnegative(reg["vout_V"], "vout_V", positive=True)
        for key in ("efficiency_active", "efficiency_sleep"):
            if nonnegative(reg.get(key, 0.85), key, positive=True) > 1:
                raise ValueError(f"{key} 不能超过 1")

    rows = []  # (名称, 类别, 电池侧平均电流 mA)

    iq = nonnegative(reg.get("iq_uA", 0.0), "iq_uA") / 1000.0
    eol_base = iq
    for item in cfg.get("always_on", []):
        i_ma = nonnegative(item["current_uA"], "current_uA") / 1000.0
        # at_battery: 直接挂在电池上的负载（如分压器、保护芯片），不经稳压器
        if not item.get("at_battery", False):
            eol_base += to_battery_side(i_ma, reg, v_eol, light_load=True)
            i_ma = to_battery_side(i_ma, reg, vnom, light_load=True)
        else:
            eol_base += i_ma
        rows.append((item["name"], "常开", i_ma))

    if iq:
        rows.append(("稳压器 Iq", "常开", iq))

    peak = event_budget(cfg.get("events", []), period, reg, vnom, rows)

    i_avg = sum(r[2] for r in rows)
    sleep = sum(r[2] for r in rows if r[1] == "常开")

    # 续航
    cap = nonnegative(bat["capacity_mAh"], "capacity_mAh", positive=True)
    usable = nonnegative(bat.get("usable_fraction", 0.8), "usable_fraction", positive=True)
    sd_pct = nonnegative(bat.get("self_discharge_pct_per_year", 0.0), "self_discharge_pct_per_year")
    if usable > 1 or sd_pct > 100:
        raise ValueError("可用容量系数或自放电比例越界")
    sd_ma = cap * sd_pct / 100.0 / 8760.0  # 自放电等效电流
    hours = cap * usable / (i_avg + sd_ma) if (i_avg + sd_ma) > 0 else None

    # 峰值压降（按电池末期条件）
    r_int = nonnegative(bat.get("eol_internal_resistance_ohm", bat.get("internal_resistance_ohm", 0.0)), "内阻")
    r_path = nonnegative(sysc.get("path_resistance_ohm", 0.0), "路径电阻")
    v_min_req = nonnegative(sysc.get("min_input_V", 0.0), "最低输入电压")
    missing = [key for obj, key in ((bat, "eol_open_circuit_V"), (bat, "eol_internal_resistance_ohm"),
                                    (sysc, "path_resistance_ohm"), (sysc, "min_input_V")) if key not in obj]
    if reg.get("type") == "switcher":
        missing.extend(k for k in ("efficiency_sleep", "efficiency_active") if k not in reg)
    if peak["untimed"]:
        missing.append("starts_ms (" + ", ".join(peak["untimed"]) + ")")
    if not rows or not i_avg:
        missing.append("有效负载")
    # 升压/降压时电池侧峰值电流按末期电压折算
    peak_bat_ma = to_battery_side(peak["load_peak_mA"], reg, v_eol, light_load=False) + eol_base
    v_droop = peak_bat_ma / 1000.0 * (r_int + r_path)
    v_at_peak = v_eol - v_droop
    peak_ok = None if missing else v_at_peak >= v_min_req

    # 储能电容：保守地假设脉冲电流全部由电容提供
    cap_needed_uF = None
    allowed_dv = v_eol - v_min_req
    if peak_ok is False and allowed_dv > 0 and peak["window_ms"]:
        peak_dur_ms = peak["window_ms"][1] - peak["window_ms"][0]
        cap_needed_uF = peak_bat_ma / 1000.0 * (peak_dur_ms / 1000.0) / allowed_dv * 1e6

    return {
        "rows": [{"name": n, "kind": k, "avg_uA": i * 1000.0, "share_pct": (i / i_avg * 100.0 if i_avg else 0.0)} for n, k, i in rows],
        "avg_current_uA": i_avg * 1000.0,
        "sleep_current_uA": sleep * 1000.0,
        "self_discharge_equiv_uA": sd_ma * 1000.0,
        "life_hours": hours,
        "life_days": hours / 24.0 if hours is not None else None,
        "life_years": hours / 8760.0 if hours is not None else None,
        "peak": {
            **peak,
            "missing": missing,
            "battery_peak_mA": peak_bat_ma,
            "eol_voltage_V": v_eol,
            "series_resistance_ohm": r_int + r_path,
            "droop_V": v_droop,
            "voltage_at_peak_V": v_at_peak,
            "min_required_V": v_min_req,
            "ok": peak_ok,
            "bulk_cap_needed_uF": cap_needed_uF,
        },
    }


def render(cfg, res):
    out = []
    out.append(f"电池: {cfg['battery'].get('name', '?')}  {cfg['battery']['capacity_mAh']} mAh  周期: {cfg['period_s']} s")
    out.append("")
    out.append(f"{'项目':<28}{'类别':<6}{'平均电流(µA)':>14}{'占比':>8}")
    out.append("-" * 60)
    for r in sorted(res["rows"], key=lambda x: -x["avg_uA"]):
        out.append(f"{r['name']:<28}{r['kind']:<6}{r['avg_uA']:>14.3f}{r['share_pct']:>7.1f}%")
    out.append("-" * 60)
    out.append(f"睡眠(常开)电流合计: {res['sleep_current_uA']:.3f} µA")
    out.append(f"平均电流(电池侧):   {res['avg_current_uA']:.3f} µA")
    out.append(f"自放电等效电流:     {res['self_discharge_equiv_uA']:.3f} µA")
    if res["life_days"] is None:
        out.append("未记录有效耗电，续航待核实")
    else:
        out.append(f"估算续航 {res['life_days']:.1f} 天 ≈ {res['life_years']:.2f} 年")
    p = res["peak"]
    out.append("")
    label = "可能并发上界" if p["untimed"] else "时序峰值包络"
    window = p["window_ms"]
    when = ""
    if window:
        start, end = (str(v).removesuffix(".0") for v in window)
        when = f" [{start}, {end}) ms"
        # Compare in the scheduler's decimal units, not a rounded float product.
        if Decimal(end) > Decimal(str(cfg["period_s"])) * 1000:
            when += "（跨周期连续）"
    out.append(f"{label}{when}「{p['event']}」负载增量 {p['load_peak_mA']:.1f} mA，电池侧 {p['battery_peak_mA']:.1f} mA")
    verdict = "待核实，缺 " + ", ".join(p["missing"]) if p["missing"] else ("估算满足" if p["ok"] else "估算不满足")
    out.append(f"  {p['eol_voltage_V']:.2f} V − {p['battery_peak_mA']/1000:.4f} A × {p['series_resistance_ohm']:.2f} Ω = {p['voltage_at_peak_V']:.2f} V"
               f"  (要求 ≥ {p['min_required_V']:.2f} V) → {verdict}")
    if p["bulk_cap_needed_uF"] is not None:
        out.append(f"  仅该峰值窗口全由理想电容供电时约 {p['bulk_cap_needed_uF']:.0f} µF，未计前后负载、ESR 和回充。")
    elif p["ok"] is False:
        out.append("  需复核常开负载、内阻及输入裕量。")
    out.append("")
    out.append("这是静态估算。开关电源按末期开路电压折算，未考虑输入下跌后电流增大。请用样机波形复核。")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="低功耗设备功耗预算计算器")
    ap.add_argument("config", help="JSON 配置文件路径")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = ap.parse_args()
    try:
        with open(args.config, "rb") as f:
            raw = f.read()
        cfg = json.loads(raw)
        res = compute(cfg)
        res["configSha256"] = sha256(raw).hexdigest()
        res["context"] = cfg.get("context", {})
    except (KeyError, ValueError, TypeError, OSError, AttributeError) as error:
        ap.error(str(error))
    if args.json:
        json.dump(res, sys.stdout, ensure_ascii=False, indent=2, allow_nan=False)
        print()
    else:
        print(render(cfg, res))


if __name__ == "__main__":
    main()
