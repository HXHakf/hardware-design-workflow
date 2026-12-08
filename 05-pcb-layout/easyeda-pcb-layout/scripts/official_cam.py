"""Derive local Gerber member evidence and compare actual emitted geometry."""

from collections import Counter
from copy import deepcopy
from dataclasses import fields, is_dataclass
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from gerbonara.utils import MM

from fab_geometry import native_layers
from fab_silk import SilkLayer
from writeback import require


def zip_members(data):
    with ZipFile(BytesIO(data)) as archive:
        members = [entry for entry in archive.infolist() if not entry.is_dir()]
        require(0 < len(members) <= 4096 and sum(e.file_size for e in members) <= 100 << 20,
                "Invalid Gerber ZIP member count or expansion size")
        require(len({entry.filename for entry in members}) == len(members), "Duplicate member in Gerber ZIP")
        return [{"name": e.filename, "size": e.file_size, "sha256": sha256(archive.read(e)).hexdigest()}
                for e in members]


def _coordinates(value):
    if type(value) is float:
        return round(value, 7)
    if isinstance(value, (list, tuple)):
        return tuple(map(_coordinates, value))
    if is_dataclass(value):
        return (type(value).__name__, *(_coordinates(getattr(value, field.name)) for field in fields(value)))
    return value


def _shape(obj):
    # Physical primitives omit parser-time aperture identities and timestamps.
    return getattr(obj, "plated", None), tuple(_coordinates(p) for p in obj.to_primitives(MM))


def _shapes(objects):
    return Counter(map(_shape, objects))


def _changed(obj, dx, dy):
    moved = deepcopy(obj)
    moved.offset(dx, dy, MM)
    # Current official exporter writes its geometry on the 4:5 millimetre grid.
    for key in ("x", "y", "x1", "x2", "y1", "y2"):
        if hasattr(moved, key):
            setattr(moved, key, round(getattr(moved, key), 5))
    return moved


def compare_silk_shift(old, new, dx_mm, dy_mm, face):
    previous, old_drill, _, old_problems = native_layers(old, zip_members(old))
    current, new_drill, _, new_problems = native_layers(new, zip_members(new))
    require(not old_problems and not new_problems, f"Gerber parsing reported issues: {old_problems + new_problems}")
    require(face in previous and set(previous) == set(current), "Gerber layer inventory differs")
    require(len(old_drill) == len(new_drill) and _shapes(o for s in old_drill for o in s.objects) ==
            _shapes(o for s in new_drill for o in s.objects), "Gerber drill geometry differs")
    for layer in previous.keys() - {face}:
        require(_shapes(previous[layer].objects) == _shapes(current[layer].objects), f"Unrelated CAM layer differs: {layer}")
    before, after = previous[face], current[face]
    require(isinstance(before, SilkLayer) and isinstance(after, SilkLayer) and before.groups and after.groups,
            "Official Gerber text and graphics could not be separated")
    require(_shapes(before.groups["PolygonModel"]) == _shapes(after.groups["PolygonModel"]),
            "Unrelated silkscreen graphics differ")
    b, a = (_shapes(layer.groups["Text"]) for layer in (before, after))
    lost, added = b - a, a - b
    require(bool(lost) and lost.total() == added.total() and len(before.objects) == len(after.objects),
            "No balanced text geometry difference in Gerber")
    moved = {}
    for obj in before.groups["Text"]:
        identity = _shape(obj)
        if identity in lost and identity not in moved:
            moved[identity] = _shape(_changed(obj, dx_mm, dy_mm))
    translated = Counter()
    for key, count in lost.items():
        translated[moved[key]] += count
    require(translated == added, "Gerber text geometry did not translate by the requested vector")
    return {"changedLayer": face, "deltaMm": [dx_mm, dy_mm], "translatedObjects": lost.total(),
            "unchangedGerberLayers": sorted(previous.keys() - {face}),
            "drillPrograms": len(old_drill), "drillObjects": sum(len(d.objects) for d in old_drill)}
