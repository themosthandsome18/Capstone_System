// Fix #20: the staff Report Profile's design, the reporter's NAME (never the phone), the Directions
// entry point, and Mark as resolved. Synthetic data only; the network is faked.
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
import 'sanitation_report_profile_test.dart' show fullRow, loadPhotos;

class Server {
  Server(this.rows, {this.patchStatus = 200, this.patchBody});
  final List<Map<String, dynamic>> rows;
  final int patchStatus;
  final Map<String, dynamic>? patchBody;
  final patches = <http.Request>[];

  MockClient get client => MockClient((request) async {
        if (request.method == 'PATCH') {
          patches.add(request);
          return http.Response(jsonEncode(patchBody ?? {'id': 1, 'status': 'resolved'}), patchStatus);
        }
        return http.Response(jsonEncode({'summary': {'total': rows.length}, 'rows': rows}), 200);
      });
}

Future<void> openProfile(WidgetTester tester, Server server, Map<String, dynamic> row,
    {void Function(SanitationComplaintItem)? onResolved, bool withApi = true}) async {
  tester.view.physicalSize = const Size(412, 3000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final item = SanitationComplaintItem.fromJson(row);
  await tester.pumpWidget(const SizedBox()); // a clean tree when a test opens a second profile
  await tester.pumpWidget(MaterialApp(
    home: Builder(builder: (context) => Scaffold(
      body: Center(child: TextButton(
        onPressed: () => Navigator.of(context).push<void>(MaterialPageRoute(
            builder: (_) => SanitationReportProfilePage(
                report: item, api: withApi ? const TourismApi() : null, onResolved: onResolved))),
        child: const Text('open')))),
    ),
  ));
  await tester.tap(find.text('open'));
  await settle(tester);
  await loadPhotos(tester);
}

Future<void> run(WidgetTester tester, Server server, Future<void> Function() body) async {
  final fake = FakeImageServer();
  debugNetworkImageHttpClientProvider = () => fake;
  try {
    await http.runWithClient(body, () => server.client);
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
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('plugins.flutter.io/path_provider'), (call) async => Directory.systemTemp.path);
  });
  tearDown(() => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'), null));

  group('design', () {
    testWidgets('the header card has the id, status pill, urgency chip and the category as subtitle', (tester) async {
      final server = Server([fullRow()]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow());
        final header = find.byKey(const ValueKey('report-profile-header'));
        expect(find.descendant(of: header, matching: find.text('CMP-2026-0001')), findsOneWidget);
        expect(find.descendant(of: header, matching: find.byType(StatusPill)), findsOneWidget);
        expect(find.descendant(of: header, matching: find.text('URGENT')), findsOneWidget);
        expect(find.descendant(of: header, matching: find.text('Contaminated Water Source')), findsOneWidget);
      });
    });

    testWidgets('each section has a title with a small leading icon', (tester) async {
      final server = Server([fullRow()]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow());
        for (final title in ['Report details', 'Location', 'Scheduled inspection', 'Action taken']) {
          final heading = find.byKey(ValueKey('section-title-$title'));
          expect(heading, findsOneWidget, reason: title);
          expect(find.descendant(of: heading, matching: find.byType(Icon)), findsOneWidget, reason: title);
          expect(find.descendant(of: heading, matching: find.text(title)), findsOneWidget);
        }
        expect(find.byKey(const ValueKey('report-profile-photo-card')), findsOneWidget);
      });
    });

    testWidgets('times read like "9:00 AM"', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(extra: {'inspection_scheduled_time': '09:00:00'}));
        expect(find.textContaining('9:00 AM'), findsOneWidget);
        expect(find.textContaining('09:00'), findsNothing);
      });
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(extra: {'inspection_scheduled_time': '14:05'}));
        expect(find.textContaining('2:05 PM'), findsOneWidget);
      });
    });
  });

  group('reporter', () {
    testWidgets('the reporter NAME is shown under "Reported by" and the phone number never is', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(extra: {
          'complainant_name': 'Synthetic Reporter', 'contact_number': '09170000000',
        }));
        final reporter = find.byKey(const ValueKey('report-profile-reporter'));
        expect(find.descendant(of: reporter, matching: find.text('Reported by')), findsOneWidget);
        expect(find.descendant(of: reporter, matching: find.text('Synthetic Reporter')), findsOneWidget);
        expect(find.textContaining('09170000000'), findsNothing);
        expect(find.textContaining('Contact'), findsNothing);
      });
    });

    testWidgets('a report without a name says so instead of inventing one', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(extra: {'complainant_name': ''}));
        expect(find.descendant(of: find.byKey(const ValueKey('report-profile-reporter')),
            matching: find.text('Not provided')), findsOneWidget);
      });
    });

    test('the model reads the name and never the contact number', () {
      final item = SanitationComplaintItem.fromJson(fullRow(extra: {
        'complainant_name': ' Synthetic Reporter ', 'contact_number': '09170000000',
      }));
      expect(item.reporterName, 'Synthetic Reporter');
      expect(item.toString(), isNot(contains('09170000000')));
    });

    testWidgets('the name is not in the map pin semantics', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(extra: {'complainant_name': 'Synthetic Reporter'}));
        final semantics = find.bySemanticsLabel(RegExp('CMP-2026-0001 — Investigating'));
        expect(semantics, findsWidgets);
        expect(find.bySemanticsLabel(RegExp('Synthetic Reporter.*—')), findsNothing);
      });
    });
  });

  group('directions entry', () {
    testWidgets('the Directions button is shown when the report has usable coordinates', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow());
        expect(find.byKey(const ValueKey('report-profile-directions')), findsOneWidget);
      });
    });

    testWidgets('the Directions button is hidden without usable coordinates', (tester) async {
      final server = Server([]);
      for (final extra in <Map<String, dynamic>>[
        {'latitude': null, 'longitude': null},
        {'map_location_eligible': false},
        {'latitude': 0.0, 'longitude': 0.0},
      ]) {
        await run(tester, server, () async {
          await openProfile(tester, server, fullRow(extra: extra));
          expect(find.byKey(const ValueKey('report-profile-directions')), findsNothing, reason: '$extra');
        });
      }
    });

    testWidgets('tapping Directions opens the directions page', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow());
        final button = find.byKey(const ValueKey('report-profile-directions'));
        await tester.ensureVisible(button);
        await tester.tap(button);
        await settle(tester);
        expect(find.byType(SanitationDirectionsPage), findsOneWidget);
      });
    });
  });

  group('mark as resolved', () {
    Future<void> tapResolve(WidgetTester tester) async {
      final button = find.byKey(const ValueKey('report-profile-resolve'));
      await tester.ensureVisible(button);
      await tester.tap(button);
      await settle(tester);
    }

    testWidgets('it asks first, and cancelling sends nothing', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow());
        await tapResolve(tester);
        expect(find.byKey(const ValueKey('report-resolve-dialog')), findsOneWidget);
        await tester.tap(find.byKey(const ValueKey('report-resolve-cancel')));
        await settle(tester);
        expect(server.patches, isEmpty);
        expect(find.byKey(const ValueKey('report-resolve-dialog')), findsNothing);
        expect(find.text('Investigating'), findsWidgets);
      });
    });

    testWidgets('the dialog warns that the note is visible to the reporter', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow());
        await tapResolve(tester);
        expect(find.descendant(of: find.byKey(const ValueKey('report-resolve-dialog')),
            matching: find.text('This note is added to Action taken and is visible to the reporter in the public report lookup. Do not include private information.')), findsOneWidget);
      });
    });

    testWidgets('confirming PATCHes status resolved with the optional note and updates the page', (tester) async {
      final server = Server([]);
      SanitationComplaintItem? resolved;
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(), onResolved: (item) => resolved = item);
        await tapResolve(tester);
        await tester.enterText(find.byKey(const ValueKey('report-resolve-note')), '  Pump replaced.  ');
        await tester.tap(find.byKey(const ValueKey('report-resolve-confirm')));
        await settle(tester);
        expect(server.patches, hasLength(1));
        final patch = server.patches.single;
        expect(patch.url.path, endsWith('/sanitation/complaints/1/'));
        expect(jsonDecode(patch.body), {"status": "resolved", "action_taken": "Pump flushed and re-tested.\nPump replaced."});
        expect(find.byKey(const ValueKey('report-resolve-dialog')), findsNothing);
        expect(find.text('Resolved'), findsWidgets);
        expect(find.byKey(const ValueKey('report-profile-resolve')), findsNothing);
        expect(find.textContaining('Pump replaced.'), findsWidgets);
        expect(resolved?.status, 'resolved');
        expect(resolved?.isActive, isFalse);
      });
    });

    testWidgets('without a note only the status is sent', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow());
        await tapResolve(tester);
        await tester.tap(find.byKey(const ValueKey('report-resolve-confirm')));
        await settle(tester);
        expect(jsonDecode(server.patches.single.body), {'status': 'resolved'});
      });
    });

    testWidgets('a server refusal is shown honestly and the report stays unresolved', (tester) async {
      final server = Server([], patchStatus: 403, patchBody: {'detail': 'You do not have permission.'});
      SanitationComplaintItem? resolved;
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(), onResolved: (item) => resolved = item);
        await tapResolve(tester);
        await tester.tap(find.byKey(const ValueKey('report-resolve-confirm')));
        await settle(tester);
        expect(find.descendant(of: find.byKey(const ValueKey('report-resolve-dialog')),
            matching: find.textContaining('You do not have permission.')), findsOneWidget);
        expect(resolved, isNull);
        expect(find.byKey(const ValueKey('report-profile-resolve')), findsOneWidget);
        // The button works again after a refusal.
        expect(tester.widget<FilledButton>(find.byKey(const ValueKey('report-resolve-confirm'))).onPressed,
            isNotNull);
      });
    });

    testWidgets('an already resolved report offers no resolve action', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(extra: {'status': 'resolved', 'status_label': 'Resolved'}));
        expect(find.byKey(const ValueKey('report-profile-resolve')), findsNothing);
      });
    });

    testWidgets('a profile opened without an api offers no resolve action', (tester) async {
      final server = Server([]);
      await run(tester, server, () async {
        await openProfile(tester, server, fullRow(), withApi: false);
        expect(find.byKey(const ValueKey('report-profile-resolve')), findsNothing);
      });
    });
  });
}
