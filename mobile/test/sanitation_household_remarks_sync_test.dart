// Household remarks (groupmate finding #6), owner decision 2026-11-30: the client's 2026-09-28
// decision stands. The staff app has NO Remarks input; it shows the remarks entered on the web
// READ-ONLY (exact text and line breaks, nothing when empty) and never sends `remarks`, so a
// phone edit of other fields can never overwrite web remarks.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_household_edit_preservation_test.dart'
    show field, pumpEdit, storedHousehold, submitEdit;

const webRemarks = ' Web note: dog at the gate\n\nAsk for Aling Rosa.\ttab  ';

Map<String, dynamic> withRemarks([String remarks = webRemarks]) =>
    {...storedHousehold(), 'remarks': remarks};

Finder remarksText() => find.byKey(const ValueKey('household-remarks-text'));
Finder anyRemarksInput() => find.byWidgetPredicate((widget) =>
    (widget is AppTextField && widget.label.contains('Remarks')) ||
    (widget is TextField && (widget.decoration?.labelText ?? '').contains('Remarks')));

MockClient recorder(List<http.Request> requests, Map<String, dynamic> reply) =>
    MockClient((request) async {
      if (request.method == 'GET' && request.url.path.endsWith('/front-photo/')) {
        return http.Response('{}', 404);
      }
      requests.add(request);
      return http.Response(jsonEncode(reply), 200);
    });

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'local-test-token'}));

  test('the model keeps the exact remarks, outside the editable survey values', () {
    final item = HouseholdSanitationItem.fromJson(withRemarks());
    expect(item.remarks, webRemarks);
    expect(item.surveyValues!.containsKey('remarks'), isFalse);
    expect(HouseholdSanitationItem.fromJson(storedHousehold()).remarks, '');
    expect(HouseholdSanitationItem.fromJson({...storedHousehold(), 'remarks': null}).remarks, '');
  });

  testWidgets('the household profile shows web remarks exactly, read-only', (tester) async {
    await pumpEdit(tester, withRemarks());
    expect(remarksText(), findsOneWidget);
    expect(tester.widget<Text>(remarksText()).data, webRemarks);
    expect(find.text('Remarks (from the web, read-only)'), findsOneWidget);
    expect(find.descendant(of: find.byKey(const ValueKey('household-remarks-readonly')),
        matching: find.byType(EditableText)), findsNothing);
    expect(anyRemarksInput(), findsNothing);
  });

  testWidgets('no remarks: nothing is shown', (tester) async {
    for (final stored in [withRemarks(''), withRemarks('  \n '), storedHousehold()]) {
      await pumpEdit(tester, stored);
      expect(find.byKey(const ValueKey('household-remarks-readonly')), findsNothing);
      expect(find.textContaining('Remarks'), findsNothing);
    }
  });

  testWidgets('the new household form has no Remarks input and no remarks block', (tester) async {
    tester.view.physicalSize = const Size(1200, 5000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(home: HouseholdSurveyPage(
        api: const TourismApi(), barangays: SanitationBootstrap.fallback().barangays)));
    await tester.pump();
    expect(anyRemarksInput(), findsNothing);
    expect(find.textContaining('Remarks'), findsNothing);
  });

  testWidgets('an edit of other fields never sends remarks', (tester) async {
    final requests = <http.Request>[];
    final client = recorder(requests, withRemarks());
    addTearDown(client.close);
    await http.runWithClient(() async {
      await pumpEdit(tester, withRemarks());
      await tester.enterText(field('Existing combined address'), 'Changed address');
      await tester.enterText(field('Household head'), 'Changed head');
      await submitEdit(tester);
    }, () => client);
    expect(requests.single.method, 'PATCH');
    final body = jsonDecode(requests.single.body) as Map<String, dynamic>;
    expect(body.containsKey('remarks'), isFalse);
    expect(body.containsKey('expected_remarks'), isFalse);
    expect(body.keys.toSet(), {'address', 'household_head'});
  });

  test('the API update path drops remarks even if the stored record had them', () async {
    Map<String, dynamic>? sent;
    final client = MockClient((request) async {
      sent = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response(jsonEncode(withRemarks()), 200);
    });
    addTearDown(client.close);
    final stored = withRemarks();
    await http.runWithClient(() => const TourismApi().submitHouseholdSurvey(
          expectedSessionToken: 'local-test-token',
          originalHousehold: HouseholdSanitationItem.fromJson(stored),
          householdCode: stored['household_code'] as String,
          householdHead: 'Changed head', barangay: stored['barangay'] as String,
          address: stored['address'] as String, maleCount: 7, femaleCount: 0,
          toiletType: 'pour_flush', septicTankType: 'vault_sealed', waterLevel: 'level_2',
          waterSource: 'Spring', wasteDisposal: 'composted',
          latitude: '${stored['latitude']}', longitude: '${stored['longitude']}',
        ), () => client);
    expect(sent, {'household_head': 'Changed head'});
  });
}
