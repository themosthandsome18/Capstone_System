// GIS Map → Households: a pin opens a details card over the map; the card (and the "Mapped
// Households" cards) open the read-only Household Profile. Synthetic data only.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'household_front_photo_test.dart' show photoBytes;
import 'sanitation_household_access_photo_test.dart' show setView, settle, tapAndSettle;
import 'sanitation_household_edit_preservation_test.dart' show storedHousehold;
import 'sanitation_staff_bootstrap_test.dart' show FakeStaffApi, pumpShell;

const token = 'local-test-token';

Map<String, dynamic> pinned(int id, String code, String head, double longitude,
        [Map<String, dynamic> changes = const {}]) =>
    {...storedHousehold(), 'id': id, 'household_code': code, 'household_head': head,
      'latitude': 14.205, 'longitude': longitude, 'house_number': 'Lot $id', ...changes};

final alpha = pinned(71, 'HH-A', 'Alpha family', 121.710, {'status': 'good_standing'});
final bravo = pinned(72, 'HH-B', 'Bravo family', 121.752, {'status': 'violation', 'house_number': '',
  'male_count': 1, 'female_count': 2, 'last_survey_date': ''});

/// Record and photo endpoints for the two households; every request is recorded.
class MapServer {
  MapServer({this.photos = const {71}, this.photoStatus = 404});
  final Set<int> photos;
  final int photoStatus;
  final requests = <http.Request>[];

  int photoReads(int id) =>
      requests.where((r) => r.url.path == '/api/households/records/$id/front-photo/').length;
  Iterable<String> get photoPaths =>
      requests.map((r) => r.url.path).where((path) => path.endsWith('/front-photo/'));

  MockClient get client => MockClient((request) async {
        final path = request.url.path;
        if (path == '/api/notifications/') return http.Response('{"results": []}', 200);
        requests.add(request);
        final photo = RegExp(r'^/api/households/records/(\d+)/front-photo/$').firstMatch(path);
        if (photo != null) {
          return photos.contains(int.parse(photo[1]!))
              ? http.Response.bytes(photoBytes, 200, headers: {'content-type': 'image/png'})
              : http.Response('{"detail":"Unavailable."}', photoStatus);
        }
        final record = RegExp(r'^/api/households/records/(\d+)/$').firstMatch(path);
        if (record != null) return http.Response(jsonEncode(record[1] == '71' ? alpha : bravo), 200);
        return http.Response('{"detail":"unexpected request"}', 599);
      });
}

Finder pin(String code) => find.byKey(ValueKey('household-map-pin-$code'));
Finder card() => find.byKey(const ValueKey('household-map-card'));
Finder inCard(String text) => find.descendant(of: card(), matching: find.text(text));
Finder openCard() => find.byKey(const ValueKey('household-map-card-open'));
Finder thumbnail() => find.descendant(of: card(), matching: find.bySemanticsLabel('House photo thumbnail'));
Finder placeholder() => find.descendant(of: card(), matching: find.byKey(const ValueKey('household-map-card-placeholder')));
Finder segment(String label) => find.descendant(
    of: find.byWidgetPredicate((w) => w is SegmentedButton), matching: find.text(label));

Future<void> openHouseholdMap(WidgetTester tester, FakeStaffApi api, {VoidCallback? onExpired}) async {
  await pumpShell(tester, api, onSessionExpired: onExpired);
  setView(tester, const Size(430, 2600));
  await tester.tap(find.byType(NavigationDestination).at(2));
  await tester.pumpAndSettle();
  await tester.tap(segment('Households'));
  await tester.pumpAndSettle();
}

Future<void> withMap(WidgetTester tester, MapServer server, Future<void> Function(FakeStaffApi) body,
        {VoidCallback? onExpired}) =>
    http.runWithClient(() async {
      final api = FakeStaffApi(staff: {'householdRecords': [alpha, bravo]});
      await openHouseholdMap(tester, api, onExpired: onExpired);
      await body(api);
    }, () => server.client);

Future<void> tapPin(WidgetTester tester, String code) async {
  await tester.tap(pin(code));
  await settle(tester);
}

/// One synthetic barangay square between the two pins, for the map's barangay filter.
void mockBoundaries() {
  rootBundle.evict('assets/mauban_barangays.json');
  TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMessageHandler('flutter/assets',
      (message) async {
    final name = utf8.decode(message!.buffer.asUint8List(message.offsetInBytes, message.lengthInBytes));
    if (name != 'assets/mauban_barangays.json') return null;
    return ByteData.sublistView(Uint8List.fromList(utf8.encode(jsonEncode({
      'type': 'FeatureCollection',
      'features': [
        {'properties': {'NAME_3': 'Daungan'}, 'geometry': {'type': 'Polygon', 'coordinates': [
          [[121.724, 14.188], [121.738, 14.188], [121.738, 14.202], [121.724, 14.202], [121.724, 14.188]],
        ]}},
      ],
    }))));
  });
  addTearDown(() {
    rootBundle.evict('assets/mauban_barangays.json');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMessageHandler('flutter/assets', null);
  });
}

Future<void> pumpBarangayMap(WidgetTester tester) async {
  mockBoundaries();
  setView(tester, const Size(430, 2600));
  await tester.pumpWidget(MaterialApp(home: Scaffold(body: SanitationMapPage(
      establishments: const [],
      householdRecords: [HouseholdSanitationItem.fromJson(alpha), HouseholdSanitationItem.fromJson(bravo)],
      onRefresh: () async {}, refreshing: false))));
  await tester.pumpAndSettle();
  await tester.tap(segment('Households'));
  await tester.pumpAndSettle();
}

/// A point inside the synthetic barangay square, away from both pins and the card.
Future<void> tapBarangay(WidgetTester tester) async {
  await tester.tapAt(tester.getCenter(find.byType(FlutterMap)) + const Offset(0, -28));
  await settle(tester);
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: token}));

  testWidgets('a pin tap shows the card with the household details, not a form', (tester) async {
    await withMap(tester, MapServer(), (_) async {
      expect(card(), findsNothing);
      await tapPin(tester, 'HH-A');
      expect(card(), findsOneWidget);
      for (final text in ['Alpha family', householdStatusLabel('good_standing'), 'Daungan',
        'House No. Lot 71', 'Members: 7', 'Last survey: 2025-07-04']) {
        expect(inCard(text), findsOneWidget, reason: text);
      }
      expect(find.byType(HouseholdSurveyPage), findsNothing);
      expect(find.byType(HouseholdProfilePage), findsNothing);
      // Over the lower part of the map, not below it.
      final map = tester.getRect(find.byType(FlutterMap));
      final rect = tester.getRect(card());
      expect(rect.bottom, lessThanOrEqualTo(map.bottom));
      expect(rect.top, greaterThan(map.top));
    });
  });

  testWidgets('another pin switches the card; missing values show a dash', (tester) async {
    await withMap(tester, MapServer(), (_) async {
      await tapPin(tester, 'HH-A');
      await tapPin(tester, 'HH-B');
      expect(card(), findsOneWidget);
      expect(inCard('Alpha family'), findsNothing);
      for (final text in ['Bravo family', householdStatusLabel('violation'), 'House No. —', 'Members: 3',
        'Last survey: —']) {
        expect(inCard(text), findsOneWidget, reason: text);
      }
    });
  });

  testWidgets('the close button clears the card', (tester) async {
    await withMap(tester, MapServer(), (_) async {
      await tapPin(tester, 'HH-A');
      await tester.tap(find.descendant(of: card(), matching: find.byTooltip('Close details')));
      await settle(tester);
      expect(card(), findsNothing);
    });
  });

  testWidgets('a tap on empty map clears the card', (tester) async {
    await pumpBarangayMap(tester);
    await tapPin(tester, 'HH-A');
    expect(card(), findsOneWidget);
    await tester.tapAt(tester.getTopLeft(find.byType(FlutterMap)) + const Offset(12, 12));
    await settle(tester);
    expect(card(), findsNothing);
  });

  testWidgets('choosing or clearing the barangay filter clears the card', (tester) async {
    await pumpBarangayMap(tester);
    await tapPin(tester, 'HH-A');
    expect(card(), findsOneWidget);
    await tapBarangay(tester);
    expect(find.text('Barangay: Daungan'), findsOneWidget);
    expect(card(), findsNothing);

    await tapPin(tester, 'HH-A');
    expect(card(), findsOneWidget);
    await tapAndSettle(tester, find.byTooltip('Clear barangay filter'));
    expect(find.text('Barangay: Daungan'), findsNothing);
    expect(card(), findsNothing);
  });

  testWidgets('leaving the Households map clears the card', (tester) async {
    await withMap(tester, MapServer(), (_) async {
      await tapPin(tester, 'HH-A');
      expect(card(), findsOneWidget);
      await tapAndSettle(tester, segment('Establishments'));
      expect(card(), findsNothing);
      await tapAndSettle(tester, segment('Households'));
      expect(card(), findsNothing);
    });
  });

  testWidgets('the thumbnail is fetched only for the selected household', (tester) async {
    final server = MapServer();
    await withMap(tester, server, (_) async {
      expect(server.photoPaths, isEmpty);
      await tapPin(tester, 'HH-A');
      expect(server.photoPaths, ['/api/households/records/71/front-photo/']);
      expect(thumbnail(), findsOneWidget);
      expect(server.requests.single.headers['Authorization'], 'Token $token');
      await tapPin(tester, 'HH-B');
      expect(server.photoReads(72), 1);
      expect(server.photoReads(71), 1);
    });
  });

  for (final status in [404, 503]) {
    testWidgets('a photo answer of $status shows the placeholder', (tester) async {
      await withMap(tester, MapServer(photos: const {}, photoStatus: status), (_) async {
        await tapPin(tester, 'HH-A');
        expect(placeholder(), findsOneWidget);
        expect(thumbnail(), findsNothing);
        expect(inCard('Alpha family'), findsOneWidget);
      });
    });
  }

  testWidgets('a rejected sign-in on the thumbnail ends the session', (tester) async {
    var expired = 0;
    await withMap(tester, MapServer(photos: const {}, photoStatus: 401), (_) async {
      await tapPin(tester, 'HH-A');
      expect(card(), findsNothing);
      expect(expired, 1);
    }, onExpired: () => expired++);
  });

  testWidgets('a staff-session change discards the card and its photo', (tester) async {
    await withMap(tester, MapServer(), (_) async {
      await tapPin(tester, 'HH-A');
      expect(thumbnail(), findsOneWidget);
      await setStaffSessionToken(await SharedPreferences.getInstance(), 'another-session');
      await settle(tester);
      expect(card(), findsNothing);
      expect(find.bySemanticsLabel('House photo thumbnail'), findsNothing);
    });
  });

  testWidgets('the card opens the profile; back returns to the map with the card fresh', (tester) async {
    final server = MapServer();
    await withMap(tester, server, (_) async {
      await tapPin(tester, 'HH-A');
      await tester.tap(openCard());
      await settle(tester);
      expect(find.byType(HouseholdProfilePage), findsOneWidget);
      expect(find.byType(HouseholdSurveyPage), findsNothing);
      final before = server.photoReads(71);
      await tester.tap(find.byType(BackButton));
      await settle(tester);
      expect(find.byType(HouseholdProfilePage), findsNothing);
      expect(tester.widget<SegmentedButton>(find.byWidgetPredicate((w) => w is SegmentedButton))
          .selected.single.toString(), contains('households'));
      expect(card(), findsOneWidget);
      expect(inCard('Alpha family'), findsOneWidget);
      // Read again after the profile, where the photo may have changed.
      expect(server.photoReads(71), before + 1);
    });
  });

  testWidgets('a "Mapped Households" card opens the profile, not the edit form', (tester) async {
    await withMap(tester, MapServer(), (_) async {
      await tapAndSettle(tester, find.widgetWithText(SimpleInfoCard, 'Bravo family'));
      expect(find.byType(HouseholdProfilePage), findsOneWidget);
      expect(find.byType(HouseholdSurveyPage), findsNothing);
    });
  });

  testWidgets('an establishment pin tap is unchanged: no card, no page', (tester) async {
    await http.runWithClient(() async {
      await pumpShell(tester, FakeStaffApi(staff: {'householdRecords': [alpha], 'establishments': [
        {'id': 5, 'business_name': 'Synthetic store', 'latitude': 14.205, 'longitude': 121.731},
      ]}));
      setView(tester, const Size(430, 2600));
      await tester.tap(find.byType(NavigationDestination).at(2));
      await tester.pumpAndSettle();
      await tapAndSettle(tester, find.byKey(const ValueKey('establishment-map-pin-5')));
      expect(card(), findsNothing);
      expect(find.byType(HouseholdProfilePage), findsNothing);
      expect(find.text('GIS Map'), findsOneWidget);
    }, () => MapServer().client);
  });
}
