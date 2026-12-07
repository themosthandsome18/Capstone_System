from django.contrib import admin
from django import forms
from django.db import router, transaction
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseForbidden

from .services.establishment_retention import ESTABLISHMENT_RETENTION_MESSAGE
from .services.establishment_archive import ESTABLISHMENT_ARCHIVED_MESSAGE
from .services.sanitation import lock_inspection_for_write
from .services.public_reporting import (
    PublicSubmissionDeletionProtected, RETENTION_MESSAGE, is_public_submission_digest,
)

from .models import (
    ActivityLog,
    Barangay,
    BoatType,
    Country,
    FeedbackEntry,
    HouseholdSanitationRecord,
    Itinerary,
    Province,
    Region,
    Resort,
    ResortMonthlyArrival,
    SanitaryBusinessType,
    SanitaryEstablishment,
    SanitaryInspection,
    SanitaryInspectionChecklistItem,
    SanitaryRequirement,
    TouristRecord,
    TouristStat,
    TravelMode,
    UserProfile,
    VisitPurpose,
)


@admin.register(Country, Region, Province, Itinerary, TravelMode, BoatType, VisitPurpose)
class NamedReferenceAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Resort)
class ResortAdmin(admin.ModelAdmin):
    list_display = (
        "resort_id",
        "resort_name",
        "type",
        "with_mayors_permit",
        "monthly_arrivals",
        "tourism_rating",
    )
    search_fields = ("resort_name", "location", "type")
    list_filter = ("type", "with_mayors_permit", "access")


@admin.register(FeedbackEntry)
class FeedbackEntryAdmin(admin.ModelAdmin):
    list_display = ("reviewer", "destination", "rating", "status", "date")
    search_fields = ("reviewer", "title", "message")
    list_filter = ("status", "rating", "destination", "date")


@admin.register(TouristRecord)
class TouristRecordAdmin(admin.ModelAdmin):
    list_display = (
        "survey_id",
        "full_name",
        "arrival_date",
        "total_visitors",
        "resort",
        "country",
        "region",
        "province",
        "status",
    )
    search_fields = (
        "survey_id",
        "full_name",
        "email",
        "contact_number",
        "country_of_origin",
        "parking_space",
    )
    list_filter = (
        "arrival_date",
        "country",
        "region",
        "province",
        "resort",
        "status",
        "consent_confirmed",
        "is_archived",
    )

    # A tourist record is never deleted, not even by a superuser: it is archived instead (see tourist_record_archive).
    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role")
    search_fields = ("user__username", "user__first_name", "user__last_name")
    list_filter = ("role",)


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "user",
        "module",
        "action",
        "record_type",
        "record_label",
    )
    search_fields = (
        "user__username",
        "record_type",
        "record_id",
        "record_label",
    )
    list_filter = ("module", "action", "created_at")
    readonly_fields = (
        "user",
        "module",
        "action",
        "record_type",
        "record_id",
        "record_label",
        "created_at",
    )

    def delete_view(self, request, object_id, extra_context=None):
        obj = self.get_object(request, object_id)
        if (obj is not None and super().has_delete_permission(request, obj)
                and is_public_submission_digest(obj)):
            return HttpResponseForbidden(RETENTION_MESSAGE)
        return super().delete_view(request, object_id, extra_context)

    def get_deleted_objects(self, objs, request):
        deletable, counts, permissions, protected = super().get_deleted_objects(objs, request)
        if any(is_public_submission_digest(obj) for obj in objs):
            protected.append(RETENTION_MESSAGE)
        return deletable, counts, permissions, protected

    def delete_model(self, request, obj):
        try:
            super().delete_model(request, obj)
        except PublicSubmissionDeletionProtected as error:
            raise PermissionDenied(RETENTION_MESSAGE) from error

    def delete_queryset(self, request, queryset):
        try:
            super().delete_queryset(request, queryset)
        except PublicSubmissionDeletionProtected as error:
            raise PermissionDenied(RETENTION_MESSAGE) from error


@admin.register(Barangay)
class BarangayAdmin(admin.ModelAdmin):
    list_display = ("name", "municipality", "province", "display_order", "is_active")
    search_fields = ("name", "municipality", "province")
    list_filter = ("is_active", "municipality", "province")


# =======================================================
# Sanitation
# =======================================================


@admin.register(SanitaryBusinessType)
class SanitaryBusinessTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "inspection_frequency")
    search_fields = ("name",)
    list_filter = ("inspection_frequency",)


@admin.register(SanitaryRequirement)
class SanitaryRequirementAdmin(admin.ModelAdmin):
    list_display = ("business_type", "permit_size", "requirement_name", "is_required")
    search_fields = ("requirement_name", "business_type__name")
    list_filter = ("business_type", "permit_size", "is_required")


class SanitaryEstablishmentAdminForm(forms.ModelForm):
    class Meta:
        model = SanitaryEstablishment
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk:
            using = self.instance._state.db
            with transaction.atomic(using=using):
                current = SanitaryEstablishment.objects.using(using).select_for_update().filter(pk=self.instance.pk).first()
                if current is not None and current.is_archived:
                    raise forms.ValidationError(ESTABLISHMENT_ARCHIVED_MESSAGE)
                if (current is not None and current.enforcement_stage == "suspension"
                        and "permit_status" in self.data
                        and self.data["permit_status"] != "suspended"):
                    raise forms.ValidationError(
                        "Lift a suspension from Establishment Records in the web app, with a reason."
                    )
        return cleaned


@admin.register(SanitaryEstablishment)
class SanitaryEstablishmentAdmin(admin.ModelAdmin):
    form = SanitaryEstablishmentAdminForm
    # The Tourism link is set only by the (future) explicit staff link workflow,
    # never by hand in admin, so it is shown read-only here.
    readonly_fields = ("compliance_status", "enforcement_stage", "tourism_resort", "tourism_linked_by", "tourism_linked_at",
                       "is_archived", "archived_at", "archived_by", "archive_reason")

    def save_model(self, request, obj, form, change):
        # Read-only UI alone is insufficient: ModelAdmin saves the entire form
        # instance, which may have been loaded before an inspection finalized.
        using = obj._state.db or router.db_for_write(type(obj), instance=obj)
        with transaction.atomic(using=using):
            if change:
                current = SanitaryEstablishment.objects.using(using).select_for_update().get(pk=obj.pk)
                if current.is_archived:
                    raise PermissionDenied(ESTABLISHMENT_ARCHIVED_MESSAGE)
                obj.compliance_status = current.compliance_status
            else:
                obj.compliance_status = SanitaryEstablishment._meta.get_field("compliance_status").get_default()
            super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False

    def delete_view(self, request, object_id, extra_context=None):
        if super().has_delete_permission(request):
            return HttpResponseForbidden(ESTABLISHMENT_RETENTION_MESSAGE)
        return super().delete_view(request, object_id, extra_context)

    def changelist_view(self, request, extra_context=None):
        if (request.method == "POST" and request.POST.get("action") == "delete_selected"
                and super().has_delete_permission(request)):
            return HttpResponseForbidden(ESTABLISHMENT_RETENTION_MESSAGE)
        return super().changelist_view(request, extra_context)

    def delete_model(self, request, obj):
        raise PermissionDenied(ESTABLISHMENT_RETENTION_MESSAGE)

    def delete_queryset(self, request, queryset):
        raise PermissionDenied(ESTABLISHMENT_RETENTION_MESSAGE)

    def get_readonly_fields(self, request, obj=None):
        if obj is not None and obj.enforcement_stage == "suspension":
            return self.readonly_fields + ("permit_status",)
        return self.readonly_fields

    list_display = (
        "business_name",
        "owner_name",
        "business_type",
        "permit_size",
        "barangay",
        "has_permit",
        "permit_status",
        "compliance_status",
    )
    search_fields = ("business_name", "owner_name", "barangay", "permit_number")
    list_filter = (
        "business_type",
        "permit_size",
        "barangay",
        "has_permit",
        "permit_status",
        "compliance_status",
    )


class FinalizedInspectionReadOnly:
    """A finalized inspection and its checklist rows can be viewed, not changed or deleted."""

    def is_finalized(self, obj):
        # Read the stored state: Django also passes objects already mutated by the posted form.
        return obj is not None and SanitaryInspection.objects.filter(
            pk=obj.pk, is_draft=False,
        ).exists()

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not self.is_finalized(obj)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and not self.is_finalized(obj)


class SanitaryInspectionChecklistItemInline(FinalizedInspectionReadOnly, admin.TabularInline):
    # For an inline, obj is the parent inspection.
    model = SanitaryInspectionChecklistItem
    extra = 0

    def has_add_permission(self, request, obj):
        return super().has_add_permission(request, obj) and not self.is_finalized(obj)


class InspectionDraftForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        if self.instance.pk:
            saved = SanitaryInspection.objects.get(pk=self.instance.pk)
            target = data.get("establishment")
            captured = (saved.base_inspection_id is not None or saved.base_inspection_known_empty
                        or saved.expected_requirement_catalogue is not None)
            if target and captured and target.pk != saved.establishment_id:
                self.add_error("establishment", "A captured draft cannot be reassigned. Record a new inspection.")
        return data


@admin.register(SanitaryInspection)
class SanitaryInspectionAdmin(FinalizedInspectionReadOnly, admin.ModelAdmin):
    form = InspectionDraftForm
    list_display = (
        "establishment",
        "inspector_name",
        "inspection_date",
        "next_due_date",
        "status_after_inspection",
        "is_draft",
    )
    search_fields = ("establishment__business_name", "inspector_name", "findings")
    list_filter = (
        "status_after_inspection",
        "inspection_date",
        "next_due_date",
        "is_draft",
    )
    inlines = [SanitaryInspectionChecklistItemInline]
    # Inspections are created and finalized only through the app endpoints.
    readonly_fields = ("is_draft",)

    def has_add_permission(self, request):
        return False

    def get_object(self, request, object_id, from_field=None):
        if request.method == "POST":
            # A concurrent finalization must not be overwritten by a stale form. The locks
            # last until the change/delete view's transaction ends.
            posted = request.POST.get("establishment", "")
            new_id = int(posted) if posted.isdecimal() and len(posted) < 19 else None
            with transaction.atomic():
                obj = super().get_object(request, object_id, from_field)
                if obj is not None:
                    obj = lock_inspection_for_write(obj.pk, new_id)
            return obj
        return super().get_object(request, object_id, from_field)


@admin.register(SanitaryInspectionChecklistItem)
class SanitaryInspectionChecklistItemAdmin(FinalizedInspectionReadOnly, admin.ModelAdmin):
    list_display = ("inspection", "requirement_name", "is_complied")
    search_fields = ("requirement_name", "inspection__establishment__business_name")
    list_filter = ("is_complied",)

    def is_finalized(self, obj):
        return obj is not None and SanitaryInspectionChecklistItem.objects.filter(
            pk=obj.pk, inspection__is_draft=False,
        ).exists()

    def get_object(self, request, object_id, from_field=None):
        if request.method == "POST":
            with transaction.atomic():
                obj = super().get_object(request, object_id, from_field)
                if obj is not None:
                    # Finalization takes these locks, so a row edit takes them as well.
                    lock_inspection_for_write(obj.inspection_id)
                    obj = super().get_object(request, object_id, from_field)
            return obj
        return super().get_object(request, object_id, from_field)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "inspection":
            kwargs["queryset"] = SanitaryInspection.objects.filter(is_draft=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(HouseholdSanitationRecord)
class HouseholdSanitationRecordAdmin(admin.ModelAdmin):
    list_display = (
        "household_code",
        "household_head",
        "barangay",
        "total_members",
        "toilet_type",
        "water_level",
        "waste_disposal",
        "status",
        "last_survey_date",
    )
    search_fields = (
        "household_code",
        "household_head",
        "barangay",
        "address",
    )
    list_filter = (
        "barangay",
        "toilet_type",
        "water_level",
        "waste_disposal",
        "status",
    )


@admin.register(ResortMonthlyArrival)
class ResortMonthlyArrivalAdmin(admin.ModelAdmin):
    list_display = ("resort", "year", "month", "total_arrivals")
    search_fields = ("resort__resort_name",)
    list_filter = ("year", "month", "resort")


admin.site.register(TouristStat)
