// Requirement notes on a NEW inspection: the form is pre-filled from the requirement state's
// `note`, the note is visible and removable at once, and the create request says the notes were
// shown (`notes_prefilled`), so the server keeps a removed note removed. Synthetic data only.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_inspection_checklist_test.dart' show FakeSanitationApi;
import 'sanitation_inspection_workflow_test.dart' show mount;

const carried = '  Carried note\nsecond line  ';
const noNoteKey = Object();

/// A requirement state whose rows carry `note` (or omit the key, like an older server), and the
/// real request code for create and save against a recording client.
class NoteApi extends FakeSanitationApi {
  NoteApi([this.first = carried, this.second]);
  final Object? first, second;
  final requests = <({String method, Map<String, dynamic> body})>[];

  @override
  Future<SanitationRequirementState> fetchSanitationRequirementState(int id,
      {required String expectedSessionToken}) async {
    Map<String, dynamic> row(int requirement, String name, bool complied, Object? note) => {
      'requirement_id': requirement, 'name': name, 'from_base': true, 'is_complied': complied,
      if (!identical(note, noNoteKey)) 'note': note,
    };
    return lastState = SanitationRequirementState.fromJson({
      'establishment_id': id, 'base_inspection_id': null, 'base_inspection_date': null,
      'zero_requirements': false,
      'requirements': [
        row(3, 'Water Potability Certificate', true, first),
        row(4, 'Health Certificate of Staff', false, second),
      ],
    });
  }

  Future<T> _wired<T>(Future<T> Function() call) => http.runWithClient(call, () => MockClient((request) async {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        requests.add((method: request.method, body: body));
        final rows = [
          for (final row in body['checklist_items'] as List)
            InspectionChecklistDraft(row['requirement_name'] as String, row['is_complied'] as bool,
                id: row['id'] as int?, notes: row['notes'] as String),
        ];
        final answer = result(702, rows, draft: body['is_draft'] as bool)
          ..['findings'] = body['findings'] ..['remarks'] = body['remarks'];
        return http.Response(jsonEncode(answer), request.method == 'POST' ? 201 : 200);
      }));

  @override
  Future<SanitationInspectionRecord> createSanitationInspectionDraft({required int establishmentId,
          required int? baseInspectionId, required String inspectionDate, required String nextDueDate,
          required String findings, required String remarks,
          required List<InspectionChecklistDraft> checklistItems, required String expectedSessionToken}) =>
      _wired(() async {
        final saved = await const TourismApi().createSanitationInspectionDraft(
            establishmentId: establishmentId, baseInspectionId: baseInspectionId,
            inspectionDate: inspectionDate, nextDueDate: nextDueDate, findings: findings, remarks: remarks,
            checklistItems: checklistItems, expectedSessionToken: expectedSessionToken);
        history.add(saved);
        return saved;
      });

  @override
  Future<SanitationInspectionRecord> saveSanitationInspectionDraft(SanitationInspectionRecord original,
          {String? inspectionDate, String? nextDueDate, String? findings, String? remarks,
          List<InspectionChecklistDraft>? checklistItems, bool finalize = false,
          required String expectedSessionToken}) =>
      _wired(() => const TourismApi().saveSanitationInspectionDraft(original,
          inspectionDate: inspectionDate, nextDueDate: nextDueDate, findings: findings, remarks: remarks,
          checklistItems: checklistItems, finalize: finalize, expectedSessionToken: expectedSessionToken));
}

Finder editor(String identity) => find.byWidgetPredicate((widget) {
      final key = widget.key;
      return key is ValueKey<String> && key.value.startsWith('inspection-note-') &&
          key.value.endsWith('-$identity');
    });
Finder inEditor(String identity, Finder matching) => find.descendant(of: editor(identity), matching: matching);
String noteText(WidgetTester tester, String identity) =>
    tester.widget<TextFormField>(inEditor(identity, find.byType(TextFormField))).controller!.text;
List<Object?> sentNotes(Map<String, dynamic> body) =>
    [for (final row in body['checklist_items'] as List) row['notes']];

Future<void> press(WidgetTester tester, String label) async {
  await tester.ensureVisible(find.text(label));
  await tester.tap(find.text(label));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'test-session'}));

  testWidgets('a new form shows the carried note without any tap; an item without one stays empty',
      (tester) async {
    await mount(tester, NoteApi());
    expect(noteText(tester, 'catalogue-3'), carried);
    expect(inEditor('catalogue-3', find.text('Has note')), findsOneWidget);
    expect(inEditor('catalogue-3', find.text('Hide note')), findsOneWidget);
    expect(inEditor('catalogue-4', find.byType(TextFormField)), findsNothing);
    expect(inEditor('catalogue-4', find.text('Add note')), findsOneWidget);
    expect(find.byType(TextFormField), findsOneWidget);
  });

  testWidgets('removing a prefilled note and saving sends a blank flagged as prefilled', (tester) async {
    final api = NoteApi();
    await mount(tester, api);
    await tester.enterText(inEditor('catalogue-3', find.byType(TextFormField)), '');
    await tester.pumpAndSettle();
    await press(tester, 'Save Draft');
    expect(api.requests.single.method, 'POST');
    expect(sentNotes(api.requests.single.body), ['', '']);
    expect(api.requests.single.body['notes_prefilled'], isTrue);
  });

  testWidgets('submitting sends the untouched note and flags the create only', (tester) async {
    final api = NoteApi();
    await mount(tester, api);
    await press(tester, 'Submit Inspection');
    expect(api.requests.map((r) => r.method), ['POST', 'PATCH']);
    expect(api.requests.first.body['notes_prefilled'], isTrue);
    expect(sentNotes(api.requests.first.body), [carried, '']);
    expect(api.requests.last.body['is_draft'], isFalse);
    expect(sentNotes(api.requests.last.body), [carried, '']);
    expect(api.requests.last.body.containsKey('notes_prefilled'), isFalse);
  });

  testWidgets('saving a saved draft again never sends the create-only flag', (tester) async {
    final api = NoteApi();
    await mount(tester, api);
    await press(tester, 'Save Draft');
    await press(tester, 'Save Draft');
    expect(api.requests.map((r) => r.method), ['POST', 'PATCH']);
    expect(api.requests.last.body.containsKey('notes_prefilled'), isFalse);
    // A saved draft keeps the earlier behaviour: its notes start collapsed.
    expect(find.byType(TextFormField), findsNothing);
    expect(inEditor('saved-81', find.text('Edit note')), findsOneWidget);
  });

  for (final (name, note) in [('without a note key (older server)', noNoteKey), ('with a null note', null)]) {
    testWidgets('a requirement state $name still works with empty notes', (tester) async {
      final api = NoteApi(note, note);
      await mount(tester, api);
      expect(find.byType(TextFormField), findsNothing);
      expect(find.text('Has note'), findsNothing);
      await press(tester, 'Save Draft');
      expect(sentNotes(api.requests.single.body), ['', '']);
    });
  }

  test('a note that is not text is refused rather than silently dropped', () async {
    await expectLater(
        NoteApi(7).fetchSanitationRequirementState(702, expectedSessionToken: 'test-session'),
        throwsFormatException);
  });
}
