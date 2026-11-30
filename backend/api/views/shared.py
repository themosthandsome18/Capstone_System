from django.db.models import Count
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from api.models import (
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_UPDATE,
    MODULE_SANITATION,
    MODULE_TOURISM,
    ROLE_ADMIN,
    ROLE_SANITATION,
    ROLE_TOURISM,
    ActivityLog,
    FeedbackEntry,
)
from api.permissions import get_user_role, module_required
from api.seeders import (
    ensure_initial_reference_data,
    ensure_initial_tourism_data,
)
from api.serializers import (
    ActivityLogSerializer,
    FeedbackEntrySerializer,
)
from api.services.tourism import (
    build_arrival_monitoring_payload,
    build_booking_management_payload,
    build_dashboard_payload,
    build_reference_tables_payload,
    build_reports_payload,
    get_reporting_years,
    read_tourism_theme,
)


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    return Response({"status": "ok"})


# Whose logs each staff role may read: its own module's, and the system admin's all of them (None = no cut). A role that is not a key here
# (the tourist, the establishment owner, one not defined yet) is refused: the default is no, not yes.
ACTIVITY_LOG_MODULES = {
    ROLE_ADMIN: None,
    ROLE_TOURISM: MODULE_TOURISM,
    ROLE_SANITATION: MODULE_SANITATION,
}


ACTIVITY_LOG_MAX_PAGE_SIZE = 100
ACTIVITY_LOG_DEFAULT_PAGE_SIZE = 10


def _whole_number(value, *, minimum, maximum):
    """A whole number written in plain digits within [minimum, maximum], else None."""
    if not isinstance(value, str) or not value.isdigit() or len(value) > 12:
        return None
    number = int(value)
    return number if minimum <= number <= maximum else None


def _paged_activity_logs(request, scoped, action_filter):
    """Optional server-side paging, used only when `page` or `page_size` is sent.

    `count` is the total after the action filter; `totals` counts create/update/delete over every log
    in the caller's scope (ignoring the action filter). A page past the end is an empty page.
    """
    params = request.query_params
    page = _whole_number(params.get("page", "1"), minimum=1, maximum=10**9)
    page_size = _whole_number(params.get("page_size", str(ACTIVITY_LOG_DEFAULT_PAGE_SIZE)),
                              minimum=1, maximum=ACTIVITY_LOG_MAX_PAGE_SIZE)
    errors = {}
    if page is None:
        errors["page"] = "Send a whole number of 1 or more."
    if page_size is None:
        errors["page_size"] = f"Send a whole number from 1 to {ACTIVITY_LOG_MAX_PAGE_SIZE}."
    if errors:
        return Response(errors, status=status.HTTP_400_BAD_REQUEST)

    totals = {ACTION_CREATE: 0, ACTION_UPDATE: 0, ACTION_DELETE: 0}
    for row in scoped.order_by().values("action").annotate(number=Count("id")):
        if row["action"] in totals:
            totals[row["action"]] = row["number"]

    filtered = scoped.filter(action=action_filter) if action_filter else scoped
    count = filtered.count()
    start = (page - 1) * page_size
    rows = filtered.order_by("-created_at", "-id")[start:start + page_size] if start < count else []
    return Response({
        "count": count,
        "page": page,
        "page_size": page_size,
        "results": ActivityLogSerializer(rows, many=True).data,
        "totals": totals,
    })


@api_view(["GET"])
def activity_log_list(request):
    role = get_user_role(request.user)

    if role not in ACTIVITY_LOG_MODULES:
        return Response(
            {"detail": "Only staff can read the activity logs."},
            status=status.HTTP_403_FORBIDDEN,
        )

    logs = ActivityLog.objects.select_related("user").all()

    own_module = ACTIVITY_LOG_MODULES[role]
    if own_module:
        logs = logs.filter(module=own_module)

    module_filter = request.query_params.get("module")
    action_filter = request.query_params.get("action")

    if module_filter:
        logs = logs.filter(module=module_filter)

    if "page" in request.query_params or "page_size" in request.query_params:
        return _paged_activity_logs(request, logs, action_filter)

    if action_filter:
        logs = logs.filter(action=action_filter)

    try:
        limit = min(int(request.query_params.get("limit", 100)), 250)
    except ValueError:
        limit = 100

    return Response(ActivityLogSerializer(logs[:limit], many=True).data)


@api_view(["GET"])
@module_required("tourism")
def bootstrap_data(request):
    from api.views.tourism import auto_update_no_show_bookings
    ensure_initial_tourism_data()
    auto_update_no_show_bookings()

    return Response(
        {
            "referenceTables": build_reference_tables_payload(request=request),
            "touristRecords": [],
            "bookingManagement": build_booking_management_payload(),
            "feedbackEntries": FeedbackEntrySerializer(
                FeedbackEntry.objects.select_related("destination").all(),
                many=True,
            ).data,
            "arrivalMonitoring": build_arrival_monitoring_payload(),
            "dashboardData": build_dashboard_payload(),
            "reportData": build_reports_payload({"include_questions": True}),
            # The years every year filter offers: years with records, plus this year.
            "reportingYears": get_reporting_years(),
            "theme": read_tourism_theme(),
        }
    )


@api_view(["GET"])
@module_required("tourism")
def reference_tables(request):
    ensure_initial_reference_data()
    return Response(build_reference_tables_payload(request=request))
