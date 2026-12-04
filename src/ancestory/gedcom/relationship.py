"""Map people, kinship, and citations to a GEDCOM document."""

from collections.abc import Sequence

from gedcom.element.element import Element

from ancestory.gedcom.document import GedcomDocument, add_field, add_link
from ancestory.models import Citation, FamilyRelationship, Person
from ancestory.utils import is_http_url


def _add_individual(document: GedcomDocument, person: Person) -> Element:
    individual = document.add_record("INDI", id_prefix="I")
    name = person.name.replace("/", "")
    if person.surname:
        surname = person.surname.replace("/", "")
        name = f"{name} /{surname}/"
    add_field(individual, "NAME", name)
    return individual


def _link_family_member(
    family: Element, person: Element, role: str
) -> Element:
    add_link(family, role, person)
    return add_link(person, "FAMC" if role == "CHIL" else "FAMS", family)


def _add_family_members(
    family: Element,
    person: Element,
    relative: Element,
    relationship: FamilyRelationship,
) -> None:
    relation = relationship.relation
    if relation in {"father", "mother"}:
        _link_family_member(
            family, relative, "HUSB" if relation == "father" else "WIFE"
        )
        child_link = _link_family_member(family, person, "CHIL")
        if relationship.pedigree:
            add_field(child_link, "PEDI", relationship.pedigree)
    elif relation == "sibling":
        _link_family_member(family, person, "CHIL")
        _link_family_member(family, relative, "CHIL")
    else:
        husband, wife = (
            (relative, person) if relation == "husband" else (person, relative)
        )
        _link_family_member(family, husband, "HUSB")
        _link_family_member(family, wife, "WIFE")


def _add_citation(
    document: GedcomDocument, family: Element, source: Citation
) -> None:
    record = document.add_record("SOUR", id_prefix="S")
    add_field(record, "TITL", source.title)
    if source.url and is_http_url(source.url):
        add_field(record, "NOTE", source.url)
    citation = add_link(family, "SOUR", record)
    if source.locator:
        add_field(citation, "PAGE", source.locator)


def render_relationship(
    relationship: FamilyRelationship, sources: Sequence[Citation]
) -> str:
    document = GedcomDocument()
    person = _add_individual(document, relationship.person)
    relative = _add_individual(document, relationship.relative)
    family = document.add_record("FAM", id_prefix="F")
    _add_family_members(family, person, relative, relationship)
    for source in sources:
        _add_citation(document, family, source)
    document.add_record("TRLR")
    return document.render()
