// Groupmate finding #4: the Community Report form layout (owner-approved design).
// "Your details" first; the categories in a bounded, scrollable 2-column box with a
// visible scroll cue; first-error focus follows the new order. Rules and payload unchanged.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_community_report_test.dart' show FakeReportApi, barangays, enter, submit;

const boxKey = ValueKey('community-report-category-box');
const fadeKey = ValueKey('community-report-category-fade');
const selectedFill = Color(0xFFEAF3DE);
const selectedInk = Color(0xFF3B6D11);

Future<FakeReportApi> pumpForm(WidgetTester tester, {Size size = const Size(412, 7000), double scale = 1}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  final api = FakeReportApi();
  await tester.pumpWidget(MaterialApp(
    builder: (context, child) =>
        MediaQuery(data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)), child: child!),
    theme: ThemeData(fontFamily: 'Roboto'),
    home: SanitationReportPage(api: api, barangays: barangays),
  ));
  await tester.pumpAndSettle();
  if (find.byType(Dialog).evaluate().isNotEmpty) {
    await tester.tap(find.descendant(of: find.byType(Dialog), matching: find.byIcon(Icons.close)));
    await tester.pumpAndSettle();
  }
  return api;
}

Finder chip(String label) => find.widgetWithText(ChoiceChip, label);
Finder field(String label) => find.widgetWithText(TextField, label);
Finder innerScrollable() => find.descendant(of: find.byKey(boxKey), matching: find.byType(Scrollable));
/// The label is drawn in full inside its chip: wrapped, never clipped or cut.
void expectWholeLabel(WidgetTester tester, String category) {
  final paragraph = tester.renderObject<RenderParagraph>(
      find.descendant(of: chip(category), matching: find.text(category)));
  final chipRect = tester.getRect(chip(category));
  final textRect = tester.getRect(find.descendant(of: chip(category), matching: find.text(category)));
  expect(paragraph.didExceedMaxLines, isFalse, reason: category);
  expect(textRect.left, greaterThanOrEqualTo(chipRect.left), reason: category);
  expect(textRect.right, lessThanOrEqualTo(chipRect.right), reason: '$category is cut off on the right');
  expect(textRect.bottom, lessThanOrEqualTo(chipRect.bottom), reason: '$category is cut off at the bottom');
  // A label laid out on one infinitely wide line is wider than its chip.
  expect(paragraph.size.width, lessThanOrEqualTo(chipRect.width), reason: category);
}

bool focused(WidgetTester tester, Finder textField) =>
    tester.widget<EditableText>(find.descendant(of: textField, matching: find.byType(EditableText))).focusNode.hasFocus;

/// Loads the real Roboto (the Android font) from the Flutter SDK, so label widths
/// match a phone: the default test font draws every character 1 em wide.
Future<void> loadRoboto() async {
  var dir = File(Platform.resolvedExecutable).parent;
  while (dir.parent.path != dir.path && !Directory('${dir.path}/bin/cache/artifacts/material_fonts').existsSync()) {
    dir = dir.parent;
  }
  final fonts = Directory('${dir.path}/bin/cache/artifacts/material_fonts');
  if (!fonts.existsSync()) return;
  final loader = FontLoader('Roboto');
  for (final name in ['roboto-regular.ttf', 'roboto-medium.ttf', 'roboto-bold.ttf']) {
    final file = File('${fonts.path}/$name');
    if (file.existsSync()) loader.addFont(Future.value(ByteData.sublistView(file.readAsBytesSync())));
  }
  await loader.load();
}

void main() {
  setUpAll(loadRoboto);
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('new order: Your details (Name | Contact), categories, Barangay, location, map, description, photos, consent, submit',
      (tester) async {
    await pumpForm(tester);
    double top(Finder finder) => tester.getTopLeft(finder.first).dy;
    final order = [
      find.text("What's covered?"),
      find.text('Your details'),
      field('Name *'),
      find.text('What are you reporting? *'),
      find.byKey(boxKey),
      find.byKey(const ValueKey('barangay-field')),
      field('Location / Address *'),
      find.text('Adjust on map'),
      field('Describe what you saw *'),
      find.text('Photos (up to 5)'),
      find.byKey(const ValueKey('community-report-consent')),
      find.byKey(const ValueKey('community-report-submit')),
    ];
    for (var i = 1; i < order.length; i++) {
      expect(top(order[i]), greaterThan(top(order[i - 1])), reason: 'item $i comes after item ${i - 1}');
    }
    // Name and Contact side by side.
    expect(top(field('Contact no. *')), top(field('Name *')));
    expect(tester.getTopLeft(field('Contact no. *')).dx, greaterThan(tester.getTopLeft(field('Name *')).dx));
  });

  testWidgets('the category box is bounded, scrollable, 2 columns, with a scrollbar and a bottom fade', (tester) async {
    await pumpForm(tester);
    final box = tester.getSize(find.byKey(boxKey));
    expect(box.height, lessThan(320));
    expect(box.height, greaterThan(180));
    expect(innerScrollable(), findsOneWidget);
    expect(find.descendant(of: find.byKey(boxKey), matching: find.byType(Scrollbar)), findsOneWidget);
    final position = tester.state<ScrollableState>(innerScrollable()).position;
    expect(position.maxScrollExtent, greaterThan(0));
    // Two columns: the first two chips share a row.
    final a = tester.getTopLeft(chip(sanitationReportCategories[0]));
    final b = tester.getTopLeft(chip(sanitationReportCategories[1]));
    expect(a.dy, b.dy);
    expect(b.dx, greaterThan(a.dx));
    // Fade while more content is below, gone at the end.
    expect(find.byKey(fadeKey), findsOneWidget);
    position.jumpTo(position.maxScrollExtent);
    await tester.pump();
    expect(find.byKey(fadeKey), findsNothing);
  });

  testWidgets('every category is reachable by scrolling the box, and long labels wrap (no ellipsis)', (tester) async {
    await pumpForm(tester);
    for (final category in sanitationReportCategories) {
      await tester.scrollUntilVisible(chip(category), 40, scrollable: innerScrollable());
      expect(tester.getRect(chip(category)).bottom, lessThanOrEqualTo(tester.getRect(find.byKey(boxKey)).bottom + 0.5));
      expectWholeLabel(tester, category);
    }
  });

  testWidgets('selection: light green with dark green border, text and a check; "Selected:" line', (tester) async {
    await pumpForm(tester);
    expect(find.textContaining('Selected:'), findsNothing);
    await tester.tap(chip('Severe Sewage Overflow'));
    await tester.pump();
    final selected = tester.widget<ChoiceChip>(chip('Severe Sewage Overflow'));
    expect(selected.selected, isTrue);
    expect(selected.selectedColor, selectedFill);
    expect(selected.side!.color, selectedInk);
    final check = find.descendant(of: chip('Severe Sewage Overflow'), matching: find.byIcon(Icons.check));
    expect(check, findsOneWidget);
    expect(tester.widget<Icon>(check).color, selectedInk);
    expect(find.descendant(of: chip('Contaminated Water Source'), matching: find.byIcon(Icons.check)), findsNothing);
    expectWholeLabel(tester, 'Severe Sewage Overflow');
    expect(find.text('Selected: Severe Sewage Overflow'), findsOneWidget);
    expect(tester.widget<ChoiceChip>(chip('Contaminated Water Source')).selected, isFalse);
  });

  testWidgets('each chip announces its label and selected state, with a 48 px touch height', (tester) async {
    final semantics = tester.ensureSemantics();
    try {
      await pumpForm(tester);
      await tester.tap(chip('Severe Sewage Overflow'));
      await tester.pump();
      expect(tester.getSemantics(chip('Severe Sewage Overflow')),
          isSemantics(label: 'Severe Sewage Overflow', isSelected: true, hasSelectedState: true, isButton: true));
      expect(tester.getSemantics(chip('Contaminated Water Source')),
          isSemantics(label: 'Contaminated Water Source', isSelected: false, hasSelectedState: true, isButton: true));
      expect(tester.getSize(chip('Contaminated Water Source')).height, greaterThanOrEqualTo(48));
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('scrolling past the end of the box moves the page (no scroll trap)', (tester) async {
    await pumpForm(tester, size: const Size(412, 800));
    final page = tester.state<ScrollableState>(find.byType(Scrollable).first).position;
    final inner = tester.state<ScrollableState>(innerScrollable()).position;
    inner.jumpTo(inner.maxScrollExtent);
    await tester.pump();
    final before = page.pixels;
    await tester.drag(find.byKey(boxKey), const Offset(0, -200));
    await tester.pumpAndSettle();
    expect(page.pixels, greaterThan(before));
  });

  testWidgets('first-error focus and scroll follow the new order', (tester) async {
    final api = await pumpForm(tester, size: const Size(412, 800));
    final page = tester.state<ScrollableState>(find.byType(Scrollable).first).position;
    Future<void> tryToSubmit() async {
      ScaffoldMessenger.of(tester.element(find.byType(SanitationReportPage))).clearSnackBars();
      await tester.pumpAndSettle();
      page.jumpTo(page.maxScrollExtent);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('community-report-submit')));
      await tester.pumpAndSettle();
    }

    await tryToSubmit();
    expect(find.text('Enter your name.'), findsOneWidget);
    expect(focused(tester, field('Name *')), isTrue);

    await enter(tester, 'Name *', 'Juana');
    await tryToSubmit();
    expect(find.text('Enter a valid mobile number (e.g. 09171234567).'), findsOneWidget);
    expect(focused(tester, field('Contact no. *')), isTrue);

    await enter(tester, 'Contact no. *', '09171234567');
    await tryToSubmit();
    expect(find.text('Choose what you are reporting.'), findsOneWidget);
    // The page was scrolled back to the category box.
    final box = tester.getRect(find.byKey(boxKey));
    expect(box.top, greaterThanOrEqualTo(0));
    expect(box.top, lessThan(800));

    await tester.tap(chip('Severe Sewage Overflow'));
    await tester.pump();
    await tryToSubmit();
    expect(find.text('Choose a barangay.'), findsOneWidget);
    final barangay = tester.getRect(find.byKey(const ValueKey('barangay-field')));
    expect(barangay.top, greaterThanOrEqualTo(0));
    expect(barangay.bottom, lessThanOrEqualTo(800));
    expect(api.calls, isEmpty);
  });

  testWidgets('the payload is unchanged', (tester) async {
    final api = await pumpForm(tester);
    await enter(tester, 'Name *', 'juana dela cruz');
    await enter(tester, 'Contact no. *', '0917 123 4567');
    await tester.tap(chip('Severe Sewage Overflow'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('barangay-field')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Daungan').last);
    await tester.pumpAndSettle();
    await enter(tester, 'Location / Address *', 'Corner of Rizal St.');
    await enter(tester, 'Describe what you saw *', 'The septic tank is overflowing.');
    await tester.tap(find.byKey(const ValueKey('community-report-consent')));
    await tester.pump();
    await submit(tester);
    expect(api.calls, [
      {
        'name': 'Juana Dela Cruz',
        'contact_number': '09171234567',
        'category': 'Severe Sewage Overflow',
        'priority': 'high',
        'barangay': 'Daungan',
        'location_address': 'Corner of Rizal St.',
        'description': 'The septic tank is overflowing.',
        'latitude': '',
        'longitude': '',
      }
    ]);
  });

  testWidgets('Name and Contact no. stack at 360 px / 2.0x text so both labels show in full', (tester) async {
    await pumpForm(tester, size: const Size(360, 4000), scale: 2);
    final name = tester.getRect(field('Name *'));
    final contact = tester.getRect(field('Contact no. *'));
    expect(contact.top, greaterThan(name.bottom - 1), reason: 'Contact no. is below Name');
    expect(contact.width, closeTo(name.width, 0.5));
    expect(name.width, greaterThan(300));
    for (final label in ['Name *', 'Contact no. *']) {
      final paragraph = tester.renderObject<RenderParagraph>(
          find.descendant(of: field(label), matching: find.text(label)));
      expect(paragraph.didExceedMaxLines, isFalse, reason: '$label is cut off');
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('Name and Contact no. stay side by side at normal size on 360 px', (tester) async {
    await pumpForm(tester, size: const Size(360, 4000));
    expect(tester.getTopLeft(field('Contact no. *')).dy, tester.getTopLeft(field('Name *')).dy);
    expect(tester.getTopLeft(field('Contact no. *')).dx, greaterThan(tester.getTopLeft(field('Name *')).dx));
  });

  testWidgets('360 px at 2.0x text: no overflow; the box grows but stays bounded and scrollable', (tester) async {
    await pumpForm(tester, size: const Size(360, 4000), scale: 2);
    expect(tester.takeException(), isNull);
    final box = tester.getSize(find.byKey(boxKey));
    expect(box.height, lessThan(700));
    final position = tester.state<ScrollableState>(innerScrollable()).position;
    expect(position.maxScrollExtent, greaterThan(0));
    for (final category in sanitationReportCategories) {
      await tester.scrollUntilVisible(chip(category), 60, scrollable: innerScrollable());
      expectWholeLabel(tester, category);
    }
    expect(tester.takeException(), isNull);
  });
}
