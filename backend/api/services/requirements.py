"""Which requirements apply to an establishment today, and how rows match them: one definition of each."""

from collections import deque
from typing import NamedTuple

from ..models import SanitaryRequirement


def current_requirement_catalogue(establishment):
    """The establishment's business type and permit size, exactly; no other-size fallback.

    In catalogue order. Match rows to it only with match_rows_to_catalogue().
    (A module of its own: serializers cannot import services.sanitation, which imports them.)
    """
    return SanitaryRequirement.objects.filter(
        business_type_id=establishment.business_type_id,
        permit_size=establishment.permit_size,
    )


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
