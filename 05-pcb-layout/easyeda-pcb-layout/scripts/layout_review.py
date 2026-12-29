"""Bind an actual routing decision to the layout shown, independently of copper batches."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from board_model import fingerprint
from design_gate import _basis, _reply_is_unresolved, check_decision_link
from desktop_online import read_json, require
from stackup import copper_stack, stack_info


def _parts(board):
    result = {}
    for part in board["components"]:
        ref = part["designator"]
        require(isinstance(ref, str) and ref.strip() and ref not in result, "缺失或重复的位号")
        require(type(part.get("layer")) is int and part["layer"] in (1, 2) and isinstance(part.get("pads"), list)
                and all(type(part.get(k)) in (int, float) for k in ("x", "y", "rotation")),
                f"{ref} 摆位、面别或焊盘缺失")
        # Include actual world pad positions, contacts, footprint, side, assembly flag and lock.
        item = {**part, "pads": sorted(part["pads"], key=fingerprint)}
        result[ref] = fingerprint(item)
    require(result, "空板没有可审布局")
    return result


def _polylines(board, *, silk):
    """Only the two explicit silk layers are cosmetic. Preserve cutouts and unknown layers."""
    return [p for p in board.get("otherPolylines", [])
            if (type(p.get("layer")) is int and p["layer"] in (3, 4)) == silk]


def layout_identity(board):
    """Bound target + geometry. A renderer change, silk edit or routing batch is not a new layout."""
    ctx = board["capture"]
    require(ctx.get("identityVerified") is True and ctx.get("documentType") == "pcb"
            and ctx.get("projectUuid") and ctx.get("documentUuid") and board.get("outline")
            and not board.get("partial") and board.get("componentsAvailability") == "available",
            "需有板框、完整摆位和已核实的工程、PCB 身份")
    require(isinstance(board["copper"].get("regions"), list), "缺少禁布区清单")
    target = {k: ctx.get(k) for k in ("backend", "mode", "projectUuid", "documentUuid",
                                       "branchUuid", "projectPath")}
    stack = [(r["id"], r["type"], r.get("name")) for r in copper_stack(board)]
    return {
        "target": fingerprint(target),
        "board": fingerprint([board.get("outline"), board.get("boardCutouts"), board.get("standalonePads"),
                              _polylines(board, silk=False), board.get("canvasOrigin")]),
        "stack": fingerprint([stack, board.get("stackup")]),
        "keepouts": fingerprint(board["copper"].get("regions")),
        "parts": _parts(board),
    }


def changed(left, right):
    return sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))


def compare(before, after):
    """Report actual copper changes, including nets whose endpoints did not move."""
    a, b = map(layout_identity, (before, after))
    def geometry(board):
        from verify_route_copper import require_copper_inventory
        require_copper_inventory(board)
        grouped = {}
        copper = board["copper"]
        parents = {p["primitiveId"]: p["net"] for p in copper["pours"]}
        for kind in ("lines", "arcs", "vias", "fills", "pours", "poured"):
            for obj in copper[kind]:
                net = obj.get("net") or parents.get(obj.get("pourPrimitiveId")) or "(无网络)"
                shape = {k: v for k, v in obj.items() if k not in ("primitiveId", "pourPrimitiveId")}
                grouped.setdefault(net, []).append(fingerprint([kind, shape]))
        return {n: sorted(rows) for n, rows in grouped.items()}

    moved = changed(a["parts"], b["parts"])
    connected = {p.get("net") for board in (before, after) for c in board["components"]
                 if c["designator"] in moved for p in c["pads"]}
    copper = changed(geometry(before), geometry(after))
    return dict(layoutChanged=a != b, changedRefs=moved,
                changedFields=[k for k in changed(a, b) if k != "parts"],
                changedCopperNets=copper, otherChangedNets=sorted(set(copper)-connected),
                silkChanged=(before.get("silk") != after.get("silk") or
                             _polylines(before, silk=True) != _polylines(after, silk=True)),
                scope="图元差异含拆线或重铺。需另核全板 DRC、实铜连通及装配。")


def preview_record(board, html_bytes):
    info = stack_info(board)
    try:
        layout = layout_identity(board)
    except (KeyError, TypeError, ValueError) as exc:
        return dict(status="unverified", stack=info, reason=str(exc))
    evidence = dict(layoutId=fingerprint(layout), previewSha256=sha256(html_bytes).hexdigest())
    return dict(status="awaiting-review", stack=info, evidence=evidence,
                basis=_basis("route", evidence), refs=len(layout["parts"]))


def question_for(evidence):
    """Short answers are meaningful only in reply to this single, version-specific question."""
    return f"是否同意按布局 {evidence['layoutId'][:10]} 开始布线？"


def check_routing_reply(decision, evidence, question=None, *, native=False):
    """The host checks the real exchange. Only an affirmative routing clause grants that scope."""
    check_decision_link(decision, evidence)
    require(decision["stage"] == "route", "只认本版布线决定")
    reply = re.sub(r"\s+", "", decision["quote"]).lower().rstrip("。.!！")
    if question is not None:
        require(question == question_for(evidence), "简答没有对应当前布局的原始布线问题")
        if reply in ("可以", "好", "好的", "是", "是的", "同意", "确认", "批准", "没问题", "yes", "ok"):
            return False  # The question never delegates automatic routing.
    require(not _reply_is_unresolved(reply), "原话有保留条件，请核对实际授权范围")
    version = r"(?:(?:这|该|本|当前|此|这个|你推荐的)(?:一)?(?:版|版本|方案|布局|摆位)(?:的?布局|的?摆位)?)"
    # '我开始布线' describes the speaker's own action; only assent or delegation takes a first-person subject.
    consent = r"(?:(?:我|本人)?(?:(?:同意|确认|批准|允许)(?:你来?)?|(?:委托|让)你)|请你?|你(?:来|可以|负责)|可以)"
    action = re.compile(
        rf"(?:现在|就|直接)*(?:(?:{consent}(?:按(?:照)?)?{version}?|按(?:照)?{version}|{version}可以)"
        r"(?:现在|直接)?(?:开始|继续|进行)?|开始|继续)(?:(?P<auto>自动)|逐段|手动)?"
        r"(?:布线|走线)(?:吧|了|即可)?|approved(?:this)?(?P<english>auto)?routing")
    # Match the whole exchange: an unrecognized condition cannot be silently discarded.
    matches = []
    for part in filter(None, re.split(r"[，,。；;！!]", reply)):
        if match := action.fullmatch(part):
            matches.append(match)
        elif re.fullmatch(r"好(?:的)?|可以|(?:同意|确认)(?:这版)?布局|布局(?:已确认|可以)|只到内部预检|自动布线另外讨论|"
                          r"(?:先|暂时|暂)?(?:不允许|不要|禁止|不能|不准|不|别)(?:投板|下单|发布|打样|采购|付款|发印)", part):
            continue
        elif not native and re.fullmatch(r"(?:但)?(?:只限|仅限|限|仅用于|仅做)(?:离线测试|离线预览|离线|预览|仿真)", part):
            continue
        else:
            raise ValueError("有未核实的布线条件或范围，请核对完整原话")
    require(len(matches) == 1, "需明确同意按本版布线。仅选中布局不能作为布线授权")
    automatic = bool(matches[0].group("auto") or matches[0].group("english"))
    require(not (automatic and "自动布线另外讨论" in reply), "自动布线决定存在矛盾")
    return automatic


def verify_approval(board, path, *, auto=False, native=False):
    require(path, "需先展示本版布局，由用户明确同意布线后传入 --layout-approval")
    path = Path(path)
    record = read_json(path.read_bytes())
    preview = path.parent / "layout.html"
    evidence = read_json((path.parent / "layout-review.json").read_bytes())
    require(isinstance(record, dict) and isinstance(evidence, dict)
            and record.get("format") == "pcb-layout-decision-v1"
            and evidence.get("status") == "awaiting-review", "缺少本版布局审阅原件")
    expected = preview_record(board, preview.read_bytes())
    require(expected.get("status") == "awaiting-review" and expected == evidence,
            "布局、板框、工程目标、焊盘、叠层或预览已改变，重新展示变更后再布线")
    decision = record["decision"]
    require(isinstance(decision, dict) and decision.get("stage") == "route", "只认本版布线决定")
    automatic = check_routing_reply(decision, expected["evidence"], record.get("question"), native=native)
    if native:
        require(not decision["source"].lower().startswith(("test:", "fixture:", "rehearsal:"))
                and not re.search(r"离线测试|只试|只做预览|模拟|演练|不写|不改|不落图|仅.*方案|offline.only",
                                  decision["quote"], re.I), "演练或限预览的决定不授权写板")
    if auto:
        require(automatic, "逐段布线许可不包含自动求解")
    return dict(basis=expected["basis"], source=decision["source"],
                decisionSha256=fingerprint(record))


def record(directory, basis, source, quote, question=None):
    review = read_json((directory / "layout-review.json").read_bytes())
    require(review.get("status") == "awaiting-review" and basis == review["basis"], "请核对展示过的版本")
    proof = review["evidence"]
    require(sha256((directory / "layout.html").read_bytes()).hexdigest() == proof["previewSha256"],
            "布局预览已变更")
    decision = dict(stage="route", basis_sha256=basis, decision="accepted-current-plan",
                    direction="按已审摆位布线", source=source, quote=quote)
    check_routing_reply(decision, proof, question)
    path = directory / "layout-approval.json"
    with path.open("x", encoding="utf-8") as f:
        json.dump(dict(format="pcb-layout-decision-v1", decision=decision, question=question),
                  f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    diff = sub.add_parser("diff", help="只读对照两份原生快照")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    entry = sub.add_parser("record", help="只登记已核实的用户原话。此命令不能授权。")
    entry.add_argument("--preview", type=Path, required=True)
    entry.add_argument("--question", help="仅在本人简答时传入已实际展示且包含本版标识的布线原问题")
    for name in ("basis", "source", "quote"):
        entry.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        if args.action == "diff":
            print(json.dumps(compare(read_json(args.before.read_bytes()), read_json(args.after.read_bytes())),
                             ensure_ascii=False, indent=2))
        else:
            print(record(args.preview, args.basis, args.source, args.quote, args.question))
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as exc:
        parser.exit(1, f"无法登记或比较布局：{exc}\n")


if __name__ == "__main__":
    main()
