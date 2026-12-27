"""Synthetic replay cases. No connection to an EDA client."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import subprocess
import sys
from official_eda import pcb_serialization
from official_eda.session import OfficialError


def fixture():
    def link(parent,pin,net):
        return ['PAD_NET',json.dumps(['PAD_NET',parent,str(pin),'e'+str(pin)]),
                {'padNet':net,'propagationDelay':None}]
    return [['LINE','L1',{'net':'PRE','startX':10,'locked':False}],
            link('P1',1,'PRE'),link('P1',2,'GND'),link('P2',1,'GND'),
            ['POURED','F1',{'pourFill':[{'strokeWidth':0,'fill':True,'path':[[1.,2.,'L',4.,5.]]}]}]]

def encode(obj,edit=None):
    result=[]
    for i,(typ,key,data) in enumerate(obj,1):
        h={'type':typ,'id':key,'ticket':i}
        if edit is not None:edit(i,h)
        result.append(json.dumps(h)+'||'+json.dumps(data)+'|')
    return '\n'.join(result)

def swapped():
    v=fixture()
    v[1],v[2]=v[2],v[1]
    return v

class BoardPersistence(TestCase):
    def setUp(self):
        self.body=encode(fixture())

    def deny(self,after):
        with self.assertRaises(OfficialError):
            pcb_serialization.compare_pcb(self.body,after)

    def test_normalization_scope(self):
        for obj,links,rounded in [(fixture(),0,0),(swapped(),2,0),(swapped(),2,1)]:
            obj[-1][2]['pourFill'][0]['path'][0][0]+=2.5e-10*rounded
            result=pcb_serialization.compare_pcb(self.body,encode(obj))
            self.assertEqual(result['reorderedPinRecords'],links)
            self.assertEqual(result['roundedNumbers'],rounded)
            self.assertLessEqual(result['maxDeviation'],1e-9)

    def test_block_silent_mutations(self):
        n=swapped()
        n[1][2]['padNet']='PRE'
        self.deny(encode(n))
        for k,v in [('startX',10.0000000001),('net','POST'),('locked',True),('locked',0)]:
            with self.subTest(key=k,new=v):
                n=swapped()
                n[0][2][k]=v
                self.deny(encode(n))
        n=swapped()
        n[2],n[3]=n[3],n[2]
        self.deny(encode(n))
        n=fixture()
        n[1][1]=json.dumps(['PAD_NET','P2','2','e2'])
        self.deny(encode(n))
        self.deny(encode(fixture()[1:]))
        self.deny(encode(list(reversed(fixture()))))
        n=fixture();n[1]=n[2]
        self.deny(encode(n))

    def test_block_bad_tickets_and_metadata(self):
        for change in [lambda h:h.pop('ticket'),lambda h:h.update(ticket=True),lambda h:h.update(ticket=0),
                       lambda h:h.update(ticket=3),lambda h:h.update(unexpected=4)]:
            with self.subTest(edit=change):
                self.deny(encode(swapped(),lambda i,h:change(h) if i==2 else None))

    def test_pour_topology_mode_and_precision(self):
        for k,v in [('path',[[1.,2.,'ARC',4.,5.]]),('path',[[1.,2.,'L',4.,5.000000005]]),
                    ('path',[[1.,2.,'L',4.]]),('path',[[True,2.,'L',4.,5.]]),
                    ('strokeWidth',1e-11),('fill',False),('fill',1)]:
            with self.subTest(field=k,value=v):
                n=swapped()
                n[-1][2]['pourFill'][0][k]=v
                self.deny(encode(n))

    def test_unicode_label_separators_do_not_split_native_records(self):
        title = "电源\u0085A\u2028B\u2029C||D"
        header = json.dumps(dict(id='label',type='STRING',ticket=1))
        record = header+'||'+json.dumps(dict(text=title),ensure_ascii=False)+'|'
        for ending in ('', '\n', '\r\n'):
            body = record + ending
            self.assertEqual(pcb_serialization.compare_pcb(body, body)['roundedNumbers'], 0)

    def test_incomplete_final_record_cannot_pass_on_repeated_input(self):
        self.deny(self.body[:-1])
        with self.assertRaises(OfficialError):
            pcb_serialization.compare_pcb(self.body[:-1], self.body[:-1])

    def test_malformed_sources_are_refused(self):
        for data in ('', '  ', self.body.replace('10,', 'NaN,'), self.body.replace('"startX":', '"startX": 1, "startX":'),
                     self.body.replace('"startX": 10', '"startX": 1e9999')):
            with self.subTest(body=data[:80]), self.assertRaises(OfficialError):
                pcb_serialization.compare_pcb(data, data)

    def test_offline_command_needs_stable_second_export_for_normalized_records(self):
        with TemporaryDirectory() as directory:
            saved, again, repeat = [Path(directory)/key for key in ('saved', 'opened', 'repeat')]
            saved.write_text(self.body)
            again.write_text(encode(swapped()))
            repeat.write_text(self.body)
            def run(*args):
                return subprocess.run([sys.executable, '-B', '-m', 'official_eda.pcb_serialization',
                                       saved, again, *args], capture_output=True, text=True,
                                      cwd=Path(__file__).resolve().parents[1])
            self.assertNotEqual(run().returncode, 0)
            self.assertNotEqual(run('--repeat', again).returncode, 0)
            self.assertNotEqual(run('--repeat', repeat).returncode, 0)
            repeat.write_bytes(again.read_bytes())
            output = run('--repeat', repeat)
            self.assertEqual(output.returncode, 0, output.stderr)
            self.assertFalse(json.loads(output.stdout)['liveVerified'])
