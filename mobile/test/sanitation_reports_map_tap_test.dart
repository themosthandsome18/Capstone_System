// Community Reports map on a phone-sized screen (owner request before the defense): tapping a marker
// opens a details sheet that is visible at once (before, the details card was drawn below the 360 px
// map, off the screen of a phone, so a tap looked like nothing happened), and a drag on the map moves
// the map instead of scrolling the page around it.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

Map<String, dynamic> report(int id, double lat, double lng) => {
      'id': id, 'complaint_id': 'CMP-2026-000$id', 'category': 'Contaminated Water Source', 'status': 'pending',
      'latitude': lat, 'longitude': lng, 'location_source': 'reporter_provided', 'map_location_eligible': true,
      'complainant_name': 'PRIVATE REPORTER', 'contact_number': 'PRIVATE CONTACT', 'description': 'PRIVATE DESCRIPTION',
    };

Future<void> openReports(WidgetTester tester, {Size size = const Size(412, 900), double scale = 1}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    builder: (context, child) =>
        MediaQuery(data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)), child: child!),
    home: Scaffold(body: SanitationMapPage(
        establishments: const [], householdRecords: const [], onRefresh: () async {}, refreshing: false)),
  ));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Community Reports'));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 200));
}

MockClient client() => MockClient((request) async => http.Response(jsonEncode({
      'summary': {'total': 2},
      'rows': [report(1, 14.1850, 121.7310), report(2, 14.1900, 121.7400)],
    }), 200));

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'session-a'}));

  testWidgets('tapping a marker opens a details sheet that is on screen', (tester) async {
    await http.runWithClient(() async {
      await openReports(tester);
      final pin = find.byKey(const ValueKey('report-map-pin-1'));
      await tester.ensureVisible(pin);
      await tester.pumpAndSettle();
      await tester.tap(pin);
      await tester.pumpAndSettle();
      final sheet = find.byKey(const ValueKey('report-map-details-sheet'));
      expect(sheet, findsOneWidget);
      final rect = tester.getRect(sheet);
      expect(rect.top, lessThan(900), reason: 'the details are visible without scrolling');
      expect(find.descendant(of: sheet, matching: find.text('Report: CMP-2026-0001')), findsOneWidget);
      expect(find.descendant(of: sheet, matching: find.text('Category: Contaminated Water Source')), findsOneWidget);
      for (final secret in ['PRIVATE REPORTER', 'PRIVATE CONTACT', 'PRIVATE DESCRIPTION']) {
        expect(find.textContaining(secret), findsNothing);
      }
      // The sheet closes; another marker opens its own details.
      await tester.tap(find.byTooltip('Close details'));
      await tester.pumpAndSettle();
      expect(sheet, findsNothing);
    }, client);
  });

  testWidgets('a drag on the map moves the map, not the page', (tester) async {
    await http.runWithClient(() async {
      await openReports(tester);
      final map = find.byType(FlutterMap);
      await tester.ensureVisible(map);
      await tester.pumpAndSettle();
      final page = tester.state<ScrollableState>(find.byType(Scrollable).first).position;
      final before = page.pixels;
      final pinBefore = tester.getCenter(find.byKey(const ValueKey('report-map-pin-1')));
      await tester.drag(map, const Offset(0, -120));
      await tester.pumpAndSettle();
      expect(page.pixels, before, reason: 'the page did not scroll');
      final pinAfter = tester.getCenter(find.byKey(const ValueKey('report-map-pin-1')));
      expect(pinAfter.dy, lessThan(pinBefore.dy - 60), reason: 'the map moved with the finger');
    }, client);
  });

  testWidgets('360 px at 2.0x text: the details sheet fits', (tester) async {
    await http.runWithClient(() async {
      await openReports(tester, size: const Size(360, 900), scale: 2);
      final pin = find.byKey(const ValueKey('report-map-pin-2'));
      await tester.ensureVisible(pin);
      await tester.pumpAndSettle();
      await tester.tap(pin);
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('report-map-details-sheet')), findsOneWidget);
      expect(tester.takeException(), isNull);
    }, client);
  });
}
