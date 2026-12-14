"""The job being edited in the Stills Editor: its items, which one is open, undo/redo history and saving.

Plain Python (no Unreal), so it's unit-tested on its own. Typing into a field changes the item straight away;
commit() turns everything since the last commit into one history step, so a typed word undoes in one go.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

HISTORY_LIMIT = 100


class Document:
    def __init__(self, path: Path, job: dict):
        if not job.get("items"):
            raise ValueError("the job has no items")
        self.path = Path(path)
        self.opened_as = self.path.stem
        self.job = job
        self.index = 0
        self._undo: list[tuple[str, tuple]] = []   # (label, state before the step)
        self._redo: list[tuple[str, tuple]] = []   # (label, state after the step)
        self._committed = self._state()
        self._saved = copy.deepcopy(self.job["items"])
        self._saved_template = self.job.get("template")  # Design mode's Save as can point the job at another
        self._pending: set[str] = set()            # fields typed into since the last commit

    # --- reading -----------------------------------------------------------------------------------------
    @property
    def items(self) -> list[dict]:
        return self.job["items"]

    @property
    def item(self) -> dict:
        return self.items[self.index]

    @property
    def unsaved(self) -> bool:
        return self.items != self._saved or self.job.get("template") != self._saved_template

    def history(self) -> tuple[list[str], list[str]]:
        """(steps that can be undone, oldest first; steps that can be redone, next first)."""
        return [label for label, _ in self._undo], [label for label, _ in reversed(self._redo)]

    # --- editing -----------------------------------------------------------------------------------------
    def set_field(self, field: str, value: str):
        if self.item.get(field) != value:
            self.item[field] = value
            self._pending.add(field)

    def commit(self) -> bool:
        """Records the changes since the last commit as one history step. Returns whether there were any."""
        label = f"Edit {next(iter(self._pending))}" if len(self._pending) == 1 else "Edit item"
        self._pending.clear()
        return self._record(label)

    def open_item(self, index: int):
        if not 0 <= index < len(self.items):
            raise IndexError(f"no item {index}")
        self.commit()
        self.index = index
        self._committed = self._state()  # switching items isn't a history step

    def add_item(self, keep: tuple = ()):
        """Adds an item after the open one, on the same team, and opens it. Fields in keep (those producers
        can't edit) are copied from the open item."""
        self.commit()
        new = {"id": self._new_id(), "name": "New name", "title": "Title"}
        if self.item.get("team"):
            new["team"] = self.item["team"]
        for f in keep:
            if f in self.item:
                new[f] = self.item[f]
        self.items.insert(self.index + 1, new)
        self.index += 1
        self._record("Add item")

    def delete_item(self):
        if len(self.items) == 1:
            raise ValueError("a job needs at least one item")
        self.commit()
        name = self.item.get("name") or self.item["id"]
        del self.items[self.index]
        self.index = min(self.index, len(self.items) - 1)
        self._record(f"Delete {name}")

    def undo(self) -> bool:
        self.commit()
        if not self._undo:
            return False
        label, before = self._undo.pop()
        self._redo.append((label, self._state()))
        self._restore(before)
        return True

    def redo(self) -> bool:
        self.commit()
        if not self._redo:
            return False
        label, after = self._redo.pop()
        self._undo.append((label, self._state()))
        self._restore(after)
        return True

    # --- saving ------------------------------------------------------------------------------------------
    def save(self, path: Path | None = None):
        self.commit()
        path = Path(path) if path else self.path
        if path != self.path:
            # The token path is relative to the job file, so a job saved elsewhere must still find it.
            tokens = (self.path.parent / self.job["tokens"]).resolve()
            self.job["tokens"] = _relative(tokens, path.parent)
        path.write_text(json.dumps(self.job, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.path = path
        self._saved = copy.deepcopy(self.items)
        self._saved_template = self.job.get("template")

    # --- internals ---------------------------------------------------------------------------------------
    def _state(self) -> tuple:
        return copy.deepcopy(self.items), self.index

    def _restore(self, state: tuple):
        items, index = copy.deepcopy(state)
        self.job["items"] = items
        self.index = min(index, len(items) - 1)
        self._committed = self._state()

    def _record(self, label: str) -> bool:
        if self.items == self._committed[0]:
            return False
        self._undo.append((label, self._committed))
        del self._undo[:-HISTORY_LIMIT]
        self._redo.clear()
        self._committed = self._state()
        return True

    def _new_id(self) -> str:
        taken = {it["id"] for it in self.items}
        nums = [int(m.group(1)) for i in taken if (m := re.fullmatch(r"lt_(\d+)", i))]
        n = max(nums, default=0) + 1
        while f"lt_{n:03d}" in taken:
            n += 1
        return f"lt_{n:03d}"


def _relative(target: Path, start: Path) -> str:
    import os
    return Path(os.path.relpath(target, start)).as_posix()
