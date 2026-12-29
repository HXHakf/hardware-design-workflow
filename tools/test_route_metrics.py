import unittest

if __package__:
    from .route_metrics import summarize
else:
    from route_metrics import summarize


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.line = dict(net="A", startX=0, startY=0, endX=300, endY=400, layer=1, lineWidth=6)
        self.board = dict(copperLayers=2, copper=dict(
            arcsAvailable=True, arcs=[], availability=dict(routing="available", vias="available"),
            lines=[self.line, dict(self.line, layer=2, lineWidth=8), dict(self.line, net="B")],
            vias=[dict(net="A")]))

    def test_selected_net(self):
        self.assertEqual(summarize(self.board, ["A"]), {"A": dict(
            segments=[1, 1], mm=[12.7, 12.7], vias=1, widthsMil=[6, 8], totalMm=25.4)})

    def test_invalid_track(self):
        for key, value in [("layer", 0), ("lineWidth", -1), ("endX", float("nan"))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize(dict(self.board, copper=dict(self.board["copper"], lines=[dict(self.line, **{key:value})])))

    def test_inner_track_follows_physical_order(self):
        ids = [1, 16, 15, 2]
        self.board.update(copperLayers=4,
                          layerInventory=[dict(id=x, type="SIGNAL", layerStatus=1) for x in ids],
                          stackup=dict(layers=[dict(layerId=x, zIndex=i, kind="copper") for i,x in enumerate(ids)]))
        self.line.update(layer=15)
        result = summarize(self.board)["A"]
        self.assertEqual(result["layerIds"], ids)
        self.assertEqual(result["mm"], [0, 0, 12.7, 12.7])

    def test_unsupported_data(self):
        with self.assertRaises(ValueError):
            summarize(self.board, ["missing"])
        for change in [dict(arcsAvailable=False), dict(arcs=[{}]), dict(availability={})]:
            with self.assertRaises(ValueError):
                summarize(dict(self.board, copper=dict(self.board["copper"], **change)))
