// Household Profile (staff app): tapping a household opens a read-only profile; "Edit Household"
// opens the existing form. Every test goes through the real staff shell. Synthetic data only.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'household_front_photo_test.dart' show photoBytes;
import 'sanitation_dashboard_navigation_test.dart' show NavigationApi;
import 'sanitation_dashboard_ui_test.dart' show pumpHome, tile;
import 'sanitation_household_access_photo_test.dart' show savedPhoto, setView, settle, tapAndSettle;
import 'sanitation_household_edit_preservation_test.dart' show storedHousehold;
import 'sanitation_staff_bootstrap_test.dart' show FakeStaffApi, pumpShell;

const token = 'local-test-token';
const webRemarks = 'Dog at the gate.\nAsk for Aling Rosa.';

Map<String, dynamic> household([Map<String, dynamic> changes = const {}]) =>
    {...storedHousehold(), 'house_number': 'Blk 4 Lot 2', 'remarks': webRemarks, ...changes};

/// The record and photo endpoints; every request is recorded. `detail` null answers 503.
class ProfileServer {
  ProfileServer({Map<String, dynamic>? detail, this.photo = false}) : detail = detail ?? household();
  Map<String, dynamic>? detail;
  bool photo;
  Completer<void>? hold;
  final requests = <http.Request>[];

  Iterable<String> get paths => requests.map((request) => request.url.path);
  int count(String path) => paths.where((p) => p == path).length;

  MockClient get client => MockClient((request) async {
        final path = request.url.path;
        if (path == '/api/notifications/') return http.Response('{"results": []}', 200);
        requests.add(request);
        if (path.endsWith('/front-photo/')) {
          return photo
              ? http.Response.bytes(photoBytes, 200, headers: {'content-type': 'image/png'})
              : http.Response('{"detail":"Photo not found."}', 404);
        }
        if (RegExp(r'^/api/households/records/\d+/$').hasMatch(path)) {
          await hold?.future;
          return detail == null
              ? http.Response('{"detail":"Unavailable."}', 503)
              : http.Response(jsonEncode(detail), 200);
        }
        return http.Response('{"detail":"unexpected request"}', 599);
      });
}

Finder profile() => find.byKey(const ValueKey('household-profile'));
Finder detail(String label) => find.byKey(ValueKey('household-detail-$label'));
String shown(WidgetTester tester, String label) => tester.widget<Text>(detail(label)).data!;
Finder editButton() => find.byKey(const ValueKey('household-profile-edit'));

Future<void> openProfile(WidgetTester tester, ProfileServer server, FakeStaffApi api,
    {String code = 'HH-H2B'}) async {
  await pumpShell(tester, api);
  setView(tester, const Size(430, 3600));
  await tester.tap(find.byType(NavigationDestination).at(3));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(ValueKey('household-card-$code')));
  await settle(tester);
}

/// Runs `body` with the shell on the household list data and the server behind real requests.
Future<void> withProfile(WidgetTester tester, ProfileServer server, Map<String, dynamic> listed,
        Future<void> Function(FakeStaffApi api) body) =>
    http.runWithClient(() async {
      final api = FakeStaffApi(staff: {'householdRecords': [listed]});
      await openProfile(tester, server, api, code: listed['household_code'] as String);
      await body(api);
    }, () => server.client);

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: token}));

  testWidgets('a list tap opens the read-only profile, not the edit form', (tester) async {
    final server = ProfileServer();
    await withProfile(tester, server, household(), (_) async {
      expect(profile(), findsOneWidget);
      expect(find.byType(HouseholdSurveyPage), findsNothing);
      expect(find.text('Household Profile'), findsOneWidget);
      expect(find.text('de la CRUZ household'), findsOneWidget);
      expect(find.text('HH-H2B'), findsOneWidget);
      expect(find.text(householdStatusLabel('for_completion')), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      // This household only, read only.
      expect(server.paths, unorderedEquals(
          ['/api/households/records/71/', '/api/households/records/71/front-photo/']));
      expect(server.requests.every((r) => r.method == 'GET'), isTrue);
      expect(server.requests.every((r) => r.headers['Authorization'] == 'Token $token'), isTrue);
    });
  });

  testWidgets('the dashboard "households this month" list opens the profile too', (tester) async {
    final server = ProfileServer(detail: {'id': 1, 'household_code': 'HH-1', 'household_head': 'This Month'});
    await http.runWithClient(() async {
      await pumpHome(tester, NavigationApi());
      await tester.ensureVisible(tile('Households this month'));
      await tester.tap(tile('Households this month'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('household-card-HH-1')));
      await settle(tester);
      expect(profile(), findsOneWidget);
      expect(find.byType(HouseholdSurveyPage), findsNothing);
      expect(server.count('/api/households/records/1/'), 1);
    }, () => server.client);
  });

  testWidgets('every detail field is shown', (tester) async {
    await withProfile(tester, ProfileServer(), household(), (_) async {
      expect({
        for (final label in [
          'Barangay', 'Address', 'House number', 'Male', 'Female', 'Total members', 'Toilet type',
          'Septic type', 'Water source', 'Water level', 'Waste disposal', 'Last survey date',
        ])
          label: shown(tester, label),
      }, {
        'Barangay': 'Daungan', 'Address': 'Existing address', 'House number': 'Blk 4 Lot 2',
        'Male': '7', 'Female': '0', 'Total members': '7',
        'Toilet type': householdToiletLabel('pour_flush'), 'Septic type': 'Vault-sealed',
        'Water source': 'Spring', 'Water level': householdWaterLabel('level_2'),
        'Waste disposal': householdWasteLabel('composted'), 'Last survey date': '2025-07-04',
      });
    });
  });

  testWidgets('missing values show a dash', (tester) async {
    final bare = <String, dynamic>{'id': 71, 'household_code': 'HH-H2B', 'household_head': 'Bare',
      'barangay': 'Daungan', 'house_number': '', 'septic_tank_type': null};
    await withProfile(tester, ProfileServer(detail: bare), bare, (_) async {
      for (final label in ['Address', 'House number', 'Male', 'Female', 'Total members', 'Toilet type',
        'Septic type', 'Water source', 'Water level', 'Waste disposal', 'Last survey date']) {
        expect(shown(tester, label), '—', reason: label);
      }
    });
  });

  testWidgets('list data shows at once and the fresh record replaces it', (tester) async {
    final server = ProfileServer(detail: household({'house_number': 'Fresh 9'}))..hold = Completer<void>();
    await withProfile(tester, server, household(), (_) async {
      expect(shown(tester, 'House number'), 'Blk 4 Lot 2');
      server.hold!.complete();
      await settle(tester);
      expect(shown(tester, 'House number'), 'Fresh 9');
      expect(find.byKey(const ValueKey('household-profile-retry')), findsNothing);
    });
  });

  testWidgets('a failed refresh keeps the list data and offers a retry', (tester) async {
    final server = ProfileServer()..detail = null;
    await withProfile(tester, server, household(), (_) async {
      expect(shown(tester, 'House number'), 'Blk 4 Lot 2');
      expect(find.textContaining('Could not refresh'), findsOneWidget);
      server.detail = household({'house_number': 'After retry'});
      await tapAndSettle(tester, find.byKey(const ValueKey('household-profile-retry')));
      expect(shown(tester, 'House number'), 'After retry');
      expect(find.textContaining('Could not refresh'), findsNothing);
    });
  });

  testWidgets('a saved front photo is shown, with no upload or replace controls', (tester) async {
    await withProfile(tester, ProfileServer(photo: true), household(), (_) async {
      expect(savedPhoto(), findsOneWidget);
      expect(find.byType(HouseholdFrontPhotoPanel), findsNothing);
      for (final control in ['Take Photo', 'Choose from Gallery', 'Save Photo', 'Reload Photo']) {
        expect(find.text(control), findsNothing, reason: control);
      }
    });
  });

  testWidgets('without a saved photo the profile says so', (tester) async {
    await withProfile(tester, ProfileServer(), household(), (_) async {
      expect(profile(), findsOneWidget);
      expect(find.text('No front photo saved.'), findsOneWidget);
      expect(savedPhoto(), findsNothing);
    });
  });

  testWidgets('recorded coordinates give one map pin with the OSM attribution', (tester) async {
    await withProfile(tester, ProfileServer(), household(), (_) async {
      final map = find.descendant(of: profile(), matching: find.byType(FlutterMap));
      expect(map, findsOneWidget);
      expect(find.byType(SanitationOsmMapFrame), findsOneWidget);
      expect(find.descendant(of: map, matching: find.byType(HouseMarker)), findsOneWidget);
      expect(find.textContaining('OpenStreetMap contributors'), findsOneWidget);
      expect(find.text('No location recorded'), findsNothing);
    });
  });

  testWidgets('a record the form rejects still opens, and Edit leads to the existing warning', (tester) async {
    final listed = household({'latitude': null, 'longitude': null, 'water_level': 'legacy_level'});
    await withProfile(tester, ProfileServer(detail: listed), listed, (_) async {
      expect(profile(), findsOneWidget);
      expect(find.text('No location recorded'), findsOneWidget);
      expect(find.byType(FlutterMap), findsNothing);
      expect(shown(tester, 'Water level'), 'legacy_level');
      await tapAndSettle(tester, editButton());
      expect(find.textContaining('Cannot safely edit'), findsOneWidget);
      expect(find.text('Repair Location'), findsOneWidget);
    });
  });

  testWidgets('remarks are shown read-only when present', (tester) async {
    await withProfile(tester, ProfileServer(), household(), (_) async {
      expect(tester.widget<Text>(find.byKey(const ValueKey('household-remarks-text'))).data, webRemarks);
      expect(find.byType(TextField), findsNothing);
    });
  });

  testWidgets('empty remarks show nothing', (tester) async {
    final listed = household({'remarks': ''});
    await withProfile(tester, ProfileServer(detail: listed), listed, (_) async {
      expect(profile(), findsOneWidget);
      expect(find.textContaining('Remarks'), findsNothing);
    });
  });

  testWidgets('Edit opens the existing form; returning refreshes the profile and the list', (tester) async {
    final server = ProfileServer();
    await withProfile(tester, server, household(), (api) async {
      await tapAndSettle(tester, editButton());
      expect(find.byType(HouseholdSurveyPage), findsOneWidget);
      expect(find.widgetWithText(AppTextField, 'Household head'), findsOneWidget);
      final listReads = api.calls;
      server.detail = household({'house_number': 'Edited 12'});
      await tester.binding.handlePopRoute();
      await settle(tester);
      expect(find.byType(HouseholdSurveyPage), findsNothing);
      expect(shown(tester, 'House number'), 'Edited 12');
      expect(server.count('/api/households/records/71/'), 2);
      expect(api.calls, greaterThan(listReads));
    });
  });

  final ways = <String, Future<void> Function(WidgetTester)>{
    'the app bar back arrow': (tester) => tester.tap(find.descendant(
        of: find.descendant(of: profile(), matching: find.byType(AppBar)),
        matching: find.byIcon(Icons.arrow_back))),
    'the labelled Back button (tester.pageBack)': (tester) => tester.pageBack(),
    'the Android system back': (tester) => tester.binding.handlePopRoute(),
    'Navigator.maybePop': (tester) => tester.state<NavigatorState>(find.byType(Navigator).first).maybePop(),
  };

  for (final MapEntry(key: way, value: goBack) in ways.entries) {
    testWidgets('$way returns to the Households list with its search and filter', (tester) async {
      final other = household({'id': 72, 'household_code': 'HH-OTHER', 'household_head': 'Other family',
        'status': 'good_standing'});
      await http.runWithClient(() async {
        await pumpShell(tester, FakeStaffApi(staff: {'householdRecords': [household(), other]}));
        setView(tester, const Size(430, 3600));
        await tester.tap(find.byType(NavigationDestination).at(3));
        await tester.pumpAndSettle();
        await tester.enterText(find.byKey(const ValueKey('household-search')), 'cruz');
        await tapAndSettle(tester, find.byKey(const ValueKey('household-status-chip-for_completion')));
        final line = tester.widget<Text>(find.byKey(const ValueKey('household-result-line'))).data;
        await tapAndSettle(tester, find.byKey(const ValueKey('household-card-HH-H2B')));
        expect(profile(), findsOneWidget);

        await goBack(tester);
        await settle(tester);

        expect(profile(), findsNothing);
        expect(find.byType(SanitationHouseholdsPage), findsOneWidget);
        expect(tester.widget<TextField>(find.byKey(const ValueKey('household-search'))).controller!.text, 'cruz');
        expect(tester.widget<Text>(find.byKey(const ValueKey('household-result-line'))).data, line);
        expect(find.byKey(const ValueKey('household-card-HH-H2B')), findsOneWidget);
        expect(find.byKey(const ValueKey('household-card-HH-OTHER')), findsNothing);
      }, () => ProfileServer().client);
    });

    testWidgets('$way returns from the profile to the dashboard list', (tester) async {
      await http.runWithClient(() async {
        await pumpHome(tester, NavigationApi());
        await tester.ensureVisible(tile('Households this month'));
        await tester.tap(tile('Households this month'));
        await tester.pumpAndSettle();
        await tester.enterText(find.byKey(const ValueKey('household-search')), 'month');
        await settle(tester);
        await tapAndSettle(tester, find.byKey(const ValueKey('household-card-HH-1')));
        expect(profile(), findsOneWidget);

        await goBack(tester);
        await settle(tester);

        expect(profile(), findsNothing);
        expect(find.text('Households this month'), findsOneWidget);
        expect(tester.widget<TextField>(find.byKey(const ValueKey('household-search'))).controller!.text, 'month');
        expect(find.byKey(const ValueKey('household-card-HH-1')), findsOneWidget);
      }, () => ProfileServer().client);
    });
  }

  testWidgets('a staff-session change discards the photo and the details', (tester) async {
    await withProfile(tester, ProfileServer(photo: true), household(), (_) async {
      expect(savedPhoto(), findsOneWidget);
      await setStaffSessionToken(await SharedPreferences.getInstance(), 'another-session');
      await settle(tester);
      expect(savedPhoto(), findsNothing);
      expect(find.text('de la CRUZ household'), findsNothing);
      expect(find.textContaining('Dog at the gate'), findsNothing);
      expect(find.textContaining('Staff session changed'), findsOneWidget);
    });
  });
}
