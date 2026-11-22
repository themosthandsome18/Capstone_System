"""Which requirements apply to an establishment today, how rows match them, and the status that follows.

One definition of each.
"""

from collections import deque
from typing import NamedTuple

from rest_framework.exceptions import APIException

from ..models import (
    SANITARY_STATUS_FOR_COMPLETION,
    SANITARY_STATUS_GOOD,
    SANITARY_STATUS_VIOLATION,
    SanitaryRequirement,
)


def current_requirement_catalogue(establishment):
    """The establishment's business type and permit size, exactly; no other-size fallback.

    In catalogue order. Match rows to it only with match_rows_to_catalogue().
    (A module of its own: serializers cannot import services.sanitation, which imports them.)
    """
    return SanitaryRequirement.objects.filter(
        business_type_id=establishment.business_type_id,
        permit_size=establishment.permit_size,
    )


class RequirementsNotConfigured(APIException):
    # Not a ValidationError: a serializer would turn these strings into one-element lists,
    # and both clients display `detail` as it is. Raising also rolls the request back.
    status_code = 400

    def __init__(self, establishment):
        super().__init__({
            "code": "no_requirements_configured",
            "detail": (
                f"No sanitary requirements are configured for {establishment.business_type.name}. "
                "Ask the Sanitation Section to add them before finalizing this inspection."
            ),
        })


def requirement_names_for_finalization(establishment):
    """Today's catalogue names. An empty catalogue blocks finalization, whatever rows a draft holds."""
    names = list(current_requirement_catalogue(establishment).values_list(
        "requirement_name", flat=True
    ))
    if not names:
        raise RequirementsNotConfigured(establishment)
    return names


def ensure_requirements_configured(establishment):
    """A cheap gate for work that comes before validation (an upload); it does not read the list."""
    if not current_requirement_catalogue(establishment).exists():
        raise RequirementsNotConfigured(establishment)


class RequirementMatches(NamedTuple):
    matches: list  # For each catalogue name, in order: its row, or None (no row for it).
    unmatched: list  # The other rows (retired, unknown or surplus repeats), in their given order.


def match_rows_to_catalogue(catalogue, rows):
    """The one matching rule: by name after strip(), case-sensitive, repeats paired in row order.

    `catalogue` yields names. `rows` yields tuples that start with the name; pass saved
    rows in id order. Each row matches at most one catalogue name.
    """
    rows = list(rows)
    waiting = {}
    for index, row in enumerate(rows):
        waiting.setdefault(row[0].strip(), deque()).append(index)

    matches, used = [], set()
    for name in catalogue:
        same_name = waiting.get(name.strip())
        if same_name:
            index = same_name.popleft()
            used.add(index)
            matches.append(rows[index])
        else:
            matches.append(None)
    unmatched = [row for index, row in enumerate(rows) if index not in used]
    return RequirementMatches(matches, unmatched)


def compute_inspection_status(catalogue, rows):
    """The one inspection status rule. `rows` are (name, is_complied) tuples, in id order.

    All of today's requirements checked: good standing. Some: for completion. None: violation.
    A requirement without a row is unchecked; a row outside the catalogue never counts.
    """
    matches = match_rows_to_catalogue(catalogue, rows).matches
    if not matches:
        # Only a draft gets here (finalization is blocked): nothing is judged, only incomplete.
        return SANITARY_STATUS_FOR_COMPLETION
    checked = sum(1 for row in matches if row is not None and row[1])
    if checked == len(matches):
        return SANITARY_STATUS_GOOD
    return SANITARY_STATUS_FOR_COMPLETION if checked else SANITARY_STATUS_VIOLATION
