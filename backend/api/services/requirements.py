"""Which requirements apply to an establishment today: the one definition."""

from ..models import SanitaryRequirement


def current_requirement_catalogue(establishment):
    """The establishment's business type and permit size, exactly; no other-size fallback.

    In catalogue order. Callers match names after strip(), case-sensitively, keeping repeats.
    (A module of its own: serializers cannot import services.sanitation, which imports them.)
    """
    return SanitaryRequirement.objects.filter(
        business_type_id=establishment.business_type_id,
        permit_size=establishment.permit_size,
    )
