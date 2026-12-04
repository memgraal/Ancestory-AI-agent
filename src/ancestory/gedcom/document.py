"""Build and serialize GEDCOM records with python-gedcom."""

from io import BytesIO, StringIO

from gedcom.element.element import Element
from gedcom.parser import Parser

from ancestory.constants import (
    GEDCOM_EXPORT_SOURCE,
    GEDCOM_MAX_LINE_BYTES,
    GEDCOM_VERSION,
    TEXT_ENCODING,
)


def _line_chunk(value: str, available_bytes: int) -> str:
    chunk = value.encode(TEXT_ENCODING)[:available_bytes].decode(
        TEXT_ENCODING, errors="ignore"
    )
    if len(chunk) == len(value):
        return chunk

    boundary = len(chunk)
    while boundary > 1:
        # Keep spaces and escaped @ intact at CONC breaks.
        trailing_at = boundary - len(value[:boundary].rstrip("@"))
        if (
            " " not in value[boundary - 1 : boundary + 1]
            and trailing_at % 2 == 0
        ):
            break
        boundary -= 1
    return value[:boundary]


def _append_element(
    parent: Element, tag: str, value: str = "", pointer: str = ""
) -> Element:
    level = parent.get_level() + 1
    element = parent.add_child_element(
        Element(level, pointer, tag, "", multi_line=False)
    )
    line = element
    while value:
        prefix_bytes = len(line.to_gedcom_string().encode(TEXT_ENCODING)) + 1
        chunk = _line_chunk(value, GEDCOM_MAX_LINE_BYTES - prefix_bytes)
        line.set_value(chunk)
        value = value[len(chunk) :]
        if value:
            line = element.add_child_element(
                Element(level + 1, "", "CONC", "", multi_line=False)
            )
    return element


def add_field(parent: Element, tag: str, value: str) -> Element:
    escaped = " ".join(value.split()).replace("@", "@@")
    return _append_element(parent, tag, escaped)


def add_link(parent: Element, tag: str, target: Element) -> Element:
    return _append_element(parent, tag, target.get_pointer())


class GedcomDocument:
    def __init__(self) -> None:
        self._parser = Parser()
        self._root = self._parser.get_root_element()
        self._record_counts: dict[str, int] = {}
        self._add_header()

    def add_record(self, tag: str, *, id_prefix: str = "") -> Element:
        pointer = ""
        if id_prefix:
            number = self._record_counts.get(id_prefix, 0) + 1
            self._record_counts[id_prefix] = number
            pointer = f"@{id_prefix}{number}@"
        return _append_element(self._root, tag, pointer=pointer)

    def _add_header(self) -> None:
        header = self.add_record("HEAD")
        submitter = self.add_record("SUBM", id_prefix="SUB")
        add_field(header, "SOUR", GEDCOM_EXPORT_SOURCE)
        add_link(header, "SUBM", submitter)
        standard = _append_element(header, "GEDC")
        add_field(standard, "VERS", GEDCOM_VERSION)
        add_field(standard, "FORM", "LINEAGE-LINKED")
        add_field(header, "CHAR", TEXT_ENCODING.upper())
        add_field(submitter, "NAME", GEDCOM_EXPORT_SOURCE)

    def render(self) -> str:
        with StringIO() as output:
            self._parser.save_gedcom(output)
            content = output.getvalue()
        Parser().parse(BytesIO(content.encode(TEXT_ENCODING)))
        return content
