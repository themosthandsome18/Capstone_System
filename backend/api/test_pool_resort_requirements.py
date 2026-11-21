"""Owner-approved Pool / Resort mapping: disposable data, additive only.

Run through backend.settings_default_users_test, never normal project settings.
The mapping is an owner decision, not independent Sanitation client approval.
"""
import importlib
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection, migrations, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryInspectionChecklistItem, SanitaryPermitRenewal, SanitaryRequirement,
    UserProfile,
)
from api.seed_data import (
    ADDITIONAL_SANITARY_REQUIREMENTS_BY_TYPE, STANDARD_SANITARY_REQUIREMENTS,
)


MODULE = "api.migrations.0080_pool_resort_requirements"
CANONICAL = "Resort / Picnic Ground"
TARGET = "Pool / Resort"
SIZES = ("sp", "large")
EXPECTED = STANDARD_SANITARY_REQUIREMENTS + ADDITIONAL_SANITARY_REQUIREMENTS_BY_TYPE[CANONICAL]


@override_settings(USE_SEED_DATA=False)
class PoolResortRequirementTests(TestCase):
    def setUp(self):
        self.canonical, _ = SanitaryBusinessType.objects.get_or_create(
            name=CANONICAL, defaults={"inspection_frequency": "annual"},
        )
        self.pool, _ = SanitaryBusinessType.objects.get_or_create(
            name=TARGET, defaults={"inspection_frequency": "monthly"},
        )
        self.pool.description = "Synthetic existing classification; do not replace"
        self.pool.save(update_fields=["description"])
        SanitaryRequirement.objects.filter(business_type__in=[self.canonical, self.pool]).delete()
        for size in SIZES:
            for name in EXPECTED:
                self.requirement(self.canonical, size, name)
        self.other = SanitaryBusinessType.objects.create(name="Synthetic other business")
        self.requirement(self.other, "sp", "Synthetic other requirement", required=False)

    def requirement(self, business_type, size, name, required=True):
        return SanitaryRequirement.objects.create(
            business_type=business_type, permit_size=size,
            requirement_name=name, is_required=required,
        )

    def apply_mapping(self, allow_missing=False):
        try:
            module = importlib.import_module(MODULE)
        except ModuleNotFoundError as error:
            if allow_missing and error.name == MODULE:
                return  # RED baseline: the old checkout provides no mapping.
            raise
        # This matches RunPython's transaction scope and historical-model API.
        with transaction.atomic():
            module.add_pool_resort_requirements(apps, SimpleNamespace(connection=connection))

    def catalogue(self, business_type):
        return {
            size: list(SanitaryRequirement.objects.filter(
                business_type=business_type, permit_size=size,
            ).order_by("id").values_list("requirement_name", "is_required"))
            for size in SIZES
        }

    def snapshot(self):
        return {
            model._meta.label: list(model.objects.order_by("pk").values())
            for model in (
                SanitaryBusinessType, SanitaryRequirement, SanitaryEstablishment,
                SanitaryInspection, SanitaryInspectionChecklistItem,
                SanitaryPermitRenewal, get_user_model(), UserProfile,
            )
        }

    def assert_aborts_without_writes(self):
        before = self.snapshot()
        with self.assertRaises(RuntimeError):
            self.apply_mapping()
        self.assertEqual(self.snapshot(), before)

    def test_pool_gets_same_eleven_requirements_for_both_sizes(self):
        self.apply_mapping(allow_missing=True)
        catalogue = self.catalogue(self.pool)
        for size in SIZES:
            self.assertEqual(sorted(catalogue[size]), sorted((name, True) for name in EXPECTED))
            self.assertEqual(len(catalogue[size]), 11)
            self.assertEqual(sorted(catalogue[size]), sorted(self.catalogue(self.canonical)[size]))

    def test_existing_requirement_ids_are_kept_and_repeat_adds_no_duplicates(self):
        retained = self.requirement(self.pool, "sp", EXPECTED[0])
        self.apply_mapping()
        first = list(SanitaryRequirement.objects.filter(business_type=self.pool).order_by("pk").values())
        self.apply_mapping()
        self.assertEqual(list(SanitaryRequirement.objects.filter(
            business_type=self.pool).order_by("pk").values()), first)
        self.assertEqual(len(first), 22)
        retained.refresh_from_db()
        self.assertEqual((retained.requirement_name, retained.is_required), (EXPECTED[0], True))

    def test_existing_inspection_history_ownership_and_renewal_are_unchanged(self):
        owner = get_user_model().objects.create_user(username="synthetic_pool_owner")
        UserProfile.objects.create(user=owner, role="establishment_owner")
        for size in SIZES:
            record = SanitaryEstablishment.objects.create(
                business_name="Synthetic existing pool " + size, owner_name="Synthetic owner",
                user=owner, business_type=self.pool, permit_size=size,
                barangay="Abo-abo", address="Synthetic address", remarks="Keep establishment remarks",
            )
            for is_draft in (True, False):
                inspection = SanitaryInspection.objects.create(
                    establishment=record, inspector_name="Synthetic recorded inspector",
                    inspection_date="2026-11-01", is_draft=is_draft,
                    findings="Keep recorded findings", remarks="Keep recorded remarks",
                    status_after_inspection="violation",
                )
                for complied in (False, True):
                    SanitaryInspectionChecklistItem.objects.create(
                        inspection=inspection, requirement_name=" Historical pool-only item ",
                        is_complied=complied, notes="  Keep exact historical note\nsecond line  ",
                    )
            SanitaryPermitRenewal.objects.create(
                renewal_id="synthetic-pool-" + size, establishment=record,
                permit_number="synthetic-permit-" + size, expiration_date="2026-12-31",
                submitted_requirements=["Historical pool-only item"], remarks="Keep renewal remarks",
            )
        before = self.snapshot()
        self.apply_mapping()
        after = self.snapshot()
        requirements_label = SanitaryRequirement._meta.label
        for label in before.keys() - {requirements_label}:
            self.assertEqual(after[label], before[label], label)
        existing_requirement_ids = {row["id"] for row in before[requirements_label]}
        self.assertEqual(
            [row for row in after[requirements_label] if row["id"] in existing_requirement_ids],
            before[requirements_label],
        )

    def test_other_catalogues_and_existing_type_attributes_are_unchanged(self):
        before = self.snapshot()
        self.apply_mapping()
        after = self.snapshot()
        self.assertEqual(after[SanitaryBusinessType._meta.label], before[SanitaryBusinessType._meta.label])
        for kind in (self.canonical, self.other):
            label = SanitaryRequirement._meta.label
            self.assertEqual([row for row in after[label] if row["business_type_id"] == kind.pk],
                             [row for row in before[label] if row["business_type_id"] == kind.pk])

    def test_absent_pool_type_is_added_without_reclassifying_other_types(self):
        self.pool.delete()
        before = list(SanitaryBusinessType.objects.order_by("pk").values())
        self.apply_mapping()
        pool = SanitaryBusinessType.objects.get(name=TARGET)
        self.assertEqual(SanitaryRequirement.objects.filter(business_type=pool).count(), 22)
        self.assertEqual(list(SanitaryBusinessType.objects.exclude(pk=pool.pk).order_by("pk").values()), before)

    def test_absent_canonical_uses_frozen_approved_requirements(self):
        self.canonical.delete()
        self.apply_mapping()
        self.assertFalse(SanitaryBusinessType.objects.filter(name=CANONICAL).exists())
        for size in SIZES:
            self.assertEqual(sorted(self.catalogue(self.pool)[size]), sorted((name, True) for name in EXPECTED))

    def test_wholly_empty_canonical_uses_frozen_approved_requirements(self):
        self.canonical.requirements.all().delete()
        self.apply_mapping()
        self.assertEqual(self.canonical.requirements.count(), 0)
        self.assertEqual(self.pool.requirements.count(), 22)

    def test_source_extra_name_aborts_before_inserts(self):
        self.requirement(self.canonical, "large", "Synthetic unexpected source item")
        self.assert_aborts_without_writes()

    def test_partial_source_size_aborts_before_inserts(self):
        self.canonical.requirements.filter(permit_size="large").delete()
        self.assert_aborts_without_writes()

    def test_source_required_flag_mismatch_aborts(self):
        self.canonical.requirements.filter(permit_size="large", requirement_name=EXPECTED[-1]).update(is_required=False)
        self.assert_aborts_without_writes()

    def test_target_extra_name_aborts_without_removing_it(self):
        self.requirement(self.pool, "large", "Synthetic custom pool requirement")
        self.assert_aborts_without_writes()

    def test_target_flag_mismatch_aborts_without_changing_it(self):
        self.requirement(self.pool, "large", EXPECTED[-1], required=False)
        self.assert_aborts_without_writes()

    def test_target_whitespace_name_conflict_aborts_without_renaming_it(self):
        self.requirement(self.pool, "large", " " + EXPECTED[-1] + " ")
        self.assert_aborts_without_writes()

    def test_existing_catalogue_api_exposes_actual_pool_rows_for_both_sizes(self):
        self.apply_mapping()
        user = get_user_model().objects.create_user(username="synthetic_pool_inspector")
        UserProfile.objects.create(user=user, role="sanitation")
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        response = client.get("/api/sanitation/business-types/")
        self.assertEqual(response.status_code, 200)
        pool = next(row for row in response.data if row["id"] == self.pool.pk)
        for size in SIZES:
            rows = [row for row in pool["requirements"] if row["permit_size"] == size]
            self.assertEqual(len(rows), 11)
            self.assertEqual(sorted(row["requirement_name"] for row in rows), sorted(EXPECTED))
            self.assertTrue(all(row["business_type"] == self.pool.pk for row in rows))

    def test_migration_dependency_and_reverse_are_non_destructive(self):
        module = importlib.import_module(MODULE)
        self.assertEqual(module.Migration.dependencies, [("api", "0079_login_admission_bucket")])
        self.assertEqual(len(module.Migration.operations), 1)
        operation = module.Migration.operations[0]
        self.assertIsInstance(operation, migrations.RunPython)
        self.assertIs(operation.reverse_code, migrations.RunPython.noop)
        self.apply_mapping()
        before = self.snapshot()
        operation.reverse_code(apps, SimpleNamespace(connection=connection))
        self.assertEqual(self.snapshot(), before)


@override_settings(USE_SEED_DATA=False)
class PoolResortMigrationUpgradeTests(TransactionTestCase):
    """Exercise the real 0079 -> 0080 graph on the disposable test database."""

    before = ("api", "0079_login_admission_bucket")
    after = ("api", "0080_pool_resort_requirements")

    def tearDown(self):
        # Restore the graph even after a failed assertion; reverse data is a no-op.
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_actual_upgrade_adds_catalogue_and_preserves_existing_history(self):
        executor = MigrationExecutor(connection)
        executor.migrate([self.before])
        old = executor.loader.project_state([self.before]).apps
        Type = old.get_model("api", "SanitaryBusinessType")
        Requirement = old.get_model("api", "SanitaryRequirement")
        Establishment = old.get_model("api", "SanitaryEstablishment")
        Inspection = old.get_model("api", "SanitaryInspection")
        Item = old.get_model("api", "SanitaryInspectionChecklistItem")
        Renewal = old.get_model("api", "SanitaryPermitRenewal")
        User = old.get_model("auth", "User")

        canonical, _ = Type.objects.get_or_create(name=CANONICAL)
        pool, _ = Type.objects.get_or_create(name=TARGET)
        # The test DB initially ran every migration. Restore an empty target as
        # it existed before 0080, without touching any historical observations.
        Requirement.objects.filter(business_type_id__in=[canonical.pk, pool.pk]).delete()
        for size in SIZES:
            for name in EXPECTED:
                Requirement.objects.create(business_type=canonical, permit_size=size,
                                           requirement_name=name, is_required=True)
        retained = Requirement.objects.create(
            business_type=pool, permit_size="sp", requirement_name=EXPECTED[0], is_required=True,
        )
        owner = User.objects.create(username="synthetic_graph_pool_owner")
        record = Establishment.objects.create(
            business_name="Synthetic graph pool", owner_name="Synthetic owner", user=owner,
            business_type=pool, permit_size="large", barangay="Abo-abo", address="Synthetic address",
            remarks="Preserve graph establishment remarks",
        )
        inspection = Inspection.objects.create(
            establishment=record, inspector_name="Synthetic historical graph inspector",
            inspection_date="2026-11-01", is_draft=True,
            status_after_inspection="for_completion", findings="Recorded graph finding",
            remarks="Recorded graph remarks",
        )
        for complied in (False, True):
            Item.objects.create(
                inspection=inspection, requirement_name=" Historical graph-only requirement ",
                is_complied=complied, notes="  Preserve graph note\nsecond line  ",
            )
        Renewal.objects.create(
            renewal_id="synthetic-graph-pool-renewal", establishment=record,
            permit_number="synthetic-graph-permit", expiration_date="2026-12-31",
            submitted_requirements=["Historical graph-only requirement"], remarks="Keep graph renewal",
        )
        labels = (
            ("api", "SanitaryBusinessType"), ("api", "SanitaryEstablishment"),
            ("api", "SanitaryInspection"), ("api", "SanitaryInspectionChecklistItem"),
            ("api", "SanitaryPermitRenewal"), ("auth", "User"),
        )
        snapshot = {
            label: list(old.get_model(*label).objects.order_by("pk").values()) for label in labels
        }
        requirements_before = list(Requirement.objects.order_by("pk").values())

        executor = MigrationExecutor(connection)
        executor.migrate([self.after])
        current = executor.loader.project_state([self.after]).apps
        for label in labels:
            self.assertEqual(list(current.get_model(*label).objects.order_by("pk").values()),
                             snapshot[label], str(label))
        current_requirements = current.get_model("api", "SanitaryRequirement")
        self.assertEqual(current_requirements.objects.filter(business_type_id=pool.pk).count(), 22)
        for size in SIZES:
            names = list(current_requirements.objects.filter(
                business_type_id=pool.pk, permit_size=size,
            ).values_list("requirement_name", flat=True))
            self.assertEqual(sorted(names), sorted(EXPECTED))
        existing_ids = [row["id"] for row in requirements_before]
        self.assertEqual(list(current_requirements.objects.filter(
            pk__in=existing_ids).order_by("pk").values()), requirements_before)
        self.assertTrue(current_requirements.objects.filter(pk=retained.pk,
                                                           requirement_name=EXPECTED[0]).exists())
