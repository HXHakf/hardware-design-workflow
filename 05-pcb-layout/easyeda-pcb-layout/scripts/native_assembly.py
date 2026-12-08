"""Attach the complete, immovable board.obj exported by easyeda-agent v1.17.

The public native bundle contains one OBJ in absolute PCB millimetres, with
z=0 on its top surface. No mesh/solid names identify component references.
Board registration is checked against the source outline and the opposite
planar board faces before exposing a local-coordinate snapshot to the viewer.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import stat
from pathlib import Path
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from board_model import MIL, fingerprint

MIB = 1024 * 1024
MAX_ARTIFACT = 20 * MIB
MAX_EXPANDED = 100 * MIB
MAX_ELEMENTS = 500_000


def require(condition, message):
    if not condition:
        raise ValueError("原生 3D 装配：" + message)


def read_file(directory, name, limit):
    require(isinstance(name, str) and re.fullmatch(r"[\w.-]+", name) and name not in (".", ".."),
            "文件引用应为本目录文件名")
    path = directory / name
    require(not path.is_symlink() and path.is_file(), f"缺少普通文件 {name}")
    with path.open("rb") as handle:
        require(path.stat().st_size <= limit, f"{name} 超过读取上限")
        data = handle.read(limit + 1)
    require(len(data) <= limit, f"{name} 超过读取上限")
    return data


def read_object(directory, name):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), f"{name} 有重复 JSON 字段")
        return result
    result = json.loads(read_file(directory, name, MAX_EXPANDED), object_pairs_hook=unique)
    require(isinstance(result, dict), f"{name} 应为 JSON 对象")
    return result


def from_zip(data):
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            require(len(entries) == 2 and len({entry.filename for entry in entries}) == 2,
                    "只支持包含一个 OBJ 和一个 MTL 的原生包")
            require(sum(entry.file_size for entry in entries) <= MAX_EXPANDED, "ZIP 解压后过大")
            contents = {}
            for entry in entries:
                name = entry.filename
                extension = Path(name).suffix.lower()
                require(re.fullmatch(r"[\w.-]+", name) and extension in (".obj", ".mtl") and extension not in contents,
                        "ZIP 包含外部路径或不支持的资源")
                require(entry.compress_type in (ZIP_STORED, ZIP_DEFLATED) and not (entry.flag_bits & 1) and
                        stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG), "ZIP 成员并非普通文件")
                contents[extension] = (name, archive.read(entry).decode("utf-8-sig"))
            return contents[".obj"][1], contents[".mtl"]
    except (BadZipFile, UnicodeError, RuntimeError) as error:
        raise ValueError("无效的原生 OBJ/MTL 压缩包") from error


def records(content):
    for line in io.StringIO(content):
        row = line.partition("#")[0].split()
        if row:
            yield row[0], row[1:]


def floats(args, size, message):
    require(len(args) == size, message)
    values = [float(a) for a in args]
    require(all(math.isfinite(v) and abs(v) <= 1e12 for v in values), message)
    return values


def materials(content):
    parsed, active = {}, None
    for command, args in records(content):
        if command == "newmtl":
            require(len(args) == 1 and args[0] not in parsed and len(parsed) < 4096, "MTL 材质名称重复或数量异常")
            active = {"name": args[0], "opacity": 1.0, "indices": []}
            parsed[args[0]] = active
        elif command == "endmtl":
            require(active is not None and not args, "无效的 endmtl")
            active = None
        else:
            require(active is not None and command in ("Ka", "Kd", "Ks", "d"), f"不支持的材质或外部引用 {command}")
            values = floats(args, 1 if command == "d" else 3, "无效的 MTL 颜色或透明度")
            require(all(0 <= v <= 1 for v in values), "MTL 值超过 0–1")
            if command == "Kd":
                active["color"] = values
            elif command == "d":
                active["opacity"] = values[0]
    require(parsed and all("color" in m for m in parsed.values()), "缺少 MTL 漫反射色")
    return parsed


def face_index(token, vertex_count, normal_count):
    fields = token.split("/")
    require(len(fields) == 3 and fields[1] == "" and fields[0].isdigit() and fields[2].isdigit(),
            "仅支持原生带法线的三角面 v//vn")
    v, n = int(fields[0]), int(fields[2])
    require(0 < v <= vertex_count and 0 < n <= normal_count, "OBJ 面索引越界")
    return v - 1, n - 1


def accumulate_plane(planes, material, points):
    # Used only to verify the whole assembly's board alignment, never to assign
    # groups to components. Native board faces use one material at both heights.
    a, b, c = points
    if max(p[2] for p in points) - min(p[2] for p in points) > 1e-6 or a[2] > 1e-6:
        return
    z = round(a[2], 5)
    area = abs((b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])) / 2
    if not area:
        return
    plane = planes.setdefault((material, z), [0, math.inf, math.inf, -math.inf, -math.inf])
    plane[0] += area
    for x, y, _ in points:
        plane[1] = min(plane[1], x)
        plane[2] = min(plane[2], y)
        plane[3] = max(plane[3], x)
        plane[4] = max(plane[4], y)


def registered_thickness(planes, outline):
    xs, ys = zip(*outline["points"])
    bounds = (min(xs)*MIL, min(ys)*MIL, max(xs)*MIL, max(ys)*MIL)
    edges = zip(outline["points"], outline["points"][1:] + outline["points"][:1])
    area = abs(sum(a[0]*b[1] - b[0]*a[1] for a, b in edges)) * MIL*MIL/2
    # The native mesh shrinks the board faces by roughly half a mil in the
    # verified export. Allow tessellation/edge finish, never translate/scale to fit.
    def spans_outline(plane):
        return (plane is not None and 0.5*area <= plane[0] <= 1.02*area and
                all(abs(a-b) <= 0.1 for a, b in zip(bounds, plane[1:])))

    thicknesses = set()
    for (material, z), plane in planes.items():
        if z >= -1e-5 or not spans_outline(plane):
            continue
        top = planes.get((material, 0))
        if spans_outline(top) and abs(top[0]-plane[0]) <= 0.02*area:
            thicknesses.add(-z)
    require(len(thicknesses) == 1, "网格的绝对 XY、顶面 Z=0 与底面未能同原生板框独立对齐")
    return thicknesses.pop()


def mesh_data(obj, library, origin, outline):
    name, material_file = library
    groups = materials(material_file)
    raw_positions, raw_normals = [], []
    vertices, normals, indices_by_pair = [], [], {}
    planes = {}
    active = None
    linked = False
    triangles = 0
    for cmd, args in records(obj):
        if cmd == "mtllib":
            require(not linked and args == [name], "OBJ 引用了包外或多个 MTL")
            linked = True
        elif cmd == "usemtl":
            require(linked and len(args) == 1 and args[0] in groups, "OBJ 引用了未知材质")
            active = groups[args[0]]
        elif cmd in ("v", "vn"):
            vec = floats(args, 3, f"无效 OBJ {cmd}")
            if cmd == "v":
                raw_positions.append(vec)
                require(len(raw_positions) <= MAX_ELEMENTS, "OBJ 顶点过多")
            else:
                length = math.hypot(*vec)
                require(length > 0, "OBJ 法线长度为零")
                raw_normals.append([x/length for x in vec])
                require(len(raw_normals) <= MAX_ELEMENTS, "OBJ 法线过多")
        elif cmd == "f":
            require(active is not None and len(args) == 3 and triangles < MAX_ELEMENTS, "仅支持有材质的三角面或面数超限")
            triangle = []
            for token in args:
                pair = face_index(token, len(raw_positions), len(raw_normals))
                v, n = pair
                position = raw_positions[v]
                triangle.append(position)
                if pair not in indices_by_pair:
                    require(len(indices_by_pair) < MAX_ELEMENTS, "展开后的顶点过多")
                    indices_by_pair[pair] = len(vertices)//3
                    x, y, z = position
                    vertices.extend((round(x-origin[0], 8), round(y-origin[1], 8), round(z, 8)))
                    normals.extend(round(value, 8) for value in raw_normals[n])
                active["indices"].append(indices_by_pair[pair])
            accumulate_plane(planes, active["name"], triangle)
            triangles += 1
        else:
            raise ValueError(f"原生 3D 装配不支持 OBJ 命令 {cmd}")
    require(linked and triangles and vertices, "空 OBJ 网格")
    return {"vertices": vertices, "normals": normals, "groups": [g for g in groups.values() if g["indices"]],
            "triangleCount": triangles, "boardThicknessMm": registered_thickness(planes, outline)}


def observed_state(board):
    return {k: v for k, v in board.items() if k not in ("capture", "capturedAt", "project")}


def verify_sources(directory, board, project, manifest):
    if manifest.get("format") == "lceda-assembly-capture-v1":
        from official_board import content_fingerprint, official_capture, same_snapshot
        measured = official_capture(board)
        require(manifest.get("modelMode") == "Parts" and
                manifest.get("localBoardContentSha256") == content_fingerprint(board), "3D 同版摘要或模式不符")
        for name in ("board-before.json", "board-after.json"):
            same_snapshot(board, read_object(directory, name))
        receipt = manifest["export"]
        ctx = receipt["context"]
        require(ctx.get("kind") == "pcb" and all(ctx.get(k) == measured.get(k) for k in
                ("projectUuid", "documentUuid", "tabId", "mode", "branchUuid")), "原生 3D 导出身份与目标不同")
        require(receipt["file"]["size"] == receipt["local"]["size"] == manifest["artifactSize"]
                and receipt["local"]["sha256"] == manifest["artifactSha256"], "原生 3D 导出回执与清单不符")
        require(fingerprint(board) == project.get("source"), "规划器与 PCB 快照不符")
        return sum(bool(c.get("model3d")) for c in board["components"]), len(board["components"])
    require(manifest.get("status") == "export-verified" and manifest.get("fileType") == "obj" and
            manifest.get("container") == "zip" and manifest.get("modelMode") in ("Parts", "Outfit") and
            manifest.get("autoGenerateModels") is False, "需要原生已验证 OBJ 装配包及库模型")
    require("Component Model" in (manifest.get("elements") or []), "导出未请求器件模型")
    semantic = manifest.get("semanticSha256")
    require(isinstance(semantic, str) and re.fullmatch("[0-9a-f]{64}", semantic), "清单缺少 PCB 语义摘要")
    snapshot = observed_state(board)
    for observed in (board, read_object(directory, "board-before.json"), read_object(directory, "board-after.json")):
        capture = observed.get("capture") or {}
        require(capture.get("identityVerified") is True and capture.get("documentType") == "pcb", "缺少已核实的 PCB 身份")
        for key in ("projectUuid", "documentUuid"):
            require(isinstance(manifest.get(key), str) and manifest[key] and manifest[key] == capture.get(key),
                    f"导出与 PCB 的 {key} 不一致")
        require(observed.get("semanticSha256") == semantic and observed_state(observed) == snapshot,
                "导出前后或当前 PCB 的实际器件、焊盘、几何和姿态不同")
    require(fingerprint(board) == project.get("source"), "规划器与 PCB 快照不符")
    components = {c["designator"]: c for c in board["components"]}
    models = manifest.get("models")
    require(isinstance(models, list) and len(models) == len(components), "导出模型清单与 PCB 件数不符")
    bindings = set()
    bound = 0
    for record in models:
        c = components.get(record.get("ref"))
        require(c and record["ref"] not in bindings and c["primitiveId"] == record.get("primitiveId") and
                record.get("status") in ("bound", "unbound", "unknown"), "模型清单的位号或实例身份不符")
        bindings.add(record["ref"])
        bound += record["status"] == "bound"
    return bound, len(bindings)


def source_poses(board, project, origin):
    parts = {p["ref"]: p for p in project["parts"]}
    require(len(parts) == len(project["parts"]) == len(board["components"]), "预览器件清单不符")
    poses = {}
    for component in board["components"]:
        ref, b = component["designator"], component["bbox"]
        item = parts.get(ref)
        require(item and item.get("easyeda", {}).get("primitiveId") == component["primitiveId"], f"{ref} 未绑定预览器件")
        placement = item["placed"]
        cx = (b["minX"] + b["maxX"])/2*MIL - origin[0]
        cy = (b["minY"] + b["maxY"])/2*MIL - origin[1]
        angle_error = (placement["rot"]-component["rotation"] + 180) % 360 - 180
        require(math.isclose(cx, placement["x"], abs_tol=1e-8) and math.isclose(cy, placement["y"], abs_tol=1e-8)
                and abs(angle_error) < 1e-8 and {1: "top", 2: "bottom"}.get(component["layer"]) == placement["side"],
                f"{ref} 的预览姿态偏离导出快照")
        poses[ref] = {k: placement[k] for k in ("x", "y", "rot", "side")}
    return poses


def from_export(directory: Path, board: dict, project: dict) -> dict:
    """Return a view-only mesh alongside (never embedded in) the writeback model."""
    directory = Path(directory)
    manifest = read_object(directory, "manifest.json")
    bound, total = verify_sources(directory, board, project, manifest)
    artifact = read_file(directory, manifest.get("file"), MAX_ARTIFACT)
    digest = hashlib.sha256(artifact).hexdigest()
    require(manifest.get("artifactSize") == len(artifact) and manifest.get("artifactSha256") == digest,
            "OBJ 压缩包与原生清单的大小或 SHA256 不符")
    outline = board["outline"]
    require(outline.get("source") == "polygon" and len(outline.get("points") or []) >= 3, "快照缺少板框中心线")
    xs, ys = zip(*outline["points"])
    origin = (min(xs)*MIL, min(ys)*MIL)
    declared = project["easyeda"]["originMil"]
    require(declared.get("x") == min(xs) and declared.get("y") == min(ys), "预览坐标原点不符")
    poses = source_poses(board, project, origin)
    content, library = from_zip(artifact)
    return {"format": "easyeda-native-assembly-v1", "source": project["source"], "poses": poses,
            "artifactSha256": digest, "modelMode": manifest["modelMode"], "boundRefs": bound, "totalRefs": total,
            **mesh_data(content, library, origin, outline)}
