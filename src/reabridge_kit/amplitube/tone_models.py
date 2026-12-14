"""The tone models of TONEX, which AmpliTube 5 plays too."""

from __future__ import annotations

import contextlib
import os
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

_LIBRARY = "Library2.db"
_COLUMNS = "Tag_ModelName, GUID, Tag_ModelCategory, Tag_AmpName, Tag_StompName, Tag_CabName, Tag_Description"


@dataclass(frozen=True)
class ToneModel:
    """A tone model. The name may be that of several; the guid is its own."""

    name: str
    guid: str
    category: str = field(default="", compare=False)  # such as "CLEAN", "DRIVE" or "HI-GAIN"
    amp: str = field(default="", compare=False)  # what it was made of
    pedal: str = field(default="", compare=False)
    cabinet: str = field(default="", compare=False)
    description: str = field(default="", compare=False)


class ToneModels:
    """The library of TONEX: library["Portable Clean V2"] is a tone model, and iteration gives all."""

    def __init__(self, models: list[ToneModel]) -> None:
        self._models = tuple(models)

    @classmethod
    def open(cls, folder: str | os.PathLike[str]) -> ToneModels:
        """Reads the library in the folder of TONEX, which is Documents/IK Multimedia/TONEX.

        The folder is one of the machine this program runs on. Nothing in it is changed, and TONEX may be open.
        """
        with tempfile.TemporaryDirectory() as copy:
            # SQLite would write beside the library to read it, and what was added last is in the second file.
            shutil.copy(Path(folder, _LIBRARY), copy)
            with contextlib.suppress(FileNotFoundError):
                shutil.copy(Path(folder, _LIBRARY + "-wal"), copy)
            with contextlib.closing(sqlite3.connect(Path(copy, _LIBRARY))) as library:
                try:
                    rows = library.execute(f"SELECT {_COLUMNS} FROM ToneModels ORDER BY Tag_ModelName").fetchall()
                except sqlite3.DatabaseError as e:
                    raise ValueError(f"{os.fspath(folder)} has no library of TONEX as is known here: {e}") from None
        return cls([ToneModel(*(text or "" for text in row)) for row in rows])

    def __iter__(self) -> Iterator[ToneModel]:
        return iter(self._models)

    def __len__(self) -> int:
        return len(self._models)

    def __getitem__(self, name: str) -> ToneModel:
        """The tone model of this name or guid."""
        found = [model for model in self._models if name in (model.name, model.guid)]
        if not found:
            raise KeyError(f"TONEX has no tone model {name!r}; see search()")
        if len(found) > 1:
            raise KeyError(f"{len(found)} tone models are named {name!r}: give one of {[m.guid for m in found]}")
        return found[0]

    def search(self, *words: str) -> list[ToneModel]:
        """Those with all of the words somewhere in what is known of them, such as search("clean", "fender")."""

        def text(model: ToneModel) -> str:
            known = (model.name, model.category, model.amp, model.pedal, model.cabinet, model.description)
            return "\n".join(known).casefold()

        return [model for model in self._models if all(word.casefold() in text(model) for word in words)]
