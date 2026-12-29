"""Pure offline layout-decision and multilayer regressions. Never open an editor."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from synthetic_route import routed_board
from design_gate import req_route_report, template
from engineering_inputs import build_inputs
from epro_import import import_epro
from inspection import track_view
from layout_review import compare, preview_record, question_for, verify_approval, record
import online_copper
from route_lint import analyze, make_constraints
from stackup import copper_stack, signal_layers, stack_info
from writeback import copper_nets


def board_with(inners=(15, 16)):
    b = routed_board()
    b["copperLayers"] = 2 + len(inners)
    b["layerInventory"].extend({"id": k, "type": "SIGNAL", "layerStatus": 2} for k in sorted(inners))
    b["stackup"] = dict(unit="mil", totalThickness=62.99, layers=[
        dict(kind="copper", layerId=k, zIndex=i) for i, k in enumerate([1, *inners, 2])])
    return b


class LayoutReview(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.folder = Path(t.name)
        self.b = board_with()
        self.preview = self.folder / "layout.html"
        self.preview.write_bytes(b"fixture view")
        r = preview_record(self.b, self.preview.read_bytes())
        self.basis = r["basis"]
        (self.folder / "layout-review.json").write_text(json.dumps(r), encoding="utf-8")

    def decision(self, quote="同意按这版布线"):
        return record(self.folder, self.basis, "fixture:layout", quote)

    def test_absent_or_preview_only_decisions_stop_before_open(self):
        for q in ("布局可以，布线再看", "同意布局", "可以开始布线吗？", "等我同意后再布线", "先别布线",
                  "同意按这版布线，但暂缓", "布局已定，布线还没同意", "只看布局", "同意布局先别自动布线",
                  "按这版布线，但只能做方案", "确认布局，禁止布线", "同意这版布局等审核完再布线", "可以"):
            with self.subTest(q=q), self.assertRaises(ValueError):
                self.decision(q)
        with self.assertRaises(ValueError):
            record(self.folder, "stale", "fixture:a", "同意按这版布线")
        offline = self.decision("可以开始布线，仅用于离线测试")
        for action in ("track", "track-delete", "via", "apply", "rebuild-pours", "pour"):
            for path in (None, offline):
                with patch.object(online_copper, "board_editor") as editor, self.assertRaises(ValueError):
                    online_copper.execute(self.b, SimpleNamespace(action=action, layout_approval=path))
                editor.assert_not_called()

    def test_layout_approval_tracks_only_what_was_approved(self):
        path = self.decision()
        with self.assertRaises(ValueError):
            verify_approval(self.b, path, auto=True)
        b = deepcopy(self.b)
        b["capture"].update(sessionId="reopened", sourceBodySha256="b"*64)
        b["components"].reverse()
        b["silk"].append({"Text": "revision B"})
        b["copper"]["lines"][0]["lineWidth"] = 7
        verify_approval(b, path)
        delta = compare(self.b, b)
        self.assertFalse(delta["layoutChanged"])
        self.assertTrue(delta["silkChanged"])
        self.assertEqual(delta["otherChangedNets"], ["SDA"])
        for op in [
            lambda q: q["components"][0].update(x=100, rotation=90),
            lambda q: q["components"][0]["pads"][0].update(net="OTHER"),
            lambda q: q["components"][0].update(footprint="new"),
            lambda q: q["components"][0].update(layer=2),
            lambda q: q.update(outline={"points": [[0, 0]]}),
            lambda q: q.update(boardCutouts=[{"layer": 12}]),
            lambda q: q["copper"].update(regions=[{"layer": 12}]),
            lambda q: q["stackup"].update(totalThickness=35),
            lambda q: q["capture"].update(branchUuid="other"),
            lambda q: q["capture"].update(documentUuid="other"),
            lambda q: q["capture"].update(projectUuid="other"),
            lambda q: q.update(partial=["incomplete"]),
        ]:
            changed = deepcopy(b)
            op(changed)
            with self.subTest(change=op.__code__.co_firstlineno), self.assertRaises(ValueError):
                verify_approval(changed, path)
        self.preview.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            verify_approval(self.b, path)

    def test_explicit_auto_does_not_cover_other_boards(self):
        path = self.decision("同意按这版自动布线")
        verify_approval(self.b, path, auto=True)
        with self.assertRaises(ValueError):
            verify_approval(board_with((15, 16, 17, 18)), path, auto=True)

    def test_short_reply_only_matches_one_precise_layout_question(self):
        a = preview_record(self.b, self.preview.read_bytes())["evidence"]
        for question in ("这版满意吗？", question_for(dict(layoutId="0"*64)), "可以开始布线或者投板吗？"):
            with self.assertRaises(ValueError):
                record(self.folder, self.basis, "fixture:turn", "可以", question)
        path = record(self.folder, self.basis, "fixture:turn", "可以。", question_for(a))
        self.assertEqual(json.loads(path.read_bytes())["decision"]["quote"], "可以。")
        verify_approval(self.b, path)
        with self.assertRaises(ValueError):
            verify_approval(self.b, path, auto=True)
        with self.assertRaises(ValueError):
            verify_approval(board_with((16, 15)), path)

    def test_manual_approval_does_not_inherit_a_mention_of_automatic_routing(self):
        path = self.decision("这版可以布线了，自动布线另外讨论")
        verify_approval(self.b, path)
        with self.assertRaises(ValueError):
            verify_approval(self.b, path, auto=True)

    def test_no_native_routing_from_preview_only_or_deferred_decisions(self):
        # Use a normal-form synthetic message ID so an offline source prefix cannot mask a scope bug.
        for suffix in ("但仅限预览", "只限预览", "仅限离线", "只限离线预览", "仅做仿真",
                       "限离线预览", "仅限预览，不要投板", "等外壳装好再开始", "只走电源网",
                       "先出建议给我，不实际操作", "需要我审完外壳再开始"):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                for name in ("layout.html", "layout-review.json"):
                    (folder/name).write_bytes((self.folder/name).read_bytes())
                with self.assertRaises(ValueError):
                    path = record(folder, self.basis, "msg_synthetic", "同意按这版自动布线，" + suffix)
                    verify_approval(self.b, path, native=True, auto=True)
        path = record(self.folder, self.basis, "msg_synthetic", "同意按这版布线，只到内部预检，不要投板")
        verify_approval(self.b, path, native=True)

    def test_graphical_silk_is_not_the_mechanical_outline(self):
        path = self.decision()
        for layer in (3, 4, 12, 15):
            with self.subTest(layer=layer):
                b = deepcopy(self.b)
                b.setdefault("otherPolylines", []).append(
                    dict(primitiveId="mark", layer=layer, net="", source=[2,3,"L",9,3]))
                delta = compare(self.b, b)
                self.assertEqual(delta["layoutChanged"], layer not in (3, 4))
                self.assertEqual(delta["silkChanged"], layer in (3, 4))
                if layer in (3,4):
                    verify_approval(b, path)
                else:
                    with self.assertRaises(ValueError):
                        verify_approval(b, path)

    def test_speaker_and_method_are_part_of_the_permission(self):
        for q in ("我开始自动布线", "本人现在开始自动布线", "我可以自动布线", "我继续布线", "我按本版布线",
                  "我可以开始布线", "本人按这个布局布线", "我自己来布线", "我来自动布线", "我现在继续布线",
                  "同意按这版自动手动布线", "按这版自动逐段布线", "自动布线另外讨论，可以自动布线",
                  "请自动布线，自动布线另外讨论"):
            with self.subTest(q=q):
                with self.assertRaises(ValueError):
                    self.decision(q)
                self.assertFalse((self.folder / "layout-approval.json").exists())
        for q in ("请你按这版自动布线", "我同意你按这版自动布线", "我让你自动布线", "请你自动布线",
                  "允许你按这版自动布线", "你来自动布线", "本人批准这版自动布线"):
            with self.subTest(q=q):
                path = self.decision(q)
                verify_approval(self.b, path, auto=True)
                path.unlink()

    def test_only_exact_through_via_changes_are_allowed(self):
        b = deepcopy(self.b)
        via = dict(net="SDA", primitiveId="v", x=190, y=150, diameter=24, holeDiameter=12)
        b["copper"]["vias"].append(dict(via, viaType=0))
        online_copper.check_via_delta(self.b, b, via)
        for patch_ in (dict(viaType=1), dict(designRuleBlindViaName="span"), dict(x=202), dict(net="wrong")):
            b["copper"]["vias"] = [dict({**via, "viaType": 0}, **patch_)]
            with self.assertRaises(ValueError):
                online_copper.check_via_delta(self.b, b, via)


class CopperOrder(unittest.TestCase):
    def test_plane_fills_need_network_and_do_not_invent_a_boundary(self):
        board = board_with()
        board["layerInventory"][2]["type"] = "PLANE"
        fill = dict(primitiveId="plane", layer=15, net="SCL", pourFills=[{"source": [0, 0]}])
        board["copper"]["poured"] = [fill]
        self.assertIn("SCL", copper_nets(board))
        for changes in (dict(layer=16), dict(net=""), dict(net="foreign"), dict(pourFills=[])):
            board["copper"]["poured"] = [{**fill, **changes}]
            with self.assertRaises(ValueError):
                copper_nets(board)

    def test_nonmonotonic_ids_hidden_layers_and_planes(self):
        b = board_with((18, 16, 17, 15))
        b["layerInventory"][2]["type"] = "PLANE"
        b["layerInventory"].append(dict(id=19, type="SIGNAL", layerStatus=0))
        b["copper"]["lines"][0]["layer"] = 18
        pack, _ = build_inputs(b)
        self.assertEqual(pack["layers"], ["1", "18", "16", "17", "15", "2"])
        self.assertEqual(pack["nets"][0]["segs"][0][0], 1)
        self.assertEqual(signal_layers(b), {1, 2, 16, 17, 18})
        self.assertEqual(track_view(b)["tracks"][0]["layer"], 18)
        self.assertAlmostEqual(stack_info(b)["thicknessMm"], 62.99 * .0254)
        b["layerInventory"][-2]["locked"] = True
        self.assertNotIn(18, signal_layers(b))

    def test_reject_incomplete_physical_copper(self):
        for op in [lambda b: b.pop("stackup"), lambda b: b.update(copperLayers=2),
                   lambda b: b["stackup"]["layers"][0].update(layerType="PLANE"),
                   lambda b: b["stackup"]["layers"][-1].update(layerType="TOP"),
                   lambda b: b["stackup"]["layers"][1].update(zIndex=0),
                   lambda b: b["stackup"]["layers"][1].update(layerId=17),
                   lambda b: b["stackup"]["layers"][1].update(layerType="PLANE"),
                   lambda b: b["layerInventory"][2].update(layerStatus=0)]:
            b = board_with()
            op(b)
            self.assertEqual(stack_info(b)["status"], "unverified")
            with self.assertRaises(ValueError):
                copper_stack(b)
            with self.assertRaises(ValueError):
                build_inputs(b)

    def test_regenerating_layer_plan_is_not_board_conversion(self):
        pack, _ = build_inputs(routed_board())
        for n in (4, 6, 8, 10, 12, 32):
            config = make_constraints(pack, n)
            self.assertEqual(len({layer["name"] for layer in config["layers"]}), n)
            with self.assertRaises(ValueError):
                analyze(pack, config)
        for n in (True, 0, 3, 34):
            with self.assertRaises(ValueError):
                make_constraints(pack, n)

    def test_missing_ground_never_means_intact(self):
        pack, _ = build_inputs(board_with())
        def metric(p):
            return analyze(p)["metrics"]["VF-21"]
        self.assertEqual(metric(pack)["level"], "未验证")
        for vals in ({}, {"frag": 0}, {"gnd_frac": 1}, {"gnd_frac": True, "frag": 0}):
            pack["checks"] = dict(planes=[dict(layer=1, **vals)])
            self.assertEqual(metric(pack)["level"], "未验证")
        pack["checks"] = dict(planes=[dict(layer=1, frag=.50, gnd_frac=.98)])
        self.assertEqual(metric(pack)["level"], "不合格")
        pack["checks"]["planes"][0].update(frag=0, gnd_frac=1)
        self.assertEqual(metric(pack)["level"], "良好")

    def test_fill_boundaries_do_not_prove_ground_continuity(self):
        def line(t, i, **data):
            return json.dumps(dict(type=t, id=i)) + "||" + json.dumps(data) + "|"
        records = [line("DOCHEAD", "h", docType="PCB", uuid="synthetic"),
                   line("POLY", "outline", layerId=11, path=["R", 0, 1000, 1000, 1000])]
        for lid in (15, 16):
            records.extend([line("LAYER", str(lid), layerId=lid, layerType="SIGNAL", use=True),
                            line("LAYER_PHYS", json.dumps(["LAYER", lid]), zIndex=lid)])
        for rings in [[[0,0,"L",1000,0,1000,10,10,10,10,1000,0,1000,0,0]],
                      [[0,0,490,0,490,1000,0,1000,0,0],[510,0,1000,0,1000,1000,510,1000,510,0]]]:
            item = line("LAYER_FILL", "zone", fill=[dict(netName="GND", layerId=15, path=rings)])
            pack = import_epro("synthetic.epru", data="\n".join([*records, item]).encode())
            self.assertEqual(analyze(pack)["metrics"]["VF-21"]["level"], "未验证")

    def test_cached_fill_estimates_and_stale_numbers_stay_unverified(self):
        pack, _ = build_inputs(board_with())
        row = dict(layer=1, gnd_frac=1.0, frag=0)
        pack["checks"] = dict(planes=[row])
        for status in ("missing", "failed", "incomplete", "unknown", "unverified", None):
            with self.subTest(status=status):
                row["status"] = status
                self.assertEqual(analyze(pack)["metrics"]["VF-21"]["level"], "未验证")
        del row["status"]
        self.assertEqual(analyze(pack)["metrics"]["VF-21"]["level"], "良好")
        pack.update(kind="board-pack", source="epro_import synthetic.epru / PCB")
        self.assertEqual(analyze(pack)["metrics"]["VF-21"]["level"], "未验证")

    def test_automatic_score_has_no_veto_but_real_failures_do(self):
        b = template()
        report = {"kind": "routing-report", "score": 43, "p0": 0, "pass": True, "violations": []}
        b["G6_acceptance"]["route_result"] = report
        self.assertFalse(req_route_report(b))
        b["G4_routing_plan"]["acceptance"]["route_lint_min_score"] = 70
        self.assertTrue(req_route_report(b))
        report["score"] = 99
        report["pass"] = False
        self.assertTrue(req_route_report(b))

    def test_no_good_grade_for_absent_geometry_or_unobserved_metrics(self):
        b = board_with()
        b["copper"]["lines"][0]["endX"] = 80
        for empty in (False, True):
            if empty:
                b["copper"]["lines"].clear()
            result = analyze(build_inputs(b)[0])
            if empty:
                self.assertIsNone(result["score"])
            for key in ("VF-21", "VF-22", "VF-24", "VF-25", "VF-28"):
                metric = result["metrics"][key]
                self.assertIn(metric["level"], ("未验证", "不适用"), key)
                self.assertEqual(metric["weight"], 0, key)
