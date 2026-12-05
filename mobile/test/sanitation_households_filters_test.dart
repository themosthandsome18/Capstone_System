// Households search and filters (owner-approved mockup, before the defense). Client-side on the
// loaded list: search name / house no. / household code, a barangay dropdown, status chips with
// counts that follow the search and barangay, "Clear filters", a result line, "House No." on the
// cards, an empty state; the filters survive refresh and tab changes (they live in the shell) and
// reset on sign-out (the shell is gone).
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_dashboard_ui_test.dart' show DashboardUiApi;
import 'sanitation_staff_bootstrap_test.dart' show publicBootstrap;

Map<String, dynamic> row(int id, String head, String barangay, String status, {String? house}) => {
      'id': id, 'household_code': 'HH-20261205-${id.toString().padLeft(4, '0')}', 'household_head': head,
      'barangay': barangay, 'status': status, 'last_survey_date': '2026-12-01',
      if (house != null) 'house_number': house,
    };

final rows = [
  row(1, 'Santos, Ana', 'Daungan', 'good_standing', house: '12-A'),
  row(2, 'Reyes, Ben', 'Daungan', 'violation', house: '7'),
  row(3, 'Cruz, Carla', 'Lual', 'violation'),
  row(4, 'Garcia, Dino', 'Lual', 'for_completion', house: 'Blk 9'),
  row(5, 'Mendoza, Elena', 'Polo', 'good_standing', house: ''),
];
List<HouseholdSanitationItem> items() => rows.map(HouseholdSanitationItem.fromJson).toList();

Future<void> pumpPage(WidgetTester tester, {Size size = const Size(430, 1600), double scale = 1}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    builder: (context, child) =>
        MediaQuery(data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)), child: child!),
    home: Scaffold(body: SanitationHouseholdsPage(
      householdRecords: items(), onOpenHouseholdSurvey: () {}, onRefresh: () async {}, refreshing: false)),
  ));
  await tester.pump();
}

List<String> shownHeads(WidgetTester tester) =>
    tester.widgetList<SimpleInfoCard>(find.byType(SimpleInfoCard)).map((card) => card.title).toList();
Finder chip(String label) => find.byKey(ValueKey('household-status-chip-$label'));
String chipText(WidgetTester tester, String label) =>
    tester.widget<Text>(find.descendant(of: chip(label), matching: find.byType(Text)).first).data!;
Future<void> search(WidgetTester tester, String text) async {
  await tester.enterText(find.byKey(const ValueKey('household-search')), text);
  await tester.pump();
}
Future<void> chooseBarangay(WidgetTester tester, String label) async {
  await tester.tap(find.byKey(const ValueKey('household-barangay')));
  await tester.pumpAndSettle();
  await tester.tap(find.text(label).last);
  await tester.pumpAndSettle();
}
String resultLine(WidgetTester tester) =>
    tester.widget<Text>(find.byKey(const ValueKey('household-result-line'))).data!;

void main() {
  testWidgets('search matches head name, house number and household code (trimmed, any case)', (tester) async {
    await pumpPage(tester);
    expect(find.text('Search name, house no. or ID'), findsOneWidget);
    expect(shownHeads(tester).length, 5);
    await search(tester, '  SANTOS ');
    expect(shownHeads(tester), ['Santos, Ana']);
    await search(tester, ' blk 9');
    expect(shownHeads(tester), ['Garcia, Dino']);
    await search(tester, 'hh-20261205-0003');
    expect(shownHeads(tester), ['Cruz, Carla']);
  });

  testWidgets('barangay dropdown and status chips with counts that follow search and barangay', (tester) async {
    await pumpPage(tester);
    expect(chipText(tester, 'all'), 'All (5)');
    expect(chipText(tester, 'good_standing'), 'Good Standing (2)');
    expect(chipText(tester, 'for_completion'), 'For Compliance (1)');
    expect(chipText(tester, 'violation'), 'Needs Assistance (2)');
    expect(resultLine(tester), '5 households · All barangays');
    await chooseBarangay(tester, 'Daungan');
    expect(chipText(tester, 'all'), 'All (2)');
    expect(chipText(tester, 'violation'), 'Needs Assistance (1)');
    await tester.ensureVisible(chip('violation'));
    await tester.tap(chip('violation'));
    await tester.pump();
    expect(shownHeads(tester), ['Reyes, Ben']);
    expect(resultLine(tester), '1 household · Daungan');
    // The chip colours are the household status colours of 1.2.7+17.
    final selected = tester.widget<ChoiceChip>(find.descendant(of: chip('violation'), matching: find.byType(ChoiceChip)));
    expect(selected.selected, isTrue);
    expect(selected.selectedColor, householdStatusBackground('violation'));
    await search(tester, 'zzz');
    expect(chipText(tester, 'all'), 'All (0)');
  });

  testWidgets('Clear filters and the empty state', (tester) async {
    await pumpPage(tester);
    await search(tester, 'nobody here');
    expect(shownHeads(tester), isEmpty);
    expect(find.text('No households match these filters'), findsOneWidget);
    await tester.tap(find.widgetWithText(TextButton, 'Clear filters').last);
    await tester.pump();
    expect(shownHeads(tester).length, 5);
    expect(tester.widget<TextField>(find.byKey(const ValueKey('household-search'))).controller!.text, '');
    expect(find.text('No households match these filters'), findsNothing);
  });

  testWidgets('cards show House No. or a dash', (tester) async {
    await pumpPage(tester);
    final subtitles = {
      for (final card in tester.widgetList<SimpleInfoCard>(find.byType(SimpleInfoCard))) card.title: card.subtitle,
    };
    expect(subtitles['Santos, Ana'], contains('House No. 12-A'));
    expect(subtitles['Cruz, Carla'], contains('House No. —'));
    expect(subtitles['Mendoza, Elena'], contains('House No. —'));
  });

  testWidgets('360 px at 2.0x text: no overflow, chips scroll, 48 px targets', (tester) async {
    await pumpPage(tester, size: const Size(360, 1600), scale: 2);
    expect(tester.takeException(), isNull);
    expect(find.byType(SingleChildScrollView), findsWidgets);
    expect(tester.getSize(find.byKey(const ValueKey('household-barangay'))).height, greaterThanOrEqualTo(48));
    expect(tester.getSize(chip('all')).height, greaterThanOrEqualTo(48));
  });

  group('in the staff app shell', () {
    setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'test-session'}));

    testWidgets('filters survive refresh and tab changes', (tester) async {
      final api = _HouseholdsApi();
      tester.view.physicalSize = const Size(430, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(home: SanitationMobileShell(
        api: api, bootstrap: publicBootstrap(), onRefresh: () async => publicBootstrap())));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Households').last);
      await tester.pumpAndSettle();
      await search(tester, 'reyes');
      expect(shownHeads(tester), ['Reyes, Ben']);
      await tester.tap(find.byIcon(Icons.refresh).first);
      await tester.pumpAndSettle();
      expect(api.staffCalls, greaterThan(1));
      expect(shownHeads(tester), ['Reyes, Ben']);
      await tester.tap(find.text('Home').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Households').last);
      await tester.pumpAndSettle();
      expect(shownHeads(tester), ['Reyes, Ben']);
      expect(tester.widget<TextField>(find.byKey(const ValueKey('household-search'))).controller!.text, 'reyes');
    });
  });
}

class _HouseholdsApi extends DashboardUiApi {
  @override
  Future<Map<String, dynamic>> fetchSanitationStaffRecords() async {
    staffCalls++;
    return {'establishments': [], 'householdRecords': rows};
  }
}
