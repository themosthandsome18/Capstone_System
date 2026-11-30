// Sitio is no longer asked in any staff-app form (groupmate finding #5). No request sends a
// Sitio: an edit keeps the stored Sitio, and on a Barangay change the server clears it. A
// stored Sitio is still shown read-only when there is one.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_household_edit_preservation_test.dart'
    show field, pumpEdit, storedHousehold, submitEdit;

const sitioKeys = {'sitio', 'sitio_reference', 'sitio_source'};
const barangays = [
  BarangayItem(id: 11, name: 'Daungan'),
  BarangayItem(id: 22, name: 'Polo'),
];

Map<String, dynamic> withSitio([String sitio = '  Stored legacy Sitio  ']) => {
  ...storedHousehold(),
  'sitio': sitio,
  'sitio_reference': 5,
  'sitio_source': 'configured',
};

Finder sitioInputs() => find.byWidgetPredicate((widget) =>
    widget is SanitationSitioField ||
    (widget is DropdownTile && widget.label.contains('Sitio')) ||
    (widget is TextField && (widget.decoration?.labelText ?? '').contains('Sitio')));

MockClient recorder(List<http.Request> requests, Map<String, dynamic> Function() reply) =>
    MockClient((request) async {
      if (request.method == 'GET' && request.url.path.endsWith('/front-photo/')) {
        return http.Response('{}', 404);
      }
      requests.add(request);
      return http.Response(jsonEncode(reply()), 200);
    });

Future<void> chooseBarangay(WidgetTester tester, String name) async {
  tester
      .widget<DropdownTile<String>>(find.byWidgetPredicate(
          (widget) => widget is DropdownTile<String> && widget.label == 'Barangay'))
      .onChanged(name);
  await tester.pump();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'local-test-token'}));

  testWidgets('the new household form has no Sitio input and asks for no Sitios', (tester) async {
    final requests = <http.Request>[];
    final client = recorder(requests, () => {'barangay_id': 11, 'rows': []});
    addTearDown(client.close);
    await http.runWithClient(() async {
      tester.view.physicalSize = const Size(1200, 5000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(home: HouseholdSurveyPage(
          api: const TourismApi(), barangays: barangays)));
      await tester.pump(const Duration(milliseconds: 100));
      expect(sitioInputs(), findsNothing);
      expect(find.textContaining('Sitio'), findsNothing);
    }, () => client);
    expect(requests.where((r) => r.url.path.contains('sitios')), isEmpty);
  });

  test('a new household request carries no Sitio key', () async {
    Map<String, dynamic>? sent;
    final client = MockClient((request) async {
      sent = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response('{"household_code":"HH-NEW"}', 201);
    });
    addTearDown(client.close);
    await http.runWithClient(() => const TourismApi().submitHouseholdSurvey(
          householdHead: 'Local Survey Household', barangay: 'Daungan', address: 'Test address',
          maleCount: 2, femaleCount: 3, toiletType: 'water_sealed', waterLevel: 'level_3',
          waterSource: 'MWSS', wasteDisposal: 'collected', latitude: '14.19', longitude: '121.73',
        ), () => client);
    expect(sent!.keys.toSet().intersection(sitioKeys), isEmpty);
  });

  testWidgets('editing a household with a stored Sitio shows it read-only and keeps it', (tester) async {
    final requests = <http.Request>[];
    final client = recorder(requests, withSitio);
    addTearDown(client.close);
    await http.runWithClient(() async {
      await pumpEdit(tester, withSitio());
      expect(sitioInputs(), findsNothing);
      expect(find.byKey(const ValueKey('household-saved-sitio')), findsOneWidget);
      expect(find.text('Sitio:   Stored legacy Sitio  '), findsOneWidget);
      await tester.enterText(field('Existing combined address'), 'Changed address');
      await submitEdit(tester);
    }, () => client);
    expect(jsonDecode(requests.single.body), {'address': 'Changed address'});
  });

  testWidgets('a Barangay change on a household sends no Sitio', (tester) async {
    final requests = <http.Request>[];
    final client = recorder(requests, withSitio);
    addTearDown(client.close);
    await http.runWithClient(() async {
      await pumpEdit(tester, withSitio());
      final other = SanitationBootstrap.fallback().barangays
          .map((item) => item.name).firstWhere((name) => name != 'Daungan');
      await chooseBarangay(tester, other);
      await submitEdit(tester);
      expect(jsonDecode(requests.single.body), {'barangay': other});
    }, () => client);
  });

  testWidgets('a household without a stored Sitio shows no Sitio line', (tester) async {
    await pumpEdit(tester, storedHousehold());
    expect(find.byKey(const ValueKey('household-saved-sitio')), findsNothing);
    expect(find.textContaining('Sitio'), findsNothing);
  });

  for (final household in [true, false]) {
    testWidgets('${household ? 'household' : 'establishment'} location repair has no Sitio input '
        'and a Barangay change sends only the Barangay', (tester) async {
      tester.view.physicalSize = const Size(1000, 4000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final writes = <http.Request>[];
      var saved = <String, dynamic>{
        'id': 71, 'household_head': 'SYNTHETIC household', 'business_name': 'SYNTHETIC establishment',
        'barangay': 'Daungan', 'address': 'Preserve complete address', 'latitude': 14.19,
        'longitude': 121.73, 'sitio': 'Legacy exact text', 'sitio_reference': null, 'sitio_source': 'manual',
      };
      final client = MockClient((request) async {
        expect(request.url.path.contains('sitios'), isFalse);
        if (request.method == 'PATCH') {
          writes.add(request);
          saved = {...saved, ...jsonDecode(request.body) as Map<String, dynamic>};
        }
        return http.Response(jsonEncode(saved), 200);
      });
      addTearDown(client.close);
      await http.runWithClient(() async {
        await tester.pumpWidget(MaterialApp(home: SavedSanitationLocationPage(
            api: const TourismApi(), recordId: 71, household: household, barangays: barangays)));
        await tester.pump(const Duration(milliseconds: 100));
        expect(sitioInputs(), findsNothing);
        expect(find.text('Sitio: Legacy exact text'), findsOneWidget);
        await chooseBarangay(tester, 'Polo');
        await tester.tap(find.text('Save Location'));
        await tester.pump(const Duration(milliseconds: 100));
        expect(find.text('Location saved.'), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
      }, () => client);
      expect(jsonDecode(writes.single.body), {'barangay': 'Polo'});
    });
  }
}
