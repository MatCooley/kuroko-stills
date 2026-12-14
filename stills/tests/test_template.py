"""Layer-document templates (no Unreal). The lower-third template must lay out exactly as layout.compute did."""
import copy
import json
import unittest
from pathlib import Path

from stills import layout as L
from stills import template as T
from stills.tests.test_layout import TOKENS, fake_measure

ROOT = Path(__file__).resolve().parents[2]
# v1: the layout that matches the brand's layout tokens (v2 moved the plate and logo by hand in Design mode)
DOC = T.load(ROOT / "templates/versions/lower_third.v1.template.json")
TEAM = {"logo": "/Game/Logo", "primary": "#2E8B57"}

CASES = [
    ("Jordan Ashby", "Captain · 112 games", {}),
    ("Sam Okafor", "Fullback · 48 games", {}),
    ("Maximilian Featherstonehaugh-Worthington", "Interchange · debut season, first start of the year", {}),
    ("Zoë Ñúñez", "Accents are in Barlow", {"accent_px": 12}),
    ("Zoë Ñúñez", "Accents are in Barlow, gjpqy", {"accent_px": 12}),
    ("Ë", "x", {"accent_px": 200}),
    ("Al", "", {}),
]


def with_token(key, value):
    t = copy.deepcopy(TOKENS)
    t["tokens"][key]["value"] = value
    return t


class LowerThirdMatchesLayout(unittest.TestCase):
    def check(self, tokens, name, title, kw):
        old = L.compute(tokens, name, title, fake_measure(**kw))
        new = T.compute(DOC, tokens, {"name": name, "title": title}, TEAM, fake_measure(**kw))
        for lid in ("plate", "logo"):
            self.assertEqual(vars(new.get(lid).rect), vars(getattr(old, lid)), lid)
        acc = new.get("accent").rect
        self.assertEqual(vars(acc) if acc else None, vars(old.accent) if old.accent else None, "accent")
        for lid in ("name", "title"):
            self.assertEqual(vars(new.get(lid).line), vars(getattr(old, lid)), lid)
        self.assertEqual((new.text_fits, new.inside_title_safe, new.notes),
                         (old.text_fits, old.inside_title_safe, old.notes))
        self.assertEqual(vars(new.safe), vars(old.safe))

    def test_all_cases_and_accent_styles(self):
        for style in ("thin-rule", "solid-plate", "none"):
            tokens = with_token("shape.accentBar", style)
            for name, title, kw in CASES:
                with self.subTest(style=style, name=name, title=title):
                    self.check(tokens, name, title, kw)

    def test_other_title_type(self):
        tokens = with_token("type.title", TOKENS["tokens"]["type.title"]["options"][1])
        for name, title, kw in CASES:
            with self.subTest(name=name):
                self.check(tokens, name, title, kw)

    def test_file_matches_the_brand_tokens(self):
        made = T.from_lower_third_tokens(TOKENS)
        for k in ("schema", "canvas", "layers", "textBlocks"):
            self.assertEqual(DOC[k], made[k], k)


class Styles(unittest.TestCase):
    def test_colours_and_sources(self):
        s = T.compute(DOC, TOKENS, {"name": "A", "title": "B"}, TEAM, fake_measure())
        self.assertEqual(s.get("plate").fill, "#0B2A3C")
        self.assertEqual(s.get("accent").fill, "#2E8B57")        # the team's colour wins
        self.assertEqual(s.get("name").fill, "#F2F2F2")
        self.assertEqual(s.get("logo").source, "/Game/Logo")
        self.assertEqual(s.get("plate").corner_radius, 4.0)
        s = T.compute(DOC, TOKENS, {"name": "A", "title": "B"}, {}, fake_measure())
        self.assertEqual(s.get("accent").fill, "#E8B04B")        # no team colour: the accent token
        self.assertIsNone(s.get("logo").source)

    def test_order_and_bindings(self):
        s = T.compute(DOC, TOKENS, {"name": "A", "title": "B"}, TEAM, fake_measure())
        self.assertEqual([p.id for p in s.layers], ["plate", "accent", "logo", "name", "title"])
        self.assertEqual(T.bindings(DOC), ["team.logo", "name", "title"])  # in layer order


class Validate(unittest.TestCase):
    def test_sample_is_valid(self):
        self.assertEqual(T.validate(DOC, TOKENS), [])

    def test_problems(self):
        doc = copy.deepcopy(DOC)
        doc["layers"][0]["fill"] = "color.nope"
        doc["layers"][1]["host"] = "logo"
        doc["layers"][2]["id"] = "plate"
        doc["layers"].append({"id": "loose", "type": "text", "text": "{name}", "font": "type.name", "color": "color.primary"})
        probs = T.validate(doc, TOKENS)
        for want in ("token 'color.nope' isn't in the style guide", "host 'logo' must be a shape layer",
                     "layer id 'plate' is used more than once", "layer 'loose': rect needs numbers"):
            self.assertTrue(any(want in p for p in probs), (want, probs))
        self.assertEqual(T.validate({"schema": "x"}, TOKENS), ["schema must be 'kuroko.template/0', got 'x'"])

    def test_wrong_token_type(self):
        doc = copy.deepcopy(DOC)
        doc["layers"][3]["font"] = "color.primary"
        self.assertTrue(any("is a color, not a typography" in p for p in T.validate(doc, TOKENS)))


if __name__ == "__main__":
    unittest.main()


class StandaloneText(unittest.TestCase):
    def doc(self, **text):
        d = copy.deepcopy(DOC)
        layer = {"id": "strap", "name": "Strap", "type": "text", "text": "Live", "font": "type.title",
                 "color": "color.textOnPlate", "rect": {"x": 100, "y": 100, "w": 400, "h": 60}}
        layer.update(text)
        d["layers"].append(layer)
        return d

    def test_valid_and_laid_out_in_its_box(self):
        d = self.doc()
        self.assertEqual(T.validate(d, TOKENS), [])
        p = T.compute(d, TOKENS, {"name": "A", "title": "B"}, TEAM, fake_measure()).get("strap")
        self.assertEqual(p.line.x, 100)
        self.assertGreater(p.line.baseline, 100)
        self.assertLess(p.line.baseline, 160)

    def test_alignment(self):
        m = fake_measure()
        left = T.compute(self.doc(), TOKENS, {}, TEAM, m).get("strap").line
        right = T.compute(self.doc(align="right"), TOKENS, {}, TEAM, m).get("strap").line
        centre = T.compute(self.doc(align="center"), TOKENS, {}, TEAM, m).get("strap").line
        self.assertAlmostEqual(right.x + right.width, 500)
        self.assertAlmostEqual(centre.x, 100 + (400 - centre.width) / 2)
        self.assertEqual(left.baseline, right.baseline)

    def test_shrinks_then_squeezes_to_the_box(self):
        s = T.compute(self.doc(text="x" * 400, rect={"x": 0, "y": 0, "w": 100, "h": 60}), TOKENS, {}, TEAM, fake_measure())
        self.assertEqual(s.get("strap").line.squeeze_to, 100)
        self.assertFalse(s.text_fits)

    def test_overrides_only_on_unlocked_type(self):
        self.assertEqual(T.validate(self.doc(sizePx=50, case="upper"), TOKENS), [])
        probs = T.validate(self.doc(font="type.name", sizePx=50), TOKENS)
        self.assertTrue(any("locked" in p for p in probs), probs)
        self.assertTrue(T.validate(self.doc(sizePx=2), TOKENS))
        self.assertTrue(T.validate(self.doc(align="middle"), TOKENS))
        jobs = dict((j[0], j) for j in T.text_jobs(self.doc(sizePx=50, case="upper"), TOKENS, {}))
        self.assertEqual((jobs["strap"][1], jobs["strap"][3]), ("LIVE", 50))

    def test_needs_a_box_and_autowidth_needs_text(self):
        d = self.doc()
        del d["layers"][-1]["rect"]
        self.assertTrue(any("strap" in p and "rect" in p for p in T.validate(d, TOKENS)))
        d = copy.deepcopy(DOC)
        d["textBlocks"] = []
        d["layers"] = [l for l in d["layers"] if l["type"] != "text"]
        self.assertTrue(any("autoWidth needs a text block" in p for p in T.validate(d, TOKENS)))


class ProducerFields(unittest.TestCase):
    def test_lower_third(self):
        self.assertEqual(T.producer_fields(DOC), [{"field": "name", "label": "Name"}, {"field": "title", "label": "Title"},
                                                  {"field": "team", "label": "Team"}])

    def test_locked_layers_hide_their_fields(self):
        d = copy.deepcopy(DOC)
        by = {l["id"]: l for l in d["layers"]}
        by["title"]["producerLocked"] = True
        self.assertEqual([f["field"] for f in T.producer_fields(d)], ["name", "team"])
        by["logo"]["producerLocked"] = True   # the accent still shows the team colour
        self.assertIn("team", [f["field"] for f in T.producer_fields(d)])
        by["accent"]["producerLocked"] = True
        self.assertEqual([f["field"] for f in T.producer_fields(d)], ["name"])

    def test_label_comes_from_the_layer(self):
        d = copy.deepcopy(DOC)
        d["layers"][3]["name"] = "Player"
        self.assertEqual(T.producer_fields(d)[0], {"field": "name", "label": "Player"})
