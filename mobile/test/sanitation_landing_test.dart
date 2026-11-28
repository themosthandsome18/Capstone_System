// The public landing page of the sanitation app.
//
// Two services only (Community Report, Establishment Portal), a Staff Sign In
// pill in the top bar instead of a separate inspector card. Public native
// landing shortcuts are omitted; the underlying feature pages remain intact.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

const oldChipLabels = [
  'Photo Upload',
  'Map Pin',
  'Draft Sync',
  'Anonymous Option',
  'Permit Code Lookup',
  'QR Pass Scan',
  'Inspection Checklist',
  'Certificate',
];

SanitationBootstrap emptyBootstrap() {
  return SanitationBootstrap(
    businessTypes: const [],
    establishments: const [],
    inspections: const [],
    complaints: const [],
    householdRecords: const [],
    barangays: const [BarangayItem(id: 1, name: 'Daungan')],
    notifications: const [],
  );
}

Future<void> pumpLanding(WidgetTester tester, {double width = 1080, double height = 2400}) async {
  tester.view.physicalSize = Size(width, height);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  await tester.pumpWidget(
    MaterialApp(
      home: SanitationAccessGateway(
        api: const TourismApi(),
        bootstrap: emptyBootstrap(),
        onRefresh: () async => emptyBootstrap(),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('shows the heading, two services and the footer', (tester) async {
    await pumpLanding(tester);

    expect(find.text('Mauban Sanitary'), findsOneWidget);
    expect(find.text('Municipal Health Office'), findsOneWidget);
    expect(find.text('What do you need today?'), findsOneWidget);
    expect(find.text('Choose a service to continue.'), findsOneWidget);
    expect(find.text('FOR RESIDENTS'), findsOneWidget);
    expect(find.text('Community Report'), findsOneWidget);
    expect(
      find.text('Report dirty places, septic tank leaks or garbage.'),
      findsOneWidget,
    );
    expect(find.text('FOR BUSINESS OWNERS'), findsOneWidget);
    expect(find.text('Establishment Portal'), findsOneWidget);
    expect(find.text('Check your sanitary permit status.'), findsOneWidget);
    expect(find.text('Official Mauban LGU e-Service · Sanitary Section'), findsOneWidget);
    expect(find.text('Municipal Inspector Portal'), findsNothing);
  });

  testWidgets('no feature chip labels render', (tester) async {
    await pumpLanding(tester);

    for (final label in oldChipLabels) {
      expect(find.textContaining(label), findsNothing, reason: label);
    }
  });

  testWidgets('Staff Sign In is a tall pill that opens the staff login', (tester) async {
    await pumpLanding(tester);

    final button = find.widgetWithText(OutlinedButton, 'Staff Sign In');
    expect(button, findsOneWidget);
    expect(tester.getSize(button).height, greaterThanOrEqualTo(44));

    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(find.text('Inspector / Staff Login'), findsOneWidget);
  });

  testWidgets('Community Report card opens the report form', (tester) async {
    await pumpLanding(tester);

    await tester.tap(find.text('Community Report'));
    await tester.pumpAndSettle();
    expect(find.byType(SanitationReportPage), findsOneWidget);
  });

  testWidgets('Establishment Portal card opens the tracking-code portal', (tester) async {
    await pumpLanding(tester);

    await tester.tap(find.text('Establishment Portal'));
    await tester.pumpAndSettle();
    expect(find.byType(SanitationOwnerPortalPage), findsOneWidget);
  });

  testWidgets('native landing omits the posted-permit shortcut', (tester) async {
    await pumpLanding(tester);
    expect(find.text('Verify a posted permit'), findsNothing);
    expect(find.byIcon(Icons.qr_code_scanner_outlined), findsNothing);
  });

  testWidgets('native landing omits the report-tracking shortcut', (tester) async {
    await pumpLanding(tester);
    expect(find.text('Track a report'), findsNothing);
    expect(find.byIcon(Icons.manage_search_outlined), findsNothing);
  });

  for (final width in [320.0, 360.0, 430.0]) {
    testWidgets('compact landing at ${width.toInt()}px retains services and balanced footer spacing', (tester) async {
      await pumpLanding(tester, width: width, height: 900);
      expect(find.text('Community Report'), findsOneWidget);
      expect(find.text('Establishment Portal'), findsOneWidget);
      expect(find.text('Staff Sign In'), findsOneWidget);
      expect(find.text('Verify a posted permit'), findsNothing);
      expect(find.text('Track a report'), findsNothing);
      final footer = find.text('Official Mauban LGU e-Service · Sanitary Section');
      await tester.ensureVisible(footer);
      await tester.pumpAndSettle();
      final card = find.ancestor(of: find.text('Establishment Portal'), matching: find.byType(InkWell)).first;
      final gap = tester.getTopLeft(footer).dy - tester.getBottomLeft(card).dy;
      expect(gap, inInclusiveRange(20, 28));
      expect(tester.getRect(card).left, greaterThanOrEqualTo(0));
      expect(tester.getRect(card).right, lessThanOrEqualTo(width));
      final staff = find.widgetWithText(OutlinedButton, 'Staff Sign In');
      expect(tester.getSize(staff).height, greaterThanOrEqualTo(44));
      expect(tester.takeException(), isNull);
    });
  }
}
