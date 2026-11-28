import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_inspection_checklist_test.dart'
    show FakeSanitationApi, aquaStation, bootstrapWith, fishballCart;
import 'sanitation_inspection_drafts_api_test.dart' show savedInspection;
import 'sanitation_inspection_workflow_test.dart' show ConflictApi, mount;

Finder noteEditor(String identity) => find.byWidgetPredicate((widget) {
  final key = widget.key;
  return key is ValueKey<String> &&
      key.value.startsWith('inspection-note-') &&
      key.value.endsWith('-$identity');
});
Finder noteField(String identity) => find.descendant(
  of: noteEditor(identity),
  matching: find.byType(TextFormField),
);
Future<void> toggleNote(WidgetTester tester, String identity) async {
  final button = find.descendant(
    of: noteEditor(identity),
    matching: find.byType(TextButton),
  );
  await tester.ensureVisible(button);
  await tester.tap(button);
  await tester.pumpAndSettle();
}

String noteText(WidgetTester tester, String identity) =>
    tester.widget<TextFormField>(noteField(identity)).controller!.text;

const exactNote = '  Requirement note\n\tSecond line  \n  ';
const exactFindings = '\n  General findings\nKeep the ending.  ';
const exactRemarks = '  Follow-up instructions\n  ';

class FailedSaveApi extends FakeSanitationApi {
  int attempts = 0;
  @override
  Future<SanitationInspectionRecord> createSanitationInspectionDraft({
    required int establishmentId,
    required int? baseInspectionId,
    required String inspectionDate,
    required String nextDueDate,
    required String findings,
    required String remarks,
    required List<InspectionChecklistDraft> checklistItems,
    required String expectedSessionToken,
  }) async {
    attempts++;
    throw Exception('Synthetic network failure; acknowledgement unavailable');
  }
}

void main() {
  setUp(
    () => SharedPreferences.setMockInitialValues({
      staffAuthTokenKey: 'test-session',
    }),
  );

  testWidgets('expanded editors have distinct accessible field names', (
    tester,
  ) async {
    final semantics = tester.ensureSemantics();
    try {
      await mount(tester, FakeSanitationApi());
      await toggleNote(tester, 'catalogue-3');
      await toggleNote(tester, 'findings');
      expect(
        find.bySemanticsLabel('Note for Water Potability Certificate (item 1)'),
        findsOneWidget,
      );
      expect(
        find.bySemanticsLabel('Note for General Findings'),
        findsOneWidget,
      );
    } finally {
      semantics.dispose();
    }
  });

  testWidgets(
    'empty checklist and observation editors start collapsed without writes',
    (tester) async {
      final api = FakeSanitationApi();
      await mount(tester, api);
      expect(find.text('Inspection Observations'), findsOneWidget);
      expect(find.text('General Findings'), findsOneWidget);
      expect(find.text('Follow-up Instructions'), findsOneWidget);
      expect(find.byType(TextFormField), findsNothing);
      expect(find.text('Add note'), findsNWidgets(4));
      expect(api.reads, 1);
      expect(api.writes, 0);
    },
  );

  testWidgets(
    'independent expansion retains exact and whitespace-only values without requests',
    (tester) async {
      final api = FakeSanitationApi();
      await mount(tester, api);
      final checks = tester
          .widgetList<CheckboxListTile>(find.byType(CheckboxListTile))
          .map((r) => r.value)
          .toList();
      for (final entry in {
        'catalogue-3': exactNote,
        'findings': exactFindings,
        'remarks': ' \n\t  ',
      }.entries) {
        await toggleNote(tester, entry.key);
        await tester.enterText(noteField(entry.key), entry.value);
        await toggleNote(tester, entry.key);
        expect(noteField(entry.key), findsNothing);
        expect(
          find.descendant(
            of: noteEditor(entry.key),
            matching: find.text('Has note'),
          ),
          findsOneWidget,
        );
        await toggleNote(tester, entry.key);
        expect(noteText(tester, entry.key), entry.value);
        await toggleNote(tester, entry.key);
      }
      expect(noteField('catalogue-4'), findsNothing);
      expect(
        tester
            .widgetList<CheckboxListTile>(find.byType(CheckboxListTile))
            .map((r) => r.value),
        checks,
      );
      expect(api.reads, 1);
      expect(api.writes, 0);
    },
  );

  testWidgets(
    'collapsed values save and resume with exact observations and stable row IDs',
    (tester) async {
      final api = FakeSanitationApi();
      await mount(tester, api);
      for (final entry in {
        'catalogue-3': exactNote,
        'findings': exactFindings,
        'remarks': exactRemarks,
      }.entries) {
        await toggleNote(tester, entry.key);
        await tester.enterText(noteField(entry.key), entry.value);
        await toggleNote(tester, entry.key);
      }
      await tester.tap(find.text('Save Draft'));
      await tester.pumpAndSettle();
      expect(api.saved!.checklistItems.first.notes, exactNote);
      expect(api.saved!.findings, exactFindings);
      expect(api.saved!.remarks, exactRemarks);
      final ids = api.saved!.checklistItems.map((r) => r.id).toList();
      expect(find.byType(TextFormField), findsNothing);
      await tester.tap(find.text('Saved inspections'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Resume Draft #30'));
      await tester.pumpAndSettle();
      expect(find.byType(TextFormField), findsNothing);
      for (final entry in {
        'saved-81': exactNote,
        'findings': exactFindings,
        'remarks': exactRemarks,
      }.entries) {
        await toggleNote(tester, entry.key);
        expect(noteText(tester, entry.key), entry.value);
        await toggleNote(tester, entry.key);
      }
      expect(api.saved!.checklistItems.map((r) => r.id), ids);
    },
  );

  testWidgets(
    'duplicate names have independent saved-row editors and draft switches reset expansion',
    (tester) async {
      final api = FakeSanitationApi();
      api.history.addAll([
        SanitationInspectionRecord.fromJson(
          savedInspection()..['establishment'] = 702,
        ),
        SanitationInspectionRecord.fromJson(
          savedInspection(id: 31)
            ..['establishment'] = 702
            ..['findings'] = 'Other draft',
        ),
      ]);
      await mount(tester, api);
      await tester.tap(find.text('Saved inspections'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Resume Draft #30'));
      await tester.pumpAndSettle();
      expect(noteEditor('saved-81'), findsOneWidget);
      expect(noteEditor('saved-82'), findsOneWidget);
      await toggleNote(tester, 'saved-81');
      expect(noteText(tester, 'saved-81'), '  Exact note\nsecond line\n  ');
      expect(noteField('saved-82'), findsNothing);
      await toggleNote(tester, 'saved-82');
      expect(noteText(tester, 'saved-82'), ' second row ');
      await tester.tap(find.text('Saved inspections'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Resume Draft #31'));
      await tester.pumpAndSettle();
      expect(find.byType(TextFormField), findsNothing);
      await toggleNote(tester, 'findings');
      expect(noteText(tester, 'findings'), 'Other draft');
      expect(api.writes, 0);
    },
  );

  for (final code in ['inspection_state_changed', 'requirements_changed']) {
    testWidgets(
      '$code retains collapsed notes and observations and blocks retries',
      (tester) async {
        final api = ConflictApi(code);
        await mount(tester, api);
        for (final entry in {
          'catalogue-3': exactNote,
          'findings': exactFindings,
          'remarks': exactRemarks,
        }.entries) {
          await toggleNote(tester, entry.key);
          await tester.enterText(noteField(entry.key), entry.value);
          await toggleNote(tester, entry.key);
        }
        await tester.tap(find.text('Submit Inspection'));
        await tester.pumpAndSettle();
        expect(api.attempts, 1);
        final feedback = tester
            .widget<SelectableText>(
              find.byKey(const ValueKey('inspection-feedback')),
            )
            .data!;
        expect(feedback, contains('Copy unsaved notes before leaving'));
        expect(find.byType(TextFormField), findsNothing);
        for (final entry in {
          'saved-81': exactNote,
          'findings': exactFindings,
          'remarks': exactRemarks,
        }.entries) {
          await toggleNote(tester, entry.key);
          expect(noteText(tester, entry.key), entry.value);
        }
        expect(
          tester
              .widget<OutlinedButton>(
                find.widgetWithText(OutlinedButton, 'Save Draft'),
              )
              .onPressed,
          isNull,
        );
        await tester.pump(const Duration(minutes: 2));
        expect(api.attempts, 1);
      },
    );
  }

  testWidgets(
    'network failure retains collapsed input and never silently retries',
    (tester) async {
      final api = FailedSaveApi();
      await mount(tester, api);
      await toggleNote(tester, 'findings');
      await tester.enterText(noteField('findings'), exactFindings);
      await toggleNote(tester, 'findings');
      await tester.tap(find.text('Save Draft'));
      await tester.pumpAndSettle();
      expect(api.attempts, 1);
      await toggleNote(tester, 'findings');
      expect(noteText(tester, 'findings'), exactFindings);
      expect(find.text('Copy unsaved notes'), findsOneWidget);
      await tester.pump(const Duration(minutes: 2));
      expect(api.attempts, 1);
      expect(
        tester
            .widget<OutlinedButton>(
              find.widgetWithText(OutlinedButton, 'Save Draft'),
            )
            .onPressed,
        isNull,
      );
    },
  );

  testWidgets(
    '360px editors remain usable and an establishment switch clears visibility',
    (tester) async {
      final api = FakeSanitationApi();
      tester.view.physicalSize = const Size(360, 5000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final bootstrap = bootstrapWith(aquaStation);
      await tester.pumpWidget(
        MaterialApp(
          home: SanitationInspectionPage(
            api: api,
            bootstrap: SanitationBootstrap(
              businessTypes: bootstrap.businessTypes,
              establishments: [aquaStation, fishballCart],
              inspections: const [],
              complaints: const [],
              householdRecords: const [],
              barangays: const [],
              notifications: const [],
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await toggleNote(tester, 'findings');
      await tester.enterText(noteField('findings'), exactFindings);
      await toggleNote(tester, 'remarks');
      expect(tester.takeException(), isNull);
      await tester.ensureVisible(find.text('Aqua Station').first);
      await tester.tap(find.text('Aqua Station').first);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Fishball Cart').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Discard unsaved input'));
      await tester.pumpAndSettle();
      expect(find.byType(TextFormField), findsNothing);
      expect(find.text('Has note'), findsNothing);
      expect(api.writes, 0);
    },
  );
}
