// Groupmate finding #2: household status matches the web (labels and colours), and the
// Household Members "+" / "−" buttons (owner design "B: soft tint", "+" first).
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';

const plusFill = Color(0xFFEAF3DE), plusIcon = Color(0xFF3B6D11);
const minusFill = Color(0xFFFCEBEB), minusIcon = Color(0xFFA32D2D);
const offFill = Color(0xFFF1EFE8), offIcon = Color(0xFFB4B2A9);

class _Members extends StatefulWidget {
  const _Members({this.male = 0, this.female = 0});
  final int male, female;
  @override
  State<_Members> createState() => _MembersState();
}

class _MembersState extends State<_Members> {
  late int male = widget.male, female = widget.female;
  @override
  Widget build(BuildContext context) => HouseholdMembersPanel(title: 'Household Members', counters: [
        CounterItem('Male', male, (value) => setState(() => male = value.clamp(0, 99))),
        CounterItem('Female', female, (value) => setState(() => female = value.clamp(0, 99))),
      ]);
}

Future<void> pumpMembers(WidgetTester tester, {int male = 0, int female = 0, double width = 412, double scale = 1}) async {
  tester.view.physicalSize = Size(width, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    builder: (context, child) =>
        MediaQuery(data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)), child: child!),
    home: Scaffold(body: SingleChildScrollView(child: _Members(male: male, female: female))),
  ));
}

Finder step(String kind, String who) => find.byKey(ValueKey('household-member-$kind-$who'));
Finder circle(String kind, String who) => find.byKey(ValueKey('household-member-$kind-$who-circle'));

Color fillOf(WidgetTester tester, Finder finder) =>
    (tester.widget<Container>(finder).decoration! as BoxDecoration).color!;
Color iconOf(WidgetTester tester, Finder finder) =>
    tester.widget<Icon>(find.descendant(of: finder, matching: find.byType(Icon))).color!;
String total(WidgetTester tester) => tester
    .widget<Text>(find.byWidgetPredicate((w) => w.key is ValueKey<String> &&
        (w.key as ValueKey<String>).value.startsWith('household-total-')))
    .data!;

void main() {
  group('household status matches the web', () {
    test('labels: Good Standing, For Compliance, Needs Assistance', () {
      expect(householdStatusLabel('good_standing'), 'Good Standing');
      expect(householdStatusLabel('for_completion'), 'For Compliance');
      expect(householdStatusLabel('violation'), 'Needs Assistance');
      expect(householdStatusLabel(''), 'Unknown status');
      expect(householdStatusLabel('upcoming'), 'Unknown status');
    });

    test('list and detail chips use the web status-pill colours', () {
      expect(householdStatusColor('good_standing'), const Color(0xFF08683F));
      expect(householdStatusBackground('good_standing'), const Color(0xFFBFE2D1));
      expect(householdStatusColor('for_completion'), const Color(0xFFC2410C));
      expect(householdStatusBackground('for_completion'), const Color(0xFFFFD3AD));
      expect(householdStatusColor('violation'), const Color(0xFFC92A2A));
      expect(householdStatusBackground('violation'), const Color(0xFFFFC1C1));
      expect(householdStatusColor('unknown'), const Color(0xFF475569));
      expect(householdStatusBackground('unknown'), const Color(0xFFF1F5F9));
      expect(householdStatusBorder('good_standing'), const Color(0xFF86EFAC));
      expect(householdStatusBorder('for_completion'), const Color(0xFFFCD34D));
      expect(householdStatusBorder('violation'), const Color(0xFFFCA5A5));
    });

    test('map pins and legend use the web GIS colours', () {
      expect(householdMapStatusColor('good_standing'), const Color(0xFF16A34A));
      expect(householdMapStatusColor('for_completion'), const Color(0xFFF59E0B));
      expect(householdMapStatusColor('violation'), const Color(0xFFDC2626));
      expect(householdMapStatusColor('unknown'), const Color(0xFF64748B));
    });

    test('barangay stripes use the web barangay fills', () {
      expect(householdStripeColors, const [Color(0xFFEF4444), Color(0xFFF59E0B), Color(0xFF22C55E)]);
    });

    testWidgets('a household card shows the server status as the web pill', (tester) async {
      await tester.pumpWidget(const MaterialApp(home: Scaffold(body: SimpleInfoCard(
        icon: Icons.home_work_outlined, title: 'Santos, Ana', subtitle: 'Daungan',
        trailing: 'Needs Assistance', statusColor: Color(0xFFC92A2A), statusBackground: Color(0xFFFFC1C1)))));
      final label = tester.widget<Text>(find.text('Needs Assistance'));
      expect(label.style!.color, const Color(0xFFC92A2A));
      final pill = tester.widget<Container>(find.ancestor(of: find.text('Needs Assistance'), matching: find.byType(Container)).first);
      expect((pill.decoration! as BoxDecoration).color, const Color(0xFFFFC1C1));
    });
  });

  group('Household Members + / −', () {
    testWidgets('"+" comes first, then "−", for Male and Female', (tester) async {
      await pumpMembers(tester, male: 1, female: 1);
      for (final who in ['male', 'female']) {
        expect(tester.getCenter(step('plus', who)).dx, lessThan(tester.getCenter(step('minus', who)).dx));
        expect(find.descendant(of: step('plus', who), matching: find.byIcon(Icons.add)), findsOneWidget);
        expect(find.descendant(of: step('minus', who), matching: find.byIcon(Icons.remove)), findsOneWidget);
      }
    });

    testWidgets('soft-tint colours, and a grey disabled "−" at 0', (tester) async {
      await pumpMembers(tester, male: 1, female: 0);
      expect(fillOf(tester, circle('plus', 'male')), plusFill);
      expect(iconOf(tester, circle('plus', 'male')), plusIcon);
      expect(fillOf(tester, circle('minus', 'male')), minusFill);
      expect(iconOf(tester, circle('minus', 'male')), minusIcon);
      expect(fillOf(tester, circle('minus', 'female')), offFill);
      expect(iconOf(tester, circle('minus', 'female')), offIcon);
      expect(fillOf(tester, circle('plus', 'female')), plusFill);
    });

    testWidgets('"−" at 0 is not tappable and never goes below 0', (tester) async {
      await pumpMembers(tester);
      await tester.tap(step('minus', 'male'), warnIfMissed: false);
      await tester.pump();
      expect(total(tester), '0');
      await tester.tap(step('plus', 'male'));
      await tester.pump();
      expect(total(tester), '1');
      await tester.tap(step('minus', 'male'));
      await tester.pump();
      await tester.tap(step('minus', 'male'), warnIfMissed: false);
      await tester.pump();
      expect(total(tester), '0');
    });

    testWidgets('counts and Total; Total is read-only text', (tester) async {
      await pumpMembers(tester);
      for (final who in ['male', 'male', 'female']) {
        await tester.tap(step('plus', who));
        await tester.pump();
      }
      expect(total(tester), '3');
      expect(find.text('2'), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
    });

    testWidgets('the existing maximum (99) is kept', (tester) async {
      await pumpMembers(tester, male: 99);
      await tester.tap(step('plus', 'male'), warnIfMissed: false);
      await tester.pump();
      expect(total(tester), '99');
      expect(fillOf(tester, circle('plus', 'male')), offFill);
    });

    testWidgets('48 x 48 touch targets with spoken labels', (tester) async {
      final semantics = tester.ensureSemantics();
      try {
        await pumpMembers(tester, male: 1);
        for (final kind in ['plus', 'minus']) {
          for (final who in ['male', 'female']) {
            final size = tester.getSize(step(kind, who));
            expect(size.width, greaterThanOrEqualTo(48));
            expect(size.height, greaterThanOrEqualTo(48));
          }
        }
        for (final label in ['Increase male', 'Decrease male', 'Increase female', 'Decrease female']) {
          expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
        }
        expect(tester.getSemantics(find.bySemanticsLabel('Decrease female')),
            isSemantics(isButton: true, hasEnabledState: true, isEnabled: false));
        expect(tester.getSemantics(find.bySemanticsLabel('Decrease male')),
            isSemantics(isButton: true, hasEnabledState: true, isEnabled: true));
      } finally {
        semantics.dispose();
      }
    });

    testWidgets('no overflow at 360 px with 2.0x text and large numbers', (tester) async {
      await pumpMembers(tester, male: 99, female: 88, width: 360, scale: 2);
      expect(tester.takeException(), isNull);
      expect(total(tester), '187');
    });
  });
}
