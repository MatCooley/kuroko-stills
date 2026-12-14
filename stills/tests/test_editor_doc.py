import json
import tempfile
import unittest
from pathlib import Path

from stills.editor_doc import Document


def job():
    return {"template": "lower_third", "tokens": "../tokens/brand.tokens.json",
            "items": [{"id": "lt_001", "name": "A", "title": "a", "team": "home"},
                      {"id": "lt_002", "name": "B", "title": "b", "team": "away"}],
            "teams": {"home": {}, "away": {}}}


class DocumentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "data"
        self.dir.mkdir()
        self.doc = Document(self.dir / "job.json", job())

    def tearDown(self):
        self.tmp.cleanup()

    def test_typing_undoes_as_one_step(self):
        for text in ("J", "Jo", "Jordan"):
            self.doc.set_field("name", text)
        self.assertTrue(self.doc.commit())
        self.assertFalse(self.doc.commit())  # nothing new
        self.assertEqual(self.doc.history(), (["Edit name"], []))
        self.assertTrue(self.doc.undo())
        self.assertEqual(self.doc.item["name"], "A")
        self.assertTrue(self.doc.redo())
        self.assertEqual(self.doc.item["name"], "Jordan")

    def test_undo_commits_pending_typing_first(self):
        self.doc.set_field("title", "x")
        self.doc.undo()
        self.assertEqual(self.doc.item["title"], "a")
        self.assertEqual(self.doc.history(), ([], ["Edit title"]))

    def test_new_edit_clears_redo(self):
        self.doc.set_field("name", "C"); self.doc.commit()
        self.doc.undo()
        self.doc.set_field("name", "D"); self.doc.commit()
        self.assertEqual(self.doc.history(), (["Edit name"], []))

    def test_add_and_delete_items(self):
        self.doc.add_item()
        self.assertEqual(self.doc.index, 1)
        self.assertEqual(self.doc.item, {"id": "lt_003", "name": "New name", "title": "Title", "team": "home"})
        self.doc.delete_item()
        self.assertEqual([i["id"] for i in self.doc.items], ["lt_001", "lt_002"])
        self.assertEqual(self.doc.history()[0], ["Add item", "Delete New name"])
        self.doc.undo()
        self.assertEqual(self.doc.item["id"], "lt_003")
        self.doc.delete_item(); self.doc.delete_item()
        with self.assertRaises(ValueError):
            self.doc.delete_item()

    def test_switching_items_is_not_a_step(self):
        self.doc.open_item(1)
        self.assertEqual(self.doc.history(), ([], []))
        self.doc.set_field("name", "Bee")
        self.doc.open_item(0)  # commits the typing on item 1
        self.doc.undo()
        self.assertEqual((self.doc.index, self.doc.items[1]["name"]), (1, "B"))

    def test_save_and_save_as_keep_tokens_reachable(self):
        self.doc.set_field("name", "Z")
        self.assertTrue(self.doc.unsaved)
        self.doc.save()
        self.assertFalse(self.doc.unsaved)
        self.assertEqual(json.loads((self.dir / "job.json").read_text(encoding="utf-8"))["items"][0]["name"], "Z")
        sub = self.dir / "copies"
        sub.mkdir()
        self.doc.save(sub / "copy.json")
        saved = json.loads((sub / "copy.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["tokens"], "../../tokens/brand.tokens.json")
        self.assertEqual(self.doc.path, sub / "copy.json")


if __name__ == "__main__":
    unittest.main()
