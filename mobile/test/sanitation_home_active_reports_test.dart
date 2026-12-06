// Fix #18 (B): Home lists the latest ACTIVE community reports (not only pending) and the reports
// assigned to the signed-in account; each opens the read-only Report Profile; the Complaints
// screen names its sections for what they hold. Synthetic data; reporter data never appears.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_dashboard_ui_test.dart' show DashboardUiApi;
import 'sanitation_household_access_photo_test.dart' show settle;
import 'sanitation_staff_bootstrap_test.dart' show publicBootstrap;

Map<String, dynamic> row(int id, String status, String date,
        {String assigned = '', int? assignedId}) =>
    {
      'id': id, 'complaint_id': 'CMP-$id', 'category': 'Cat-$id', 'barangay': 'Brgy-$id',
      'description': 'Description $id', 'status': status, 'priority': id.isEven ? 'high' : 'medium',
      'reported_date': date, 'assigned_inspector': assigned,
      if (assignedId != null) 'assigned_inspector_id': assignedId,
      'complainant_name': 'PRIVATE REPORTER', 'contact_number': 'PRIVATE CONTACT',
    };

final rows = [
  row(1, 'pending', '2026-11-01'),
  row(2, 'investigating', '2026-11-05', assigned: 'Local Inspector'),
  row(3, 'resolved', '2026-11-09', assigned: 'Local Inspector'),
  row(4, 'rejected', '2026-11-08'),
  row(5, 'investigating', '2026-11-03'),
  row(6, 'pending', '2026-11-07'),
  row(7, 'investigating', '2026-11-06', assigned: 'Dup Name'),
  row(8, 'pending', '2026-11-02', assigned: 'Local Inspector'),
  row(9, 'pending', '2026-11-04', assigned: 'Local Inspector', assignedId: 99),
  row(10, 'investigating', '2026-10-30', assigned: 'Local Inspector', assignedId: 42),
];

class HomeApi extends DashboardUiApi {
  HomeApi({List<Map<String, dynamic>>? reports, this.inspectorsFail = false}) : reports = reports ?? rows;
  final List<Map<String, dynamic>> reports;
  final bool inspectorsFail;

  @override
  Future<Map<String, dynamic>> fetchSanitationStaffIdentity({String? expectedSessionToken}) async => {
        'user': {'id': 42, 'display_name': 'Local Inspector', 'username': 'local'},
      };

  @override
  Future<Map<String, dynamic>> fetchSanitationStaffRecords() async => {
        'establishments': [],
        'householdRecords': [],
        'complaintData': {'rows': reports},
      };

  @override
  Future<List<Map<String, dynamic>>> fetchSanitationInspectors() async {
    if (inspectorsFail) throw StateError('synthetic');
    return [
      {'id': 42, 'name': 'Local Inspector'},
      {'id': 50, 'name': 'Dup Name'},
      {'id': 51, 'name': 'Dup Name'},
    ];
  }
}

Future<void> pumpHome(WidgetTester tester, HomeApi api) async {
  tester.view.physicalSize = const Size(430, 4000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(MaterialApp(
    home: SanitationMobileShell(
        api: api, bootstrap: publicBootstrap(), onRefresh: () async => publicBootstrap()),
  ));
  await tester.pump();
  await settle(tester);
}

Finder section(String key) => find.byKey(ValueKey(key));
List<String> cardIds(WidgetTester tester, String sectionKey) => tester
    .widgetList(find.descendant(of: section(sectionKey), matching: find.byWidgetPredicate((w) =>
        w.key is ValueKey && '${(w.key as ValueKey).value}'.startsWith('home-report-'))))
    .map((w) => '${(w.key as ValueKey).value}'.replaceFirst('home-report-', ''))
    .toList();

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'test-session'}));

  testWidgets('Home lists the latest active reports: newest first, at most 5, none resolved or rejected',
      (tester) async {
    await pumpHome(tester, HomeApi());
    expect(find.text('Active community reports'), findsOneWidget);
    expect(cardIds(tester, 'home-active-reports'), ['6', '7', '2', '9', '5']);
    expect(find.descendant(of: section('home-active-reports'), matching: find.text('Cat-3')), findsNothing);
    expect(find.descendant(of: section('home-active-reports'), matching: find.text('Cat-4')), findsNothing);
  });

  testWidgets('a card shows the report date from the bootstrap row, not "unavailable"', (tester) async {
    await pumpHome(tester, HomeApi());
    final card = find.byKey(const ValueKey('home-report-6'));
    expect(find.descendant(of: card, matching: find.text('11/7/2026')), findsOneWidget);
    expect(find.text('Submission time unavailable'), findsNothing);
  });

  testWidgets('tapping a Home card opens the Report Profile: the reporter name shown, the phone never', (tester) async {
    await pumpHome(tester, HomeApi());
    await tester.tap(find.byKey(const ValueKey('home-report-6')));
    await settle(tester);
    expect(find.byKey(const ValueKey('report-profile')), findsOneWidget);
    expect(find.textContaining('Description 6'), findsOneWidget);
    expect(find.text('PRIVATE REPORTER'), findsOneWidget);
    expect(find.textContaining('PRIVATE CONTACT'), findsNothing);
  });

  testWidgets('See all opens the active list, not the pending-only list', (tester) async {
    await pumpHome(tester, HomeApi());
    await tester.ensureVisible(find.text('See all'));
    await tester.tap(find.text('See all'));
    await settle(tester);
    expect(find.byType(SanitationReportsPage), findsOneWidget);
    expect(find.text('Pending complaints'), findsNothing);
    expect(find.text('Cat-5'), findsWidgets);
    expect(find.text('Cat-3'), findsNothing);
  });

  testWidgets('the Complaints screen names its sections for what they hold', (tester) async {
    await pumpHome(tester, HomeApi());
    await tester.ensureVisible(find.text('See all'));
    await tester.tap(find.text('See all'));
    await settle(tester);
    expect(find.text('Reports you submitted from this phone'), findsOneWidget);
    expect(find.text('Reports from the web or the public form appear under Active community reports.'),
        findsOneWidget);
    expect(find.text('Submitted Community Reports'), findsNothing);
    expect(find.text('Active community reports'), findsOneWidget);
    expect(find.text('Compliance & Alerts'), findsNothing);
    expect(find.text('No community reports submitted yet'), findsOneWidget);
  });

  testWidgets('Assigned to me lists only the signed-in account: exact id, unique name; not a shared name',
      (tester) async {
    await pumpHome(tester, HomeApi());
    expect(find.text('Assigned to me'), findsOneWidget);
    // 2 and 8: the name belongs to one account (mine). 10: exact id 42. 9: id 99 is someone else.
    // 7: "Dup Name" belongs to two accounts, so nobody. 3: resolved.
    expect(cardIds(tester, 'home-assigned-reports'), ['2', '8', '10']);
  });

  testWidgets('a card under Assigned to me opens the Report Profile', (tester) async {
    await pumpHome(tester, HomeApi());
    await tester.tap(find.descendant(of: section('home-assigned-reports'), matching: find.byKey(const ValueKey('home-report-8'))));
    await settle(tester);
    expect(find.byKey(const ValueKey('report-profile')), findsOneWidget);
    expect(find.textContaining('Description 8'), findsOneWidget);
  });

  testWidgets('empty states, and a failed inspector list fails closed', (tester) async {
    await pumpHome(tester, HomeApi(reports: [row(1, 'resolved', '2026-11-01')]));
    expect(find.text('No active community reports.'), findsOneWidget);
    expect(find.text('No reports assigned to you.'), findsOneWidget);
  });

  testWidgets('if the inspector list cannot be read, nothing is claimed as assigned to me', (tester) async {
    await pumpHome(tester, HomeApi(inspectorsFail: true));
    expect(cardIds(tester, 'home-assigned-reports'), isEmpty);
    expect(find.text('No reports assigned to you.'), findsNothing);
    expect(find.text('Assigned reports could not be checked. Refresh to retry.'), findsOneWidget);
  });

  testWidgets('reporter name and phone are nowhere on the Home or Complaints lists (only on the profile, name only)', (tester) async {
    await pumpHome(tester, HomeApi());
    expect(find.textContaining('PRIVATE'), findsNothing);
    await tester.ensureVisible(find.text('See all'));
    await tester.tap(find.text('See all'));
    await settle(tester);
    expect(find.textContaining('PRIVATE'), findsNothing);
  });
}
