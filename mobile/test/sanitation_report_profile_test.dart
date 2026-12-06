// Fix #18: a community report opens a full read-only profile from the map card and from the
// Complaints screen's "Compliance & Alerts" list. Synthetic data only; the network is faked.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_household_access_photo_test.dart' show settle;
import 'sanitation_inspection_photo_view_test.dart' show FakeImageServer;

const photoUrl = 'https://example.test/media/complaints/synthetic-1.jpg';

Map<String, dynamic> fullRow({int id = 1, Map<String, dynamic> extra = const {}}) => {
      'id': id, 'complaint_id': 'CMP-2026-000$id', 'category': 'Contaminated Water Source',
      'status': 'investigating', 'status_label': 'Investigating', 'priority': 'high',
      'description': 'Brown water from the shared pump.', 'barangay': 'Bagong Bayan',
      'location_address': 'Near the chapel', 'reported_date': '2026-11-12', 'reported_time_12h': '9:30 AM',
      'latitude': 14.185, 'longitude': 121.731, 'location_source': 'reporter_provided',
      'map_location_eligible': true, 'photo_documentation': photoUrl,
      'assigned_inspector': 'Synthetic Inspector', 'inspection_scheduled_date': '2026-11-20',
      'inspection_scheduled_time': '10:00', 'inspection_schedule_note': 'Bring sample bottles',
      'action_taken': 'Pump flushed and re-tested.',
      'complainant_name': 'PRIVATE REPORTER', 'contact_number': 'PRIVATE CONTACT',
      ...extra,
    };

MockClient client(List<Map<String, dynamic>> rows) => MockClient((request) async =>
    http.Response(jsonEncode({'summary': {'total': rows.length}, 'rows': rows}), 200));

Future<void> openReports(WidgetTester tester) async {
  tester.view.physicalSize = const Size(412, 3000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(body: SanitationMapPage(
        establishments: const [], householdRecords: const [], onRefresh: () async {}, refreshing: false)),
  ));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Community Reports'));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 200));
}

/// The fake photo arrives on a real timer: let it, then draw.
Future<void> loadPhotos(WidgetTester tester) async {
  await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 60)));
  await settle(tester);
}

Future<void> openSheetAndProfile(WidgetTester tester, {int id = 1}) async {
  await openReports(tester);
  final pin = find.byKey(ValueKey('report-map-pin-$id'));
  await tester.ensureVisible(pin);
  await tester.pumpAndSettle();
  await tester.tap(pin);
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const ValueKey('report-map-details-open')));
  await settle(tester);
  await loadPhotos(tester);
}

Future<void> withFakes(WidgetTester tester, List<Map<String, dynamic>> rows, Future<void> Function() body,
    {FakeImageServer? images}) async {
  final fake = images ?? FakeImageServer();
  debugNetworkImageHttpClientProvider = () => fake;
  try {
    await http.runWithClient(body, () => client(rows));
  } finally {
    debugNetworkImageHttpClientProvider = null;
    PaintingBinding.instance.imageCache.clear();
    PaintingBinding.instance.imageCache.clearLiveImages();
  }
}

final profile = find.byKey(const ValueKey('report-profile'));

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'session-a'});
    // The map's tile cache asks for a folder; give it the system's temp one.
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('plugins.flutter.io/path_provider'), (call) async => Directory.systemTemp.path);
  });
  tearDown(() => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'), null));

  testWidgets('the map card opens a profile with every recorded field', (tester) async {
    await withFakes(tester, [fullRow()], () async {
      await openSheetAndProfile(tester);
      expect(profile, findsOneWidget);
      expect(find.text('CMP-2026-0001'), findsWidgets);
      expect(find.text('Investigating'), findsOneWidget);
      expect(find.byKey(const ValueKey('report-profile-urgency')), findsOneWidget);
      expect(find.text('URGENT'), findsOneWidget);
      expect(find.textContaining('Contaminated Water Source'), findsOneWidget);
      expect(find.textContaining('Brown water from the shared pump.'), findsOneWidget);
      expect(find.textContaining('2026-11-12 · 9:30 AM'), findsOneWidget);
      expect(find.textContaining('Bagong Bayan'), findsOneWidget);
      expect(find.textContaining('Near the chapel'), findsOneWidget);
      expect(find.text('Reporter-provided location — not independently GPS-verified'), findsOneWidget);
      expect(find.byKey(const ValueKey('report-profile-map')), findsOneWidget);
      expect(find.descendant(of: find.byKey(const ValueKey('report-profile-map')),
          matching: find.byType(MegaphoneMarker)), findsOneWidget);
      expect(find.byKey(const ValueKey('inspection-photo-section')), findsOneWidget);
      expect(find.textContaining('2026-11-20'), findsOneWidget);
      expect(find.textContaining('10:00'), findsOneWidget);
      expect(find.textContaining('Synthetic Inspector'), findsOneWidget);
      expect(find.textContaining('Bring sample bottles'), findsOneWidget);
      expect(find.textContaining('Pump flushed and re-tested.'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('the profile shows the reporter name, never the contact number', (tester) async {
    await withFakes(tester, [fullRow()], () async {
      await openSheetAndProfile(tester);
      // Fix #20: the NAME is shown ("Reported by"); the phone number still never is.
      expect(find.text('PRIVATE REPORTER'), findsOneWidget);
      expect(find.textContaining('PRIVATE CONTACT'), findsNothing);
    });
  });

  testWidgets('the photo opens full screen, and a failed photo shows the placeholder', (tester) async {
    await withFakes(tester, [fullRow()], () async {
      await openSheetAndProfile(tester);
      final thumb = find.byKey(const ValueKey('inspection-photo-thumbnail'));
      await tester.ensureVisible(thumb);
      await tester.tap(thumb);
      await settle(tester);
      expect(find.byKey(const ValueKey('inspection-photo-viewer')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('inspection-photo-viewer-close')));
      await settle(tester);
      expect(profile, findsOneWidget);
    });
  });

  testWidgets('a photo that fails to load shows the placeholder', (tester) async {
    await withFakes(tester, [fullRow()], () async {
      await openSheetAndProfile(tester);
      expect(find.text('The photo could not be loaded.'), findsOneWidget);
    }, images: FakeImageServer(status: 404));
  });

  testWidgets('missing fields show placeholders, not blanks or invented values', (tester) async {
    final bare = {
      'id': 2, 'complaint_id': 'CMP-2026-0002', 'category': 'Garbage', 'status': 'pending',
      'latitude': null, 'longitude': null, 'location_source': 'unknown', 'map_location_eligible': false,
      'photo_documentation': '',
    };
    await withFakes(tester, [fullRow(), bare], () async {
      // An unmapped report has no pin: open its profile from the Complaints list instead.
      final item = SanitationComplaintItem.fromJson({...bare, 'description': ''});
      await tester.pumpWidget(MaterialApp(home: SanitationReportProfilePage(report: item)));
      await settle(tester);
      expect(find.text('No location recorded'), findsOneWidget);
      expect(find.text('No photo was attached to this report.'), findsOneWidget);
      expect(find.text('Scheduled inspection'), findsNothing);
      expect(find.text('Action taken'), findsNothing);
      expect(find.byKey(const ValueKey('report-profile-provenance')), findsNothing);
      expect(find.byType(FlutterMap), findsNothing);
    });
  });

  testWidgets('back returns to the map with the card still shown and the tab kept', (tester) async {
    await withFakes(tester, [fullRow(), fullRow(id: 2, extra: {'latitude': 14.19, 'longitude': 121.74})], () async {
      await openSheetAndProfile(tester, id: 2);
      await tester.tap(find.byTooltip('Back'));
      await settle(tester);
      expect(profile, findsNothing);
      final sheet = find.byKey(const ValueKey('report-map-details-sheet'));
      expect(sheet, findsOneWidget);
      expect(find.descendant(of: sheet, matching: find.text('Report: CMP-2026-0002')), findsOneWidget);
      expect(find.byKey(const ValueKey('report-map-pin-1')), findsOneWidget);
    });
  });

  testWidgets('a Compliance & Alerts item opens the same profile', (tester) async {
    // The bootstrap row has no photo field: the profile looks the photos up in the staff reports list.
    final bootstrapRow = Map<String, dynamic>.from(fullRow())..remove('photo_documentation');
    final item = SanitationComplaintItem.fromJson(bootstrapRow);
    expect(item.photoUrls, isNull);
    await withFakes(tester, [fullRow()], () async {
      tester.view.physicalSize = const Size(412, 3000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SanitationReportsPage(
          reports: const [], drafts: const [], complaints: [item], householdRecords: const [],
          api: const TourismApi(), onOpenReport: () {}, onEditDraft: (_) {}, onRetryDraft: (_) {},
          onDeleteDraft: (_) {}, onOpenHouseholdSurvey: () {}, onRefresh: () async {}, refreshing: false)),
      ));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Contaminated Water Source'));
      await settle(tester);
      await loadPhotos(tester);
      expect(profile, findsOneWidget);
      expect(find.textContaining('Brown water from the shared pump.'), findsOneWidget);
      expect(find.byKey(const ValueKey('inspection-photo-section')), findsOneWidget);
      expect(find.text('PRIVATE REPORTER'), findsOneWidget);
      expect(find.textContaining('PRIVATE CONTACT'), findsNothing);
      await tester.tap(find.byTooltip('Back'));
      await settle(tester);
      expect(profile, findsNothing);
      expect(find.text('Active community reports'), findsOneWidget);
    });
  });
}
