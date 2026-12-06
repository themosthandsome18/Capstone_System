// Fix #20: the staff Community Reports map hides Resolved reports until asked, and a report
// resolved from its profile leaves the map. Synthetic data only; the network is faked.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_household_access_photo_test.dart' show settle;
import 'sanitation_inspection_photo_view_test.dart' show FakeImageServer;
import 'sanitation_report_profile_test.dart' show fullRow, openReports, loadPhotos;

Finder key(String k) => find.byKey(ValueKey(k));

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'session-a'});
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('plugins.flutter.io/path_provider'), (call) async => Directory.systemTemp.path);
  });
  tearDown(() => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'), null));

  final rows = [
    fullRow(),
    fullRow(id: 2, extra: {'status': 'resolved', 'status_label': 'Resolved', 'latitude': 14.19, 'longitude': 121.74}),
    fullRow(id: 3, extra: {'status': 'rejected', 'status_label': 'Rejected', 'latitude': 14.2, 'longitude': 121.75}),
  ];

  Future<void> run(Future<void> Function(List<http.Request> patches) body) async {
    final patches = <http.Request>[];
    final fake = FakeImageServer();
    debugNetworkImageHttpClientProvider = () => fake;
    try {
      await http.runWithClient(() => body(patches), () => MockClient((request) async {
            if (request.method == 'PATCH') {
              patches.add(request);
              return http.Response(jsonEncode({'id': 1, 'status': 'resolved'}), 200);
            }
            return http.Response(jsonEncode({'summary': {'total': rows.length}, 'rows': rows}), 200);
          }));
    } finally {
      debugNetworkImageHttpClientProvider = null;
      PaintingBinding.instance.imageCache.clear();
      PaintingBinding.instance.imageCache.clearLiveImages();
    }
  }

  testWidgets('Resolved reports are hidden by default; the other pins stay', (tester) async {
    await run((_) async {
      await openReports(tester);
      expect(key('report-map-pin-1'), findsOneWidget);
      expect(key('report-map-pin-3'), findsOneWidget);
      expect(key('report-map-pin-2'), findsNothing);
      expect(key('report-map-show-resolved'), findsOneWidget);
      expect(tester.widget<Switch>(find.descendant(of: key('report-map-show-resolved'),
          matching: find.byType(Switch))).value, isFalse);
    });
  });

  testWidgets('"Show resolved" brings the resolved pins in and turning it off hides them again', (tester) async {
    await run((_) async {
      await openReports(tester);
      await tester.ensureVisible(key('report-map-show-resolved'));
      await tester.tap(key('report-map-show-resolved'));
      await tester.pumpAndSettle();
      expect(key('report-map-pin-2'), findsOneWidget);
      await tester.tap(key('report-map-show-resolved'));
      await tester.pumpAndSettle();
      expect(key('report-map-pin-2'), findsNothing);
    });
  });

  testWidgets('hiding resolved reports closes the card of a resolved one', (tester) async {
    await run((_) async {
      await openReports(tester);
      await tester.ensureVisible(key('report-map-show-resolved'));
      await tester.tap(key('report-map-show-resolved'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(key('report-map-pin-2'));
      await tester.tap(key('report-map-pin-2'));
      await tester.pumpAndSettle();
      expect(key('report-map-details-sheet'), findsOneWidget);
      await tester.tap(key('report-map-show-resolved'));
      await tester.pumpAndSettle();
      expect(key('report-map-details-sheet'), findsNothing);
    });
  });

  testWidgets('a report resolved from its profile leaves the map when back is pressed', (tester) async {
    await run((patches) async {
      await openReports(tester);
      await tester.ensureVisible(key('report-map-pin-1'));
      await tester.tap(key('report-map-pin-1'));
      await tester.pumpAndSettle();
      await tester.tap(key('report-map-details-open'));
      await settle(tester);
      await loadPhotos(tester);
      final resolve = key('report-profile-resolve');
      await tester.ensureVisible(resolve);
      await tester.tap(resolve);
      await settle(tester);
      await tester.tap(key('report-resolve-confirm'));
      await settle(tester);
      expect(patches, hasLength(1));
      await tester.tap(find.byTooltip('Back'));
      await settle(tester);
      expect(key('report-map-pin-1'), findsNothing, reason: 'resolved reports are hidden by default');
      expect(key('report-map-details-sheet'), findsNothing);
      await tester.ensureVisible(key('report-map-show-resolved'));
      await tester.tap(key('report-map-show-resolved'));
      await tester.pumpAndSettle();
      expect(key('report-map-pin-1'), findsOneWidget);
    });
  });
}
