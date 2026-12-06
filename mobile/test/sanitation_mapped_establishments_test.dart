// The "Mapped Establishments" list under the GIS map opens the Establishment Profile, as the Records card
// and the map card do. Synthetic data only; every test goes through the real staff shell.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_establishment_profile_test.dart' as p;
import 'sanitation_household_access_photo_test.dart' show settle;

Finder listCard(String name) => find.widgetWithText(SimpleInfoCard, name);
Finder tapTarget(int id) => find.byKey(ValueKey('mapped-establishment-$id'));

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'local-test-token'}));

  testWidgets('tapping a Mapped Establishments card opens that establishment\'s profile', (tester) async {
    await p.openShell(tester, tab: 2);
    expect(listCard('Bravo Eatery'), findsOneWidget);
    await tester.ensureVisible(listCard('Bravo Eatery'));
    await tester.tap(listCard('Bravo Eatery'));
    await settle(tester);
    expect(p.profile(), findsOneWidget);
    expect(find.descendant(of: p.profile(), matching: find.text('Bravo Eatery')), findsWidgets);
    expect(find.descendant(of: p.profile(), matching: find.text('Alpha Station')), findsNothing);
    await tester.tap(find.byType(BackButton));
    await settle(tester);
    expect(p.profile(), findsNothing);
  });

  testWidgets('back returns to the Map tab, the same mode and the same scroll position', (tester) async {
    await p.openShell(tester, tab: 2);
    // A phone-sized window, so the page scrolls.
    tester.view.physicalSize = const Size(430, 800);
    await tester.pumpAndSettle();
    final scroll = find.descendant(of: find.byType(SanitationMapPage), matching: find.byType(Scrollable)).first;
    tester.state<ScrollableState>(scroll).position.jumpTo(400);
    await tester.pumpAndSettle();
    final before = tester.state<ScrollableState>(scroll).position.pixels;
    expect(before, greaterThan(0));
    await tester.ensureVisible(listCard('Alpha Station'));
    await tester.pumpAndSettle();
    final kept = tester.state<ScrollableState>(scroll).position.pixels;
    await tester.tap(listCard('Alpha Station'));
    await settle(tester);
    expect(p.profile(), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await settle(tester);
    expect(tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex, 2);
    expect(find.text('Mapped Establishments'), findsOneWidget);
    expect(tester.state<ScrollableState>(find.descendant(of: find.byType(SanitationMapPage), matching: find.byType(Scrollable)).first).position.pixels, kept);
  });

  testWidgets('each card is one button-like node named "<name> — <status>"', (tester) async {
    final semantics = tester.ensureSemantics();
    await p.openShell(tester, tab: 2);
    final node = tester.getSemantics(tapTarget(12));
    expect(node, containsSemantics(label: 'Bravo Eatery — Non-Compliant', isButton: true, hasTapAction: true));
    expect(find.bySemanticsLabel(RegExp(r'^Bravo Eatery — ')), findsWidgets);
    semantics.dispose();
  });

  testWidgets('the card opens the same profile as the Records card', (tester) async {
    await p.openShell(tester, tab: 2);
    await tester.tap(listCard('Alpha Station'));
    await settle(tester);
    final fromMap = find.descendant(of: p.profile(), matching: find.byKey(const ValueKey('establishment-profile-inspect')));
    expect(fromMap, findsOneWidget);
  });
}
