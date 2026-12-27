from unittest import TestCase

from official_eda.session import OfficialError
from official_eda.sheet_layout import paper, fit


class SheetLayout(TestCase):
    def test_measured_sheet_frames_and_title(self):
        sheet = dict(componentType="sheet", bbox=dict(minX=0, minY=0, maxX=1100, maxY=820),
                     otherProperty={"Width": "1100", "Height": "820", "Page Size": "A4",
                                    "Title Block": "1", "Border": "1", "Title Block Position": "Bottom Right"})
        default = paper(sheet)
        frames = [[40, 50, 490, 340], [510, 50, 1030, 340], [40, 370, 490, 760]]
        def check(canvas, boxes):
            return fit(default, canvas, boxes, [40, 40, 1060, 780], [730, 660, 1060, 780])
        self.assertTrue(check(default, frames))
        for canvas in (dict(default, width=2200), dict(default, name="A3")):
            with self.assertRaises(OfficialError):
                check(canvas, frames)
        for bad in ([490, 120, 495, 180], [700, 600, 850, 700], [320, 160, 560, 560], [35, 40, 39, 95], [40, 40, True, 120]):
            with self.subTest(box=bad), self.assertRaises(OfficialError):
                check(default, frames + [bad])
        with self.assertRaises(OfficialError):
            check(default, [])
        with self.assertRaises(OfficialError):
            paper(dict(sheet, otherProperty={**sheet["otherProperty"], "Title Block": "0"}))
