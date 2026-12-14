import copy
import unittest

from stills import design as D
from stills import template as TPL
from stills.tests.test_layout import TOKENS, fake_measure

DOC = TPL.load(TPL.path_for("lower_third").parent / "versions" / "lower_third.v1.template.json")  # fixed numbers below are v1's


class Owners(unittest.TestCase):
    def test_attached_layers_move_with_their_host(self):
        self.assertEqual(D.owner(DOC, "name"), "plate")
        self.assertEqual(D.owner(DOC, "title"), "plate")
        self.assertEqual(D.owner(DOC, "accent"), "plate")
        self.assertEqual(D.owner(DOC, "logo"), "logo")
        self.assertEqual(D.group(DOC, "plate"), ["plate", "accent", "name", "title"])
        self.assertEqual(D.group(DOC, "logo"), ["logo"])

    def test_box_and_set_box(self):
        doc = copy.deepcopy(DOC)
        self.assertEqual(D.box(doc, "logo"), (192, 828, 140, 140))
        self.assertEqual(D.box(doc, "name", shown_width=700), (344, 828, 700, 140))
        D.set_box(doc, "title", (300.4, 800.6, 620, 150))
        plate = doc["layers"][0]
        self.assertEqual((plate["rect"]["x"], plate["rect"]["y"], plate["rect"]["h"]), (300, 801, 150))
        self.assertEqual(plate["autoWidth"], {"min": 620, "max": 1100})
        self.assertNotIn("w", plate["rect"])
        D.set_box(doc, "plate", (300, 800, 1200, 150))  # past the max: the max follows
        self.assertEqual(plate["autoWidth"], {"min": 1200, "max": 1200})
        D.set_box(doc, "logo", (10, 20, 3, 50))
        self.assertEqual(doc["layers"][2]["rect"], {"x": 10, "y": 20, "w": D.MIN_SIZE, "h": 50})
        self.assertTrue(D.width_is_min(doc, "name"))
        self.assertFalse(D.width_is_min(doc, "logo"))


class Resize(unittest.TestCase):
    B = (100, 100, 200, 100)

    def test_edges_and_corners(self):
        self.assertEqual(D.resized(self.B, "e", 50, 999), (100, 100, 250, 100))
        self.assertEqual(D.resized(self.B, "w", 50, 0), (150, 100, 150, 100))
        self.assertEqual(D.resized(self.B, "n", 0, -20), (100, 80, 200, 120))
        self.assertEqual(D.resized(self.B, "se", 10, 10), (100, 100, 210, 110))
        self.assertEqual(D.resized(self.B, "w", 500, 0), (300 - D.MIN_SIZE, 100, D.MIN_SIZE, 100))

    def test_keep_aspect_on_corners(self):
        self.assertEqual(D.resized(self.B, "se", 200, 0, keep_aspect=True), (100, 100, 400, 200))
        self.assertEqual(D.resized(self.B, "nw", -200, 0, keep_aspect=True), (-100, 0, 400, 200))
        self.assertEqual(D.resized(self.B, "e", 200, 0, keep_aspect=True), (100, 100, 400, 100))  # edges stay free


class Snap(unittest.TestCase):
    def test_move_snaps_nearest_edge_or_centre(self):
        xs, ys = D.targets((1920, 1080), [(96, 54, 1728, 972)], [(192, 828, 140, 140)])
        b, gx, gy = D.snap_move((100, 500, 200, 100), xs, ys, tol=6)
        self.assertEqual((b[0], gx), (96, 96))      # left edge to title-safe
        self.assertEqual((b[1], gy), (500, None))   # nothing near in y
        b, gx, gy = D.snap_move((858, 437, 200, 200), xs, ys, tol=6)
        self.assertEqual((b[0], b[1], gx, gy), (860, 440, 960, 540))  # centre to canvas centre

    def test_resize_snaps_only_the_dragged_edge(self):
        xs, ys = [96.0], [1026.0]
        b, gx, gy = D.snap_resize((100, 900, 200, 120), "se", xs, ys, tol=8)
        self.assertEqual((b, gx, gy), ((100, 900, 200, 126), None, 1026))
        b, gx, _ = D.snap_resize((100, 900, 200, 120), "w", xs, ys, tol=8)
        self.assertEqual((b, gx), ((96, 900, 204, 120), 96))

    def test_handle_points(self):
        self.assertEqual(D.handle_points((0, 0, 10, 4))[3], (10, 2))
        self.assertEqual(len(D.HANDLES), len(D.handle_points((0, 0, 1, 1))))




class Build(unittest.TestCase):
    def setUp(self):
        self.doc = copy.deepcopy(DOC)

    def ok(self):
        self.assertEqual(TPL.validate(self.doc, TOKENS), [])
        TPL.compute(self.doc, TOKENS, {"name": "A", "title": "B"}, {"primary": "#123456"}, fake_measure())

    def test_add_each_kind_above_the_selection(self):
        for kind in ("text", "shape", "image"):
            lid = D.new_layer(self.doc, kind, TOKENS, above="logo")
            ids = [l["id"] for l in self.doc["layers"]]
            self.assertEqual(ids[ids.index("logo") + 1], lid)
        self.assertEqual(D.new_layer(self.doc, "text", TOKENS), "text_2")
        self.assertEqual(self.doc["layers"][-1]["name"], "Text 2")
        self.ok()

    def test_delete_a_host_takes_its_group(self):
        self.assertEqual(sorted(D.delete_layer(self.doc, "plate")), ["accent", "name", "plate", "title"])
        self.assertEqual([l["id"] for l in self.doc["layers"]], ["logo"])
        self.assertEqual(self.doc["textBlocks"], [])
        self.ok()

    def test_delete_lines_then_the_host_keeps_its_width(self):
        D.delete_layer(self.doc, "title")
        self.assertEqual(self.doc["textBlocks"][0]["lines"], ["name"])
        D.delete_layer(self.doc, "name")
        plate = self.doc["layers"][0]
        self.assertEqual((plate["rect"]["w"], "autoWidth" in plate, self.doc["textBlocks"]), (560, False, []))
        self.ok()

    def test_duplicate(self):
        lid = D.duplicate_layer(self.doc, "title", (376, 917, 299, 42))
        dup = self.doc["layers"][[l["id"] for l in self.doc["layers"]].index("title") + 1]
        self.assertEqual((dup["id"], dup["name"], dup["rect"]), (lid, "Title copy", {"x": 396, "y": 929, "w": 339, "h": 58}))
        pid = D.duplicate_layer(self.doc, "plate", (344, 828, 700, 140))
        p = next(l for l in self.doc["layers"] if l["id"] == pid)
        self.assertEqual((p["rect"]["w"], "autoWidth" in p, "padding" in p), (700, False, False))
        with self.assertRaises(ValueError):
            D.duplicate_layer(self.doc, "accent", (0, 0, 1, 1))
        self.ok()

    def test_restack_and_rename(self):
        self.assertTrue(D.restack(self.doc, "logo", +1))
        self.assertEqual([l["id"] for l in self.doc["layers"]][2:4], ["name", "logo"])
        self.assertFalse(D.restack(self.doc, "plate", -1))
        D.rename(self.doc, "logo", "  Crest ")
        self.assertEqual(self.doc["layers"][3]["name"], "Crest")
        with self.assertRaises(ValueError):
            D.rename(self.doc, "logo", " ")


class Style(unittest.TestCase):
    def setUp(self):
        self.doc = copy.deepcopy(DOC)

    def test_choices_follow_the_brand(self):
        c = D.choices(self.doc, "name", TOKENS)
        self.assertEqual((c["case"], c["size"]), ([], []))  # type.name is locked
        self.assertNotIn("align", c)                         # a text-block line is placed by its block
        c = D.choices(self.doc, "title", TOKENS)
        self.assertTrue(c["case"] and c["size"])
        self.assertIn(("Team colour", "team.primary"), c["color"])
        self.assertIn("cornerRadius", D.choices(self.doc, "plate", TOKENS))

    def test_set_style(self):
        D.set_style(self.doc, "title", "size", "40", TOKENS)
        D.set_style(self.doc, "title", "case", "upper", TOKENS)
        D.set_style(self.doc, "title", "color", "team.primary", TOKENS)
        t = self.doc["layers"][4]
        self.assertEqual((t["sizePx"], t["case"], t["color"]), (40.0, "upper", ["team.primary", "color.subTextOnPlate"]))
        self.assertEqual(D.style_value(self.doc, "title", "color", TOKENS), "team.primary")
        D.set_style(self.doc, "title", "font", "type.name", TOKENS)  # locked: overrides go
        self.assertNotIn("sizePx", t)
        with self.assertRaises(ValueError):
            D.set_style(self.doc, "name", "size", 40, TOKENS)
        with self.assertRaises(ValueError):
            D.set_style(self.doc, "plate", "fill", "#FF0000", TOKENS)
        D.set_style(self.doc, "plate", "cornerRadius", "", TOKENS)
        self.assertNotIn("cornerRadius", self.doc["layers"][0])
        D.set_style(self.doc, "title", "text", "fixed", TOKENS)
        D.set_style(self.doc, "title", "fixed", "Live", TOKENS)
        self.assertEqual((t["text"], D.style_value(self.doc, "title", "text", TOKENS)), ("Live", "fixed"))
        D.set_style(self.doc, "title", "producerLocked", True, TOKENS)
        self.assertEqual(TPL.validate(self.doc, TOKENS), [])


if __name__ == "__main__":
    unittest.main()
