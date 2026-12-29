#!/usr/bin/env python3
"""核对布局与布线范围。支持已审方案一次记录，也保留逐关确认。
proposal、batches、ask 都只读。record-plan 只登记已有的用户决定，
不会推断同意、批准写入、免除检查或授权投板。详见 references/19-design-gate.md。
"""
from __future__ import annotations

import argparse
import math
import copy
import datetime as _dt
import hashlib
import json
import re
import sys
from pathlib import Path

KIND = "lpiot-design-brief"
GATES = ["G0", "G1", "G2", "G3", "G4", "G5", "G6"]
SECTION = {
    "G0": "G0_requirements",
    "G1": "G1_mechanical",
    "G2": "G2_partition",
    "G3": "G3_layout_check",
    "G4": "G4_routing_plan",
    "G5": "G5_finish",
    "G6": "G6_acceptance",
}
TITLE = {
    "G0": "需求与工艺",
    "G1": "板框、外壳与固定位置",
    "G2": "功能分区与布局评审",
    "G3": "布局检查",
    "G4": "布线规划：叠层、优先级、约束、验收标准",
    "G5": "丝印、位号编号与泪滴",
    "G6": "交付验收",
}
STAGES = {"place": ["G0", "G1"], "route": ["G0", "G1", "G2", "G3", "G4"], "finish": ["G0", "G1", "G2", "G3", "G4", "G5"], "deliver": GATES}
STAGE_NAME = {"place": "开始摆放器件", "route": "开始布线（含自动布线、自动修复、写入 EDA）", "finish": "导出 Gerber / 坐标文件",
              "deliver": "宣布完成 / 交付打样"}

PLACEHOLDER = re.compile(
    r"^\s*(?:|待填|待定|tbd|todo|\?+|？+|xx+|n/?a|未知|不知道|随便|都行|随你|"
    r"(?:请)?(?:由你|你来?|你?帮我)(?:定|决定|挑选?|选型?|选择|看着办)吧?)[。！.!]*\s*$", re.I)


def template():
    """待填模板。先从工程与现有决定补齐数据。"""
    return {
        "kind": KIND,
        "version": 2,
        "project": {"name": "待填", "owner": "待填"},
        "roles": {},
        "G0_requirements": {
            "function": "待填：这块板做什么、给谁用、在什么场景下用（不少于一句完整的话）",
            "power": {"source": "待填：如 CR2032 / 1S 锂电 500 mAh / USB 5 V", "peak_ma": "待填", "sleep_ua": "待填"},
            "wireless": "待填：BLE / Wi-Fi / LoRa / 无",
            "environment": "待填：温度、佩戴/固定方式、防水等",
            "fab": {"layers": "待填", "thickness_mm": "待填", "fab": "待填：如 JLC", "tier": "待填：standard / 加价档"},
        },
        "G1_mechanical": {
            "outline": {"shape": "待填：rect / round / dxf", "w_mm": "待填", "h_mm": "待填", "file": ""},
            "enclosure": {"material": "待填：塑料 / 金属 / 无外壳", "max_height_top_mm": "待填", "max_height_bottom_mm": "待填"},
            "holes": "待填：固定孔列表 [{x_mm,y_mm,d_mm}]，没有就写 无",
            "fixed": "待填：位置被外壳决定的器件 [{ref, what, edge: left/right/top/bottom, along_mm, tol_mm, side, reason}]",
            "keepouts": "待填：禁布区 [{rect_mm:[x0,y0,x1,y1] 或 rect_frac, reason}]，没有就写 无",
        },
        "G2_partition": {
            "blocks": "待填：功能块 [{name, parts:[位号…], region, why}]，region 可写 left/right/top/bottom/top-left… 或 [fx0,fy0,fx1,fy1]（板框比例，y 向上）",
            "signal_flow": "待填：电源和信号从哪里进、经过哪些块、到哪里去，例如 USB(左) → 充电 → LDO → MCU(中) → 射频与天线(右)",
            "layout_review": {"screenshot": "待填：用户看过并认可的布局截图文件名", "notes": ""},
        },
        "G3_layout_check": {
            "report": "待填：layout_lint.py 生成的 JSON 报告路径",
            "accepted_exceptions": "待填：用户同意保留的 P1/P2 问题 [{rule, refs, why}]，没有就写 无",
        },
        "G4_routing_plan": {
            "stackup": "待填：每层用途 [{layer, use}]，例如 B.Cu 完整地平面",
            "priorities": "待填：布线顺序 [{tier, class, nets:[…], method: 手工/工具辅助, rules}]，先射频、晶振、开关回路、高速差分",
            "diff_pairs": "待填：差分对 [{p, n, impedance_ohm, skew_mm}]，没有就写 无",
            "power_nets": "待填：电源网络 [{net, current_ma, width_mm}]",
            "length_groups": "无",
            "acceptance": {"drc_zero": True, "human_review": True},
        },
        "G5_finish": finish_template(),
        "G6_acceptance": {
            "route_report": "待填：route_lint.py lint --json 的报告路径",
            "drc_errors": "待填：EDA 原生 DRC 的错误数",
            "screenshots": "待填：用户看过的布线截图 [文件名…]",
        },
        "confirmations": {},
    }


# ------------------------------------------------------------------ G5：丝印、位号编号、泪滴的引导问题
# (路径, 问题, 选项, 推荐, 为什么要问)。选项为空表示自由填写；建议、决策与核实结果分别记录。
FINISH_QUESTIONS = [
    ("silk.process", "丝印用什么工艺？", ["标准丝印", "高精度丝印", "镂空字"], "标准丝印",
     "决定最小线宽和字高：嘉立创标准丝印线宽 ≥ 0.153 mm、字高 ≥ 1.0 mm；高精度可到 0.1 mm / 0.8 mm（看板厂是否支持、是否加价）；镂空字要 0.2 mm / 1.5 mm"),
    ("silk.text_height_mm", "位号和文字的字高（mm）？", [], "1.0",
     "小于工艺下限会糊成一团；板子很挤可以只印关键器件，而不是把字缩到印不出来"),
    ("silk.line_width_mm", "文字线宽（mm）？", [], "0.153",
     "字高与线宽约 6:1 最清楚；线太细会断笔"),
    ("silk.pad_clearance_mm", "丝印离焊盘至少多远（mm）？", [], "0.2",
     "板厂会把压到焊盘的丝印自动裁掉（字会残缺），至少 0.15 mm，建议 0.2–0.25 mm"),
    ("silk.designators", "位号怎么印？", ["全部显示", "只印关键器件", "不印（用装配图）"], "不印（用装配图）",
     "全部显示方便调试和维修；板子太小可以只印芯片、接口、晶振、按键、二极管、电池等，阻容靠装配图"),
    ("silk.orientation", "文字方向怎么统一？", ["0° 和 90°", "全部 0°"], "0° 和 90°",
     "全板只用两种读向（从下往上、从左往右），装配和维修时不用转板；倒着或斜着的字最容易看错"),
    ("silk.polarity", "极性和 1 脚怎么标？", [], "芯片 1 脚圆点，二极管和 LED 阴极横杠，电解或钽电容 + 号，接口 1 脚三角",
     "贴片和手焊最常见的错误就是贴反；标记要在贴片后还看得到（不要只画在器件下面）"),
    ("silk.labels", "哪些接口、按键、指示灯、测试点要印说明？", [], "[{ref: J1, text: USB}, {ref: SW1, text: RST}, …]，没有写 无",
     "用户和测试人员只看丝印认接口；写成 [{ref, text}] 列表，检查时会在器件旁边找这段文字"),
    ("silk.board_marking", "板名、版本号（可加日期、作者）？", [], "{name: 板名, version: V1.0}",
     "改版后最怕分不清哪块板是哪一版；版本号每次改板都要改"),
    ("silk.warnings", "要不要警示标注（电池极性、高压、禁止热插拔、ESD 敏感）？", [], "无",
     "有电池座、外部电源输入或高压时建议加；写成文字列表，没有写 无"),
    ("silk.compliance", "要不要认证或回收标志（CE、FCC ID、WEEE、UL 94V-0 等）？", [], "无",
     "量产或出口才需要；位置和尺寸按认证要求，没有写 无"),
    ("silk.jlc_order_no", "嘉立创订单号印在哪里？", ["板厂默认位置", "指定位置", "不加"], "指定位置",
     "默认会落在空白处，可能在外壳开窗或导光柱下；指定位置就放一行 JLCJLCJLCJLC 占位；不加可能要加价，以下单页为准"),
    ("silk.bottom_silk", "底面要不要丝印？", ["需要", "不需要"], "需要",
     "底面有器件、测试点或要写板名时需要；底面文字要镜像"),
    ("annotation.scheme", "位号编号用什么方式？", ["按位置重新编号", "按原理图顺序", "保持现状"], "保持现状",
     "按位置（从上到下、从左到右）编号，维修时按位号找器件最快；重新编号后必须反标回原理图，BOM 和坐标文件才对得上"),
    ("annotation.back_annotated", "位号改动是否已经反标回原理图，BOM 和坐标文件重新导出？", ["是", "没有改动"], "是",
     "PCB 和原理图位号不一致时，贴片厂会按错的 BOM 贴料"),
    ("teardrops.policy", "泪滴怎么加？", ["全部焊盘与过孔", "仅过孔和插件孔", "不加"], "全部焊盘与过孔",
     "泪滴加固线和焊盘、过孔的连接，钻孔偏位或热应力时线不容易断；细线（≤ 0.2 mm）进大焊盘尤其要加"),
    ("teardrops.exclude_rf_diff", "射频和差分线上要不要去掉泪滴？", ["去掉", "保留"], "去掉",
     "泪滴会让线宽在焊盘前突变，影响 50 Ω 射频和差分阻抗；一般不加"),
    ("teardrops.done", "泪滴执行了吗？（执行后要重新铺铜）", ["已执行并重新铺铜", "不加泪滴"], "已执行并重新铺铜",
     "泪滴要在布线定稿后执行，之后改线要重新执行；嘉立创扩展读不到泪滴，靠这一项和截图确认"),
    ("silk.review.screenshot", "用户看过的丝印截图（只开丝印层和焊盘，或 3D 预览）", [], "silk-top.png",
     "工具查不出“看起来乱”“指认不清”这种问题，必须用户自己看一遍"),
    ("silk.review.polarity_checked", "是否已对照原理图逐个核对极性器件和 1 脚标记？", ["已核对"], "已核对",
     "封装库里的 1 脚标记可能是错的，或者被位号挡住；工具只能找到“有没有标记”，标得对不对要人看"),
]
FINISH_DEFAULT = {"silk.process": "标准丝印"}
FINISH_FREEFORM = {"silk.labels", "silk.warnings", "silk.board_marking", "silk.text_height_mm", "silk.line_width_mm", "silk.pad_clearance_mm"}


def finish_template():
    t = {"silk": {"review": {}}, "annotation": {}, "teardrops": {}}
    for path, q, opts, rec, why in FINISH_QUESTIONS:
        cur = t
        keys = path.split(".")
        for k in keys[:-1]:
            cur = cur.setdefault(k, {})
        cur[keys[-1]] = "待填：" + q + (f"（{' / '.join(opts)}）" if opts else "")
    t["annotation"]["bom"] = ""
    t["report"] = "待填：finish_lint.py --json 的报告路径"
    t["accepted_exceptions"] = "待填：用户同意保留的 P1 问题 [{rule, refs, why}]，没有就写 无"
    return t


FINISH_VOLATILE = (("report",), ("result",), ("accepted_exceptions",), ("silk", "review"), ("teardrops", "done"), ("annotation", "back_annotated"))


def finish_rules_hash(b):
    """G5 里影响检查结果的决定（去掉报告、截图、保留问题、执行记录）的哈希；finish_lint.py 写进报告，用来判断报告是否过期。"""
    d = copy.deepcopy(get(b, "G5_finish") or {})
    for path in FINISH_VOLATILE:
        cur = d
        for k in path[:-1]:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if isinstance(cur, dict):
            cur.pop(path[-1], None)
    return hashlib.sha256(canonical(d).encode("utf-8")).hexdigest()


def migrate(b):
    """旧版（G5 是交付验收）→ 新版：G5 丝印 / 位号 / 泪滴，G6 交付验收。旧的 G5 确认作废。"""
    if isinstance(b, dict) and "G5_acceptance" in b and "G6_acceptance" not in b:
        b["G6_acceptance"] = b.pop("G5_acceptance")
        conf = b.get("confirmations") or {}
        if "G5" in conf:
            conf["G6_legacy"] = conf.pop("G5")
        b.setdefault("G5_finish", finish_template())
        b["version"] = max(2, int(b.get("version") or 1))
    return b


# ------------------------------------------------------------------ 取值与校验
def get(d, path):
    cur = d
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def is_blank(v):
    return v is None or (isinstance(v, str) and (PLACEHOLDER.match(v) or v.strip().startswith("待填")))


def is_none_word(v):
    return isinstance(v, str) and v.strip() in ("无", "没有", "none", "None", "NONE")


def num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    if isinstance(v, str):
        try:
            n = float(v.strip())
            return n if math.isfinite(n) else None
        except ValueError:
            return None
    return None


def req_text(path, label, min_len=1):
    def chk(b, base=None):
        v = get(b, path)
        if is_blank(v) or not isinstance(v, str) or len(v.strip()) < min_len:
            return [f"{label}（{path}）" + (f"：至少 {min_len} 个字，说清楚" if min_len > 1 else "")]
        return []
    return chk


def req_num(path, label, lo=None):
    def chk(b, base=None):
        v = num(get(b, path))
        if v is None:
            return [f"{label}（{path}）：要一个数字"]
        if lo is not None and v < lo:
            return [f"{label}（{path}）：不能小于 {lo}"]
        return []
    return chk


def req_list(path, label, min_items=1, item_keys=(), allow_none=False):
    def chk(b, base=None):
        v = get(b, path)
        if allow_none and (is_none_word(v) or v == []):
            return []
        if not isinstance(v, list) or len(v) < min_items:
            return [f"{label}（{path}）：至少 {min_items} 项" + ("；确实没有就写 无" if allow_none else "")]
        out = []
        for i, it in enumerate(v):
            if item_keys and not isinstance(it, dict):
                out.append(f"{label} 第 {i + 1} 项应写成对象，含 {'、'.join(item_keys)}")
                continue
            for k in item_keys:
                x = it.get(k)
                if is_blank(x) if not isinstance(x, list) else not x:
                    out.append(f"{label} 第 {i + 1} 项缺 {k}")
        return out
    return chk


def req_outline(b, base=None):
    o = get(b, "G1_mechanical.outline") or {}
    f = o.get("file")
    if isinstance(f, str) and f.strip() and not is_blank(f):
        return []
    if (num(o.get("w_mm")) or 0) > 0 and (num(o.get("h_mm")) or 0) > 0:
        return []
    return ["板框（G1_mechanical.outline）：给出外形尺寸 w_mm × h_mm，或外壳图纸导出的 DXF 文件"]


def req_fixed_edges(b, base=None):
    v = get(b, "G1_mechanical.fixed")
    out = []
    if isinstance(v, list):
        for i, it in enumerate(v):
            if isinstance(it, dict) and it.get("edge") not in (None, "left", "right", "top", "bottom", "inner"):
                out.append(f"固定件第 {i + 1} 项 edge 只能是 left/right/top/bottom/inner")
    return out


def req_stackup_layers(b, base=None):
    st, n = get(b, "G4_routing_plan.stackup"), num(get(b, "G0_requirements.fab.layers"))
    if isinstance(st, list) and n and (len(st) != n or len({str(r.get("layer", "")).strip()
            for r in st if isinstance(r, dict)}) != len(st)):
        return ["叠层清单和实际层数不一致或有重复层"]
    return []


def req_min_score(b, base=None):
    raw = get(b, "G4_routing_plan.acceptance.route_lint_min_score")
    if raw is not None and (num(raw) is None or not 0 <= num(raw) <= 100):
        return ["本项目另行约定的分数应为 0 到 100"]
    return []


def _load_report(b, key_path, key_result, base):
    """报告可以是文件路径（命令行），也可以直接内嵌（EDA 扩展写入的 result 对象）。返回 (报告, 错误列表)。"""
    emb = get(b, key_result)
    if isinstance(emb, dict):
        return emb, []
    p = get(b, key_path)
    if is_blank(p) or not isinstance(p, str):
        return None, []
    path = Path(p) if base is None or Path(p).is_absolute() else Path(base) / p
    if not path.exists():
        return None, [f"报告 {p} 不存在"]
    try:
        return _read_json(path), []
    except Exception:
        return None, [f"报告 {p} 读不出来"]


def req_layout_report(b, base=None):
    rep, err = _load_report(b, "G3_layout_check.report", "G3_layout_check.result", base)
    if err:
        return [e + "：先运行 layout_lint.py --brief … --json <报告>" for e in err]
    if rep is None:
        return ["布局检查报告（G3_layout_check.report）：运行 layout_lint.py --brief design-brief.json --json layout-lint.json，或在扩展“布局”页记录"]
    out = []
    if rep.get("kind") != "lpiot-layout-lint":
        out.append("布局检查报告不是 layout_lint.py / 扩展生成的")
    if rep.get("p0", 1) > 0:
        out.append(f"布局检查还有 {rep.get('p0')} 个 P0：改完布局重新检查")
    if rep.get("brief_hash") != gate_hash(b, "G2"):
        out.append("布局检查报告是按旧的 G0–G2 内容生成的：重新运行 layout_lint.py")
    return out


def req_route_report(b, base=None):
    rep, err = _load_report(b, "G6_acceptance.route_report", "G6_acceptance.route_result", base)
    if err:
        return [e + "：运行 route_lint.py lint 板子 --json <报告>" for e in err]
    if rep is None:
        return ["布线检查报告（G6_acceptance.route_report）：运行 route_lint.py lint 板子 --json route-lint.json，或在扩展里记录"]
    out = []
    score = rep.get("score")
    need = num(get(b, "G4_routing_plan.acceptance.route_lint_min_score"))
    # Earlier routing-report v1 files carry the full violation list without a p0 total.
    violations = rep.get("violations")
    count = rep.get("p0")
    if isinstance(violations, list) and all(isinstance(x, dict) and x.get("sev") in
                                            ("P0","P1","P2","P3","INFO") for x in violations):
        observed = sum(x["sev"] == "P0" for x in violations)
        if "p0" not in rep and rep.get("kind") == "routing-report":
            count = observed
        if count != observed:
            out.append("布线报告中的 P0 数量与明细不一致")
    elif "violations" in rep:
        out.append("布线问题清单格式不完整")
    if (rep.get("kind") != "routing-report" or type(count) is not int or count != 0
            or rep.get("pass") is not True or not isinstance(violations, list)):
        out.append("布线未通过，或缺少可核实的 P0 结果")
    if need is not None and (num(score) is None or num(score) < need):
        out.append(f"布线得分 {score} 低于验收线 {need:g}")
    return out


def req_drc_zero(b, base=None):
    v = num(get(b, "G6_acceptance.drc_errors"))
    if v is None:
        return ["DRC 错误数（G6_acceptance.drc_errors）：在 EDA 里跑一次 DRC 填数字"]
    if v != 0:
        return [f"DRC 还有 {int(v)} 个错误"]
    return []


def req_finish_answers(b, base=None):
    """核对 G5 的设计值和执行证据。"""
    out = []
    for path, q, opts, rec, why in FINISH_QUESTIONS:
        v = get(b, "G5_finish." + path)
        if opts and path not in FINISH_FREEFORM and not isinstance(v, str):
            out.append(f"{q}（G5_finish.{path}）：需要明确的选项或核验结果")
            continue
        if isinstance(v, bool) or (isinstance(v, (int, float)) and not isinstance(v, bool)):
            continue
        if isinstance(v, (list, dict)) and v:
            continue
        if is_blank(v) or (isinstance(v, str) and not v.strip()) or v == [] or v == {}:
            out.append(f"{q}（G5_finish.{path}）" + (f"：选 {' / '.join(opts)}" if opts else "") + f"，推荐 {rec}")
            continue
        if opts and path not in FINISH_FREEFORM and isinstance(v, str) and v.strip() not in opts:
            out.append(f"{q}（G5_finish.{path}）：只能选 {' / '.join(opts)}，现在是“{v}”")
    return out


def req_finish_values(b, base=None):
    """数值是否满足所选工艺的下限；板名、版本、标注列表的格式。"""
    out = []
    f = get(b, "G5_finish") or {}
    s = f.get("silk") or {}
    proc = {"标准丝印": (0.153, 1.0), "高精度丝印": (0.1, 0.8), "镂空字": (0.2, 1.5)}.get(s.get("process"))
    if proc:
        h, w, c = num(s.get("text_height_mm")), num(s.get("line_width_mm")), num(s.get("pad_clearance_mm"))
        if s.get("text_height_mm") is not None and not is_blank(s.get("text_height_mm")) and (h is None or h < proc[1]):
            out.append(f"字高（G5_finish.silk.text_height_mm）：{s.get('process')} 至少 {proc[1]:g} mm")
        if s.get("line_width_mm") is not None and not is_blank(s.get("line_width_mm")) and (w is None or w < proc[0] - 0.005):
            out.append(f"线宽（G5_finish.silk.line_width_mm）：{s.get('process')} 至少 {proc[0]:g} mm")
        if s.get("pad_clearance_mm") is not None and not is_blank(s.get("pad_clearance_mm")) and (c is None or c < 0.15):
            out.append("丝印离焊盘（G5_finish.silk.pad_clearance_mm）：至少 0.15 mm")
    bm = s.get("board_marking")
    if isinstance(bm, dict):
        for k, zh in (("name", "板名"), ("version", "版本号")):
            if is_blank(bm.get(k)) or not str(bm.get(k)).strip():
                out.append(f"{zh}（G5_finish.silk.board_marking.{k}）")
    elif bm is not None and not is_blank(bm):
        out.append("板名与版本（G5_finish.silk.board_marking）：写成 {name, version}")
    lb = s.get("labels")
    if isinstance(lb, list):
        for i, it in enumerate(lb):
            if not isinstance(it, dict) or is_blank(it.get("ref")) or is_blank(it.get("text")):
                out.append(f"说明丝印第 {i + 1} 项（G5_finish.silk.labels）：写成 {{ref, text}}")
    elif lb is not None and not is_blank(lb) and not is_none_word(lb):
        out.append("说明丝印（G5_finish.silk.labels）：写成 [{ref, text}] 列表，没有写 无")
    wn = s.get("warnings")
    if wn is not None and not is_blank(wn) and not is_none_word(wn) and not isinstance(wn, list):
        out.append("警示标注（G5_finish.silk.warnings）：写成文字列表，没有写 无")
    td = f.get("teardrops") or {}
    if td.get("policy") == "不加" and td.get("done") == "已执行并重新铺铜":
        out.append("泪滴策略是“不加”，执行记录却是“已执行”：两项要一致")
    if td.get("policy") in ("全部焊盘与过孔", "仅过孔和插件孔") and td.get("done") == "不加泪滴":
        out.append("泪滴策略要求加泪滴，执行记录却是“不加泪滴”：执行泪滴并重新铺铜后再填")
    return out


def finish_unresolved(rep, b):
    """报告里的 P1 减去用户同意保留的（按当前 G5_finish.accepted_exceptions 重新算）。"""
    acc = get(b, "G5_finish.accepted_exceptions")
    acc = acc if isinstance(acc, list) else []
    keys = set()
    for a in acc:
        if isinstance(a, dict) and not is_blank(a.get("why")) and a.get("rule"):
            r = a.get("refs")
            keys.add((a["rule"], (r[0] if isinstance(r, list) and r else (r if isinstance(r, str) else ""))))
    out = []
    for v in rep.get("issues") or []:
        if v.get("sev") != "P1":
            continue
        k0 = (v.get("refs") or [""])[0]
        if (v.get("rule"), k0) in keys or (v.get("rule"), "") in keys:
            continue
        out.append(v)
    return out


def req_finish_report(b, base=None):
    rep, err = _load_report(b, "G5_finish.report", "G5_finish.result", base)
    if err:
        return ["出图前检查报告（G5_finish.report）：" + e + "，运行 finish_lint.py 板子 --brief design-brief.json --json finish-lint.json" for e in err]
    if rep is None:
        return ["出图前检查报告（G5_finish.report）：运行 finish_lint.py 板子 --brief design-brief.json --json finish-lint.json，或在扩展“丝印”页记录"]
    out = []
    if rep.get("kind") != "lpiot-finish-lint":
        return ["出图前检查报告不是 finish_lint.py / 扩展生成的"]
    if rep.get("rules_hash") != finish_rules_hash(b):
        out.append("出图前检查报告是按旧的 G5 决定生成的（或生成时没带 --brief）：重新检查")
    if rep.get("p0", 1) > 0:
        out.append(f"出图前检查还有 {rep.get('p0')} 个 P0（位号未编号或重复）：在原理图里重新编号，更新到 PCB 再检查")
    un = finish_unresolved(rep, b)
    if un:
        ex = "；".join(f"{v.get('rule')} {'、'.join(v.get('refs') or [])}" for v in un[:4])
        out.append(f"还有 {len(un)} 个 P1 没改也没有用户同意保留：{ex}{' 等' if len(un) > 4 else ''}（改掉，或把用户同意保留的写进 accepted_exceptions，附原因）")
    td = get(b, "G5_finish.teardrops") or {}
    if rep.get("teardrop_source") in (None, "none") and td.get("policy") not in (None, "不加") and td.get("done") != "已执行并重新铺铜":
        out.append("读不到泪滴：在 EDA 里执行泪滴并重新铺铜，再把 G5_finish.teardrops.done 填成“已执行并重新铺铜”")
    return out


# ------------------------------------------------------------------ 能力边界：只布确认范围内的网络
MAX_SCOPE_NETS = 8
WILDCARD = re.compile(r"^\s*(?:\*|(?:all|any|rest|others?|everything)(?:\s+nets?)?|"
                      r"(?:全部|所有|全板|剩下的?|其余|其他|其它|剩余)(?:网络|网)?)\s*$", re.I)
BOUNDARY = ("从当前布局和确认过的具体网络清单生成分批计划，每批最多 8 网。"
            "全部或剩余指计划范围，实际批次仍需列明网络。")


def route_scope(b, nets, plan_nets=None, base=None):
    """检查这一批要布的网络是否在能力边界内。返回问题列表；空表示可以布。"""
    out = []
    names = [n.strip() for n in (nets or []) if isinstance(n, str) and n.strip()]
    review = group_review(b, "G4", base)
    if not names and review and plan_nets:
        names = list(plan_nets)
    if not names:
        return ["没有点名要布的网络。" + BOUNDARY]
    wild = [n for n in names if WILDCARD.match(n)]
    if wild:
        return [f"“{'、'.join(wild)}”不是网络名。" + BOUNDARY]
    if len(names) > MAX_SCOPE_NETS:
        out.append(f"一次点名了 {len(names)} 个网络，超过 {MAX_SCOPE_NETS} 个：这已经是大范围布线，请按 batches 拆分。")
    explicit, star = set(), False
    sts = {str(t): st for t, _, st, _ in tier_states(b)}
    for i, t in enumerate(tier_list(b)):
        if not review and sts.get(str(t.get("tier", i + 1))) != "confirmed":
            continue
        for n in t.get("nets") or []:
            if n == "*":
                star = True
            else:
                explicit.add(n)
    unknown = [n for n in names if n not in explicit and not star]
    if unknown:
        out.append(f"{'、'.join(unknown[:6])} 不在已确认的布线优先级里：先复核本版 G4 的范围。")
    if plan_nets is not None:
        extra = sorted(set(plan_nets) - set(names))
        if extra:
            out.append(f"走线里还有没点名的网络：{'、'.join(extra[:6])}{' 等' if len(extra) > 6 else ''}。只能处理当前批次的网络。")
    return out


def req_length_groups(b, base=None):
    """等长组（可选）：[{name, nets: [≥ 2 个], tol_mm}]，没有写 无。由用户决定哪些线要等长。"""
    v = get(b, "G4_routing_plan.length_groups")
    if v is None or is_blank(v) or is_none_word(v) or v == []:
        return []
    if not isinstance(v, list):
        return ["等长组（G4_routing_plan.length_groups）：写成 [{name, nets, tol_mm}]，没有写 无"]
    out = []
    for i, g in enumerate(v):
        if not isinstance(g, dict) or is_blank(g.get("name")) or not isinstance(g.get("nets"), list) or len(g["nets"]) < 2 \
                or num(g.get("tol_mm")) is None or num(g.get("tol_mm")) < 0:
            out.append(f"等长组第 {i + 1} 项：要有 name、至少 2 个 nets 和 tol_mm（mm，≥ 0）")
    return out


def tier_list(b):
    v = get(b, "G4_routing_plan.priorities")
    return [t for t in v if isinstance(t, dict)] if isinstance(v, list) else []


def tier_hash(b, idx):
    """第 idx 档（从 0 数）的哈希：第 1…idx+1 档的内容，外加 G0–G3 的哈希（前面改了，档位确认也作废）。"""
    tiers = [{k: v for k, v in t.items() if k != "confirmed"} for t in tier_list(b)[: idx + 1]]
    return hashlib.sha256(canonical({"base": gate_hash(b, "G3"), "tiers": tiers}).encode("utf-8")).hexdigest()


def tier_code(b, idx):
    t = tier_list(b)[idx]
    return f"T{t.get('tier', idx + 1)}-{tier_hash(b, idx)[:6]}"


def tier_states(b):
    """[(档位, 档名, 状态, 确认码)]，状态：confirmed / pending / blocked / stale。"""
    out, prev_ok = [], True
    conf = (b.get("confirmations") or {}).get("tiers") or {}
    for i, t in enumerate(tier_list(b)):
        key = str(t.get("tier", i + 1))
        c = conf.get(key)
        code = tier_code(b, i)
        if c and c.get("hash") == tier_hash(b, i):
            st = "confirmed"
        elif not prev_ok:
            st = "blocked"
        else:
            st = "stale" if c else "pending"
        out.append((t.get("tier", i + 1), t.get("name", ""), st, code))
        prev_ok = st == "confirmed"
    return out


def req_tiers_confirmed(b, base=None):
    sts = tier_states(b)
    left = [f"第 {t} 档{('（' + n + '）') if n else ''}" for t, n, st, _ in sts if st != "confirmed"]
    if sts and left:
        return [f"尚未覆盖的布线优先级有{'、'.join(left[:4])}{' 等' if len(left) > 4 else ''}。可用 proposal --stage route 集中核对，或沿用逐档确认"]
    return []


# Reject uncertain or withdrawn decisions even if the same message mentions a code.
# A limit on later, independently authorized actions (e.g. "不要投板") still applies.
_UNRESOLVED = re.compile(
    r"[?？]|拒绝|等等|等我|另定|待定|待确认|待批准|再议|再决定|再说|再看|再考虑|"
    r"暂停|撤销|取消|暂缓|先停|先等等|延后|稍后|以后再|等(?:一下|通知|确认)|"
    r"只(?:想)?(?:看|预览|做方案|做草稿)|仅供预览|先看看|先看方案|"
    r"不(?:能|行|用|好|做|许|同意|接受|认可|批准|确认|通过|要|可以|准|允许|改|写|动|执行|继续|布线|走线|出图)|"
    r"暂不|先不|还不|没(?:有|定|想好|同意|确认|批准)|未(?:定|同意|确认|批准|通过)|"
    r"别(?:动|改|写|做|执行|继续|确认|布线|走线|出图)|"
    r"(?:需要?|请|等|待|能否|能不能|想|再|准备|帮我|让你|由你|还要|记得)(?:你|我|再)?(?:检查|核对|看过|审核)?(?:同意|确认|认可|批准)|"
    r"(?:如果|假如|除非|是否|确认后|确认前|确认一下|同意后)|"
    r"reject|decline|donot|don't|notapproved|disapproved|notyet|pending|holdoff|cancel"
)


def _reply_is_unresolved(text):
    # Ignore only the phrase limiting a separate downstream action; keep the full quote on file.
    relevant = re.sub(r"(?:先|暂时|暂)?(?:不允许|不要|禁止|不能|不准|不|别)(?:投板|下单|发布|打样|采购|付款|发印)", "", text)
    return bool(_UNRESOLVED.search(relevant))


def _code_in_reply(code, quote):
    if not isinstance(quote, str) or _reply_is_unresolved(re.sub(r"\s+", "", quote).lower()):
        return False
    return bool(re.search(r"(?<![a-z0-9_-])"+re.escape(code.lower())+r"(?![a-z0-9_-])",quote.lower()))


def confirm_tier(b, tier, quote, by="user"):
    tiers = tier_list(b)
    idx = next((i for i, t in enumerate(tiers) if str(t.get("tier", i + 1)) == str(tier)), None)
    if idx is None:
        raise SystemExit(f"没有第 {tier} 档；先用 priorities 梳理或在 G4_routing_plan.priorities 里写好")
    for i, (t, n, st, _) in enumerate(tier_states(b)[:idx]):
        if st != "confirmed":
            raise SystemExit(f"不能确认：先确认第 {t} 档（{n}）")
    code = tier_code(b, idx)
    if not _code_in_reply(code, quote):
        raise SystemExit(f"不能确认。请核实用户对 {code} 的实际决定")
    b.setdefault("confirmations", {}).setdefault("tiers", {})[str(tier)] = {
        "code": code, "hash": tier_hash(b, idx), "quote": quote.strip()[:500], "by": by,
        "at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")}
    return code


def tier_summary(b, tier):
    tiers = tier_list(b)
    idx = next((i for i, t in enumerate(tiers) if str(t.get("tier", i + 1)) == str(tier)), None)
    if idx is None:
        return f"没有第 {tier} 档"
    t = tiers[idx]
    st = dict(((str(x[0]), x[2]) for x in tier_states(b)))[str(t.get("tier", idx + 1))]
    lines = [f"【第 {t.get('tier')} 档 · {t.get('name', '')}】（{ {'confirmed': '已确认', 'pending': '待确认', 'blocked': '先确认前一档', 'stale': '内容改过，需要重新确认'}[st] }）",
             f"网络：{'、'.join(t.get('nets', []))}", f"为什么排在这一档：{t.get('why', '')}"]
    for nm, why in (t.get("notes") or {}).items():
        lines.append(f"  · {nm}：{why}")
    lines += [f"走法：{t.get('method', '')}", f"规则：{t.get('rules', '')}"]
    if st in ("pending", "stale"):
        lines += ["", f"网络归档、走法和规则都同意，请回复：确认 {tier_code(b, idx)}；要调整（挪档、改走法）请直接说。"]
    return "\n".join(lines)


CLASS_ZH = {"RF50": "射频 50 Ω", "XTAL": "晶振", "SW": "开关节点", "HV": "高压", "USB90": "USB 差分", "DIFF100": "100 Ω 差分",
            "CLK": "时钟", "ANALOG": "模拟", "PWR_MAIN": "主电源", "PWR_LOW": "电源", "SIG": "一般信号", "GND": "地"}
ROLE_ZH = {"antenna": "天线", "rf_match": "射频匹配", "crystal": "晶振", "inductor": "电感", "connector": "接口", "cap": "电容", "res": "电阻",
           "diode": "二极管", "ic": "芯片", "soc_rf": "无线 SoC", "dcdc": "DCDC", "ldo": "LDO", "charger": "充电", "imu": "IMU", "button": "按键",
           "testpoint": "测试点", "battery": "电池", "magnetometer": "磁力计", "temp_humidity": "温湿度", "rf_module": "无线模组"}

RULES_BY_CLASS = {
    "RF50": "50 Ω 共面波导（线宽按叠层计算），不打过孔、不分支，两侧密打地过孔，拐角 135° 或圆弧",
    "XTAL": "≤ 5 mm、不打过孔，负载电容贴晶振，下方完整地，远离开关节点和时钟",
    "SW": "热回路面积最小，开关节点铜皮最小，线宽 ≥ 0.6 mm",
    "HV": "先按电压定间距和爬电距离，再布线",
    "USB90": "90 Ω 差分，同层、并行、等距、对内等长 ≤ 0.5 mm，过孔成对",
    "DIFF100": "100 Ω 差分，同层、并行、等距、对内等长 ≤ 0.13 mm，过孔成对",
    "CLK": "串阻贴驱动端，少拐弯少过孔，远离模拟和射频",
    "ANALOG": "远离攻击网络，走在完整地正上方，必要时包地",
    "PWR_MAIN": "按电流定线宽（见电源网络表），先干线后支路，去耦就近",
    "PWR_LOW": "按电流定线宽（见电源网络表），去耦电容贴引脚",
    "SIG": "八方向、拐角只用 135°，总线成束等距",
    "GND": "最后铺铜、补缝合过孔，修补被切开的地",
}


def draft_priorities(pack):
    """按网络类和布线优先级档位梳理草稿：[{tier, name, classes, nets, notes, why, method, rules}]。"""
    import route_principles as RP
    RL = _rl()
    nets = [RL.norm_net(n) for n in pack.get("nets", [])]
    import layout_lint as LL
    values = {p["ref"]: p.get("value") for p in pack.get("parts", [])}
    classes, notes = {}, {}
    for n in nets:
        c, _, why = RL.infer_class(n["name"], n["pads"])
        classes[n["name"]] = c
        notes[n["name"]] = "按网络名判断" if "网络名匹配" in why else why
    RL.upgrade_pairs(classes, nets, RL.merge_cons(None), [])
    for n in nets:
        refs = []
        for p in n["pads"]:
            r = p["ref"]
            if r and r not in refs:
                refs.append(r)
        lab = [f"{r}（{ROLE_ZH.get(LL.role_of(r, values.get(r), {}), '')}{(' ' + values[r]) if values.get(r) else ''}）".replace("（）", "") for r in refs[:5]]
        notes[n["name"]] = f"{CLASS_ZH.get(classes[n['name']], classes[n['name']])}，{notes[n['name']]}；连接 {'、'.join(lab)}{' 等' if len(refs) > 5 else ''}"
    rows = RP.routing_order(nets, classes)
    out = []
    for t, name, cls, why in RP.TIERS:
        ns = [r["net"] for r in rows if r["tier"] == t]
        if not ns:
            continue
        out.append({"tier": t, "name": name, "classes": sorted({classes[x] for x in ns}), "nets": ns,
                    "notes": {x: notes[x] for x in ns}, "why": why,
                    "method": "铺铜" if t == 9 else ("工具辅助" if t == 8 else "手工"),
                    "rules": "；".join(RULES_BY_CLASS[c] for c in sorted({classes[x] for x in ns}) if c in RULES_BY_CLASS)})
    return out


REQUIRE = {
    "G0": [
        req_text("project.name", "项目名"),
        req_text("G0_requirements.function", "产品功能与使用场景", 10),
        req_text("G0_requirements.power.source", "供电方式"),
        req_num("G0_requirements.power.peak_ma", "峰值电流 mA", 0),
        req_text("G0_requirements.wireless", "无线方式（没有写 无）"),
        req_text("G0_requirements.environment", "使用环境"),
        req_num("G0_requirements.fab.layers", "层数", 1),
        req_num("G0_requirements.fab.thickness_mm", "板厚 mm", 0.2),
        req_text("G0_requirements.fab.fab", "板厂"),
    ],
    "G1": [
        req_outline,
        req_text("G1_mechanical.enclosure.material", "外壳材料（没有外壳写 无外壳）"),
        req_num("G1_mechanical.enclosure.max_height_top_mm", "顶面限高 mm", 0),
        req_list("G1_mechanical.holes", "固定孔", allow_none=True),
        req_list("G1_mechanical.fixed", "固定位置的器件（接口、按键、灯、天线、电池、传感器开窗）", 1, ("ref", "edge", "reason")),
        req_fixed_edges,
        req_list("G1_mechanical.keepouts", "禁布区", allow_none=True),
    ],
    "G2": [
        req_list("G2_partition.blocks", "功能块", 1, ("name", "parts", "region")),
        req_text("G2_partition.signal_flow", "信号与电源流向", 10),
        req_text("G2_partition.layout_review.screenshot", "用户看过的布局截图"),
    ],
    "G3": [
        req_layout_report,
        req_list("G3_layout_check.accepted_exceptions", "保留的问题", allow_none=True),
    ],
    "G4": [
        req_list("G4_routing_plan.stackup", "叠层用途", 1, ("layer", "use")),
        req_stackup_layers,
        req_list("G4_routing_plan.priorities", "布线优先级", 1, ("tier", "nets", "method")),
        req_tiers_confirmed,
        req_list("G4_routing_plan.diff_pairs", "差分对", allow_none=True),
        req_list("G4_routing_plan.power_nets", "电源网络与电流", 1, ("net", "current_ma")),
        req_length_groups,
        req_min_score,
    ],
    "G5": [
        req_finish_answers,
        req_finish_values,
        req_finish_report,
        req_list("G5_finish.accepted_exceptions", "保留的问题", allow_none=True),
    ],
    "G6": [
        req_route_report,
        req_drc_zero,
        req_list("G6_acceptance.screenshots", "用户看过的布线截图", 1),
    ],
}


def missing(b, gate, base=None):
    out = []
    for f in REQUIRE[gate]:
        out += f(b, base)
    return out


# ------------------------------------------------------------------ 哈希与确认
def _norm(v):
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_norm(x) for x in v]
    return v


def canonical(v):
    """与扩展 src/core/brief.ts 的 canonical() 一致：键排序、无空格、不转义中文。"""
    return json.dumps(_norm(v), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def gate_hash(b, gate):
    """该闸门及其之前所有闸门（含 project、roles）的内容哈希。"""
    i = GATES.index(gate)
    payload = {"project": b.get("project"), "roles": b.get("roles") or {}}
    for g in GATES[: i + 1]:
        payload[SECTION[g]] = b.get(SECTION[g])
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def code_of(b, gate, base=None):
    value = gate_hash(b, gate)
    if gate == "G6" and b.get("plan_reviews"):
        value = _hash([value, _delivery_evidence(b, base)])
    return f"{gate}-{value[:6]}"


# A decision records one real, already reviewed plan. It never supplies engineering facts.
GROUP_STAGES = ("place", "route", "finish")
READY = ("confirmed", "reviewed")


def _hash(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _concrete_nets(b):
    """Keep the approved tier order. Never turn a wildcard into authority."""
    ordered = []
    seen_tiers = set()
    for row in tier_list(b):
        tier, names = row.get("tier"), row.get("nets")
        if (type(tier) is not int or tier <= 0 or tier in seen_tiers
                or not _meaningful(row.get("method")) or not isinstance(names, list) or not names):
            raise ValueError("每档需有唯一的正整数档号和具体网络列表")
        seen_tiers.add(tier)
        for name in names:
            if (not isinstance(name, str) or not name or is_blank(name) or name != name.strip()
                    or WILDCARD.fullmatch(name) or re.search(r"[，,\r\n*]", name) or name in ordered):
                raise ValueError("检查重复、占位或泛指的网络名，需按实际板上的名称逐一列出")
            ordered.append(name)
    if not ordered:
        raise ValueError("尚无网络清单")
    return ordered


def batches(b, remaining=None):
    """Only split a concrete list. A batch plan is not a permission to write."""
    ordered = _concrete_nets(b)
    if remaining is not None:
        if (not isinstance(remaining, list) or not all(isinstance(x, str) for x in remaining)
                or len(set(remaining)) != len(remaining) or not set(remaining) <= set(ordered)):
            raise ValueError("剩余网络必须来自同版清单，且不能重复")
        todo = set(remaining)
        ordered = [x for x in ordered if x in todo]
    result = []
    for row in tier_list(b):
        names = [x for x in row["nets"] if x in ordered]
        for index in range(0, len(names), MAX_SCOPE_NETS):
            result.append({"tier": row["tier"], "method": row["method"],
                           "nets": names[index:index + MAX_SCOPE_NETS]})
    return result


def _prefixes(b, last, base):
    """Pin evidence and each dependency prefix, so a later edit spares earlier decisions."""
    files, hashes = {}, {}
    for g in GATES[:GATES.index(last)+1]:
        fields = []
        if g == "G1" and not is_blank(get(b, "G1_mechanical.outline.file")):
            fields.append("G1_mechanical.outline.file")
        if g == "G2":
            fields.append("G2_partition.layout_review.screenshot")
        if g == "G5":
            fields.append("G5_finish.silk.review.screenshot")
        if g in ("G3", "G5") and not isinstance(get(b, SECTION[g]+".result"), dict):
            fields.append(SECTION[g]+".report")
        for field in fields:
            name = get(b, field)
            if not isinstance(name, str) or is_blank(name):
                raise ValueError(f"缺少原件 {field}")
            path = Path(base or ".") / name
            if not path.is_file() or not path.stat().st_size:
                raise ValueError(f"需提供本版非空原件 {field}")
            files[field] = hashlib.sha256(path.read_bytes()).hexdigest()
        hashes[g] = _hash({"gate": gate_hash(b, g), "files": files})
    return hashes


def _basis(stage, prefixes):
    return _hash({"format":"pcb-review-v1", "stage":stage, "prefixes":prefixes})


def _delivery_evidence(b, base):
    """For the grouped path, keep final acceptance distinct and pin actual file bytes."""
    files = get(b, "G6_acceptance.screenshots")
    if not isinstance(files, list) or not files:
        raise ValueError("需本版布线截图")
    paths = list(files)
    if not isinstance(get(b, "G6_acceptance.route_result"), dict):
        paths.append(get(b, "G6_acceptance.route_report"))
    values = []
    for name in paths:
        if not _meaningful(name):
            raise ValueError("需当前布线报告与截图的原件")
        f = Path(base or ".") / name
        if not f.is_file() or not f.stat().st_size:
            raise ValueError("需当前布线报告与截图的非空原件")
        values.append(hashlib.sha256(f.read_bytes()).hexdigest())
    return _hash({"prior":_prefixes(b,"G5",base), "final":values})


def proposal(b, stage, base=None):
    if stage not in GROUP_STAGES:
        raise ValueError("集中核对只适用于摆位、布线和出图准备，G6 仍单独验收")
    # Skip *only* the redundant tier-by-tier acknowledgements. Check the complete
    # engineering inputs first, then bind their actual contents to one decision.
    problems = [reason for g in STAGES[stage] for check in REQUIRE[g]
                if check is not req_tiers_confirmed for reason in check(b, base)]
    if problems:
        raise ValueError("\n".join(problems))
    layers = num(get(b, "G0_requirements.fab.layers"))
    if not layers or not layers.is_integer():
        raise ValueError("板层数须为正整数")
    if stage in ("route", "finish"):
        stackup = get(b,"G4_routing_plan.stackup")
        if len(stackup) != int(layers) or len({str(row["layer"]).strip() for row in stackup}) != len(stackup):
            raise ValueError("层叠清单和实际层数不一致")
        for row in get(b, "G4_routing_plan.power_nets"):
            current = num(row["current_ma"])
            if not _meaningful(row["net"]) or current is None or current < 0:
                raise ValueError("电源网络及电流需有具体依据")
        rep, errors = _load_report(b, "G3_layout_check.report", "G3_layout_check.result", base)
        if (errors or not rep or rep.get("pass") is not True or type(rep.get("p0")) is not int
                or rep["p0"] != 0 or rep.get("brief_complete") != dict.fromkeys(("G0","G1","G2"), True)):
            raise ValueError("缺少通过且基于完整 G0–G2 的布局检查")
        if not _accepted_exceptions(b, "G3", rep):
            raise ValueError("布局报告矛盾或例外未经核实")
    if stage == "finish":
        rep, errors = _load_report(b, "G5_finish.report", "G5_finish.result", base)
        if (errors or not rep or rep.get("pass") is not True or type(rep.get("p0")) is not int or rep["p0"] != 0
                or type(rep.get("unresolved_p1")) is not int or rep["unresolved_p1"] != 0
                or not _accepted_exceptions(b, "G5", rep)):
            raise ValueError("出图前检查或例外决定不完整")
        if not _meaningful(get(b, "G5_finish.silk.review.screenshot")):
            raise ValueError("缺少本版丝印核对原件")
    return {"stage": stage, "basis_sha256": _basis(stage, _prefixes(b, STAGES[stage][-1], base)), "project": b["project"],
            "inputs": {g: b[SECTION[g]] for g in STAGES[stage]},
            "batches": batches(b) if stage != "place" else [],
            "note": "仅供核对方案。不会生成同意、写入 EDA 或批准投板。"}


def _accepted_exceptions(b, gate, report):
    issues = report.get("issues")
    if not isinstance(issues, list) or not all(
            isinstance(x, dict) and x.get("sev") in ("P1","P2","P3") for x in issues):
        return False
    levels = ("P1", "P2") if gate == "G3" else ("P1",)
    accepted = get(b, SECTION[gate] + ".accepted_exceptions")
    if not isinstance(accepted, list):
        accepted = []
    for level in levels:
        rows = [v for v in issues if v.get("sev") == level]
        if report.get(level.lower(), len(rows)) != len(rows):
            return False
        for issue in rows:
            if not any(isinstance(a, dict) and a.get("rule") == issue.get("rule")
                       and a.get("refs") == issue.get("refs") and _meaningful(a.get("why"))
                       and _meaningful(a.get("decision_ref")) for a in accepted):
                return False
    return True


def _meaningful(text):
    return isinstance(text, str) and bool(text.strip()) and not is_blank(text.strip().rstrip("。！.!"))


def check_decision_link(record, prefixes):
    """Verify the recorded scope and reference, without interpreting or rewriting a reply."""
    if not isinstance(record, dict) or set(record) != {
            "stage", "basis_sha256", "decision", "source", "quote", "direction"}:
        raise ValueError("请提供阶段、当前方案摘要、用户决定、出处、原话和已对齐的方向")
    stage = record["stage"]
    if stage not in GROUP_STAGES or record["decision"] != "accepted-current-plan":
        raise ValueError("只记录用户已经认可的本版方案，不接受未决或泛化授权")
    if not all(_meaningful(record[k]) for k in ("source", "direction", "quote")):
        raise ValueError("方向、原话和出处都要具体。委托选项不等于批准方案")
    if not re.fullmatch(r"(?:[A-Za-z][A-Za-z0-9_.+-]*:\S+|msg_[0-9a-zA-Z_-]+|/[^\r\n]+)", record["source"]):
        raise ValueError("请引用真实决定的消息、事项或原件位置")
    if _basis(stage, prefixes) != record["basis_sha256"]:
        raise ValueError("方案或依据已变化，请核对受影响的决定")


def _check_decision(record, prefixes):
    """Validate linkage. The caller still has to read and interpret the actual reply."""
    check_decision_link(record, prefixes)
    stage = record["stage"]
    # Never combine consent in one clause with a different scope elsewhere.
    # This is a consistency check on a human-reviewed record, not a source of authority.
    reply = re.sub(r"\s+", "", record["quote"]).lower()
    scope = {"place": r"摆位|布局|摆放|放置|placement", "route": r"布线|走线|routing",
             "finish": r"出图|制造文件|finish"}[stage]
    affirmative = r"^(?:好(?:的)?|可以|就|我|本人|已|已经|只|仅|明确|现在)*(?:同意|确认|认可|批准|接受|approved)"
    directive = r"按(?:照)?(?:这|该|本|当前|此|你推荐的)(?:一)?(?:版|方案)"
    def accepts(clause):
        if not re.search(scope, clause):
            return False
        if stage == "route" and re.fullmatch(
                r"(?:现在|请|就|直接)*(?:可以|开始|继续|进行|可以开始|可以继续)(?:自动|手动|逐段)?(?:布线|走线)(?:吧|了)?", clause):
            return True
        if re.search(affirmative, clause):
            return True
        if re.search(r"(?:已确认|已认可|已批准|我同意|同意|确认了|approved)$", clause):
            return True
        return bool(re.search(directive, clause) and not re.search(r"建议|想想|考虑|试试|预览|先出|草稿", clause))
    if (_reply_is_unresolved(reply) or
            not any(accepts(c) for c in re.split(r"[，,。；;！!]", reply))):
        raise ValueError("原话含歧义或未明确接受当版方案。保留草稿，核对原决定")


def with_decision(b, decision, base=None):
    if not isinstance(decision, dict) or decision.get("stage") not in GROUP_STAGES:
        raise ValueError("核对决定阶段")
    stage = decision["stage"]
    reviewed = proposal(b, stage, base)
    prefixes = _prefixes(b, STAGES[stage][-1], base)
    _check_decision(decision, prefixes)
    if reviewed["basis_sha256"] != decision["basis_sha256"]:
        raise ValueError("核对过程中原件发生了变化")
    updated = copy.deepcopy(b)
    updated.setdefault("plan_reviews", []).append({"record": copy.deepcopy(decision),
        "sha256": _hash(decision), "prefixes": prefixes,
        "recorded_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")})
    return updated


def _latest(b, gate):
    for entry in reversed(b.get("plan_reviews", [])):
        record = entry["record"]
        stage = record["stage"]
        if stage not in GROUP_STAGES or _hash(record) != entry["sha256"]:
            raise ValueError("集中核对记录已被改动")
        if gate in STAGES[stage]:
            return entry
    return None


def group_review(b, gate, base=None):
    if gate == "G6":
        return None
    try:
        entry = _latest(b, gate)
        if entry is None:
            return None
        record, prefixes = entry["record"], entry["prefixes"]
        _check_decision(record, prefixes)
        if _prefixes(b, gate, base)[gate] != prefixes[gate]:
            return None
        # Recheck the covered engineering inputs even when the hash matches.
        if gate in ("G1", "G4", "G5"):
            proposal(b, {"G1":"place", "G4":"route", "G5":"finish"}[gate], base)
        elif missing(b, gate, base):
            return None
        return record
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def finish_outline(b):
    """Separate choices from evidence. None of these suggestions are written to the brief."""
    suggested, needs_input, evidence = {}, [], []
    checks = {"silk.review.screenshot", "silk.review.polarity_checked", "annotation.back_annotated",
              "teardrops.done"}
    defaults = {"silk.designators": "不印（用装配图）", "annotation.scheme": "保持现状",
                "silk.orientation": "0° 和 90°", "teardrops.exclude_rf_diff": "去掉"}
    for path, question, options, rec, _ in FINISH_QUESTIONS:
        raw = get(b, "G5_finish." + path)
        if not is_blank(raw) and raw not in ({}, []) and (not options or raw in options):
            continue
        if path in checks:
            evidence.append(path)
        elif path in defaults:
            suggested[path] = defaults[path]
        else:
            needs_input.append(path)
    return {"建议值（只读，沿用项目明确要求）": suggested, "先查图纸和工艺、只问未决取舍": needs_input,
            "须有实际证据": evidence, "说明": "保留必要名称和极性、方向标记。未核实的事实不填，例外按原决定核实。"}


def gate_state(b, gate, base=None):
    """返回 (状态, 细节)。状态：missing / blocked / pending / confirmed / stale。"""
    record = group_review(b, gate, base)
    if record:
        return "reviewed", [record["stage"], record["source"]]
    if gate != "G6":
        try:
            if _latest(b, gate) is not None:
                return "stale", ["本版资料或决定已变，请重新核对受影响的部分"]
        except (ValueError, TypeError, KeyError, AttributeError):
            return "stale", ["核对记录损坏"]
    miss = missing(b, gate, base)
    if miss:
        return "missing", miss
    i = GATES.index(gate)
    for g in GATES[:i]:
        st, _ = gate_state(b, g, base)
        if st not in READY:
            return "blocked", [f"先确认 {g}"]
    c = (b.get("confirmations") or {}).get(gate)
    if gate == "G6" and b.get("plan_reviews"):
        try:
            final = _delivery_evidence(b, base)
        except (ValueError, OSError) as exc:
            return "missing", [str(exc)]
        if c and c.get("evidence_sha256") != final:
            return "stale", ["最终证据已变化，请复核本版布线报告和截图"]
    if not c:
        return "pending", [code_of(b, gate, base)]
    if c.get("hash") != gate_hash(b, gate):
        return "stale", ["确认之后内容被改过，需要重新确认：" + code_of(b, gate, base)]
    return "confirmed", [c.get("code", "")]


STATE_ZH = {"reviewed": "已按本版方案集中核对", "missing": "缺信息", "blocked": "等前一级", "pending": "待用户确认", "confirmed": "已确认", "stale": "已失效"}


def _read_json(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(pairs) != len(obj):
            raise ValueError("JSON 键重复")
        return obj
    def invalid(value):
        raise ValueError(f"无效数值 {value}")
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique, parse_constant=invalid)


def load(path):
    b = _read_json(path)
    if b.get("kind") != KIND:
        raise SystemExit(f"{path} 不是设计确认文件（kind 应为 {KIND}）；用 init 生成模板")
    return migrate(b)


def save(path, b):
    Path(path).write_text(json.dumps(b, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pretty(v, ind=0):
    pad = "  " * ind
    if isinstance(v, dict):
        return "\n".join(f"{pad}{k}: " + (("\n" + pretty(x, ind + 1)) if isinstance(x, (dict, list)) and x else str(x)) for k, x in v.items())
    if isinstance(v, list):
        return "\n".join(f"{pad}- " + (json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else str(x)) for x in v)
    return pad + str(v)


def status_text(b, base=None):
    lines = [f"设计确认状态：{(b.get('project') or {}).get('name', '')}"]
    for g in GATES:
        st, det = gate_state(b, g, base)
        lines.append(f"  {g} {TITLE[g]}：{STATE_ZH[st]}")
        if st in ("missing",):
            lines += [f"      · 缺：{m}" for m in det]
        elif st == "stale" and b.get("plan_reviews"):
            lines.append(f"      · {det[0]}")
        elif st in ("pending", "stale"):
            lines.append(f"      · 逐关确认码 {code_of(b, g, base)}" + ("，也可按本版方案集中核对" if g!="G6" else "，须单独核对最终结果"))
        elif st == "blocked":
            lines.append(f"      · {det[0]}")
        if g == "G4" and tier_list(b) and st != "reviewed" and not b.get("plan_reviews"):
            for t, n, tst, code in tier_states(b):
                lines.append(f"      第 {t} 档 {n}：{ {'confirmed': '已确认', 'pending': '待确认 ' + code, 'blocked': '等前一档', 'stale': '已失效 ' + code}[tst] }")
    for s, gs in STAGES.items():
        ok = all(gate_state(b, g, base)[0] in READY for g in gs)
        lines.append(f"  {'✓' if ok else '✗'} {STAGE_NAME[s]}（需要 {'、'.join(gs)}）")
    return "\n".join(lines)


def finish_questionnaire(b):
    """G5 的引导问题：已答的显示答案，没答的给出选项、推荐值和理由。"""
    lines, n_todo = [], 0
    groups = [("silk", "丝印"), ("annotation", "位号编号"), ("teardrops", "泪滴")]
    for g, zh in groups:
        lines.append(f"〔{zh}〕")
        for path, q, opts, rec, why in FINISH_QUESTIONS:
            if not path.startswith(g + "."):
                continue
            v = get(b, "G5_finish." + path)
            answered = not (v is None or (isinstance(v, str) and (is_blank(v) or not v.strip())) or v in ([], {}))
            if answered and opts and path not in FINISH_FREEFORM and isinstance(v, str) and v.strip() not in opts:
                answered = False
            if answered:
                lines.append(f"  ✓ {q} {json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v}")
            else:
                n_todo += 1
                lines.append(f"  {n_todo}. {q}" + (f"  选项：{' / '.join(opts)}" if opts else ""))
                lines.append(f"     推荐：{rec}")
                lines.append(f"     为什么要问：{why}")
    return n_todo, "\n".join(lines)


def ask_text(b, gate, base=None):
    if gate != "G5":
        st, det = gate_state(b, gate, base)
        if st == "missing":
            return f"【{gate} {TITLE[gate]}】先查原件，缺少的关键取舍集中询问\n" + "\n".join(f"  · {m}" for m in det)
        return summary_text(b, gate, base)
    return json.dumps(finish_outline(b), ensure_ascii=False, indent=2)


def summary_text(b, gate, base=None):
    st, det = gate_state(b, gate, base)
    head = f"【{gate} {TITLE[gate]}】"
    if st == "reviewed":
        return head + f"已在本版 {det[0]} 集中核对，见 {det[1]}"
    if st == "confirmed":
        return head + f"已确认 {det[0]}"
    if st == "stale" and gate != "G6" and b.get("plan_reviews"):
        return head + "本版资料或决定已变化，按受影响的范围重新核对。"
    if st == "missing" and gate == "G5":
        return head + "先核实工艺与实际结果。\n" + ask_text(b, gate, base) + "\n" + "\n".join(det)
    if st == "missing":
        return head + "还不能确认，缺以下信息（查原件，未核实的事实保持待核）：\n" + "\n".join(f"  · {m}" for m in det)
    if st == "blocked":
        return head + det[0]
    body = pretty(b.get(SECTION[gate]))
    if gate == "G0":
        body = pretty(b.get("project")) + "\n" + body
    code = code_of(b, gate, base)
    return (f"{head}\n{body}\n\n"
            f"请逐项核对上面的内容。全部正确，请回复：确认 {code}\n"
            f"有任何不对或不确定，请直接指出，我改完会重新生成确认码。")


def confirm(b, gate, quote, by="user", base=None):
    st, det = gate_state(b, gate, base)
    if st == "missing":
        raise SystemExit("不能确认：\n" + "\n".join(f"  · {m}" for m in det))
    if st == "blocked":
        raise SystemExit(f"不能确认：{det[0]}")
    code = code_of(b, gate, base)
    if not _code_in_reply(code, quote):
        raise SystemExit(f"不能确认。请核实用户对 {code} 的实际决定")
    if st == "stale" and gate != "G6" and b.get("plan_reviews") and _latest(b, gate):
        raise SystemExit("集中核对已失效，请按受影响的范围重新核对本版方案")
    final = _delivery_evidence(b,base) if gate == "G6" and b.get("plan_reviews") else None
    if final and code != "G6-" + _hash([gate_hash(b, gate), final])[:6]:
        raise SystemExit("核对时最终原件已变化，请先复核")
    b.setdefault("confirmations", {})[gate] = {
        "code": code, "hash": gate_hash(b, gate), "quote": quote.strip()[:500], "by": by,
        **({"evidence_sha256":final} if final else {}),
        "at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
    }
    # 后面的确认基于旧内容，统一清掉
    for g in GATES[GATES.index(gate) + 1:]:
        c = (b.get("confirmations") or {}).get(g)
        if c and c.get("hash") != gate_hash(b, g):
            del b["confirmations"][g]
    return code


def require(b, stage, base=None):
    """返回未满足的条目列表；空列表表示可以进入该阶段。"""
    out = []
    for g in STAGES[stage]:
        st, det = gate_state(b, g, base)
        if st not in READY:
            out.append(f"{g} {TITLE[g]}：{STATE_ZH[st]}" + (f"（{det[0]}）" if det and st != "pending" else ""))
    return out


def _rl():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import route_lint
    return route_lint


def require_or_exit(brief_path, stage):
    """给其他脚本调用：不满足就打印原因并退出 3。"""
    if not brief_path:
        sys.stderr.write(
            f"拒绝{STAGE_NAME[stage]}：没有设计确认文件。\n"
            "查找当前 design-brief.json。缺少时用 design_gate.py init 生成模板。\n"
            "按 references/19-design-gate.md 核实已有材料，选择集中核对或沿用逐关决定。\n"
            "再用 --brief design-brief.json 调用。\n")
        raise SystemExit(3)
    b = load(brief_path)
    miss = require(b, stage, Path(brief_path).parent)
    if miss:
        sys.stderr.write(f"拒绝{STAGE_NAME[stage]}：以下闸门未通过——\n" + "\n".join(f"  · {m}" for m in miss)
                         + f"\n运行 python scripts/design_gate.py status {brief_path} 查看缺什么。\n")
        raise SystemExit(3)
    return b


def main(argv=None):
    ap = argparse.ArgumentParser(description="PCB 设计范围与检查记录")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="生成待填模板")
    p.add_argument("-o", "--output", default="design-brief.json")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("status", help="各闸门的状态")
    p.add_argument("brief")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("summary", help="生成发给用户核对的摘要和确认码（G0…G6，或 T1…T9 某一档优先级）")
    p.add_argument("brief")
    p.add_argument("gate")
    p = sub.add_parser("ask", help="列出某闸门还要问用户的问题（G5 带选项、推荐值和理由）")
    p.add_argument("brief")
    p.add_argument("gate", choices=GATES)
    p = sub.add_parser("proposal", help="集中列出可审阅方案和摘要，不生成授权")
    p.add_argument("brief")
    p.add_argument("--stage", choices=GROUP_STAGES, required=True)
    p = sub.add_parser("record-plan", help="按实际回复登记当版方案，另存新文件")
    p.add_argument("brief")
    p.add_argument("--decision", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("batches", help="按优先级为本版清单分批，只读")
    p.add_argument("brief")
    p.add_argument("--remaining", help="同版待布网络名的 JSON 数组文件")
    p = sub.add_parser("scope", help="布线前检查这一批网络是否在能力边界内（只布确认范围内的网络，每批不超过 8 个）")
    p.add_argument("brief")
    p.add_argument("--nets", required=True, help="本批具体网络，逗号分隔")
    p = sub.add_parser("priorities", help="按板子功能梳理网络优先级草稿")
    p.add_argument("brief")
    p.add_argument("--board", required=True, help=".kicad_pcb 或 copper-pack.json（也可以是 eda_bridge.py export 导出的板子）")
    p.add_argument("--write", action="store_true", help="写进 G4_routing_plan.priorities（会清掉已有的档位确认）")
    p = sub.add_parser("confirm-tier", help="记录用户对某一档优先级的确认（必须带用户原话）")
    p.add_argument("brief")
    p.add_argument("tier")
    p.add_argument("--quote", required=True)
    p = sub.add_parser("confirm", help="记录用户的确认（必须带用户原话）")
    p.add_argument("brief")
    p.add_argument("gate", choices=GATES)
    p.add_argument("--quote", help="用户回复的原话，必须包含确认码")
    p.add_argument("--tty", action="store_true", help="在终端里由用户亲手输入确认码")
    p.add_argument("--by", default="user")
    p = sub.add_parser("require", help="检查能否进入某阶段，不满足退出 3")
    p.add_argument("brief")
    p.add_argument("--stage", choices=list(STAGES), required=True)
    p = sub.add_parser("code", help="只打印某闸门当前的确认码")
    p.add_argument("brief")
    p.add_argument("gate", choices=GATES)
    a = ap.parse_args(argv)

    if a.cmd == "init":
        out = Path(a.output)
        if out.exists() and not a.force:
            raise SystemExit(f"{out} 已存在；加 --force 覆盖")
        save(out, template())
        print(f"已生成 {out}。先从既有资料核实，缺项集中处理。")
        return 0
    b = load(a.brief)
    base = Path(a.brief).parent
    if a.cmd in ("proposal", "record-plan", "batches"):
        try:
            if a.cmd == "proposal":
                data = proposal(b, a.stage, base)
            elif a.cmd == "record-plan":
                dest = Path(a.out)
                if dest.suffix.lower() != ".json" or dest.parent.resolve() != base.resolve():
                    raise ValueError("请另存到原目录的新 JSON 文件以保持报告相对路径")
                data = with_decision(b, _read_json(a.decision), base)
                with dest.open("x", encoding="utf-8") as stream:
                    json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
                data = {"output": str(dest), "stage": data["plan_reviews"][-1]["record"]["stage"]}
            else:
                data = {"batches": batches(b, _read_json(a.remaining) if a.remaining else None),
                        "pending": require(b, "route", base), "writes": False}
            print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
            return 0
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"未继续：{exc}", file=sys.stderr)
            return 3
    if a.cmd == "status":
        if a.json:
            print(json.dumps({g: dict(zip(("state", "detail"), gate_state(b, g, base))) for g in GATES}, ensure_ascii=False, indent=2))
        else:
            print(status_text(b, base))
        return 0
    if a.cmd == "summary":
        if re.fullmatch(r"[Tt]\d+", a.gate):
            print(tier_summary(b, a.gate[1:]))
        elif a.gate in GATES:
            print(summary_text(b, a.gate, base))
        else:
            raise SystemExit("gate 只能是 G0…G6 或 T1…T9")
        return 0
    if a.cmd == "ask":
        print(ask_text(b, a.gate, base))
        return 0
    if a.cmd == "scope":
        miss = require(b, "route", base) + route_scope(b, re.split(r"[,，\s]+", a.nets), base=base)
        if miss:
            print("✗ 不能布这一批：")
            print("\n".join(f"  · {m}" for m in miss))
            return 3
        print(f"✓ 可以布：{a.nets}")
        return 0
    if a.cmd == "priorities":
        pack, _ = _rl().load_any(a.board)
        draft = draft_priorities(pack)
        for t in draft:
            print(f"第 {t['tier']} 档 {t['name']}（{t['method']}）：{'、'.join(t['nets'])}")
        if a.write:
            b.setdefault("G4_routing_plan", {})["priorities"] = draft
            (b.get("confirmations") or {}).pop("tiers", None)
            save(a.brief, b)
            print(f"已写入 {a.brief}。这是按网络名和连接关系推断的草稿：结合实际功能核对，使用 proposal 集中复核或沿用逐档确认。")
        return 0
    if a.cmd == "confirm-tier":
        code = confirm_tier(b, a.tier, a.quote)
        save(a.brief, b)
        print(f"已记录第 {a.tier} 档的确认（{code}）。")
        return 0
    if a.cmd == "code":
        try:
            print(code_of(b, a.gate, base))
        except (OSError, ValueError) as exc:
            print(f"无法核对当前版本。{exc}",file=sys.stderr)
            return 3
        return 0
    if a.cmd == "confirm":
        quote = a.quote
        if a.tty:
            if not sys.stdin.isatty():
                raise SystemExit("--tty 只能由用户在终端里运行")
            print(summary_text(b, a.gate, base))
            quote = input("\n请输入确认码：")
        code = confirm(b, a.gate, quote, a.by, base)
        save(a.brief, b)
        print(f"已记录 {a.gate} 的确认（{code}）。")
        return 0
    if a.cmd == "require":
        miss = require(b, a.stage, base)
        if miss:
            print(f"✗ 不能{STAGE_NAME[a.stage]}：")
            print("\n".join(f"  · {m}" for m in miss))
            return 3
        print(f"✓ 可以{STAGE_NAME[a.stage]}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
