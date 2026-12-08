"""Compare printed text and graphics in the same native EasyEDA silkscreen export."""
import math

from gerbonara import GerberFile
from gerbonara.apertures import CircleAperture
from gerbonara.graphic_objects import Arc, Flash, Line
from gerbonara.rs274x import GerberParser
from gerbonara.utils import MM

from board_model import silk_inventory
from route_review import point_distance, segment_distance


class SectionParser(GerberParser):
    """Record object offsets at the exporter's comments without splitting the modal program."""

    def __init__(self, target):
        super().__init__(target)
        self.markers = []

    def _parse_comment(self, match):
        super()._parse_comment(match)
        comment = match["comment"].strip()
        if comment.endswith((" Start", " End")):
            # A marker inside an unfinished region or step-repeat cannot delimit objects.
            safe = self.current_region is None and self.step_repeat_coords is None
            self.markers.append((len(self.target.objects), comment, safe))


class SilkLayer(GerberFile):
    @classmethod
    def from_native(cls, source):
        layer = cls()
        parser = SectionParser(layer)
        parser.parse(source)
        layer.groups = layer._groups(parser.markers)
        return layer

    def _groups(self, markers):
        if self.file_attrs.get('.FilePolarity', ('Positive',)) != ('Positive',):
            return None
        groups = {"Text": [], "PolygonModel": []}
        active, start = None, 0
        circle_section = False
        for end, marker, safe in [*markers, (len(self.objects), "EOF", True)]:
            if not safe or (active is None and end != start):
                return None
            if active:
                groups[active].extend(self.objects[start:end])
            if marker == "EOF":
                # This exporter leaves its final PolygonModel section open up to M02.
                if active == "Text" or circle_section:
                    return None
            else:
                name, event = marker.rsplit(" ", 1)
                if name == "Circle" and active == "PolygonModel":
                    if (event == "Start") == circle_section:
                        return None
                    circle_section = event == "Start"
                elif (circle_section or name not in groups or (event == "End" and active != name)
                      or (event == "Start" and active)):
                    return None
                else:
                    active = name if event == "Start" else None
            start = end
        for obj in self.objects:
            # Gerbonara renders non-round interpolation with an equivalent width.
            # Its coloured intersection would not be the physical tool sweep.
            if isinstance(obj, (Line, Arc)) and (not isinstance(obj.aperture, CircleAperture) or obj.aperture.hole_dia):
                return None
            if not obj.polarity_dark or any(not p.polarity_dark for p in obj.to_primitives(MM)):
                return None
        return groups


def extent(obj):
    (x0, y0), (x1, y1) = obj.bounding_box(MM)
    return (x0, y0, x1, y1)


def intersects_box(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


class ExtentIndex:
    """An interval tree for locating strokes and labels on a single face."""
    def __init__(self, entries):
        self.left = self.right = None
        self.entries = []
        if not entries:
            return
        self.split = sorted((b[0]+b[2])/2 for b, _ in entries)[len(entries)//2]
        left, right = [], []
        for entry in entries:
            b = entry[0]
            if b[2] < self.split:
                left.append(entry)
            elif b[0] > self.split:
                right.append(entry)
            else:
                self.entries.append(entry)
        if left:
            self.left = ExtentIndex(left)
        if right:
            self.right = ExtentIndex(right)

    def hits(self, box):
        for bounds, value in self.entries:
            if intersects_box(bounds, box):
                yield value
        if self.left and box[0] <= self.split:
            yield from self.left.hits(box)
        if self.right and box[2] >= self.split:
            yield from self.right.hits(box)


def round_stroke(obj):
    tool = getattr(obj, 'aperture', None)
    if not isinstance(obj, (Line, Flash)) or not isinstance(tool, CircleAperture) or tool.hole_dia:
        return None
    item = obj.converted(MM)
    a, b = ((item.x, item.y), (item.x, item.y)) if isinstance(item, Flash) else (item.p1, item.p2)
    return a, b, tool.equivalent_width(MM) / 2


def ink_contact(left, right):
    # Called only for intersecting bounds. Curves, regions, logos and other tools
    # retain their original artwork for review when their actual ink is unresolved.
    if left is None or right is None:
        return 'review'
    a, b, r = left
    c, d, s = right
    if a == b and c == d:
        distance = math.dist(a, c)
    elif a == b:
        distance = point_distance(a, c, d)
    elif c == d:
        distance = point_distance(c, a, b)
    else:
        distance = segment_distance(a, b, c, d)
    gap = distance - r - s
    if gap < -1e-9:
        return 'overlap'
    return 'review' if gap <= 1e-9 else None


def inspect_face(layer, rows, reasons):
    info = {'rows': rows, 'reasons': reasons, 'textObjects': None, 'graphicObjects': None,
            'unmatchedTextObjects': 0}
    if layer is None or not layer.objects:
        if rows:
            reasons.append('有可见文字，但缺少对应的丝印制造图形。')
        return info
    if layer.groups is None:
        reasons.append('丝印分段、曝光极性或绘图光圈需复核，请查看原始丝印层。')
        return info
    texts, graphics = layer.groups['Text'], layer.groups['PolygonModel']
    info.update(textObjects=len(texts), graphicObjects=len(graphics))
    owners = ExtentIndex([(r['boundsMm'], r) for r in rows])
    obstacles = ExtentIndex([(extent(g), round_stroke(g)) for g in graphics])
    for text in texts:
        bounds = extent(text)
        # The native mil label box is rounded independently of Gerber's 4:5 mm coordinates.
        tol = 0.00002
        query = (bounds[0]-tol, bounds[1]-tol, bounds[2]+tol, bounds[3]+tol)
        candidates = list(owners.hits(query))
        if len(candidates) != 1:
            info['unmatchedTextObjects'] += 1
            continue
        row = candidates[0]
        x0, y0, x1, y1 = row['boundsMm']
        if (bounds[0] < x0-tol or bounds[1] < y0-tol or bounds[2] > x1+tol or bounds[3] > y1+tol):
            info['unmatchedTextObjects'] += 1
            continue
        row['strokes'] += 1
        stroke = round_stroke(text)
        for graphic in obstacles.hits(bounds):
            contact = ink_contact(stroke, graphic)
            if contact and (contact == 'overlap' or row['status'] != 'overlap'):
                row['status'] = contact
    if info['unmatchedTextObjects']:
        reasons.append(f"{info['unmatchedTextObjects']} 段文字无法唯一对应原生文字框，请查看该面丝印。")
    for row in rows:
        if row['status'] == 'unverified' and row['strokes'] and not reasons:
            row['status'] = 'screened'
    if any(not row['strokes'] for row in rows):
        reasons.append('部分可见文字未匹配到制造笔画。')
    return info


def silk_review(board, layers, registered):
    owners = {c['primitiveId']: c['designator'] for c in board['components']}
    try:
        inventory = silk_inventory(board, owners, (0, 0))
    except ValueError as err:
        inventory = {'items': [], 'missing': [{'reason': str(err)}]}
    sides = {}
    for side, ext in [('top', 'gto'), ('bottom', 'gbo')]:
        reasons = [m['reason'] for m in inventory['missing'] if m.get('side') in (side, None)]
        rows = []
        for item in inventory['items']:
            if item['side'] == side and registered:
                box = item['rect']
                rows.append({'id': item['id'], 'label': item['label'], 'side': side, 'strokes': 0,
                             'status': 'unverified', 'boundsMm': [box[k] for k in ('x0', 'y0', 'x1', 'y1')]})
        if not registered:
            reasons.append('制造几何核对受阻，已暂停丝印定位。')
        sides[side] = inspect_face(layers.get(ext) if registered else None, rows, reasons)
    states = [r['status'] for face in sides.values() for r in face['rows']]
    incomplete = any(face['reasons'] for face in sides.values()) or 'unverified' in states
    status = ('overlap' if 'overlap' in states else 'review' if 'review' in states else
              'incomplete' if incomplete else 'screened')
    return {'status': status, 'complete': not incomplete and 'review' not in states, 'sides': sides}
