"""Sanitation's read-only list of resorts registered in the Tourism System.

Phase 1 only: nothing here links, creates or changes a Resort or a Sanitation
establishment. Tourism registration is not a sanitary permit and says nothing
about sanitation compliance, so no Tourism permit/compliance field is exposed.
"""
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from api.models import Resort
from api.permissions import module_required


class SanitationTourismResortSerializer(serializers.ModelSerializer):
    """Explicit allowlist. Never add owner account, photos, ratings, arrivals,
    itinerary, the Mayor's-permit flag or anything from tourist records."""

    class Meta:
        model = Resort
        fields = ["resort_id", "resort_name", "type", "location", "is_active"]
        read_only_fields = fields


@api_view(["GET"])
@module_required("sanitation")
def sanitation_tourism_resort_list(request):
    # Import-made placeholders and the fallback bucket are not real resorts.
    # No reference seeding is triggered here: the Tourism seeder can add/delete resorts.
    resorts = Resort.objects.filter(is_placeholder=False, is_fallback=False)
    if request.query_params.get("include_inactive", "").strip().lower() != "true":
        resorts = resorts.filter(is_active=True)
    resorts = resorts.only(*SanitationTourismResortSerializer.Meta.fields).order_by("resort_name", "resort_id")
    return Response(SanitationTourismResortSerializer(resorts, many=True).data)
