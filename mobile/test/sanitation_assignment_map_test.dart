// Assigned inspections (owner request before the defense): tapping the "Inspection assigned" notice
// opens the report's location on the map, centred, with a marker and a details sheet (place, address,
// schedule, inspector, notes the staff may see). A report without an exact location shows the details
// and says so; a report no longer in the list says that.
import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:latlong2/latlong.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_dashboard_ui_test.dart' show DashboardUiApi;
import 'sanitation_staff_bootstrap_test.dart' show publicBootstrap;

Map<String, dynamic> complaint({bool eligible = true}) => {
      'id': 41, 'complaint_id': 'CMP-2026-0041', 'category': 'Contaminated Water Source', 'barangay': 'Daungan',
      'location_address': 'Purok 3, near the chapel', 'description': 'Greenish water from the communal well.',
      'status': 'pending', 'priority': 'high', 'latitude': 14.1881, 'longitude': 121.7312,
      'location_source': eligible ? 'reporter_provided' : 'barangay_approximate', 'map_location_eligible': eligible,
      'establishment_name': 'Kapehan sa Bayan', 'assigned_inspector': 'Ivy Inspector',
      'inspection_scheduled_date': '2026-12-08', 'inspection_scheduled_time': '09:30',
      'inspection_schedule_note': 'Bring water test kit.',
    };

class AssignmentApi extends DashboardUiApi {
  AssignmentApi({this.rows = const []});
  List<Map<String, dynamic>> rows;
  @override
  Future<Map<String, dynamic>> fetchSanitationStaffRecords() async => {
        ...await super.fetchSanitationStaffRecords(),
        'complaintData': {'summary': {}, 'rows': rows},
      };
  @override
  Future<Map<String, dynamic>> fetchSanitationNotifications({int limit = 30}) async => {
        'unread_count': 1, 'module_unread_count': 1,
        'results': [
          {'id': 70, 'title': 'Inspection assigned', 'message': 'You have been assigned: Kapehan sa Bayan — 8 Dec 2026, 9:30 AM',
            'notification_type': 'system', 'related_model': 'SanitaryComplaint', 'related_object_id': '41',
            'is_read': false, 'created_at': DateTime.now().toIso8601String()},
        ],
      };
  @override
  Future<Map<String, dynamic>> markSanitationNotificationRead(int id) async => {'id': id};
}

Future<void> openAssignment(WidgetTester tester, AssignmentApi api, {Size size = const Size(412, 900), double scale = 1}) async {
  SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'session-a'});
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    builder: (context, child) =>
        MediaQuery(data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)), child: child!),
    home: SanitationMobileShell(api: api, bootstrap: publicBootstrap(), onRefresh: () async => publicBootstrap()),
  ));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 100));
  await tester.tap(find.byTooltip('Notifications').first);
  await tester.pumpAndSettle();
  await tester.tap(find.text('Inspection assigned'));
  await tester.pumpAndSettle();
}

void main() {
  test('schedule label', () {
    expect(sanitationScheduleLabel('2026-12-08', '09:30'), 'Tue, 8 Dec 2026 · 9:30 AM');
    expect(sanitationScheduleLabel('2026-12-08', '13:05'), 'Tue, 8 Dec 2026 · 1:05 PM');
    expect(sanitationScheduleLabel('', ''), 'Not scheduled yet');
  });

  testWidgets('the notice opens the location on the map, centred, with a marker and the details', (tester) async {
    await openAssignment(tester, AssignmentApi(rows: [complaint()]));
    expect(find.byType(SanitationAssignmentMapPage), findsOneWidget);
    expect(find.byKey(const ValueKey('assignment-map-pin')), findsOneWidget);
    final map = tester.widget<FlutterMap>(find.byType(FlutterMap));
    expect(map.options.initialCenter, const LatLng(14.1881, 121.7312));
    final sheet = find.byKey(const ValueKey('assignment-details-sheet'));
    for (final text in ['Kapehan sa Bayan', 'Purok 3, near the chapel, Daungan', 'Tue, 8 Dec 2026 · 9:30 AM',
      'Ivy Inspector', 'Bring water test kit.', 'Greenish water from the communal well.']) {
      expect(find.descendant(of: sheet, matching: find.textContaining(text)), findsOneWidget, reason: text);
    }
    // The pin is on the screen, above the sheet.
    final pin = tester.getCenter(find.byKey(const ValueKey('assignment-map-pin')));
    expect(pin.dy, lessThan(tester.getRect(sheet).top));
  });

  testWidgets('a report with only a barangay location shows the details without a map', (tester) async {
    await openAssignment(tester, AssignmentApi(rows: [complaint(eligible: false)]));
    expect(find.byType(FlutterMap), findsNothing);
    expect(find.byKey(const ValueKey('assignment-no-map')), findsOneWidget);
    expect(find.textContaining('Bring water test kit.'), findsOneWidget);
  });

  testWidgets('a report no longer in the list says so', (tester) async {
    await openAssignment(tester, AssignmentApi());
    expect(find.byType(SanitationAssignmentMapPage), findsNothing);
    expect(find.text('This report is no longer in the open reports list.'), findsOneWidget);
  });

  testWidgets('360 px at 2.0x text: no overflow', (tester) async {
    await openAssignment(tester, AssignmentApi(rows: [complaint()]), size: const Size(360, 800), scale: 2);
    expect(tester.takeException(), isNull);
    expect(find.byType(SanitationAssignmentMapPage), findsOneWidget);
  });
}
