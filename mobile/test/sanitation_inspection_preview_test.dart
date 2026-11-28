import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_inspection_checklist_test.dart' show FakeSanitationApi;
import 'sanitation_inspection_drafts_api_test.dart' show savedInspection;
import 'sanitation_inspection_workflow_test.dart' show mount, ConflictApi;
import 'sanitation_inspection_notes_test.dart'
    show toggleNote, noteField, noteText, FailedSaveApi, exactNote;

const proposedKey = ValueKey('inspection-status-preview');
Finder proposed(String label) => find.descendant(
  of: find.byKey(proposedKey), matching: find.text('Proposed result: $label'));

class PreviewApi extends FakeSanitationApi {
  PreviewApi({this.values = const [true, false], this.failure = false,
    this.invalid = false, this.base, this.names});
  final List<bool> values;
  final bool failure, invalid;
  final int? base;
  final List<String>? names;
  @override
  Future<SanitationRequirementState> fetchSanitationRequirementState(int id,
      {required String expectedSessionToken}) async {
    reads++;
    if (failure) throw Exception('Synthetic unavailable state');
    return lastState = SanitationRequirementState.fromJson({
      'establishment_id': id, 'base_inspection_id': base,
      'base_inspection_date': base == null ? null : '2026-11-19',
      'zero_requirements': invalid ? true : values.isEmpty,
      'requirements': [for (var i = 0; i < values.length; i++) {
        'requirement_id': 3 + i, 'name': names?[i] ?? ' Duplicate ',
        'from_base': base != null, 'is_complied': values[i],
      }],
    });
  }
}

Future<void> check(WidgetTester tester, int index) async {
  final row = find.byType(CheckboxListTile).at(index);
  await tester.ensureVisible(row);
  await tester.tap(row);
  await tester.pump();
}

Future<void> resume(WidgetTester tester) async {
  await tester.tap(find.text('Saved inspections'));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Resume Draft #30'));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({
    staffAuthTokenKey: 'test-session',
  }));

  for (final sample in [
    (values: [true, true], label: 'Good Standing', checked: 2, percent: 100),
    (values: [true, false], label: 'For Completion', checked: 1, percent: 50),
    (values: [false, false], label: 'Non-Compliant', checked: 0, percent: 0),
    (values: [true, false, true], label: 'For Completion', checked: 2, percent: 67),
  ]) {
    testWidgets('duplicate occurrences ${sample.values} propose ${sample.label}', (tester) async {
      final api = PreviewApi(values: sample.values);
      await mount(tester, api);
      expect(proposed(sample.label), findsOneWidget);
      expect(find.text('Completed: ${sample.checked} of ${sample.values.length} applicable requirements (${sample.percent}%).'), findsOneWidget);
      expect(find.text('Preview only. The server validates requirements and confirms the final result.'), findsOneWidget);
      expect(api.writes, 0);
    });
  }

  testWidgets('checkbox changes update immediately without requests or note resets', (tester) async {
    final api = FakeSanitationApi();
    await mount(tester, api);
    await toggleNote(tester, 'catalogue-3');
    await tester.enterText(noteField('catalogue-3'), exactNote);
    expect(proposed('For Completion'), findsOneWidget);
    await check(tester, 1);
    expect(proposed('Good Standing'), findsOneWidget);
    expect(noteText(tester, 'catalogue-3'), exactNote);
    expect(noteField('catalogue-3'), findsOneWidget);
    await check(tester, 0);
    expect(proposed('For Completion'), findsOneWidget);
    await check(tester, 1);
    expect(proposed('Non-Compliant'), findsOneWidget);
    expect(api.reads, 1);
    expect(api.writes, 0);
    expect(find.byType(DropdownButtonFormField<String>), findsNothing);
  });

  testWidgets('follow-up uses carried-forward rows, not establishment status', (tester) async {
    await mount(tester, PreviewApi(base: 9, values: [true, true]));
    expect(proposed('Good Standing'), findsOneWidget);
    expect(find.text('Completed: 2 of 2 applicable requirements (100%).'), findsOneWidget);
  });

  testWidgets('blank catalogue names do not propose Good Standing', (tester) async {
    await mount(tester, PreviewApi(values: [true], names: [' \n ' ]));
    expect(find.textContaining('Proposed result unavailable'), findsOneWidget);
    expect(proposed('Good Standing'), findsNothing);
  });

  testWidgets('newer finalized history invalidates an older requirement-state preview', (tester) async {
    final api = PreviewApi(base: 9, values: [true, true]);
    api.history.add(SanitationInspectionRecord.fromJson(savedInspection(draft: false, id: 10)
      ..['establishment'] = 702));
    await mount(tester, api);
    expect(find.textContaining('Proposed result unavailable'), findsOneWidget);
    expect(proposed('Good Standing'), findsNothing);
    expect(api.reads, 1);
    expect(api.writes, 0);
  });

  testWidgets('saved draft restores row multiplicity instead of stored draft status', (tester) async {
    final api = PreviewApi();
    api.history.add(SanitationInspectionRecord.fromJson(savedInspection(base: null, knownEmpty: true)
      ..['establishment'] = 702
      ..['status_after_inspection'] = 'good_standing'));
    await mount(tester, api);
    await resume(tester);
    expect(proposed('For Completion'), findsOneWidget);
    expect(find.text('Completed: 1 of 2 applicable requirements (50%).'), findsOneWidget);
    await check(tester, 1);
    expect(proposed('Good Standing'), findsOneWidget);
    await toggleNote(tester, 'saved-81');
    expect(noteText(tester, 'saved-81'), '  Exact note\nsecond line\n  ');
  });

  for (final state in ['empty', 'unavailable', 'invalid']) {
    testWidgets('$state state never proposes Good Standing', (tester) async {
      await mount(tester, PreviewApi(values: state == 'empty' ? [] : [true],
        failure: state == 'unavailable', invalid: state == 'invalid'));
      expect(proposed('Good Standing'), findsNothing);
      expect(find.byKey(proposedKey), findsOneWidget);
      expect(find.textContaining('Proposed result unavailable'), findsOneWidget);
      expect(find.textContaining('(100%)'), findsNothing);
    });
  }

  for (final issue in ['base', 'catalogue', 'missing row', 'surplus row', 'legacy']) {
    testWidgets('$issue draft evidence does not present an actionable result', (tester) async {
      final api = PreviewApi();
      final raw = savedInspection(base: null, knownEmpty: true, catalogue: issue != 'legacy')
        ..['establishment'] = 702;
      if (issue == 'base') { raw['base_inspection_id'] = 9; raw['base_inspection_known_empty'] = false; }
      if (issue == 'catalogue') { (raw['expected_requirement_catalogue'] as Map)['requirements'] = [[3, 'Renamed', true], [4, 'Duplicate', true]]; }
      if (issue == 'missing row') { (raw['checklist_items'] as List).removeLast(); }
      if (issue == 'surplus row') { (raw['checklist_items'] as List).add({'id': 83, 'requirement_name': 'Duplicate', 'is_complied': true, 'notes': ''}); }
      api.history.add(SanitationInspectionRecord.fromJson(raw));
      await mount(tester, api);
      await resume(tester);
      expect(find.textContaining('Proposed result unavailable'), findsOneWidget);
      expect(proposed('Good Standing'), findsNothing);
      expect(api.writes, 0);
    });
  }

  for (final code in ['inspection_state_changed', 'requirements_changed']) {
    testWidgets('$code invalidates preview and keeps note editors intact', (tester) async {
      final api = ConflictApi(code);
      await mount(tester, api);
      await toggleNote(tester, 'findings');
      await tester.enterText(noteField('findings'), exactNote);
      await toggleNote(tester, 'findings');
      await tester.tap(find.text('Submit Inspection'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Proposed result unavailable'), findsOneWidget);
      expect(proposed('Good Standing'), findsNothing);
      expect(noteField('findings'), findsNothing);
      await toggleNote(tester, 'findings');
      expect(noteText(tester, 'findings'), exactNote);
      expect(api.attempts, 1);
    });
  }

  testWidgets('uncertain save disables the proposal without clearing text', (tester) async {
    final api = FailedSaveApi();
    await mount(tester, api);
    await tester.tap(find.text('Save Draft'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Proposed result unavailable'), findsOneWidget);
    expect(api.attempts, 1);
  });

  testWidgets('finalized view shows server result rather than a new proposal', (tester) async {
    final api = PreviewApi();
    api.history.add(SanitationInspectionRecord.fromJson(savedInspection(draft: false)..['establishment'] = 702));
    await mount(tester, api);
    await tester.tap(find.text('Saved inspections'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('View #30'));
    await tester.pumpAndSettle();
    expect(find.text('Finalized — For Completion. Historical evidence is read-only.'), findsOneWidget);
    expect(find.byKey(proposedKey), findsNothing);
  });

  testWidgets('360px preview fits without changing notes or checkbox availability', (tester) async {
    await mount(tester, PreviewApi(), width: 360);
    expect(proposed('For Completion'), findsOneWidget);
    expect(tester.getRect(find.byKey(proposedKey)).width, lessThanOrEqualTo(360));
    await check(tester, 1);
    expect(proposed('Good Standing'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
