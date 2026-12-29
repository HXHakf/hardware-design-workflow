"""Build a self-contained CAM review from authenticated, parsed native files."""
import json
from pathlib import Path
from string import Template

from gerbonara import GerberFile
from gerbonara.utils import MM, sum_bounds

from board_model import MIL
from inspection import drc_view

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
# Paint order, starting at the bottom of the drawing.
LAYER_STYLES = {
    'gtl': '#f1b768', 'gbl': '#f1b768', 'gts': '#44d8af', 'gbs': '#44d8af',
    **{f'g{i}': ('#57beb7' if i % 2 else '#cf97fb') for i in range(1, 31)},
    'gtp': '#bfaaff', 'gbp': '#bfaaff', 'gto': '#e3ecef', 'gbo': '#e3ecef',
    'gko': '#81a9b7', 'drl': '#648ec4',
}


def layer_artwork(files, bounds):
    (left, bottom), (right, top) = bounds
    # An explicit user-space mask retains ordered dark/clear exposures within each
    # layer. Clear strokes reveal the layers below rather than painting over them.
    area = f'x="{left}" y="{bottom}" width="{right-left}" height="{top-bottom}"'
    masks, ink, silk_overlays = [], [], []
    for ext, color in LAYER_STYLES.items():
        if ext not in files:
            continue
        shapes = '\n'.join(str(tag) for program in files[ext] for tag in program.svg_objects(MM, fg='white', bg='black'))
        masks.append(f'<mask id="mask-{ext}" maskUnits="userSpaceOnUse" maskContentUnits="userSpaceOnUse" '
                     f'{area} style="mask-type:luminance">{shapes}</mask>')
        ink.append(f'<rect id="layer-{ext}" {area} fill="{color}" mask="url(#mask-{ext})" display="none"/>')
        if ext in ('gto', 'gbo') and files[ext][0].groups is not None:
            for kind, objects in files[ext][0].groups.items():
                paths = ''.join(map(str, GerberFile(objects=objects).svg_objects(MM, fg='white', bg='black')))
                masks.append(f'<mask id="{ext}-{kind}" maskUnits="userSpaceOnUse" maskContentUnits="userSpaceOnUse" '
                             f'{area} style="mask-type:luminance">{paths}</mask>')
            silk_overlays.append(f'<g id="silk-{ext}" display="none" mask="url(#{ext}-Text)">'
                                 f'<rect {area} fill="#69dbeb"/><rect {area} fill="#ff6659" '
                                 f'mask="url(#{ext}-PolygonModel)"/></g>')
    return ''.join(masks), ''.join(ink + silk_overlays)


def review_rows(board, drc, registered):
    rows = drc_view(board, drc)['rows']
    copper_pads = {pad['primitiveId'] for part in board['components'] for pad in part['pads']
                   if pad['layer'] in (1, 2) or (pad['layer'] == 12 and pad.get('metallization') is True)}
    for row, violation in zip(rows, drc['violations']):
        point = row.pop('pointMil', None)
        refs = violation.get('objs') or []
        row['ruleName'] = violation.get('ruleName') or ''
        if registered and point and row.get('pad') and len(refs) == 1 and refs[0] in copper_pads:
            row['pointMm'] = [v * MIL for v in point]
    return rows


def write_review(path, board, drc, summary, layers, drills):
    files = {ext: [layer] for ext, layer in layers.items()}
    if drills:
        files['drl'] = drills
    boxes = [program.bounding_box(MM) for programs in files.values() for program in programs]
    bounds = sum_bounds(boxes)
    masks = artwork = ''
    if bounds:
        (x1, y1), (x2, y2) = bounds
        # Include half strokes at image boundaries and leave space for zoom/fit.
        margin = max((x2-x1)*0.06, (y2-y1)*0.06, 0.5)
        bounds = ((x1-margin, y1-margin), (x2+margin, y2+margin))
        masks, artwork = layer_artwork(files, bounds)
    gerber = summary['gerber']
    model = {
        'project': board['capture'].get('projectName') or 'PCB',
        'summary': summary, 'bounds': bounds,
        'outline': ([[x * MIL, y * MIL] for x, y in board['outline']['points']] if 'outline' in gerber else []),
        'counts': {ext: sum(len(f.objects) for f in programs) for ext, programs in files.items()},
        'rows': review_rows(board, drc, gerber['passed']),
    }
    html = Template((ASSETS / 'fab-review.html').read_text(encoding='utf-8')).substitute(
        styles=(ASSETS / 'fab-review.css').read_text(encoding='utf-8'),
        script=(ASSETS / 'js/fab-review.js').read_text(encoding='utf-8'),
        data=json.dumps(model, ensure_ascii=False, allow_nan=False).replace('<', '\\u003c'),
        masks=masks, artwork=artwork)
    with path.open('x', encoding='utf-8') as output:
        output.write(html)
