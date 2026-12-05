// N3: the staff app's in-app notifications (backend N1 + field recipients). The badge polls
// ?module=sanitation&limit=1 every 60 s only while the app is in the foreground and signed in; the
// page shows the account's own latest 30 (unread dot and tint, icon and colour by related_model,
// relative time), tap = mark read and open the related screen, Mark all read, pull-to-refresh,
// empty and error states; public advisories stay on the page; stale answers are ignored; the
// signed-out (public) screens never call these endpoints.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_dashboard_ui_test.dart' show DashboardUiApi;
import 'sanitation_staff_bootstrap_test.dart' show publicBootstrap;

final now = DateTime.now();
Map<String, dynamic> notice(int id, String title, String model, {bool read = false, String type = 'system', int minutes = 5}) => {
      'id': id, 'title': title, 'message': '$title message', 'notification_type': type, 'module': 'sanitation',
      'is_read': read, 'related_model': model, 'related_object_id': '$id',
      'action_url': '', 'created_at': now.subtract(Duration(minutes: minutes)).toIso8601String(),
    };

final fullList = [
  notice(1, 'New community report', 'SanitaryComplaint'),
  notice(2, 'New establishment', 'SanitaryEstablishment', minutes: 90),
  notice(3, 'Sanitary Violation: Synthetic Grill', 'SanitaryEstablishment', type: 'violation_alert', read: true),
  notice(4, 'Households surveyed', 'HouseholdSurveyDay', read: true),
  notice(5, 'Permit released', 'SanitaryPermitRenewal', read: true, minutes: 3000),
];

class NoticesApi extends DashboardUiApi {
  int unread = 2;
  List<Map<String, dynamic>> results = fullList;
  final List<int> limits = [];
  final List<int> markedRead = [];
  int markAllCalls = 0;
  Completer<Map<String, dynamic>>? pendingPoll;
  Object? listError;

  @override
  Future<Map<String, dynamic>> fetchSanitationNotifications({int limit = 30}) async {
    limits.add(limit);
    if (limit == 1 && pendingPoll != null) return pendingPoll!.future;
    if (limit != 1 && listError != null) throw listError!;
    return {'unread_count': unread + 1, 'module_unread_count': unread, 'results': limit == 1 ? results.take(1).toList() : results};
  }

  // The staff bootstrap still sends its computed list (advisories plus complaint and permit rows) for
  // older apps; this app keeps only the advisories from it.
  @override
  Future<Map<String, dynamic>> fetchSanitationStaffRecords() async => {
        ...await super.fetchSanitationStaffRecords(),
        'notifications': [
          {'id': 'advisory-1', 'type': 'sanitation', 'title': 'Water interruption', 'message': 'Synthetic advisory'},
          {'id': 'permit-9', 'type': 'permit', 'title': 'Permit expiring soon', 'message': 'Computed row'},
        ],
      };

  @override
  Future<Map<String, dynamic>> markSanitationNotificationRead(int id) async {
    markedRead.add(id);
    return {'id': id, 'is_read': true};
  }

  @override
  Future<Map<String, dynamic>> markAllSanitationNotificationsRead() async {
    markAllCalls++;
    return {'count': unread};
  }
}

Future<void> pumpShell(WidgetTester tester, NoticesApi api, {Size size = const Size(430, 1600), double scale = 1}) async {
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
}

Finder badge() => find.byKey(const ValueKey('sanitation-notification-badge'));
String badgeText(WidgetTester tester) =>
    tester.widget<Text>(find.descendant(of: badge().first, matching: find.byType(Text))).data!;
Future<void> openPage(WidgetTester tester) async {
  await tester.tap(find.byTooltip('Notifications').first);
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'test-session'}));

  test('kind, colour and badge helpers', () {
    final kinds = fullList.map((raw) => staffNoticeKind(StaffNotification.fromJson(raw)!)).toList();
    expect(kinds, ['report', 'establishment', 'violation', 'household', 'other']);
    // Without related_model (an older answer) the N1 titles decide.
    expect(staffNoticeKind(const StaffNotification(id: 1, title: 'New community report', message: '')), 'report');
    expect(staffNoticeLook('violation').color, const Color(0xFFC81E1E));
    expect(staffNoticeLook('report').color, const Color(0xFFB45309));
    expect(staffNoticeLook('household').color, const Color(0xFF1D5FC2));
    expect(staffNoticeLook('establishment').color, AppColors.deepGreen);
    expect([sanitationBadgeText(1), sanitationBadgeText(99), sanitationBadgeText(100)], ['1', '99', '99+']);
    expect(staffNoticeAgo(now.subtract(const Duration(minutes: 5)), now), '5 min ago');
  });

  testWidgets('the bell shows the unread count, 99+ at most', (tester) async {
    final api = NoticesApi();
    await pumpShell(tester, api);
    expect(api.limits, [1]);
    expect(badgeText(tester), '2');
    api.unread = 250;
    await tester.pump(sanitationNotificationPollInterval);
    await tester.pump();
    expect(badgeText(tester), '99+');
    api.unread = 0;
    await tester.pump(sanitationNotificationPollInterval);
    await tester.pump();
    expect(badge(), findsNothing);
  });

  testWidgets('polls every 60 s only in the foreground and asks again on resume', (tester) async {
    final api = NoticesApi();
    await pumpShell(tester, api);
    await tester.pump(sanitationNotificationPollInterval);
    expect(api.limits.where((limit) => limit == 1).length, 2);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump(sanitationNotificationPollInterval * 4);
    expect(api.limits.where((limit) => limit == 1).length, 2);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    await tester.pump();
    expect(api.limits.where((limit) => limit == 1).length, 3);
  });

  testWidgets('the page lists the latest 30 with unread dot and tint, colours and relative time; advisories stay', (tester) async {
    final api = NoticesApi();
    await pumpShell(tester, api);
    await openPage(tester);
    expect(api.limits.last, 30);
    expect(find.byKey(const ValueKey('staff-notice-unread-1')), findsOneWidget);
    expect(find.byKey(const ValueKey('staff-notice-unread-2')), findsOneWidget);
    expect(find.byKey(const ValueKey('staff-notice-unread-3')), findsNothing);
    expect(tester.widget<Card>(find.byKey(const ValueKey('staff-notice-1'))).color, const Color(0xFFF1F8F4));
    expect(tester.widget<Card>(find.byKey(const ValueKey('staff-notice-4'))).color, Colors.white);
    for (final kind in ['report', 'establishment', 'violation', 'household', 'other']) {
      expect(find.byKey(ValueKey('staff-notice-icon-$kind')), findsOneWidget, reason: kind);
    }
    expect(find.text('5 min ago'), findsWidgets);
    expect(find.text('Public advisories'), findsOneWidget);
    expect(find.text('Water interruption'), findsOneWidget);
    // The old computed complaint / permit rows of the bootstrap are no longer on the page.
    expect(find.text('Permit expiring soon'), findsNothing);
  });

  testWidgets('tapping an unread notice marks it read and opens its screen', (tester) async {
    final api = NoticesApi();
    await pumpShell(tester, api);
    await openPage(tester);
    await tester.tap(find.text('New community report'));
    await tester.pumpAndSettle();
    expect(api.markedRead, [1]);
    expect(find.byType(SanitationStaffNotificationsPage), findsNothing);
    expect(find.byType(SanitationReportsPage), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(badgeText(tester), '1');
    // A notice without a screen of its own is only marked read.
    await openPage(tester);
    await tester.tap(find.text('Permit released'));
    await tester.pumpAndSettle();
    expect(find.byType(SanitationStaffNotificationsPage), findsOneWidget);
  });

  testWidgets('Mark all read clears the badge and the dots', (tester) async {
    final api = NoticesApi();
    await pumpShell(tester, api);
    await openPage(tester);
    await tester.tap(find.byKey(const ValueKey('notifications-mark-all')));
    await tester.pumpAndSettle();
    expect(api.markAllCalls, 1);
    expect(find.byKey(const ValueKey('staff-notice-unread-1')), findsNothing);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(badge(), findsNothing);
  });

  testWidgets('a late poll begun before Mark all read cannot bring the badge back', (tester) async {
    final api = NoticesApi();
    await pumpShell(tester, api);
    await openPage(tester);
    api.pendingPoll = Completer();
    await tester.pump(sanitationNotificationPollInterval); // a poll is now in flight
    await tester.tap(find.byKey(const ValueKey('notifications-mark-all')));
    await tester.pumpAndSettle();
    api.pendingPoll!.complete({'unread_count': 9, 'module_unread_count': 7, 'results': []});
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(badge(), findsNothing);
  });

  testWidgets('an answer for an older session is ignored', (tester) async {
    final api = NoticesApi()..pendingPoll = Completer();
    await pumpShell(tester, api);
    final prefs = await SharedPreferences.getInstance();
    await setStaffSessionToken(prefs, 'another-session');
    api.pendingPoll!.complete({'unread_count': 5, 'module_unread_count': 5, 'results': []});
    await tester.pump();
    await tester.pump();
    expect(badge(), findsNothing);
  });

  testWidgets('empty and error states; Retry; the other screens keep working', (tester) async {
    final api = NoticesApi()..listError = const ApiException(statusCode: 503, message: 'down');
    await pumpShell(tester, api);
    await openPage(tester);
    expect(find.text('The notifications could not be loaded.'), findsOneWidget);
    api
      ..listError = null
      ..results = []
      ..unread = 0;
    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();
    expect(find.text('No notifications yet'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('Good day, Local Inspector'), findsOneWidget);
  });

  testWidgets('360 px at 2.0x text: page and bell without overflow', (tester) async {
    final api = NoticesApi();
    await pumpShell(tester, api, size: const Size(360, 1600), scale: 2);
    expect(tester.takeException(), isNull);
    await openPage(tester);
    expect(tester.takeException(), isNull);
    expect(find.text('New community report'), findsOneWidget);
  });

  testWidgets('signed out (public screens): the endpoints are never called', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final api = NoticesApi();
    tester.view.physicalSize = const Size(430, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(home: SanitationAccessGateway(
      api: api, bootstrap: publicBootstrap(), onRefresh: () async => publicBootstrap())));
    await tester.pumpAndSettle();
    await tester.pump(sanitationNotificationPollInterval * 3);
    expect(api.limits, isEmpty);
    expect(api.markedRead, isEmpty);
    expect(api.markAllCalls, 0);
  });
}
