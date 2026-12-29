"""Map native IDs to actual copper order. Placement sides and physical layers are distinct."""
import math

from desktop_online import require


def valid_count(n):
    return type(n) is int and 2 <= n <= 32 and n % 2 == 0


def copper_id(layer):
    return type(layer) is int and (layer in (1, 2) or 15 <= layer <= 44)


def copper_stack(board):
    """Read enabled SIGNAL/PLANE layers, including hidden layers. Never sort by native ID."""
    count = board.get("copperLayers")
    require(valid_count(count), "缺少有效的铜层数，需核对原生 PCB")
    inventory = board.get("layerInventory")
    if inventory is None and count == 2 and not board.get("stackup") and (
            board.get("capture") or {}).get("backend") != "lceda-pro":
        # Old two-sided offline dumps have no inventory. They cannot authorize native edits.
        return [dict(id=k, type="SIGNAL", name=str(k)) for k in (1, 2)]
    require(isinstance(inventory, list) and all(isinstance(r, dict) for r in inventory), "缺少图层清单")
    rows = {}
    for row in inventory:
        if row.get("type") not in ("SIGNAL", "PLANE"):
            continue
        status = row.get("layerStatus")
        require(type(status) is int and status in (0, 1, 2), "铜层启用状态未知")
        if not status:
            continue
        lid = row.get("id")
        require(copper_id(lid) and lid not in rows, "铜层 ID 无效或重复")
        rows[lid] = row
    require(len(rows) == count and all(rows.get(i, {}).get("type") == "SIGNAL" for i in (1, 2)),
            "铜层数量或外层类型与图层清单不符")
    physical = board.get("stackup")
    if physical is None and count == 2:
        return [rows[1], rows[2]]
    require(isinstance(physical, dict) and isinstance(physical.get("layers"), list)
            and all(isinstance(r, dict) for r in physical["layers"]), "多层板缺少物理层序，请保存、重开并重新采集")
    copper = [row for row in physical["layers"] if row.get("kind") == "copper"]
    require(len(copper) == count and all(copper_id(r.get("layerId")) and type(r.get("zIndex")) in (int, float)
            and math.isfinite(r["zIndex"]) for r in copper)
            and len({r["zIndex"] for r in copper}) == count and {r["layerId"] for r in copper} == rows.keys(),
            "物理铜层和已启用层不一致，请保存重开核实")
    order = sorted(copper, key=lambda r: r["zIndex"])
    require(order[0]["layerId"] == 1 and order[-1]["layerId"] == 2, "顶底层与物理层序不符")
    for row, label in ((order[0], "TOP"), (order[-1], "BOTTOM")):
        require(row.get("layerType", label) in (label, "SIGNAL"), "外层用途和物理叠层不一致")
    for r in order[1:-1]:
        require(r.get("layerType", rows[r["layerId"]]["type"]) == rows[r["layerId"]]["type"],
                "内层类型和物理叠层不一致")
    return [rows[r["layerId"]] for r in order]


def signal_layers(board):
    return {row["id"] for row in copper_stack(board) if row["type"] == "SIGNAL" and not row.get("locked")}


def through_only(board):
    for v in board["copper"]["vias"]:
        require(type(v.get("viaType")) is int and v["viaType"] == 0 and not v.get("designRuleBlindViaName"),
                "过孔跨度未确认，请单独核对盲埋孔与钻孔文件")


def fill_net(board, item, parents):
    """A signal pour references its boundary. A plane's materialized fill has no parent."""
    pid, net = item.get("pourPrimitiveId"), item.get("net")
    if pid is None and item.get("layer") not in (1, 2):
        planes = {r["id"] for r in copper_stack(board) if r["type"] == "PLANE"}
        require(item.get("layer") in planes and isinstance(net, str) and net.strip()
                and net in board.get("nets", []) and item.get("pourFills"),
                "内电层须有实际填充及明确的原生网络")
        return net
    parent = parents.get(pid)
    require(parent is not None and parent.get("layer") == item["layer"],
            "unidentified native parent pour or different fill layer; cannot exclude pad attachment")
    require(net is None or net == parent.get("net"), "native pour and fill nets disagree; cannot exclude pad attachment")
    return parent.get("net")


def thickness_mm(stack):
    if not isinstance(stack, dict):
        return None
    scale = {"mil": 0.0254, "mm": 1, "um": .001, "µm": .001}.get(str(stack.get("unit")).lower())
    t = stack.get("totalThickness")
    return t * scale if scale and type(t) in (int, float) and math.isfinite(t) and t > 0 else None


def stack_info(board):
    """Report missing evidence without suppressing read-only placement previews."""
    result = dict(copperLayers=board.get("copperLayers"), thicknessMm=thickness_mm(board.get("stackup")),
                  status="unverified", layers=[], fabricationProfile="unverified")
    try:
        rows = copper_stack(board)
        result.update(status="observed" if board.get("stackup") else "outer-only",
                      layers=[dict(id=r["id"], type=r["type"], name=r.get("name"), order=i)
                              for i, r in enumerate(rows, 1)])
    except ValueError as error:
        result["reason"] = str(error)
    return result
