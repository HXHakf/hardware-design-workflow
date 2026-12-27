import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import preview
import schematic_parity as parity
import writeback

BOARD = ROOT / 'examples/synthetic-board.json'
NETLIST = ROOT / 'examples/synthetic.enet'


class ParityTests(unittest.TestCase):
    def setUp(self):
        self.board = json.loads(BOARD.read_bytes())
        self.raw = NETLIST.read_bytes()
        self.net = json.loads(self.raw)
        self.u1 = self.board['components'][0]

    def test_bidirectional_and_blank_pin_is_not_nc(self):
        report = parity.compare(self.board, self.raw)
        self.assertEqual(report['status'], 'match')
        self.assertEqual(report['pairs'], 14)
        self.assertEqual(report['blankNetworks'], ['H1.1'])
        self.board['components'].pop()
        self.assertIn('H1', str(parity.compare(self.board, self.raw)['issues']))
        self.net['components'].pop('fixture-sch-U2')
        self.assertIn('U2', str(parity.compare(self.board, json.dumps(self.net).encode())['issues']))

    def test_equal_net_counts_different_pins(self):
        self.u1['pads'][2]['net'], self.u1['pads'][3]['net'] = 'SCL', 'SDA'
        report = parity.compare(self.board, self.raw)
        self.assertEqual(report['status'], 'mismatch')
        self.assertEqual([i['at'] for i in report['issues']], ['U1.3', 'U1.4'])
        self.assertEqual(report['issues'][0]['pcb'], 'SCL')

    def test_bom_exclusion_does_not_remove_a_physical_part(self):
        self.board['components'].pop()
        props = self.net['components']['fixture-sch-H1']['props']
        props['Add into BOM'] = 'no'
        self.assertEqual(parity.compare(self.board, json.dumps(self.net).encode())['status'], 'mismatch')
        props['Convert to PCB'] = 'no'
        report = parity.compare(self.board, json.dumps(self.net).encode())
        self.assertEqual(report['status'], 'match')
        self.assertEqual(report['schematicOnly'], ['H1'])

    def test_multiple_pads_same_number(self):
        other = dict(self.u1['pads'][0], primitiveId='other')
        self.u1['pads'].append(other)
        self.assertEqual(parity.compare(self.board, self.raw)['pairs'], 14)
        other['net'] = 'GND'
        with self.assertRaisesRegex(ValueError, 'U1.1'):
            parity.compare(self.board, self.raw)

    def test_native_footprint_identity_and_reviewed_alias(self):
        uid = self.u1['uniqueId']
        props = self.net['components'][uid]['props']
        props.update(Footprint='a'*32, FootprintName='FP-SENSOR')
        self.u1.update(footprint='FP-SENSOR', footprintIdentity={'uuid':'a'*32, 'name':'FP-SENSOR'})
        raw = json.dumps(self.net).encode()
        result = parity.compare(self.board, raw)
        self.assertEqual(result['footprints']['matched'], ['U1'])
        self.u1['footprintIdentity']['uuid'] = 'b'*32
        self.assertEqual(parity.compare(self.board, raw)['status'], 'mismatch')
        self.u1['footprintIdentity']['uuid'] = 'a'*32
        expected = {'U1': {'package':'LGA', 'footprint_uuid':'a'*32}}
        self.assertEqual(parity.compare(self.board, raw, packages=expected)['status'], 'match')
        props['Footprint'] = 'b'*32
        self.assertEqual(parity.compare(self.board, json.dumps(self.net).encode(), packages=expected)['status'], 'mismatch')

    def test_reviewed_legacy_alias_survives_preview_and_writeback(self):
        props = self.net['components'][self.u1['uniqueId']]['props']
        props['Footprint'] = '0805'
        self.u1.update(footprint='CAP-LAND-0805', footprintIdentity=dict(uuid='a'*32, name='CAP-LAND-0805'))
        mapping = {'U1': dict(package='0805', footprint_name='CAP-LAND-0805', footprint_uuid='a'*32)}
        enet = json.dumps(self.net).encode()
        self.assertEqual(parity.compare(self.board, enet)['status'], 'mismatch')
        self.assertEqual(parity.compare(self.board, enet, packages=mapping)['status'], 'match')
        with tempfile.TemporaryDirectory() as d:
            temp = Path(d)
            (temp/'board').write_text(json.dumps(self.board), encoding='utf-8')
            (temp/'net').write_bytes(enet)
            preview.make_preview(temp/'board', None, temp/'preview', netlist=temp/'net', packages=mapping)
            model = json.loads((temp/'preview/project.json').read_bytes())
        candidate = dict(format='easyeda-placement-v1', source=model['source'],
                         constraintsFingerprint=model['easyeda']['constraintsFingerprint'],
                         placements=[dict(ref=p['ref'], **p['placed']) for p in model['parts']])
        self.assertEqual(writeback.plan(self.board, model, candidate, netlist=enet)['count'], 0)
        with self.assertRaises(ValueError):
            writeback.plan(self.board, model, candidate, netlist=enet+b' ')
        model['easyeda']['reviewedFootprints']['U1'].pop('footprint_name')
        with self.assertRaises(ValueError):
            writeback.plan(self.board, model, candidate, netlist=enet)

    def test_supplier_contradiction_is_not_hidden_by_an_approved_library_name(self):
        props = self.net['components'][self.u1['uniqueId']]['props']
        props.update(Footprint='a'*32, FootprintName='CAP-LAND-0805')
        props['Supplier Footprint'] = '0402'
        self.u1.update(footprint='CAP-LAND-0805', footprintIdentity=dict(uuid='a'*32, name='CAP-LAND-0805'))
        approved = {'U1': dict(package='0805', footprint_uuid='a'*32, footprint_name='CAP-LAND-0805')}
        result = parity.compare(self.board, json.dumps(self.net).encode(), packages=approved)
        self.assertEqual(result['status'], 'mismatch')
        self.assertIn('supplier', result['issues'][0]['at'].lower())

    def test_equal_pin_count_cannot_mask_a_package_change(self):
        props = self.net['components'][self.u1['uniqueId']]['props']
        props['Footprint'] = '0805'
        self.u1['footprint'] = '0402'
        result = parity.compare(self.board, json.dumps(self.net).encode())
        self.assertEqual(result['status'], 'mismatch')
        self.assertEqual(result['pairs'], 14)
        self.assertIn('U1', result['issues'][0]['at'])

    def test_unknown_is_never_a_blank_net(self):
        for val in (None, 0, ' ', 'unknown'):
            self.board['components'][-1]['pads'][0]['net'] = val
            with self.subTest(val=val), self.assertRaises(ValueError):
                parity.compare(self.board, self.raw)

    def test_stale_project_component_and_pad_numbers(self):
        self.u1['uniqueId'] = 'different'
        self.board['capture']['projectUuid'] = 'elsewhere'
        self.u1['pads'][0]['padNumber'] = '01'
        issues = parity.compare(self.board, self.raw)['issues']
        self.assertEqual(len(issues), 4)
        self.assertIn('U1.01', str(issues))

    def test_malformed_duplicate_key_and_duplicate_reference(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            parity.compare(self.board, self.raw.replace(b'"net":"SDA"', b'"net":"GND","net":"SDA"'))
        self.board['components'].append(copy.deepcopy(self.u1))
        with self.assertRaises(ValueError):
            parity.compare(self.board, self.raw)

    def test_preview_binds_netlist_and_requires_recheck_before_plan(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dest = root/'preview'
            preview.make_preview(BOARD, None, dest, netlist=NETLIST)
            report = json.loads((dest/'parity.json').read_bytes())
            project = json.loads((dest/'project.json').read_bytes())
            meta = project['easyeda']
            self.assertEqual(report['netlistSha256'], meta['netlistSha256'])
            candidate = dict(format='easyeda-placement-v1', source=project['source'],
                             constraintsFingerprint=meta['constraintsFingerprint'],
                             placements=[dict(ref=p['ref'], **p['placed']) for p in project['parts']])
            args = (self.board, project, candidate)
            self.assertEqual(writeback.plan(*args, netlist=self.raw)['count'], 0)
            for raw in (None, self.raw+b'\n', self.raw.replace(b'SDA', b'SCL')):
                with self.subTest(data=bool(raw)), self.assertRaises(ValueError):
                    writeback.plan(*args, netlist=raw)
            candidate['constraintsFingerprint'] = writeback.fingerprint({})
            with self.assertRaises(ValueError):
                writeback.plan(*args, netlist=self.raw)

    def test_cli_differences_and_no_usable_mismatched_preview(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)/'bad'
            self.u1['pads'][2]['net'] = 'SCL'
            board = Path(td)/'changed.json'
            board.write_text(json.dumps(self.board))
            cmd = [sys.executable, str(ROOT/'scripts/schematic_parity.py'), '--board', str(board),
                   '--netlist', str(NETLIST)]
            p = subprocess.run(cmd, text=True, capture_output=True)
            self.assertEqual(p.returncode, 2, p.stderr)
            self.assertEqual(json.loads(p.stdout)['issues'][0]['at'], 'U1.3')
            with self.assertRaisesRegex(ValueError, 'U1.3'):
                preview.make_preview(board, None, dest, netlist=NETLIST)
            self.assertFalse(dest.exists())
