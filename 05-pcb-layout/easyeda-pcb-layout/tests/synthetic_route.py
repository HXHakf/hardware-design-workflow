"""Two pads, one route and no live EDA calls. Also used by the installed CLI check."""
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]


def line(ident, a, b, net="SDA", layer=1):
    return dict(primitiveId=ident, net=net, layer=layer, startX=a[0], startY=a[1],
                endX=b[0], endY=b[1], lineWidth=10)


def routed_board():
    b = json.loads((SKILL / "examples/synthetic-board.json").read_bytes())
    b["capture"].update(backend="lceda-pro", sessionId=b["capture"]["windowId"], sourceBodySha256="a"*64)
    b["rules"] = dict(trackWidthMinMil=6, spacingMil={
        "Track|Track": 6, "Board Outline|Track": 8, "Board Outline|Via": 8, "Hole|Track": 6,
    })
    b["partial"] = []
    b["outline"] = {"format": "polyline", "points": [[0, 0], [400, 0], [400, 300], [0, 300]]}
    b["copperLayers"] = 2
    b["layerInventory"] = [dict(id=k, type="SIGNAL", layerStatus=1) for k in (1, 2)]
    b["silk"] = []
    b["components"] = []
    for i, x in enumerate((75, 325), 1):
        pad = dict(primitiveId=f"pad-{i}", padNumber="1", x=x, y=150, net="SDA", layer=1,
                   width=24, height=24, rotation=0, shape=["RECT", 24, 24, 0], hole=None)
        b["components"].append(dict(primitiveId=f"r-{i}", designator=f"R{i}", layer=1,
                                    x=x, y=150, pads=[pad]))
    b["copper"].update(lines=[line("route", (75, 150), (325, 150))], arcs=[], vias=[], pours=[], poured=[],
                       fills=[], regions=[], arcsAvailable=True)
    b["nets"] = ["SDA", "SCL"]
    for item in b["components"]:
        x = item["x"]
        item.update(rotation=0, bbox=dict(minX=x - 12, minY=138, maxX=x + 12, maxY=162))
    return b
