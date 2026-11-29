// Staff inspection screen: every note type is visible when a finalized inspection is viewed,
// and saved inspections that have notes say so in the list.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_inspection_checklist_test.dart' show FakeSanitationApi;
import 'sanitation_inspection_drafts_api_test.dart' show savedInspection;
import 'sanitation_inspection_workflow_test.dart' show mount;

Finder shownNote(String identity) => find.byKey(ValueKey('inspection-note-text-$identity'));

String shownText(WidgetTester tester, String identity) => tester.widget<Text>(shownNote(identity)).data!;

Future<void> openSaved(WidgetTester tester) async {
  await tester.tap(find.text('Saved inspections'));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'test-session'}));

  testWidgets('a finalized inspection shows findings, follow-up and requirement notes without tapping',
      (tester) async {
    final api = FakeSanitationApi();
    api.history.add(SanitationInspectionRecord.fromJson(savedInspection(draft: false)..['establishment'] = 702));
    await mount(tester, api);
    await openSaved(tester);
    await tester.tap(find.text('View #30'));
    await tester.pumpAndSettle();
    expect(shownText(tester, 'findings'), ' Exact findings\nsecond line ');
    expect(shownText(tester, 'remarks'), ' Exact remarks ');
    expect(shownText(tester, 'saved-81'), '  Exact note\nsecond line\n  ');
    expect(shownText(tester, 'saved-82'), ' second row ');
    // Read-only: nothing to edit, nothing written.
    expect(find.byType(TextFormField), findsNothing);
    expect(api.writes, 0);
  });

  testWidgets('a finalized inspection without a note says so instead of hiding the field', (tester) async {
    final api = FakeSanitationApi();
    final json = savedInspection(draft: false)
      ..['establishment'] = 702
      ..['findings'] = ''
      ..['remarks'] = '';
    for (final row in json['checklist_items'] as List) {
      (row as Map)['notes'] = '';
    }
    api.history.add(SanitationInspectionRecord.fromJson(json));
    await mount(tester, api);
    await openSaved(tester);
    await tester.tap(find.text('View #30'));
    await tester.pumpAndSettle();
    expect(shownText(tester, 'findings'), 'No note recorded.');
    expect(shownText(tester, 'remarks'), 'No note recorded.');
    expect(shownNote('saved-81'), findsNothing);
  });

  testWidgets('saved inspections with notes are marked in the list', (tester) async {
    final api = FakeSanitationApi();
    final silent = savedInspection(draft: false, id: 31)
      ..['establishment'] = 702
      ..['findings'] = ''
      ..['remarks'] = '';
    for (final row in silent['checklist_items'] as List) {
      (row as Map)['notes'] = '';
    }
    api.history.addAll([
      SanitationInspectionRecord.fromJson(savedInspection(draft: false)..['establishment'] = 702),
      SanitationInspectionRecord.fromJson(silent),
    ]);
    await mount(tester, api);
    await openSaved(tester);
    final noted = find.ancestor(of: find.text('View #30'), matching: find.byType(ListTile));
    final quiet = find.ancestor(of: find.text('View #31'), matching: find.byType(ListTile));
    expect(find.descendant(of: noted, matching: find.textContaining('Has notes')), findsOneWidget);
    expect(find.descendant(of: quiet, matching: find.textContaining('Has notes')), findsNothing);
  });

  testWidgets('drafts keep the collapsible editors', (tester) async {
    final api = FakeSanitationApi();
    api.history.add(SanitationInspectionRecord.fromJson(savedInspection()..['establishment'] = 702));
    await mount(tester, api);
    await openSaved(tester);
    await tester.tap(find.text('Resume Draft #30'));
    await tester.pumpAndSettle();
    expect(shownNote('findings'), findsNothing);
    expect(find.text('Has note'), findsWidgets);
  });
}
