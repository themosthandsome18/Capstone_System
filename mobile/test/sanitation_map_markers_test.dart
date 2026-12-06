// Establishments are coloured buildings and community reports coloured megaphones on the staff
// app's GIS map, like the web (and like the household HouseMarker); the assignment notice's map
// shows a megaphone. Colour rules are the app's own, unchanged. The marker widgets are found by type
// name, so these tests compile against the old round pin too. Synthetic data only.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:latlong2/latlong.dart';
import 'package:mauban_mobile_app/constants/colors.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_assignment_map_test.dart' show AssignmentApi, complaint, openAssignment;
import 'sanitation_reports_map_test.dart' show open, response, row;

Finder kind(String name, [Finder? within]) {
  final finder = find.byWidgetPredicate((widget) => widget.runtimeType.toString() == name);
  return within == null ? finder : find.descendant(of: within, matching: finder);
}

Color colourOf(WidgetTester tester, Finder marker) => (tester.widget(marker) as dynamic).color as Color;
bool selectedOf(WidgetTester tester, Finder marker) => (tester.widget(marker) as dynamic).selected as bool;

SanitationEstablishment shop(int id, String name, String status, double longitude) =>
    SanitationEstablishment.fromJson({
      'id': id, 'business_name': name, 'barangay': 'Daungan', 'latitude': 14.185, 'longitude': longitude,
      'compliance_status': status,
    });

final shops = [
  shop(1, 'Good store', 'good_standing', 121.690),
  shop(2, 'Upcoming store', 'upcoming', 121.710),
  shop(3, 'Completion store', 'for_completion', 121.730),
  shop(4, 'Violation store', 'violation', 121.750),
  shop(5, 'No permit store', 'no_permit', 121.770),
  shop(6, 'Never inspected store', 'not_yet_inspected', 121.790),
  shop(7, 'Strange store', 'something_new', 121.810),
];
const shopColours = {
  1: AppColors.green, 2: AppColors.amber, 3: Color(0xFFEF6C00), 4: Color(0xFFF44336), 5: Color(0xFF7B1FA2),
  6: AppColors.muted, 7: AppColors.muted,
};
const shopLabels = {
  1: 'Good store — Good Standing', 2: 'Upcoming store — Upcoming', 3: 'Completion store — For Completion',
  4: 'Violation store — Non-Compliant', 5: 'No permit store — No Permit',
  6: 'Never inspected store — Not Yet Inspected', 7: 'Strange store — something_new',
};

Future<void> pumpEstablishments(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1000, 3200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: SanitationMapPage(establishments: shops, householdRecords: const [], onRefresh: () async {}, refreshing: false),
    ),
  ));
  await tester.pumpAndSettle();
}

Finder building(int id) => find.byKey(ValueKey('establishment-map-pin-$id'));

/// The screen position of a map point, relative to the map widget.
Offset onScreen(WidgetTester tester, double latitude, double longitude) {
  final camera = MapCamera.of(tester.element(find.byType(MarkerLayer)));
  return camera.getOffsetFromOrigin(LatLng(latitude, longitude));
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({
        staffAuthTokenKey: 'session-a', staffAuthRoleKey: 'sanitation', staffAuthUsernameKey: 'synthetic-inspector',
      }));

  group('establishment pins', () {
    testWidgets('are buildings in the app\'s own status colours, grey for none or unknown', (tester) async {
      await pumpEstablishments(tester);
      for (final entry in shopColours.entries) {
        expect(building(entry.key).evaluate().single.widget.runtimeType.toString(), 'BuildingMarker', reason: 'store ${entry.key}');
        expect(colourOf(tester, building(entry.key)), entry.value, reason: 'store ${entry.key}');
        expect(selectedOf(tester, building(entry.key)), isFalse);
      }
      expect(find.byType(MapPin), findsNothing);
      expect(kind('HouseMarker'), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('sit in a 48 x 48 box, bottom-centre anchored exactly on the location', (tester) async {
      await pumpEstablishments(tester);
      final markers = tester.widget<MarkerLayer>(find.byType(MarkerLayer)).markers;
      expect(markers, hasLength(7));
      for (final marker in markers) {
        expect([marker.width, marker.height], [48, 48]);
        expect(marker.alignment, Alignment.topCenter);
      }
      final mapTopLeft = tester.getTopLeft(find.byType(FlutterMap));
      for (final shop in shops) {
        final ground = tester.getRect(building(shop.id)).bottomCenter - mapTopLeft;
        final expected = onScreen(tester, 14.185, shop.longitude!);
        expect(ground.dx, closeTo(expected.dx, 1.5), reason: shop.businessName);
        expect(ground.dy, closeTo(expected.dy, 1.5), reason: shop.businessName);
      }
    });

    testWidgets('are named "<name> — <status>" for assistive technology', (tester) async {
      final semantics = tester.ensureSemantics();
      await pumpEstablishments(tester);
      for (final label in shopLabels.values) {
        // The pin, and its Mapped Establishments card below the map (Fix #15) carry the same name.
        expect(find.bySemanticsLabel(label), findsNWidgets(2), reason: label);
      }
      semantics.dispose();
    });

    testWidgets('the legend shows the same buildings with their labels and colours', (tester) async {
      await pumpEstablishments(tester);
      for (final entry in sanitationEstablishmentMapStatuses.entries) {
        final item = find.byKey(ValueKey('establishment-map-legend-${entry.key}'));
        expect(kind('BuildingMarker', item), findsOneWidget, reason: entry.key);
        expect(colourOf(tester, kind('BuildingMarker', item)), entry.value.color, reason: entry.key);
        expect(find.descendant(of: item, matching: find.text(entry.value.label)), findsOneWidget);
        expect(find.descendant(of: item, matching: find.byType(Container)), findsNothing);
        expect(tester.getSize(kind('BuildingMarker', item)).width, lessThan(24));
      }
      final other = find.ancestor(of: find.text('Other / Unknown'), matching: find.byType(Row)).first;
      expect(colourOf(tester, kind('BuildingMarker', other)), AppColors.muted);
    });

    testWidgets('the Households tab still shows houses, and no building', (tester) async {
      tester.view.physicalSize = const Size(1000, 3200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: SanitationMapPage(
            establishments: shops,
            householdRecords: [
              HouseholdSanitationItem.fromJson({
                'id': 2, 'household_code': 'HH-MAP', 'household_head': 'Mapped household', 'barangay': 'Daungan',
                'status': 'violation', 'latitude': 14.186, 'longitude': 121.732,
              }),
            ],
            onRefresh: () async {},
            refreshing: false,
          ),
        ),
      ));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Households'));
      await tester.pumpAndSettle();
      expect(kind('HouseMarker', find.byKey(const ValueKey('household-map-pin-HH-MAP'))), findsOneWidget);
      expect(kind('BuildingMarker'), findsNothing);
      expect(kind('MegaphoneMarker'), findsNothing);
    });
  });

  group('community report pins', () {
    final rows = [
      {...row(1, lng: 121.700), 'status': 'pending'},
      {...row(2, lng: 121.720), 'status': 'investigating'},
      {...row(3, lng: 121.740), 'status': 'resolved'},
      {...row(4, lng: 121.760), 'status': 'rejected'},
      {...row(5, lng: 121.780), 'status': 'something_new'},
    ];
    const reportColours = {
      1: AppColors.amber, 2: Colors.blue, 3: AppColors.green, 4: AppColors.muted, 5: AppColors.muted,
    };
    const reportLabels = {
      1: 'REPORT-1 — Pending', 2: 'REPORT-2 — Investigating', 3: 'REPORT-3 — Resolved',
      4: 'REPORT-4 — Rejected', 5: 'REPORT-5 — Status unavailable',
    };
    Finder pin(int id) => find.byKey(ValueKey('report-map-pin-$id'));

    Future<void> withReports(WidgetTester tester, Future<void> Function() body) =>
        http.runWithClient(() async {
          await open(tester);
          // Fix #20: resolved reports are hidden by default; these tests look at every status's pin.
          final toggle = find.byKey(const ValueKey('report-map-show-resolved'));
          await tester.ensureVisible(toggle);
          await tester.tap(toggle);
          await tester.pumpAndSettle();
          await body();
        }, () => MockClient((_) async => response(rows)));

    testWidgets('are megaphones in the app\'s own status colours', (tester) async {
      await withReports(tester, () async {
        for (final entry in reportColours.entries) {
          expect(kind('MegaphoneMarker', pin(entry.key)), findsOneWidget, reason: 'report ${entry.key}');
          expect(colourOf(tester, kind('MegaphoneMarker', pin(entry.key))), entry.value, reason: 'report ${entry.key}');
          expect(selectedOf(tester, kind('MegaphoneMarker', pin(entry.key))), isFalse);
        }
        expect(find.byType(MapPin), findsNothing);
      });
    });

    testWidgets('keep a 48 x 48 hit area, bottom-centre anchored exactly on the location', (tester) async {
      await withReports(tester, () async {
        final markers = tester.widget<MarkerLayer>(find.byType(MarkerLayer)).markers;
        for (final marker in markers) {
          expect([marker.width, marker.height], [48, 48]);
          expect(marker.alignment, Alignment.topCenter);
        }
        final mapTopLeft = tester.getTopLeft(find.byType(FlutterMap));
        for (final id in reportColours.keys) {
          final size = tester.getSize(pin(id));
          expect(size.width, greaterThanOrEqualTo(44));
          expect(size.height, greaterThanOrEqualTo(44));
          final ground = tester.getRect(kind('MegaphoneMarker', pin(id))).bottomCenter - mapTopLeft;
          final expected = onScreen(tester, 14.185, 121.700 + (id - 1) * 0.02);
          expect(ground.dx, closeTo(expected.dx, 1.5), reason: 'report $id');
          expect(ground.dy, closeTo(expected.dy, 1.5), reason: 'report $id');
        }
      });
    });

    testWidgets('are named "<report id> — <status>", never with the reporter\'s name or phone number', (tester) async {
      final semantics = tester.ensureSemantics();
      await withReports(tester, () async {
        for (final label in reportLabels.values) {
          expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
        }
        expect(find.bySemanticsLabel(RegExp('PRIVATE')), findsNothing);
      });
      semantics.dispose();
    });

    testWidgets('a tap still opens the same details sheet; the chosen megaphone is larger, ringed and on top', (tester) async {
      await withReports(tester, () async {
        final before = tester.getSize(kind('MegaphoneMarker', pin(2)));
        await tester.tap(pin(2));
        await tester.pump();
        expect(find.byKey(const ValueKey('report-map-details-sheet')), findsOneWidget);
        expect(find.text('Report: REPORT-2'), findsOneWidget);
        expect(find.textContaining('PRIVATE'), findsNothing);
        expect(selectedOf(tester, kind('MegaphoneMarker', pin(2))), isTrue);
        final after = tester.getSize(kind('MegaphoneMarker', pin(2)));
        expect(after.width, greaterThan(before.width));
        expect(after.height, greaterThan(before.height));
        for (final id in [1, 3, 4, 5]) {
          expect(selectedOf(tester, kind('MegaphoneMarker', pin(id))), isFalse);
          expect(tester.getSize(kind('MegaphoneMarker', pin(id))), before);
        }
        final drawn = kind('MegaphoneMarker', find.byType(MarkerLayer)).evaluate().map((e) => e.widget as dynamic).toList();
        expect(drawn.last.selected, isTrue);
        expect(drawn.where((marker) => marker.selected as bool), hasLength(1));
        // Closing the sheet un-selects it.
        await tester.tap(find.byTooltip('Close details'));
        await tester.pump();
        expect(selectedOf(tester, kind('MegaphoneMarker', pin(2))), isFalse);
      });
    });

    testWidgets('the legend shows megaphones with their labels and colours', (tester) async {
      await withReports(tester, () async {
        final legend = find.ancestor(of: find.text('Community Report GIS Status Legend'), matching: find.byType(Container)).first;
        final inLegend = kind('MegaphoneMarker', legend);
        expect(inLegend, findsNWidgets(4));
        expect(inLegend.evaluate().map((e) => (e.widget as dynamic).color as Color),
            [AppColors.amber, Colors.blue, AppColors.green, AppColors.muted]);
        for (final label in ['Pending', 'Investigating', 'Resolved', 'Rejected / Other']) {
          expect(find.descendant(of: legend, matching: find.text(label)), findsOneWidget, reason: label);
        }
        expect(tester.takeException(), isNull);
      });
    });
  });

  group('the assignment notice map', () {
    testWidgets('shows a megaphone, in the assignment colour, standing on the location', (tester) async {
      await openAssignment(tester, AssignmentApi(rows: [complaint()]));
      final pin = find.byKey(const ValueKey('assignment-map-pin'));
      expect(pin, findsOneWidget);
      expect(pin.evaluate().single.widget.runtimeType.toString(), 'MegaphoneMarker');
      expect(colourOf(tester, pin), const Color(0xFFB45309));
      expect(find.byType(MapPin), findsNothing);
      final ground = tester.getRect(pin).bottomCenter;
      final centre = tester.getCenter(find.byType(FlutterMap));
      expect(ground.dx, closeTo(centre.dx, 1.5));
      expect(ground.dy, closeTo(centre.dy, 1.5));
    });
  });
}
