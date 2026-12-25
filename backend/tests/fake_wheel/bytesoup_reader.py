"""A stand-in for the internal package bytesoup_reader, with the same functions and types.

Its files are JSON and not real ByteSoup files, so the tests cannot show that a real one is read:
    {"interfaces": [names], "hidden": [names], "samples": [[interface, time, data]], "cut": bool}
`hidden` have no reflection, as the log of the recorder. With "cut", the file ends with an error.
"""

import json
from types import SimpleNamespace

__version__ = "0.0.0"


class _Sample:
    def __init__(self, name, timestamp, number, data, lazy):
        self.interface_name, self.timestamp, self.sequence_number = name, timestamp, number
        self._data = data
        if not lazy:
            self.data = self.convert_to_py_datatypes()

    def convert_to_py_datatypes(self):
        if self._data == "unreadable":
            raise RuntimeError("unknown type")
        return self._data


class BytesoupReader:
    def __init__(self, path):
        with open(path, "rb") as f:
            content = f.read()
        try:
            self._file = json.loads(content)
        except ValueError as exc:
            raise RuntimeError("no ByteSoup header") from exc
        self._registered = set()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def list_interfaces(self):
        names = [x[0] for x in self._file["samples"]]
        return [
            SimpleNamespace(name=x, type_name="T", message_count=names.count(x))
            for x in self._file["interfaces"] + self._file.get("hidden", [])
        ]

    def get_class_reflections(self):
        if self._file.get("no_class_info"):
            raise RuntimeError("no ClassInfo")
        return dict.fromkeys(self._file["interfaces"])

    def register_interface(self, name):
        self._registered.add(name)

    def read_samples(self, data_mode="eager"):
        for i, (name, timestamp, data) in enumerate(self._file["samples"]):
            if name in self._registered:
                yield _Sample(name, timestamp, i, data, data_mode == "lazy")
        if self._file.get("cut"):
            raise RuntimeError("unexpected end of file")
