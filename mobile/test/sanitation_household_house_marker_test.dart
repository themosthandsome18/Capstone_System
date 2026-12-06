// Household map pins are small coloured houses, as on the web map: on the GIS Map Households tab
// (with its legend) and on the household profile's map. Establishment pins are unchanged.
// The house widget is found by its type name, so these tests compile against the old pin too.
// Synthetic data only; every test goes through the real staff shell.
import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:latlong2/latlong.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_household_access_photo_test.dart' show setView, settle;
import 'sanitation_household_map_card_test.dart'
    show MapServer, card, openHouseholdMap, pin, pinned, tapPin;
import 'sanitation_household_profile_test.dart' show ProfileServer, household, profile, withProfile;
import 'sanitation_staff_bootstrap_test.dart' show FakeStaffApi;

const token = 'local-test-token';
const red = Color(0xFFDC2626), orange = Color(0xFFF59E0B), green = Color(0xFF16A34A), grey = Color(0xFF64748B);

final records = [
  pinned(71, 'HH-A', 'Alpha family', 121.700, {'status': 'good_standing'}),
  pinned(72, 'HH-B', 'Bravo family', 121.725, {'status': 'violation'}),
  pinned(73, 'HH-C', 'Charlie family', 121.750, {'status': 'for_completion'}),
  pinned(74, 'HH-D', 'Delta family', 121.775, {'status': ''}),
];

bool isHouse(Widget widget) => widget is HouseMarker;
Finder houses([Finder? within]) => within == null
    ? find.byWidgetPredicate(isHouse)
    : find.descendant(of: within, matching: find.byWidgetPredicate(isHouse));
Color colourOf(WidgetTester tester, Finder house) => (tester.widget(house) as dynamic).color as Color;
bool selectedOf(WidgetTester tester, Finder house) => (tester.widget(house) as dynamic).selected as bool;
Finder legendBox() => find
    .ancestor(of: find.text('Household GIS Status Legend'), matching: find.byType(Container))
    .first;

Future<void> withHouseholds(WidgetTester tester, Future<void> Function(FakeStaffApi) body) =>
    http.runWithClient(() async {
      final api = FakeStaffApi(staff: {'householdRecords': records});
      await openHouseholdMap(tester, api);
      await body(api);
    }, () => MapServer(photos: const {}).client);

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: token}));

  group('household pins on the Households tab', () {
    testWidgets('are houses in the household status colours, Unknown grey', (tester) async {
      await withHouseholds(tester, (_) async {
        expect(houses(pin('HH-A')), findsOneWidget);
        expect(colourOf(tester, houses(pin('HH-A'))), green);
        expect(colourOf(tester, houses(pin('HH-B'))), red);
        expect(colourOf(tester, houses(pin('HH-C'))), orange);
        expect(colourOf(tester, houses(pin('HH-D'))), grey);
        for (final code in ['HH-A', 'HH-B', 'HH-C', 'HH-D']) {
          expect(selectedOf(tester, houses(pin(code))), isFalse);
          expect(find.descendant(of: pin(code), matching: find.byType(MapPin)), findsNothing);
        }
        expect(tester.takeException(), isNull);
      });
    });

    testWidgets('have a hit area of at least 44 x 44', (tester) async {
      await withHouseholds(tester, (_) async {
        for (final code in ['HH-A', 'HH-B', 'HH-C', 'HH-D']) {
          final size = tester.getSize(pin(code));
          expect(size.width, greaterThanOrEqualTo(44), reason: code);
          expect(size.height, greaterThanOrEqualTo(44), reason: code);
          expect(tester.getSize(houses(pin(code))).width, lessThanOrEqualTo(size.width));
        }
      });
    });

    testWidgets('stand with the bottom centre of the house on the household location', (tester) async {
      await withHouseholds(tester, (_) async {
        final camera = MapCamera.of(tester.element(find.byType(MarkerLayer)));
        final mapTopLeft = tester.getTopLeft(find.byType(FlutterMap));
        for (final record in records) {
          final point = LatLng(record['latitude'] as double, record['longitude'] as double);
          final ground = tester.getRect(houses(pin(record['household_code'] as String))).bottomCenter - mapTopLeft;
          final expected = camera.getOffsetFromOrigin(point);
          expect(ground.dx, closeTo(expected.dx, 1.5), reason: '${record['household_code']} x');
          expect(ground.dy, closeTo(expected.dy, 1.5), reason: '${record['household_code']} y');
        }
      });
    });

    testWidgets('are named "<household head> — <status>" for assistive technology', (tester) async {
      final semantics = tester.ensureSemantics();
      await withHouseholds(tester, (_) async {
        expect(find.bySemanticsLabel('Alpha family — Good Standing'), findsOneWidget);
        expect(find.bySemanticsLabel('Bravo family — Needs Assistance'), findsOneWidget);
        expect(find.bySemanticsLabel('Charlie family — For Compliance'), findsOneWidget);
        expect(find.bySemanticsLabel('Delta family — Unknown status'), findsOneWidget);
      });
      semantics.dispose();
    });

    testWidgets('the tapped house is larger and ringed while its card is open, the others are not', (tester) async {
      await withHouseholds(tester, (_) async {
        final before = tester.getSize(houses(pin('HH-B')));
        await tapPin(tester, 'HH-B');
        expect(card(), findsOneWidget);
        expect(selectedOf(tester, houses(pin('HH-B'))), isTrue);
        final after = tester.getSize(houses(pin('HH-B')));
        expect(after.width, greaterThan(before.width));
        expect(after.height, greaterThan(before.height));
        for (final code in ['HH-A', 'HH-C', 'HH-D']) {
          expect(selectedOf(tester, houses(pin(code))), isFalse);
          expect(tester.getSize(houses(pin(code))), before);
        }
        // Still standing on its location, and still the right colour.
        expect(colourOf(tester, houses(pin('HH-B'))), red);
        final camera = MapCamera.of(tester.element(find.byType(MarkerLayer)));
        final ground = tester.getRect(houses(pin('HH-B'))).bottomCenter - tester.getTopLeft(find.byType(FlutterMap));
        expect(ground.dy, closeTo(camera.getOffsetFromOrigin(LatLng(14.205, 121.725)).dy, 1.5));
        // Another pin moves the selection; the map closes the card on an empty tap.
        await tapPin(tester, 'HH-A');
        expect(selectedOf(tester, houses(pin('HH-A'))), isTrue);
        expect(selectedOf(tester, houses(pin('HH-B'))), isFalse);
      });
    });

    testWidgets('the selected house is drawn above its neighbours', (tester) async {
      await withHouseholds(tester, (_) async {
        await tapPin(tester, 'HH-A');
        final layer = tester.widget<MarkerLayer>(find.byType(MarkerLayer));
        final keys = layer.markers.map((marker) {
          final tooltip = marker.child as Tooltip;
          return tooltip.message!;
        }).toList();
        expect(keys.last, startsWith('Alpha family'));
      });
    });

    testWidgets('the card still opens on a tap, and the profile from the card', (tester) async {
      final opened = <String>[];
      await http.runWithClient(() async {
        final api = FakeStaffApi(staff: {'householdRecords': records});
        await openHouseholdMap(tester, api);
        await tapPin(tester, 'HH-A');
        expect(card(), findsOneWidget);
        expect(find.descendant(of: card(), matching: find.text('Alpha family')), findsWidgets);
        await tester.tap(find.byKey(const ValueKey('household-map-card-open')));
        await settle(tester);
        opened.add(profile().evaluate().isEmpty ? 'none' : 'profile');
      }, () => MapServer(photos: const {}).client);
      expect(opened, ['profile']);
    });
  });

  group('the Households legend', () {
    testWidgets('shows the same small houses with their labels', (tester) async {
      await withHouseholds(tester, (_) async {
        final legend = legendBox();
        final inLegend = houses(legend);
        expect(inLegend, findsNWidgets(4));
        expect(inLegend.evaluate().map((e) => (e.widget as dynamic).color as Color),
            [green, orange, red, grey]);
        for (final label in ['Good Standing', 'For Compliance', 'Needs Assistance', 'Unknown status']) {
          expect(find.descendant(of: legend, matching: find.text(label)), findsOneWidget);
        }
        for (final house in inLegend.evaluate()) {
          expect((house.widget as dynamic).selected, isFalse);
        }
        expect(tester.getSize(inLegend.first).width, lessThan(24));
        expect(tester.takeException(), isNull);
      });
    });
  });

  group('the other map pins are unchanged', () {
    testWidgets('establishments are buildings, not houses or the round pin', (tester) async {
      setView(tester, const Size(430, 2600));
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: SanitationMapPage(
            establishments: [
              SanitationEstablishment.fromJson({
                'id': 1, 'business_name': 'Mapped establishment', 'barangay': 'Daungan',
                'latitude': 14.185, 'longitude': 121.731, 'compliance_status': 'good_standing',
              }),
            ],
            householdRecords: const [],
            onRefresh: () async {},
            refreshing: false,
          ),
        ),
      ));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('establishment-map-pin-1')).evaluate().single.widget.runtimeType.toString(), 'BuildingMarker');
      expect(find.byType(MapPin), findsNothing);
      expect(houses(), findsNothing);
      expect(find.text('Establishment GIS Status Legend'), findsOneWidget);
    });

    testWidgets('the Households tab shows no round household pin', (tester) async {
      await withHouseholds(tester, (_) async {
        expect(find.byType(MapPin), findsNothing);
      });
    });
  });

  group('the household profile map', () {
    testWidgets('has one house in the status colour on the recorded location', (tester) async {
      await withProfile(tester, ProfileServer(), household(), (_) async {
        final map = find.descendant(of: profile(), matching: find.byType(FlutterMap));
        expect(houses(map), findsOneWidget);
        expect(colourOf(tester, houses(map)), orange);
        expect(selectedOf(tester, houses(map)), isFalse);
        expect(find.descendant(of: map, matching: find.byType(MapPin)), findsNothing);
        expect(tester.takeException(), isNull);
      });
    });
  });
}
