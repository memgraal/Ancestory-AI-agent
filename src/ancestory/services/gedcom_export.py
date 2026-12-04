"""Save documented relationships as standalone GEDCOM files."""

from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from ancestory.constants import TEXT_ENCODING
from ancestory.gedcom.relationship import render_relationship
from ancestory.models import FamilyRelationship
from ancestory.utils import is_http_url


def _save_file(content: str, directory: Path) -> Path:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / f"relationship-{uuid4().hex}.ged"
    file = NamedTemporaryFile(
        mode="w", encoding=TEXT_ENCODING, dir=directory, delete=False
    )
    temporary_path = Path(file.name)
    try:
        with file:
            file.write(content)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return path


def export_relationships(
    relationships: Sequence[FamilyRelationship],
    directory: Path,
) -> list[Path]:
    """Write one GEDCOM file for each documented relationship."""
    files: list[Path] = []
    for relationship in relationships:
        if relationship.status != "documented":
            continue
        sources = [
            source
            for source in relationship.sources
            if source.locator or is_http_url(source.url)
        ]
        if sources:
            content = render_relationship(relationship, sources)
            files.append(_save_file(content, directory))
    return files
