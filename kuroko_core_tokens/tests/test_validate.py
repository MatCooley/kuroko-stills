"""Run: python -m unittest discover -s tests  (from kuroko_core_tokens)."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from validate_tokens import validate  # noqa: E402

SAMPLE = json.loads((ROOT / "samples" / "harbour-city-hawks.tokens.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((ROOT / "schema" / "style-tokens.v0.schema.json").read_text(encoding="utf-8"))

try:
    import jsonschema
except ImportError:  # Unreal's Python has no jsonschema; the schema cross-check is skipped there.
    jsonschema = None


def mutate(fn):
    doc = copy.deepcopy(SAMPLE)
    fn(doc)
    return doc


def schema_ok(doc) -> bool:
    return jsonschema.Draft202012Validator(SCHEMA).is_valid(doc)


# (description, mutation, expected text in one issue, also rejected by the JSON Schema?)
BAD = [
    ("locked token with options", lambda d: d["tokens"]["color.primary"].update(options=["#000000", "#FFFFFF"]),
     "locked token can't have options", False),
    ("value not in options", lambda d: d["tokens"]["color.accent"].update(value="#123456"),
     "must be one of its options", False),
    ("unlicensed font", lambda d: d["tokens"]["type.name"]["value"].update(family="Comic Sans MS"),
     "not in fonts.licensed", False),
    ("unlicensed weight", lambda d: d["tokens"]["type.name"]["value"].update(weight=900),
     "not a licensed weight", False),
    ("motion value not in options", lambda d: d["tokens"]["motion.in"]["value"].update(preset="spin"),
     "must be one of its options", False),
    ("title safe outside action safe", lambda d: d["tokens"]["layout.safeArea"]["value"].update(titleSafe=0.95),
     "titleSafe must sit inside actionSafe", False),
    ("bad hex", lambda d: d["tokens"]["color.secondary"].update(value="teal"), "hex colour", True),
    ("bad token name", lambda d: d["tokens"].update({"Colour": {"type": "color", "value": "#000000"}}),
     "dot-separated camelCase", True),
    ("unknown token type", lambda d: d["tokens"]["color.secondary"].update(type="gradient"), "must be one of", True),
    ("dimension without unit", lambda d: d["tokens"]["shape.cornerRadius"].pop("unit"),
     "missing required field 'unit'", True),
    ("unknown top-level field", lambda d: d.update(extra=1), "unknown field 'extra'", True),
    ("wrong raster", lambda d: d["raster"].update(width=3840), "1920x1080", True),
    ("wrong schema version", lambda d: d.update(schemaVersion="1.0.0"), "this validator reads", True),
    ("too few options", lambda d: d["tokens"]["shape.accentBar"].update(options=["thin-rule"]),
     "at least 2", True),
]


class ValidatorTests(unittest.TestCase):
    def test_sample_is_valid(self):
        self.assertEqual([str(i) for i in validate(SAMPLE)], [])

    def test_bad_documents(self):
        for desc, fn, expect, _ in BAD:
            with self.subTest(desc):
                issues = [str(i) for i in validate(mutate(fn))]
                self.assertTrue(any(expect in i for i in issues), f"{desc}: got {issues}")


@unittest.skipIf(jsonschema is None, "jsonschema not installed")
class SchemaAgreementTests(unittest.TestCase):
    def test_schema_itself_is_valid(self):
        jsonschema.Draft202012Validator.check_schema(SCHEMA)

    def test_sample_passes_schema(self):
        errs = [e.message for e in jsonschema.Draft202012Validator(SCHEMA).iter_errors(SAMPLE)]
        self.assertEqual(errs, [])

    def test_structural_errors_rejected_by_schema(self):
        for desc, fn, _, structural in BAD:
            if structural:
                with self.subTest(desc):
                    self.assertFalse(schema_ok(mutate(fn)), desc)


if __name__ == "__main__":
    unittest.main()
