import unittest

from official_eda.schematic import embedded_library
from official_eda.session import OfficialError


def records(device):
    yield {"type": "DOCHEAD"}, {"docType": "DEVICE", "uuid": "aaa"}
    yield {"type": "META"}, {"title": "Exact part", "source": "111|222", "attributes": {"Footprint": "ccc"}}
    for kind, embedded, origin in (("SYMBOL", "bbb", "333"), ("FOOTPRINT", "ccc", "444")):
        yield {"type": "DOCHEAD"}, {"docType": kind, "uuid": embedded}
        yield {"type": "META"}, {"title": kind, "source": f"{origin}|222"}
    yield {"type": "DOCHEAD"}, {"docType": "SCH_PAGE", "uuid": "page"}
    yield {"type": "COMPONENT", "id": "p1"}, {}
    for key, value in (("Device", device), ("Symbol", "bbb"), ("Designator", "R1"), ("Unique ID", "gge1")):
        yield {"type": "ATTR"}, {"key": key, "parentId": "p1", "value": value}


class OfficialSchematicTests(unittest.TestCase):
    def setUp(self):
        self.part = {"componentType": "part", "primitiveId": "p1", "designator": "R1", "uniqueId": "gge1",
                     "component": {"uuid": "aaa", "libraryUuid": "222"},
                     "symbol": {"uuid": "bbb", "libraryUuid": "222"},
                     "footprint": {"uuid": "ccc", "libraryUuid": "222"}}

    def test_embedded_ids_and_original_library_ids_are_both_retained(self):
        embedded_library(records("aaa"), "page", [self.part])
        self.assertEqual(self.part["component"]["uuid"], "aaa")
        self.assertEqual(self.part["device"], {"uuid": "111", "libraryUuid": "222", "name": "Exact part"})
        self.assertEqual(self.part["libraryIdentity"]["symbol"]["original"]["uuid"], "333")
        self.assertEqual(self.part["libraryIdentity"]["footprint"]["original"]["uuid"], "444")

    def test_foreign_archive_cannot_supply_identity(self):
        with self.assertRaisesRegex(OfficialError, "instance inventories"):
            embedded_library(records("aaa"), "other-page", [self.part])
        with self.assertRaisesRegex(OfficialError, "association differ"):
            embedded_library(records("unexpected"), "page", [self.part])
