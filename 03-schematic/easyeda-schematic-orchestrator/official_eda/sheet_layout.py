"""Check frame placement against a measured, unchanged native drawing sheet."""
import math

from .session import require


def rect(values):
    require(isinstance(values, (tuple, list)) and len(values) == 4
            and all(type(v) in (int, float) and math.isfinite(v) for v in values)
            and values[0] < values[2] and values[1] < values[3], "Invalid rectangle")
    return values


def paper(sheet):
    props, box = sheet["otherProperty"], sheet["bbox"]
    width, height = int(props["Width"]), int(props["Height"])
    require(sheet["componentType"] == "sheet" and box["minX"] == box["minY"] == 0
            and width == box["maxX"] > 0 and height == box["maxY"] > 0
            and props.get("Page Size") and props.get("Title Block Position")
            and props["Title Block"] == props["Border"] == "1", "Missing native paper measurements")
    return dict(name=props["Page Size"], width=width, height=height, border=props["Border"],
                titleBlock=props["Title Block"], titlePosition=props["Title Block Position"])


def fit(default, canvas, frames, usable, title):
    require(default == canvas, "Sheet changed from the measured project default")
    require(isinstance(frames, list) and frames, "Missing module frames")

    def inside(a, b):
        return b[0] <= a[0] and b[1] <= a[1] and a[2] <= b[2] and a[3] <= b[3]

    # Sheet frames must leave a gap. Even edge or corner contact obscures the boundaries.
    def intersects(a, b):
        return min(a[2], b[2]) >= max(a[0], b[0]) and min(a[3], b[3]) >= max(a[1], b[1])

    page = [0, 0, default["width"], default["height"]]
    require(inside(rect(usable), page) and inside(rect(title), page), "Usable or title rectangle outside paper")
    for index, frame in enumerate(frames):
        require(inside(rect(frame), usable) and not any(intersects(frame, box) for box in [title, *frames[:index]]),
                "Frame outside the default content area or touching or overlapping the title/other frame")
    return True
