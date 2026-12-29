from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL/'scripts'))
HAS_CAM = find_spec('gerbonara') is not None
if HAS_CAM:
    from assembly_review import evaluate as assembly_review
    from fab_geometry import board_drills, compare_features, feature, inspect_gerber, native_layers
    from fab_preflight import capture, check_desktop, evaluate, online_mode, placement_check, receipt
    from fab_review import review_rows
    from fab_silk import silk_review
    from official_cam import compare_silk_shift


def gerber(layer, ops):
    return (f'G04 Layer: {layer}*\n%FSLAX45Y45*%\n%MOMM*%\n%ADD10C,0.254*%\n'
            f'D10*\n{ops}\nM02*\n').encode()


def archive(files):
    result = BytesIO()
    with ZipFile(result, 'w') as z:
        for name, data in files.items():
            z.writestr(name, data)
    entries = [{'name': name, 'size': len(data), 'sha256': sha256(data).hexdigest()} for name, data in files.items()]
    return result.getvalue(), entries


@unittest.skipUnless(HAS_CAM, 'optional PCB fabrication dependency')
class FabTests(unittest.TestCase):
    def setUp(self):
        self.b = json.loads((SKILL/'examples/synthetic-board.json').read_bytes())
        b = self.b
        b.update(semanticSha256='a'*64, copperLayers=2, silk=[], rules={'source': 'synthetic'})
        b['availability'].update(rules='available', silk='available')
        b['capture']['tabId'] = 'fixture-tab'
        b['outline'] = {'format': 'polyline', 'points': [[0, 0], [200, 0], [200, 100], [0, 100]]}
        part = b['components'][0]
        part.update(x=50, y=50, rotation=-90, layer=2)
        pad = dict(part['pads'][0], x=50, y=50, layer=12, hole=['ROUND', 2, 2],
                   metallization=True, availability={'hole': 'available'})
        part['pads'] = [pad]
        b['components'] = [part]
        b['copper']['vias'] = []
        b['copper']['lines'] = [dict(primitiveId='line', startX=0, startY=0, endX=50, endY=0, lineWidth=10, layer=1)]
        shape = 'X0Y0D02*\nX127000Y0D01*\nX127000Y127000D03*'
        self.files = {f'{name}.{ext}': gerber(name, shape) for ext, name in
                      [('GTL','TopLayer'), ('GBL','BottomLayer'), ('GTS','TopSolderMaskLayer'), ('GBS','BottomSolderMaskLayer')]}
        # Only the front side has a track. The plated pad spans both sides.
        self.files['BottomLayer.GBL'] = gerber('BottomLayer', 'X127000Y127000D03*')
        self.files['Outline.GKO'] = gerber('BoardOutlineLayer',
            'X0Y0D02*\nX508000Y0D01*\nX508000Y254000D01*\nX0Y254000D01*\nX0Y0D01*')
        self.drill = b';TYPE=PLATED\nM48\nMETRIC,LZ,0000.00000\nT01C0.508\n%\nT01\nX1.27Y1.27\nM30\n'
        self.files['PTH.DRL'] = self.drill
        self.csv = 'Designator\tMid X\tMid Y\tRef X\tRef Y\tLayer\tRotation\nU1\t1.57mm\t1.27mm\t1.27mm\t1.27mm\tB\t270\n'.encode('utf-16')
        self.rows = [dict(designator='U1', midX=1.57, midY=1.27, layer='B', rotation=270)]
        self.desktop = {'windowId': b['capture']['windowId'], 'context': dict(b['capture']),
                        'hostKind': 'electron', 'version': 'fixture', 'workMode':'ONLINE'}
        self.drc = {'passed': True, 'total': 0, 'counts': {}, 'violations': [], 'nativeResult': {'passed': True}}

    def inspect(self, **changes):
        files = {**self.files, **changes}
        return inspect_gerber(*archive({k: v for k, v in files.items() if v is not None}), self.b)

    def test_inner_files_have_to_match_the_actual_native_layer_order(self):
        from test_layout_review import board_with
        order = [1, 16, 15, 2]
        multi = board_with((16, 15))
        for name in ("layerInventory", "copperLayers", "stackup"):
            self.b[name] = multi[name]
        config = b"G04 Layer Configs: 1,16,15,2,3,4,11,13,14,56*\n"
        for i, layer in enumerate(order[1:-1], 1):
            self.files[f"InnerLayer{i}.G{i}"] = gerber(f"InnerLayer{i}",
                f"X0Y0D02*\nX{127000*i}Y0D01*\nX127000Y127000D03*")
            self.b["copper"]["lines"].append(dict(self.b["copper"]["lines"][0],
                                                 layer=layer, endX=50*i, primitiveId=f"l{i}"))
        for key in ("TopLayer.GTL", "BottomLayer.GBL", "InnerLayer1.G1", "InnerLayer2.G2"):
            self.files[key] = config + self.files[key]
        ok = self.inspect()
        self.assertFalse(ok["issues"])
        self.assertEqual(ok["copper"]["layerMap"], {"gtl": 1, "g1": 16, "g2": 15, "gbl": 2})
        inner = self.files["InnerLayer1.G1"]
        for bad in (None, inner.replace(b"1,16,15", b"1,15,16"), inner.replace(config, b""),
                    inner.replace(b"X127000Y0D01", b"X127800Y0D01")):
            self.assertTrue(self.inspect(**{"InnerLayer1.G1": bad})["issues"])
        with self.assertRaises(ValueError):
            self.inspect(**{"InnerLayer1.G1": self.files["InnerLayer2.G2"]})
        self.assertTrue(self.inspect(**{"InnerLayer3.G3": inner.replace(b"InnerLayer1", b"InnerLayer3")})["issues"])
        self.b["copper"]["vias"] = [dict(primitiveId="blind", viaType=1, x=100, y=50,
                                           holeDiameter=20, diameter=32)]
        self.assertIn("跨度", str(self.inspect()["issues"]))

    def test_via_distinguishes_native_rounding_from_different_aperture(self):
        def disk(mm):
            return feature((1, 2), (1, 2), mm)
        expected = [("v", disk(23.6 * .0254))]
        self.assertEqual(compare_features(expected, [disk(.599)], True, "via", rounded_mm=True), 1)
        for wrong in (.5998, .5991, .6):
            with self.assertRaises(ValueError):
                compare_features(expected, [disk(wrong)], True, "via", rounded_mm=True)
        with self.assertRaises(ValueError):
            compare_features(expected, [disk(.599)], True, "no rounding")

    def test_missing_pour_even_when_pad_and_via_artwork_remains(self):
        self.b['copper']['pours'] = [dict(primitiveId='p', layer=1)]
        self.b['copper']['poured'] = [dict(pourPrimitiveId='p', layer=1, pourFills=[{}])]
        self.assertIn('铜区缺失', str(self.inspect()['issues']))

    def test_later_clear_exposure_cannot_pass_by_matching_an_earlier_flash(self):
        b = self.b
        b["copper"]["vias"] = [dict(primitiveId="via", x=100, y=50, holeDiameter=20, diameter=30, viaType=0)]
        self.files["PTH.DRL"] = self.drill.replace(b"M30", b"X2.54Y1.27\nM30")
        for key in ("TopLayer.GTL", "BottomLayer.GBL"):
            self.files[key] = self.files[key].replace(
                b"M02*", b"%ADD11C,0.762*%\nD11*\nX254000Y127000D03*\nM02*")
        self.assertFalse(self.inspect()["issues"])
        for key in ("TopLayer.GTL", "BottomLayer.GBL"):
            erased = self.files[key].replace(b"M02*", b"%LPC*%\nX254000Y127000D03*\n%LPD*%\nM02*")
            report = self.inspect(**{key: erased})
            self.assertTrue(report["issues"])
            self.assertNotIn("copper", report)
            hollow = self.files[key].replace(b"C,0.762*", b"C,0.762X0.72*")
            self.assertTrue(self.inspect(**{key: hollow})["issues"])

    def test_copper_polarity_side_and_excess_tracks(self):
        key = "BottomLayer.GBL"
        artwork = self.files[key]
        def with_attrs(fields):
            return self.inspect(**{key: artwork.replace(b"%MOMM*%", b"%MOMM*%\n"+fields)})
        self.assertFalse(with_attrs(b"%TF.FileFunction,Copper,L2,Bot*%\n%TF.FilePolarity,Positive*%")["issues"])
        for attr in (b"%TF.FilePolarity,Negative*%", b"%TF.FileFunction,Copper,L31,Inr*%",
                     b"%TF.FileFunction,Copper,L1,Bot*%", b"%TF.FileFunction,Legend,Bot*%",
                     b"G04 #@! TF.FilePolarity,Negative*", b"G04 #@! TF.FileFunction,Copper,L9,Inr*",
                     b"%TF.FilePolarity,Negative*%\n%TF.FilePolarity,Positive*%",
                     b"G04 #@! TF.FileFunction,Legend,Bot*\n%TF.FileFunction,Copper,L2,Bot*%"):
            with self.subTest(attr=attr):
                self.assertTrue(with_attrs(attr)["issues"])
        self.assertFalse(with_attrs(b"G04 #@! TF.FilePolarity,Positive*\nG04 #@! TF.FileFunction,Copper,L2,Bot*")["issues"])
        extra = artwork.replace(b"M02*", b"X0Y0D02*\nX127000Y0D01*\nM02*")
        self.assertTrue(self.inspect(**{key: extra})["issues"])

    def test_empty_present_mask_needs_evidence_and_no_pads_on_that_side(self):
        empty = gerber("BottomSolderMaskLayer", "")
        self.assertTrue(self.inspect(**{"BottomSolderMaskLayer.GBS": empty})["issues"])
        b = self.b
        b["components"][0]["pads"][0].update(layer=1, hole=None)
        b.update(standalonePads=[], otherPolylines=[])
        b["rules"] = {"source":"live", "configuration":{"config":{"Expansion":{
            "Solder Mask Expansion":{"rule":{"isSetDefault":True, "unit":"mm",
            "form":{"viaBottomlayerExpansion":-25.4}}}}}}}
        ids = {"BottomSolderMaskLayer.GBS": empty, "PTH.DRL": None}
        self.assertFalse(self.inspect(**ids)["issues"])
        ids["BottomSolderMaskLayer.GBS"] = None
        self.assertTrue(self.inspect(**ids)["issues"])

    def test_assembly_variant_bom_and_placement_with_dnp(self):
        self.b['components'].append(dict(self.b['components'][0], designator='R2'))
        board = json.dumps(self.b).encode()
        selection = {'schemaVersion': 1, 'variant': 'bench',
                     'boardSha256': sha256(board).hexdigest(), 'designators': {'U1': 'SMT', 'R2': 'DNP'},
                     'materials': {'U1': {'Manufacturer Part': 'Exact-MPN'}}}
        bom = b'Designator\tManufacturer Part\nU1\tExact-MPN\n'
        cpl = ('Designator\tMid X\tMid Y\tRef X\tRef Y\tLayer\tRotation\tSMD\n'
               'U1\t1.57mm\t1.27mm\t1.27mm\t1.27mm\tB\t270\tYes\n')
        result, _ = assembly_review(board, selection, bom, cpl.encode('utf-16'), 'Designator')
        self.assertEqual(result['dnpRefs'], ['R2'])
        self.assertEqual(result['placement']['midRefOffsetsMm'], {'U1': [0.3, 0]})
        with self.assertRaisesRegex(ValueError, 'BOM 变体位号'):
            assembly_review(board, selection, bom + b'R2\tExtra-MPN\n', cpl.encode('utf-16'), 'Designator')
        with self.assertRaisesRegex(ValueError, '旋转角'):
            assembly_review(board, selection, bom, cpl.replace('270', '90').encode('utf-16'), 'Designator')
        with self.assertRaisesRegex(ValueError, 'UTF-16LE'):
            assembly_review(board, selection, bom, cpl.encode(), 'Designator')
        with self.assertRaisesRegex(ValueError, '变体 BOM 型号'):
            assembly_review(board, selection, bom.replace(b'Exact-MPN', b'Other-MPN'), cpl.encode('utf-16'), 'Designator')
        full = cpl + 'R2\t1.57mm\t1.27mm\t1.27mm\t1.27mm\tB\t270\tYes\n'
        with self.assertRaisesRegex(ValueError, "官方变体证据"):
            assembly_review(board, selection, bom, full.encode('utf-16'), 'Designator', full_placement=True)

    def test_footprint_cutout_requires_bound_template_and_observed_pad_transform(self):
        part = self.b['components'][0]
        part.update(layer=1, footprintIdentity={'uuid': 'fixture-fp'}, footprintCutouts={
            'footprintUuid': 'fixture-fp', 'templatePads': [
                {'num': part['pads'][0]['padNumber'], 'x': 0, 'y': 0}],
            'shapes': [{'id': 'cutout-1', 'path': [['CIRCLE', 20, 10, 11.811]]}],
        })
        key, (a, b, width, plated) = board_drills(self.b)[-1]
        self.assertEqual(key, 'U1 挖槽 cutout-1')
        self.assertEqual(a, b)
        self.assertAlmostEqual(a[0], 1.524)
        self.assertAlmostEqual(a[1], 0.762)
        self.assertAlmostEqual(width, 0.6, places=5)
        self.assertFalse(plated)
        part['pads'][0]['x'] += 10
        with self.assertRaisesRegex(ValueError, '挖槽坐标'):
            board_drills(self.b)

    def silk_sample(self, graphic, text=None, layer=3):
        # A visible manual label and two crossing letter strokes. All coordinates
        # are native Gerber 4:5 mm except the PCB dump's mil text envelope.
        label = dict(ID='manual', Kind='string', Layer=layer, Text='X', visible=True,
                     visibilityAvailability='available', BBox=dict(MinX=25, MinY=25, MaxX=95, MaxY=95))
        self.b['silk'] = [label]
        if text is None:
            text = 'X100000Y100000D02*\nX200000Y200000D01*\nX100000Y200000D02*\nX200000Y100000D01*'
        ops = 'G04 Text Start*\n' + text + '\nG04 Text End*\nG04 PolygonModel Start*\n' + graphic
        name, ext = ('TopSilkscreenLayer', 'GTO') if layer == 3 else ('BottomSilkscreenLayer', 'GBO')
        self.files['Native.'+ext] = gerber(name, ops)

    def silk_result(self):
        layers = native_layers(*archive(self.files))[0]
        return silk_review(self.b, layers, True)

    def test_sectioned_silk_separates_self_crossings_sides_and_hidden_text(self):
        self.silk_sample('X310000Y310000D03*')
        self.files['Other.GBO'] = gerber('BottomSilkscreenLayer', 'G04 PolygonModel Start*\nX150000Y150000D03*')
        self.b['silk'].append(dict(self.b['silk'][0], ID='hidden', visible=False, BBox=None))
        result = self.silk_result()
        face = result['sides']['top']
        self.assertEqual((result['status'], face['textObjects'], face['graphicObjects']), ('screened',2,1))
        self.assertEqual([(r['label'],r['strokes']) for r in face['rows']], [('X',2)])
        self.assertEqual(result['sides']['bottom']['graphicObjects'], 1)

    def test_official_cam_shift_rejects_unrelated_geometry(self):
        graphic = 'G04 Circle Start*\nX310000Y310000D03*\nG04 Circle End*'
        self.silk_sample(graphic, 'X100000Y100000D02*\nX200000Y200000D01*')
        old = archive(self.files)[0]
        self.silk_sample(graphic, 'X125400Y100000D02*\nX225400Y200000D01*')
        self.assertEqual(compare_silk_shift(old, archive(self.files)[0], 0.254, 0, 'gto')['translatedObjects'], 1)
        with self.assertRaisesRegex(ValueError, 'translate'):
            compare_silk_shift(old, archive(self.files)[0], 0.508, 0, 'gto')
        self.files['TopLayer.GTL'] = gerber('TopLayer', 'X0Y0D03*')
        with self.assertRaisesRegex(ValueError, 'Unrelated CAM layer'):
            compare_silk_shift(old, archive(self.files)[0], 0.254, 0, 'gto')

    def test_silk_intersection_blocks_preflight_independently_of_drc(self):
        self.silk_sample('X150000Y150000D03*', layer=4)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root)
            page = root/'review.html'
            report = evaluate(run, self.b, review_out=page)
            self.assertTrue(report['gerber']['passed'] and report['drc']['passed'])
            self.assertEqual(report['status'], 'blocked')
            row, = report['silkGraphics']['sides']['bottom']['rows']
            self.assertEqual((row['side'], row['strokes'], row['status']), ('bottom',2,'overlap'))
            self.assertIn('mask-gbo', page.read_text())
            self.assertIn('url(#gbo-PolygonModel)', page.read_text())

    def test_moving_the_printed_label_clears_the_same_cam_overlap(self):
        shape = 'X150000Y100000D03*'
        self.silk_sample(shape, 'X100000Y100000D02*\nX200000Y100000D01*', layer=4)
        original = archive(self.files)[0]
        self.assertEqual(self.silk_result()['status'], 'overlap')
        self.silk_sample(shape, 'X100000Y150800D02*\nX200000Y150800D01*', layer=4)
        repaired = archive(self.files)[0]
        changed = compare_silk_shift(original, repaired, 0, 0.508, 'gbo')
        self.assertEqual(changed['translatedObjects'], 1)
        self.assertEqual(self.silk_result()['status'], 'screened')

    def test_stroke_widths_tangency_and_overlapping_empty_bounds(self):
        text = 'X100000Y100000D02*\nX200000Y100000D01*'
        for y, status in [('125300','overlap'), ('125400','review'), ('125500','screened')]:
            self.silk_sample(f'X130000Y{y}D02*\nX180000Y{y}D01*', text)
            self.assertEqual(self.silk_result()['status'], status)
        self.silk_sample('X100000Y150000D02*\nX200000Y250000D01*', 'X100000Y100000D02*\nX200000Y200000D01*')
        self.assertEqual(self.silk_result()['status'], 'screened')

    def test_region_envelope_is_a_review_candidate(self):
        self.silk_sample('G36*\nX140000Y140000D02*\nX160000Y140000D01*\nX150000Y160000D01*\nX140000Y140000D01*\nG37*')
        self.assertEqual(self.silk_result()['status'], 'review')

    def test_unassigned_text_clear_polarity_and_unknown_sections_require_review(self):
        self.silk_sample('X150000Y150000D03*')
        original = self.files['Native.GTO']
        for value in (original.replace(b'G04 Text End*',b''),
                      original.replace(b'G04 PolygonModel Start*',b'G04 Unknown Start*'),
                      original.replace(b'%MOMM*%',b'%MOMM*%\n%TF.FilePolarity,Negative*%'),
                      original.replace(b'ADD10C,0.254',b'ADD10R,0.254X0.3'),
                      original.replace(b'M02*', b'%LPC*%\nX150000Y150000D03*\nM02*'),
                      original.replace(b'G04 Text Start*', b'X150000Y150000D03*\nG04 Text Start*')):
            self.files['Native.GTO'] = value
            result = self.silk_result()
            self.assertEqual(result['status'],'incomplete')
            self.assertIsNone(result['sides']['top']['textObjects'])
        self.files['Native.GTO'] = original
        self.b['silk'].append(dict(self.b['silk'][0], ID='second'))
        result = self.silk_result()
        self.assertEqual(result['status'],'incomplete')
        self.assertEqual(result['sides']['top']['unmatchedTextObjects'],2)
        del self.b['silk']
        self.assertEqual(self.silk_result()['status'], 'incomplete')

    def test_layout_links_only_its_own_manufacturing_capture(self):
        from preview import make_preview
        self.b['outline'].update(source='polygon', bbox={'minX':0, 'minY':0, 'maxX':200, 'maxY':100})
        self.silk_sample('X150000Y150000D03*')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root)
            source = root/'input.json'
            layout = make_preview(source, None, root/'bundle', fab_run=run)
            model = json.loads(re.search(r'<script[^>]+id="pcb-inspection"[^>]*>(.*?)</script>',
                                         layout.read_text(), re.S)[1])
            self.assertEqual(model['silkGraphicsStatus'], 'overlap')
            self.assertTrue((layout.parent/'manufacturing.html').is_file())
            self.b['silk'][0]['Text'] = 'revised'
            source.write_text(json.dumps(self.b))
            with self.assertRaisesRegex(ValueError, '内容不同'):
                make_preview(source, None, root/'stale', fab_run=run)
            self.assertFalse((root/'stale').exists())

    def test_geometry_and_offset_placement(self):
        report = self.inspect()
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['outline'], {'edges': 4, 'widthMm': 5.08, 'heightMm': 2.54})
        self.assertEqual(report['drills']['toolsMm'], [0.508])
        self.assertEqual(report['copper']['matchedStraightTracks'], 1)
        result = placement_check(self.csv, self.rows, self.b)
        self.assertEqual((result['bottom'], result['offsetCentres']), (1, ['U1']))

    def test_layer_coverage_and_labels(self):
        for name in ('TopLayer.GTL', 'BottomSolderMaskLayer.GBS', 'Outline.GKO', 'PTH.DRL'):
            with self.subTest(name=name):
                self.assertTrue(self.inspect(**{name: None})['issues'])
        with self.assertRaisesRegex(ValueError, '层标识'):
            self.inspect(**{'TopLayer.GTL': self.files['BottomLayer.GBL']})
        self.b['copperLayers'] = 4
        self.assertTrue(self.inspect()['issues'])

    def test_outline_open_shifted_and_trace_substitution(self):
        outline = self.files['Outline.GKO']
        for replacement in [outline.replace(b'X0Y0D01', b'X1Y0D01'), outline.replace(b'X508000', b'X408000')]:
            self.assertTrue(self.inspect(**{'Outline.GKO': replacement})['issues'])
        new = gerber('TopLayer', 'X127000Y0D03*')
        self.assertTrue(self.inspect(**{'TopLayer.GTL': new})['issues'])
        missing_pad = self.files['BottomLayer.GBL'].replace(b'X127000Y127000D03*', b'X100Y100D03*')
        self.assertTrue(self.inspect(**{'BottomLayer.GBL': missing_pad})['issues'])

    def test_drill_points_tools_and_plating_and_extra(self):
        for new in [self.drill.replace(b'0.508', b'0.4'), self.drill.replace(b'X1.27', b'X1.37'),
                    self.drill.replace(b'M30', b'X1.0Y2.0\nM30')]:
            self.assertTrue(self.inspect(**{'PTH.DRL': new})['issues'])
        with self.assertRaisesRegex(ValueError, '金属化'):
            self.inspect(**{'PTH.DRL': self.drill.replace(b'TYPE=PLATED', b'TYPE=NON_PLATED')})
        self.b['components'][0]['pads'][0]['availability'] = {}
        self.assertTrue(self.inspect()['issues'])

    def test_slot_orientation_and_via_units(self):
        pad = self.b['components'][0]['pads'][0]
        pad.update(hole=['SLOT', 2, 4], rotation=-90)
        self.b['copper']['vias'] = [dict(primitiveId='via', x=100, y=50, holeDiameter=20)]
        ok = self.drill.replace(b'X1.27Y1.27', b'X1.016Y1.27G85X1.524Y1.27\nX2.54Y1.27')
        report = self.inspect(**{'PTH.DRL': ok})
        self.assertFalse(report['issues'])
        self.assertEqual((report['drills']['slots'], report['drills']['round']), (1, 1))
        pad['rotation'] = 0
        self.assertTrue(self.inspect(**{'PTH.DRL': ok})['issues'])

    def test_no_drill_board_and_nonplated_hole(self):
        pad = self.b['components'][0]['pads'][0]
        pad['metallization'] = False
        npth = self.drill.replace(b';TYPE=PLATED', b';TYPE=NON_PLATED')
        self.assertEqual(self.inspect(**{'PTH.DRL': None, 'NPTH.DRL': npth})['drills']['plated'], 0)
        pad.pop('hole')
        pad['layer'] = 1
        self.assertFalse(self.inspect(**{'PTH.DRL': None})['issues'])

    def test_pnp_errors_stay_separate_from_fab(self):
        for before, after in [('B\t270', 'T\t270'), ('B\t270', 'B\t90'), ('1.27mm\tB', '1.3mm\tB'),
                              ('U1\t', 'J9\t'), ('1.57mm', '1.27mm')]:
            changed = self.csv.decode('utf-16').replace(before, after).encode()
            with self.assertRaises(ValueError):
                placement_check(changed, self.rows, self.b)

    def test_native_receipt_checks_file_and_revision_independently(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/'gerber.zip').write_bytes(b'some bytes')
            raw = (p/'gerber.zip').read_bytes()
            result = self.make_receipt(raw, 'zip', [])
            for changes in [{'semanticSha256':'f'*64}, {'size':0}, {'fileSha256':'bad'},
                            {'exportContext':{**self.b['capture'], 'tabId':'other'}}]:
                (p/'gerber.json').write_text(json.dumps({'ok':True, 'result':{**result, **changes}}))
                with self.assertRaises(ValueError):
                    receipt(p, 'gerber', 0, self.b)
            data, entries = archive(self.files)
            entries[0]['sha256'] = 'bad'
            with self.assertRaisesRegex(ValueError, '摘要'):
                native_layers(data, entries)
            config = p/'client.json'
            config.write_text(json.dumps({'type':'OFFLINE'}))
            with self.assertRaisesRegex(ValueError, '全在线'):
                online_mode(config)
            with self.assertRaises(ValueError):
                check_desktop({**self.desktop, 'hostKind':'browser'}, self.b)

    def make_receipt(self, data, kind, rows):
        dig = sha256(data).hexdigest()
        return {'fileType':kind, 'fileSha256':dig, 'artifactSha256':dig, 'size':len(data),
                'artifactSize':len(data), 'unit':'mm', 'semanticSha256':self.b['semanticSha256'],
                'exportContext':self.b['capture'], 'content':rows}

    def old_capture_fixture(self, board_path, run, placement, *, fail_gerber=False):
        from capture_drc import FILES as DRC_FILES
        from fab_preflight import OUTPUTS, evidence_names

        run.mkdir()
        board_bytes = board_path.read_bytes()
        (run/'board.json').write_bytes(board_bytes)
        (run/'after.json').write_bytes(board_bytes)
        (run/'after.stderr').touch()
        (run/'desktop.json').write_text(json.dumps(self.desktop))
        drc = run/'drc'
        drc.mkdir()
        values = [self.b, self.drc, self.b]
        for path, value in zip(DRC_FILES, values):
            (drc/path).write_text(json.dumps(value))
            (drc/(path+'.stderr')).touch()
        (drc/'manifest.json').write_text(json.dumps({
            'format':'easyeda-drc-capture-v1', 'exitCode':int(not self.drc['passed']),
            'sha256':{path:sha256((drc/path).read_bytes()).hexdigest() for path in DRC_FILES}}))
        codes = {'gerber': int(fail_gerber)}
        if placement:
            codes['placement'] = 0
        for kind, code in codes.items():
            (run/(kind+'.stderr')).touch()
            if code:
                (run/(kind+'.json')).write_text('{}')
                continue
            data, rows = archive(self.files) if kind=='gerber' else (self.csv,self.rows)
            path = run/OUTPUTS[kind]
            path.write_bytes(data)
            (run/(kind+'.json')).write_text(json.dumps({
                'ok':True, 'result':self.make_receipt(data,path.suffix[1:],rows)}))
        (run/'manifest.json').write_text(json.dumps({'format':'easyeda-fab-capture-v1',
            'exitCodes':codes, 'sha256':{path:sha256((run/path).read_bytes()).hexdigest() for path in evidence_names(codes)}}))

    def test_capture_replay_drc_failure_and_changed_board(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root/'config.json'
            config.write_text(json.dumps({'type':'ONLINE'}))
            board_path = root/'board.json'
            board_path.write_text(json.dumps(self.b))
            for name, placement in [('bare',False), ('assembly',True)]:
                if placement:
                    self.drc.update(passed=False, nativeResult={'passed':False}, counts={'connection':1},
                                    violations=[{'rule':'connection'}], total=1)
                run = root/name
                self.old_capture_fixture(board_path, run, placement)
                result = evaluate(run, self.b, images=run)
                self.assertEqual(result['status'], 'blocked' if placement else 'checks-passed')
                self.assertEqual('placement' in result, placement)
                self.assertTrue(result['gerber']['passed'])
                self.assertTrue((run/'bottom.svg').is_file())
                with self.assertRaises(FileExistsError):
                    self.old_capture_fixture(board_path, run, placement)
            other = deepcopy(self.b)
            other['components'][0]['x'] += 1
            with self.assertRaisesRegex(ValueError, '内容不同'):
                evaluate(run, other)
            (run/'gerber.zip').write_bytes(b'truncated')
            with self.assertRaisesRegex(ValueError, '摘要'):
                evaluate(run)

    def test_failure_of_one_export_keeps_the_other_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root/'config.json'
            config.write_text(json.dumps({'type':'ONLINE'}))
            board_path = root/'board.json'
            board_path.write_text(json.dumps(self.b))
            run = root/'capture'
            self.old_capture_fixture(board_path, run, True, fail_gerber=True)
            result = evaluate(run, review_out=root/'failed.html')
            self.assertFalse((root/'failed.html').exists())
            self.assertTrue(result['drc']['passed'])
            self.assertTrue(result['placement']['passed'])
            self.assertFalse(result['gerber']['passed'])
            self.assertEqual(result['status'], 'blocked')

    def make_run(self, root, placement=False):
        config = root/'client.json'
        config.write_text('{"type":"ONLINE"}')
        board = root/'input.json'
        board.write_text(json.dumps(self.b))
        run = root/'capture'
        self.old_capture_fixture(board, run, placement)
        return run

    def test_replay_review_binds_drc_and_layer_artwork(self):
        pad = self.b['components'][0]['pads'][0]
        finding = dict(rule='Connection Error', net=pad['net'], objs=[pad['primitiveId']],
                       x=pad['x'], y=pad['y'], message='native </script> message')
        self.drc.update(passed=False, nativeResult={'passed':False}, counts={'Connection Error':1,'Netlist Error':1},
                        total=2, violations=[finding, dict(rule='Netlist Error', ruleName='Import Changes')])
        self.files['Silk.GTO'] = gerber('TopSilkscreenLayer', 'X127000Y127000D03*\n%LPC*%\nX127000Y127000D03*')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root, placement=True)
            page = root/'offline.html'
            report = evaluate(run, self.b, review_out=page)
            self.assertEqual(report, evaluate(run))
            html = page.read_text()
            self.assertNotIn(finding['message'], html)
            model = json.loads(re.search(r'<script id="review-data"[^>]*>(.*?)</script>', html, re.S)[1])
            one, two = model['rows']
            self.assertEqual((one['pointMm'], one['layer'], one['message']), ([1.27, 1.27], 12, finding['message']))
            self.assertNotIn('pointMm', two)
            self.assertEqual(two['ruleName'], 'Import Changes')
            self.assertEqual(model['summary'], report)
            self.assertEqual(model['counts']['drl'], 1)
            mask = re.search(r'<mask id="mask-gto"[^>]*>(.*?)</mask>', html, re.S)[1]
            self.assertLess(mask.index('fill="white"'), mask.index('fill="black"'))
            self.assertIn('mask="url(#mask-gto)"', html)
            with self.assertRaisesRegex(ValueError, '输出已存在'):
                evaluate(run, review_out=page)
            self.assertEqual(page.read_text(), html)

    def test_missing_layer_remains_visible_as_blocked_without_locations(self):
        del self.files['BottomSolderMaskLayer.GBS']
        pad = self.b['components'][0]['pads'][0]
        self.drc.update(passed=False, nativeResult={'passed':False}, counts={'open':1}, total=1,
                        violations=[dict(rule='open', objs=[pad['primitiveId']], x=pad['x'], y=pad['y'])])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root)
            page = root/'missing-layer.html'
            report = evaluate(run, review_out=page)
            self.assertEqual(report['status'], 'blocked')
            model = json.loads(re.search(r'<script id="review-data"[^>]*>(.*?)</script>', page.read_text(), re.S)[1])
            self.assertNotIn('gbs', model['counts'])
            self.assertIn('gtl', model['counts'])
            self.assertNotIn('pointMm', model['rows'][0])
            self.assertNotIn('placement', report)
            revised = dict(self.b, semanticSha256='b'*64)
            with self.assertRaisesRegex(ValueError, '内容不同'):
                evaluate(run, revised, review_out=root/'revised.html')
            self.assertFalse((root/'revised.html').exists())
            (run/'gerber.zip').write_bytes(b'truncated')
            with self.assertRaisesRegex(ValueError, '摘要'):
                evaluate(run, review_out=root/'truncated.html')
            self.assertFalse((root/'truncated.html').exists())

    def test_only_unambiguous_copper_pad_can_be_located_on_cam(self):
        pad = self.b['components'][0]['pads'][0]
        issue = dict(rule='open', objs=[pad['primitiveId']], x=pad['x'], y=pad['y'])
        drc = dict(passed=False, violations=[issue])
        def located():
            return 'pointMm' in review_rows(self.b, drc, True)[0]
        self.assertTrue(located())
        pad['metallization'] = False
        self.assertFalse(located())
        pad['layer'] = 2
        issue['layer'] = 'Top Layer'
        self.assertFalse(located())
        issue['layer'] = 'Bottom Layer'
        self.assertTrue(located())
        self.b['components'][0]['pads'].append(dict(pad))
        self.assertFalse(located())
