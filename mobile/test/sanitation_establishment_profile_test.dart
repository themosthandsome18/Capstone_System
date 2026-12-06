// Establishment Profile (staff app): a read-only profile opened from the Records list and from the
// Map's building pin (through a card). It shows the saved record, the latest finalized inspection with
// its requirements, notes and photo, and the same actions the Records card has. Every test goes through
// the real staff shell. Marker widgets are found by type name. Synthetic data only.
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'household_front_photo_test.dart' show photoBytes;
import 'sanitation_household_access_photo_test.dart' show setView, settle;
import 'sanitation_inspection_drafts_api_test.dart' show savedInspection;
import 'sanitation_staff_bootstrap_test.dart' show FakeStaffApi;

const token = 'local-test-token';

Map<String, dynamic> shop(int id, String name, Map<String, dynamic> extra) => {
      'id': id, 'business_name': name, 'owner_name': 'Synthetic Owner', 'business_type': 8,
      'business_type_name': 'Water Refilling Station', 'inspection_frequency': 'monthly', 'barangay': 'Daungan',
      'address': 'Purok 3, Rizal St.', 'contact_number': '09170000000', 'permit_number': 'SP-2026-001',
      'permit_expiry_date': '2027-03-31', 'permit_status': 'active', 'permit_status_label': 'Active',
      'compliance_status': 'good_standing', 'compliance_status_label': 'Good Standing',
      'latitude': 14.19, 'longitude': 121.72, ...extra,
    };

final alpha = shop(11, 'Alpha Station', {});
final bravo = shop(12, 'Bravo Eatery', {'compliance_status': 'violation', 'longitude': 121.76, 'latitude': 14.2});
// No coordinates, and almost nothing else recorded.
final charlie = {
  'id': 13, 'business_name': 'Charlie Cart', 'business_type': 8, 'business_type_name': 'Ambulant Food Vendor',
  'barangay': 'Daungan', 'latitude': null, 'longitude': null,
};
final dela = shop(14, 'Dela Warehouse', {'is_archived': true, 'compliance_status': 'no_permit', 'latitude': 14.17, 'longitude': 121.70});

Map<String, dynamic> finalized(int id, int establishment, String date, String next, String status,
        {List<Map<String, dynamic>>? items, String photo = ''}) =>
    {
      ...savedInspection(draft: false, id: id),
      'establishment': establishment, 'inspection_date': date, 'next_due_date': next,
      'status_after_inspection': status, 'photo_documentation': photo,
      'finalized_at': '${date}T01:02:03.123457Z', 'created_at': '${date}T01:02:03.123456Z',
      'checklist_items': items ?? [
        {'id': id * 10 + 1, 'requirement_name': 'Health Certificate', 'is_complied': true, 'notes': ''},
        {'id': id * 10 + 2, 'requirement_name': 'Water Potability Test', 'is_complied': false, 'notes': 'Retest in two weeks.\nBring the lab form.'},
      ],
    };

class ProfileApi extends FakeStaffApi {
  ProfileApi({super.staff, this.inspections = const [], this.photo, this.photoError});

  final List<Map<String, dynamic>> inspections;
  final Uint8List? photo;
  final Object? photoError;
  final inspectionReads = <int>[];
  final photoReads = <int>[];

  @override
  Future<List<SanitationInspectionRecord>> fetchSanitationInspections(int establishmentId,
      {required String expectedSessionToken}) async {
    inspectionReads.add(establishmentId);
    return inspections
        .where((row) => row['establishment'] == establishmentId)
        .map(SanitationInspectionRecord.fromJson)
        .toList();
  }

  @override
  Future<Uint8List?> fetchEstablishmentFrontPhoto(int establishmentId, {required String expectedSessionToken}) async {
    photoReads.add(establishmentId);
    if (photoError != null) throw photoError!;
    return photo;
  }

  @override
  Future<Map<String, dynamic>> fetchSanitationLocationRecord(int id,
          {required bool household, required String expectedSessionToken}) async =>
      throw const ApiException(statusCode: 503, message: 'Synthetic: not needed here.');
}

List<Map<String, dynamic>> history() => [
      finalized(31, 11, '2026-09-01', '2026-10-01', 'violation', items: [
        {'id': 1, 'requirement_name': 'Old requirement', 'is_complied': false, 'notes': 'Old note'},
      ]),
      finalized(33, 11, '2026-11-20', '2027-11-20', 'for_completion', photo: '/media/inspections/synthetic.jpg'),
      {...savedInspection(id: 34), 'establishment': 11, 'is_draft': true, 'inspection_date': '2026-12-01'},
      finalized(35, 12, '2026-11-05', '2026-12-05', 'violation'),
    ];

Future<ProfileApi> openShell(WidgetTester tester, {int tab = 1, ProfileApi? api}) async {
  final fake = api ??
      ProfileApi(
        staff: {'establishments': [alpha, bravo, charlie, dela], 'householdRecords': []},
        inspections: history(),
        photo: photoBytes,
      );
  setView(tester, const Size(430, 2600));
  await tester.pumpWidget(MaterialApp(
    home: SanitationMobileShell(api: fake, bootstrap: publicBootstrap2(), onRefresh: () async => publicBootstrap2()),
  ));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 100));
  await tester.tap(find.byType(NavigationDestination).at(tab));
  await tester.pumpAndSettle();
  return fake;
}

SanitationBootstrap publicBootstrap2() => SanitationBootstrap(
      businessTypes: [SanitationBusinessType(id: 8, name: 'Water Refilling Station', inspectionFrequency: 'monthly', requirements: const [])],
      establishments: const [],
      inspections: const [],
      complaints: const [],
      householdRecords: const [],
      barangays: const [BarangayItem(id: 1, name: 'Daungan')],
      notifications: const [],
    );

Finder card(int id) => find.byKey(ValueKey('establishment-card-open-$id'));
Finder profile() => find.byKey(const ValueKey('establishment-profile'));
Finder detail(String label) => find.byKey(ValueKey('establishment-detail-$label'));
String shown(WidgetTester tester, String label) => tester.widget<Text>(detail(label)).data!;
Finder kind(String name, [Finder? within]) {
  final finder = find.byWidgetPredicate((widget) => widget.runtimeType.toString() == name);
  return within == null ? finder : find.descendant(of: within, matching: finder);
}

Future<void> openProfile(WidgetTester tester, int id) async {
  await tester.tap(card(id));
  await settle(tester);
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: token}));

  group('from the Records list', () {
    testWidgets('a tap on a record opens its profile, not the inspection form', (tester) async {
      await openShell(tester);
      await openProfile(tester, 11);
      expect(profile(), findsOneWidget);
      expect(find.byType(SanitationInspectionPage), findsNothing);
      expect(find.text('Establishment Profile'), findsOneWidget);
    });

    testWidgets('the card\'s own buttons keep their direct behaviour', (tester) async {
      await openShell(tester);
      await tester.tap(find.widgetWithText(FilledButton, 'Inspect').first);
      await settle(tester);
      expect(find.byType(SanitationInspectionPage), findsOneWidget);
      expect(profile(), findsNothing);
    });

    testWidgets('Back returns to the Records tab with its search kept', (tester) async {
      await openShell(tester);
      await tester.enterText(find.byType(TextField).first, 'Alpha');
      await tester.pumpAndSettle();
      expect(card(12), findsNothing);
      await openProfile(tester, 11);
      await tester.tap(find.byType(BackButton));
      await settle(tester);
      expect(profile(), findsNothing);
      expect(find.widgetWithText(TextField, 'Alpha'), findsOneWidget);
      expect(card(11), findsOneWidget);
      expect(card(12), findsNothing);
      expect(tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex, 1);
    });
  });

  group('the profile', () {
    testWidgets('shows the saved record: header, details and last and next inspection', (tester) async {
      await openShell(tester);
      await openProfile(tester, 11);
      expect(find.descendant(of: profile(), matching: find.text('Alpha Station')), findsWidgets);
      expect(find.descendant(of: profile(), matching: find.text('Good Standing')), findsWidgets);
      expect(find.descendant(of: profile(), matching: find.text('Water Refilling Station')), findsWidgets);
      expect(shown(tester, 'Owner'), 'Synthetic Owner');
      expect(shown(tester, 'Barangay'), 'Daungan');
      expect(shown(tester, 'Address'), 'Purok 3, Rizal St.');
      expect(shown(tester, 'Permit number'), 'SP-2026-001');
      expect(shown(tester, 'Permit status'), 'Active');
      expect(shown(tester, 'Permit expiry'), '2027-03-31');
      expect(shown(tester, 'Last inspection'), '2026-11-20');
      expect(shown(tester, 'Next inspection'), '2027-11-20');
    });

    testWidgets('a record with almost nothing recorded shows dashes, never invented values', (tester) async {
      await openShell(tester);
      await openProfile(tester, 13);
      for (final label in ['Owner', 'Address', 'Permit number', 'Permit expiry', 'Last inspection', 'Next inspection']) {
        expect(shown(tester, label), '—', reason: label);
      }
      expect(find.byKey(const ValueKey('establishment-latest-inspection')), findsOneWidget);
      expect(find.text('No finalized inspection yet.'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('the latest finalized inspection: result, date, requirements with their notes', (tester) async {
      await openShell(tester);
      await openProfile(tester, 11);
      final latest = find.byKey(const ValueKey('establishment-latest-inspection'));
      expect(find.descendant(of: latest, matching: find.text('For Completion')), findsOneWidget);
      expect(find.descendant(of: latest, matching: find.text('2026-11-20')), findsWidgets);
      await tester.ensureVisible(latest);
      expect(find.descendant(of: latest, matching: find.text('Health Certificate')), findsOneWidget);
      expect(find.descendant(of: latest, matching: find.text('Water Potability Test')), findsOneWidget);
      expect(find.byKey(const ValueKey('establishment-requirement-0')), findsOneWidget);
      expect(find.descendant(of: find.byKey(const ValueKey('establishment-requirement-0')), matching: find.text('Complied')), findsOneWidget);
      expect(find.descendant(of: find.byKey(const ValueKey('establishment-requirement-1')), matching: find.text('Not complied')), findsOneWidget);
      // The note exactly as recorded, only where there is one.
      expect(tester.widget<Text>(find.byKey(const ValueKey('establishment-requirement-note-1'))).data, 'Retest in two weeks.\nBring the lab form.');
      expect(find.byKey(const ValueKey('establishment-requirement-note-0')), findsNothing);
      // Older inspections and drafts are not shown as the latest.
      expect(find.text('Old requirement'), findsNothing);
      expect(find.text('Old note'), findsNothing);
    });

    testWidgets('shows the inspection photo, and nothing when there is none', (tester) async {
      await openShell(tester);
      await openProfile(tester, 11);
      await tester.ensureVisible(find.text('Photo Documentation'));
      expect(find.text('Photo Documentation'), findsOneWidget);
      await tester.pageBack();
      await settle(tester);
      await openProfile(tester, 12);
      expect(find.text('Photo Documentation'), findsNothing);
    });

    testWidgets('shows the front photo when it can be fetched, and omits the section when not', (tester) async {
      await openShell(tester);
      await openProfile(tester, 11);
      expect(find.byKey(const ValueKey('establishment-profile-photo')), findsOneWidget);
      expect(find.byType(Image), findsWidgets);
      await tester.pageBack();
      await settle(tester);
      await openShell(tester, api: ProfileApi(
        staff: {'establishments': [alpha], 'householdRecords': []}, inspections: history(),
        photoError: const ApiException(statusCode: 404, message: 'none')));
      await openProfile(tester, 11);
      expect(find.byKey(const ValueKey('establishment-profile-photo')), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('a building stands on the location; without one it says so', (tester) async {
      await openShell(tester);
      await openProfile(tester, 11);
      final building = kind('BuildingMarker', find.byKey(const ValueKey('establishment-profile-map')));
      expect(building, findsOneWidget);
      expect((tester.widget(building) as dynamic).color, AppColors.green);
      await tester.pageBack();
      await settle(tester);
      await openProfile(tester, 13);
      expect(find.text('No location recorded'), findsOneWidget);
      expect(kind('BuildingMarker', profile()), findsNothing);
    });

    testWidgets('an archived establishment shows a banner and offers no inspection', (tester) async {
      await openShell(tester);
      await openProfile(tester, 14);
      expect(find.byKey(const ValueKey('establishment-profile-archived')), findsOneWidget);
      expect(find.byKey(const ValueKey('establishment-profile-inspect')), findsNothing);
      await tester.pageBack();
      await settle(tester);
      await openProfile(tester, 11);
      expect(find.byKey(const ValueKey('establishment-profile-archived')), findsNothing);
    });

    testWidgets('the actions open the same flows as the Records card', (tester) async {
      await openShell(tester);
      await openProfile(tester, 11);
      await tester.ensureVisible(find.byKey(const ValueKey('establishment-profile-inspect')));
      await tester.tap(find.byKey(const ValueKey('establishment-profile-inspect')));
      await settle(tester);
      final page = tester.widget<SanitationInspectionPage>(find.byType(SanitationInspectionPage));
      expect(page.initialEstablishment?.id, 11);
      await tester.pageBack();
      await settle(tester);
      expect(profile(), findsOneWidget);
      await tester.ensureVisible(find.byKey(const ValueKey('establishment-profile-front-photo')));
      await tester.tap(find.byKey(const ValueKey('establishment-profile-front-photo')));
      await settle(tester);
      expect(find.byType(EstablishmentFrontPhotoPage), findsOneWidget);
      Navigator.of(tester.element(find.byType(EstablishmentFrontPhotoPage))).pop();
      await settle(tester);
      await tester.ensureVisible(find.byKey(const ValueKey('establishment-profile-location')));
      await tester.tap(find.byKey(const ValueKey('establishment-profile-location')));
      await settle(tester);
      expect(find.byType(SavedSanitationLocationPage), findsOneWidget);
    });

    testWidgets('a read-only screen: nothing to type into', (tester) async {
      await openShell(tester);
      await openProfile(tester, 11);
      expect(find.descendant(of: profile(), matching: find.byType(TextField)), findsNothing);
    });
  });

  group('from the Map', () {
    Finder pin(int id) => find.byKey(ValueKey('establishment-map-tap-$id'));
    Finder mapCard() => find.byKey(const ValueKey('establishment-map-card'));

    testWidgets('a building pin opens a closable card, and the card opens the profile', (tester) async {
      final api = await openShell(tester, tab: 2);
      expect(pin(11), findsOneWidget);
      expect(mapCard(), findsNothing);
      await tester.tap(pin(11));
      await settle(tester);
      expect(mapCard(), findsOneWidget);
      for (final text in ['Alpha Station', 'Good Standing', 'Water Refilling Station', 'Daungan']) {
        expect(find.descendant(of: mapCard(), matching: find.text(text)), findsWidgets, reason: text);
      }
      expect(find.descendant(of: mapCard(), matching: find.textContaining('2027-11-20')), findsOneWidget);
      expect(find.descendant(of: mapCard(), matching: find.byType(Image)), findsOneWidget);
      expect(api.photoReads, [11]);
      expect(profile(), findsNothing);
      await tester.tap(find.byKey(const ValueKey('establishment-map-card-open')));
      await settle(tester);
      expect(profile(), findsOneWidget);
      // Back to the map, card still open, tab kept.
      await tester.tap(find.byType(BackButton));
      await settle(tester);
      expect(mapCard(), findsOneWidget);
      expect(tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex, 2);
      await tester.tap(find.byTooltip('Close details'));
      await tester.pump();
      expect(mapCard(), findsNothing);
    });

    testWidgets('the chosen building is larger and ringed, and drawn on top', (tester) async {
      await openShell(tester, tab: 2);
      final before = tester.getSize(kind('BuildingMarker', pin(11)));
      await tester.tap(pin(11));
      await settle(tester);
      final selected = kind('BuildingMarker', pin(11));
      expect((tester.widget(selected) as dynamic).selected, isTrue);
      expect(tester.getSize(selected).width, greaterThan(before.width));
      expect((tester.widget(kind('BuildingMarker', pin(12))) as dynamic).selected, isFalse);
      await tester.tap(pin(12));
      await settle(tester);
      expect((tester.widget(kind('BuildingMarker', pin(11))) as dynamic).selected, isFalse);
      expect((tester.widget(kind('BuildingMarker', pin(12))) as dynamic).selected, isTrue);
    });

    testWidgets('the pin still says "<name> — <status>" to assistive technology', (tester) async {
      final semantics = tester.ensureSemantics();
      await openShell(tester, tab: 2);
      // The pin and its Mapped Establishments card (Fix #15) carry the same name.
      expect(find.bySemanticsLabel('Alpha Station — Good Standing'), findsNWidgets(2));
      expect(find.bySemanticsLabel('Bravo Eatery — Non-Compliant'), findsNWidgets(2));
      semantics.dispose();
    });

    testWidgets('an establishment without a location has no pin and no card', (tester) async {
      await openShell(tester, tab: 2);
      expect(pin(13), findsNothing);
    });
  });
}
