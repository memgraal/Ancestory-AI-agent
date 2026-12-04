"""Draft requests for historical records held by archives."""

from agents import function_tool

from ancestory.utils import is_http_url, read_rule


@function_tool
def draft_archive_request(
    person_name: str,
    record_type: str,
    locality: str,
    period: str,
    known_details: str | None = None,
    official_draft: str | None = None,
    official_template_url: str | None = None,
) -> str:
    """Draft a Russian-language request for a specific archival record.

    Args:
        person_name: Name of the person mentioned in the record.
        record_type: Type of record to request, such as a birth or
            marriage record.
        locality: Place associated with the record.
        period: Approximate year or range of years to search.
        known_details: Optional identifiers or source references already
            known.
        official_draft: Draft filled using the form on the archive's
            official website.
        official_template_url: Source URL of the official form used for
            the draft.
    """
    details = [
        person_name.strip(),
        record_type.strip(),
        locality.strip(),
        period.strip(),
    ]
    if not all(details):
        raise ValueError(
            "Для запроса укажите имя, тип записи, место и период."
        )
    person_name, record_type, locality, period = details

    official_draft = (official_draft or "").strip()
    if official_draft and is_http_url(official_template_url):
        return official_draft

    known_details = (known_details or "").strip()
    template = read_rule("archive_request.md")
    if not known_details:
        template = "\n".join(
            line
            for line in template.splitlines()
            if "{known_details}" not in line
        )
    return template.format(
        person_name=person_name,
        record_type=record_type,
        locality=locality,
        period=period,
        known_details=known_details,
    )
