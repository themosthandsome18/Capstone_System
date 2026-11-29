// Establishment Portal: the inspection result card and the requirement checkboxes.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/constants/colors.dart';
import 'package:mauban_mobile_app/sanitation_public/owner_models.dart';
import 'package:mauban_mobile_app/sanitation_public/owner_portal_view.dart';

const green = Color(0xFF1E6B45);
const amber = Color(0xFF8A5A00);
const red = Color(0xFF8A1C12);
const neutral = Color(0xFF4B5563);
const resultKey = ValueKey('owner-inspection-result');

Map<String, dynamic> payload({Map<String, dynamic> changes = const {}, bool withResult = true}) => {
      'business_name': 'Synthetic Carinderia',
      'business_type': 'Food Establishment',
      'barangay': 'Daungan',
      'permit_number': 'SP-2026-0101',
      'permit_status': 'active',
      'permit_status_label': 'Active',
      'permit_expiry_date': '2026-12-31',
      'days_left': 32,
      'is_expired': false,
      'renewal_notice': null,
      'expired_notice': null,
      'suspended_notice': null,
      'requirements': [
        {'name': 'Health Certificate', 'submitted': true},
        {'name': 'Water Potability Test', 'submitted': false},
        {'name': 'Pest Control Record', 'submitted': null},
      ],
      'requirements_note': null,
      if (withResult)
        'inspection_result': {
          'code': 'for_completion',
          'label': 'For Completion',
          'inspection_date': '2026-11-20',
        },
      ...changes,
    };

Map<String, dynamic> result(String code, String label) =>
    {'code': code, 'label': label, 'inspection_date': '2026-11-20'};

Future<void> show(
  WidgetTester tester,
  Map<String, dynamic> json, {
  Size size = const Size(1080, 4000),
  double textScale = 1,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(MaterialApp(
    builder: (context, child) => MediaQuery(
      data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)),
      child: child!,
    ),
    home: OwnerPortalView(
      lookup: (_) async => OwnerPermitStatus.fromJson(json),
      formatError: (_) => 'Safe fixture error.',
    ),
  ));
  await tester.enterText(find.byKey(const ValueKey('owner-code-input')), 'MBN-7KQ4-XP2M');
  await tester.tap(find.byKey(const ValueKey('owner-code-submit')));
  await tester.pumpAndSettle();
}

Color? colorOf(WidgetTester tester, Finder finder) => tester.widget<Text>(finder).style?.color;

Finder inResult(Finder finder) => find.descendant(of: find.byKey(resultKey), matching: finder);

Finder box(int index) => find.byKey(ValueKey('owner-requirement-box-$index'));

void main() {
  group('inspection result card', () {
    for (final entry in {
      'good_standing': ['Good Standing', green],
      'for_completion': ['For Completion', amber],
      'violation': ['Non-Compliant', red],
    }.entries) {
      testWidgets('${entry.key} shows its label, colour and date', (tester) async {
        final label = entry.value[0] as String;
        await show(tester, payload(changes: {'inspection_result': result(entry.key, label)}));
        expect(inResult(find.text('Inspection result')), findsOneWidget);
        expect(inResult(find.text(label)), findsOneWidget);
        expect(colorOf(tester, inResult(find.text(label))), entry.value[1]);
        expect(inResult(find.text('Last inspection: Nov 20, 2026')), findsOneWidget);
      });
    }

    testWidgets('no finalized inspection is neutral "Not yet inspected" without a date', (tester) async {
      await show(tester, payload(changes: {'inspection_result': null}));
      expect(inResult(find.text('Not yet inspected')), findsOneWidget);
      expect(colorOf(tester, inResult(find.text('Not yet inspected'))), neutral);
      expect(inResult(find.textContaining('Last inspection')), findsNothing);
    });

    testWidgets('an older backend without the key hides the card', (tester) async {
      await show(tester, payload(withResult: false));
      expect(find.byKey(resultKey), findsNothing);
      expect(find.text('Requirements'), findsOneWidget);
    });

    testWidgets('an unknown result code shows the server label in neutral', (tester) async {
      await show(tester, payload(changes: {'inspection_result': result('upcoming', 'Upcoming')}));
      expect(colorOf(tester, inResult(find.text('Upcoming'))), neutral);
    });

    testWidgets('the card sits above Requirements; the permit chip is unchanged and separate', (tester) async {
      await show(tester, payload());
      final card = tester.getRect(find.byKey(resultKey));
      expect(card.bottom, lessThan(tester.getTopLeft(find.text('Requirements')).dy));
      final chip = find.byKey(const ValueKey('owner-status-chip'));
      expect(find.descendant(of: chip, matching: find.text('Active')), findsOneWidget);
      expect(find.descendant(of: find.byKey(resultKey), matching: chip), findsNothing);
      expect(tester.getRect(chip).bottom, lessThan(card.top));
    });
  });

  group('requirement rows', () {
    testWidgets('checked, unchecked and not yet inspected each have a box and a text label', (tester) async {
      await show(tester, payload());
      expect(find.text('Complied'), findsOneWidget);
      expect(find.text('Not complied'), findsOneWidget);
      expect(find.text('Not yet inspected'), findsOneWidget);
      expect(colorOf(tester, find.text('Complied')), green);
      expect(colorOf(tester, find.text('Not complied')), red);

      final checked = tester.widget<Container>(box(0));
      final checkedDecoration = checked.decoration! as BoxDecoration;
      expect(checkedDecoration.color, green);
      expect(find.descendant(of: box(0), matching: find.byIcon(Icons.check)), findsOneWidget);

      final empty = tester.widget<Container>(box(1));
      final emptyDecoration = empty.decoration! as BoxDecoration;
      expect(emptyDecoration.color, Colors.white);
      expect((emptyDecoration.border! as Border).top.color, red);
      expect(find.descendant(of: box(1), matching: find.byIcon(Icons.check)), findsNothing);

      expect(find.descendant(of: box(2), matching: find.byType(CustomPaint)), findsWidgets);
      expect(find.descendant(of: box(2), matching: find.byIcon(Icons.check)), findsNothing);
      expect(colorOf(tester, find.text('Pest Control Record')), AppColors.muted);
      expect(colorOf(tester, find.text('Health Certificate')), AppColors.ink);
    });

    testWidgets('each row reads as one sentence for screen readers', (tester) async {
      final handle = tester.ensureSemantics();
      await show(tester, payload());
      expect(find.bySemanticsLabel('Health Certificate: Complied'), findsOneWidget);
      expect(find.bySemanticsLabel('Water Potability Test: Not complied'), findsOneWidget);
      expect(find.bySemanticsLabel('Pest Control Record: Not yet inspected'), findsOneWidget);
      handle.dispose();
    });

    testWidgets('the count under the list counts only complied rows', (tester) async {
      await show(tester, payload());
      expect(find.text('1 of 3 complied'), findsOneWidget);
      expect(
        tester.getTopLeft(find.text('1 of 3 complied')).dy,
        greaterThan(tester.getTopLeft(find.text('Pest Control Record')).dy),
      );
    });

    testWidgets('all complied', (tester) async {
      await show(tester, payload(changes: {
        'inspection_result': result('good_standing', 'Good Standing'),
        'requirements': [
          {'name': 'Health Certificate', 'submitted': true},
          {'name': 'Water Potability Test', 'submitted': true},
        ],
      }));
      expect(find.text('2 of 2 complied'), findsOneWidget);
      expect(find.text('Complied'), findsNWidgets(2));
      expect(find.text('Not complied'), findsNothing);
    });

    testWidgets('an empty list shows the note and no count', (tester) async {
      await show(tester, payload(changes: {
        'requirements': <Map<String, dynamic>>[],
        'requirements_note': 'No requirements set yet',
      }));
      expect(find.text('No requirements set yet'), findsOneWidget);
      expect(find.textContaining(' complied'), findsNothing);
    });

    testWidgets('never inspected: every row neutral, 0 of n complied', (tester) async {
      await show(tester, payload(changes: {
        'inspection_result': null,
        'requirements': [
          {'name': 'Health Certificate', 'submitted': null},
          {'name': 'Water Potability Test', 'submitted': null},
        ],
        'requirements_note': 'No finalized inspection recorded yet.',
      }));
      expect(find.text('Not yet inspected'), findsNWidgets(3));
      expect(find.text('0 of 2 complied'), findsOneWidget);
      expect(find.text('No finalized inspection recorded yet.'), findsOneWidget);
    });
  });

  group('layout', () {
    final longName = 'Certificate of potability of the water source issued by an accredited '
        'laboratory within the last six months, with the sampling point marked';

    testWidgets('long names wrap at 360 px without overflow', (tester) async {
      await show(
        tester,
        payload(changes: {
          'requirements': [
            {'name': longName, 'submitted': false},
            {'name': 'Health Certificate', 'submitted': true},
          ],
        }),
        size: const Size(360, 2400),
      );
      expect(tester.takeException(), isNull);
      expect(find.text(longName), findsOneWidget);
      expect(tester.getSize(find.text(longName)).height, greaterThan(20));
      expect(tester.getRect(box(0)).right, lessThan(360));
    });

    testWidgets('large text (2x) at 360 px has no overflow', (tester) async {
      await show(
        tester,
        payload(changes: {
          'requirements': [
            {'name': longName, 'submitted': null},
            {'name': 'Health Certificate', 'submitted': true},
            {'name': 'Water Potability Test', 'submitted': false},
          ],
        }),
        size: const Size(360, 6000),
        textScale: 2,
      );
      expect(tester.takeException(), isNull);
      expect(find.text('1 of 3 complied'), findsOneWidget);
      expect(inResult(find.text('For Completion')), findsOneWidget);
      // The status moves under the name rather than breaking mid-word.
      expect(tester.getTopLeft(find.text('Not complied')).dy,
          greaterThan(tester.getBottomLeft(find.text('Water Potability Test')).dy - 1));
      expect(tester.getTopLeft(find.text('Not complied')).dx,
          tester.getTopLeft(find.text('Water Potability Test')).dx);
    });

    testWidgets('normal text keeps the status on the same line as the name', (tester) async {
      await show(tester, payload(), size: const Size(360, 2400));
      expect(tester.getTopLeft(find.text('Not complied')).dy,
          tester.getTopLeft(find.text('Water Potability Test')).dy);
      expect(tester.getTopLeft(find.text('Not complied')).dx,
          greaterThan(tester.getTopRight(find.text('Water Potability Test')).dx));
    });
  });

  group('tracking-code field', () {
    Future<void> pumpField(WidgetTester tester, double textScale) async {
      tester.view.physicalSize = const Size(360, 2400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(MaterialApp(
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)),
          child: child!,
        ),
        home: OwnerPortalView(lookup: (_) async => throw StateError('unused'), formatError: (_) => ''),
      ));
      await tester.enterText(find.byKey(const ValueKey('owner-code-input')), 'MBN-7KQ4-XP2M');
      await tester.pump();
    }

    testWidgets('normal text keeps the 52 px field', (tester) async {
      await pumpField(tester, 1);
      expect(tester.getSize(find.byKey(const ValueKey('owner-code-input'))).height, 52);
      expect(tester.takeException(), isNull);
    });

    testWidgets('2x text grows the field so the whole code is visible', (tester) async {
      await pumpField(tester, 2);
      final field = tester.getRect(find.byKey(const ValueKey('owner-code-input')));
      final text = tester.getRect(find.byType(EditableText));
      expect(field.height, greaterThan(52));
      expect(text.top, greaterThanOrEqualTo(field.top));
      expect(text.bottom, lessThanOrEqualTo(field.bottom));
      // The whole code fits on the line: nothing is scrolled out of view.
      final scrollable = tester.state<ScrollableState>(find.descendant(
          of: find.byKey(const ValueKey('owner-code-input')), matching: find.byType(Scrollable)));
      expect(scrollable.position.maxScrollExtent, 0);
      // Still larger than normal-size text.
      expect(text.height, greaterThan(24));
      expect(tester.takeException(), isNull);
    });
  });

  test('unknown keys are ignored and the old fields are unchanged', () {
    final status = OwnerPermitStatus.fromJson(payload(changes: {'future_key': {'x': 1}}));
    expect(status.businessName, 'Synthetic Carinderia');
    expect(status.permitStatus, 'active');
    expect(status.requirements.map((item) => item.name),
        ['Health Certificate', 'Water Potability Test', 'Pest Control Record']);
    expect(status.requirements.map((item) => item.submitted), [true, false, null]);
  });
}
