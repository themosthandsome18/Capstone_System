// T1 + T2: a destination's STARTING PRICE, or a RANGE (starting_price .. price_up_to), in the Tourism app (synthetic data only).
//  - The model reads `starting_price` (a decimal as text or a number), null-safe: missing, null, empty, garbage and negative all mean "none".
//  - The cards say it on the SAME line as the location, same small font, icon + price only: "📍 <location> · 🏷 ₱<price>". The location is
//    ellipsized, never the price. With no price the line is the location alone.
//  - Destination details, "Tourism Record": the FIRST row is "Starting price" (hidden with none), above "Visitor arrivals".
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';

Map<String, dynamic> row({Object? price = 'absent', Object? upTo = 'absent', String location = 'Sample Barangay', int id = 1}) => {
      'resort_id': id,
      'resort_name': 'Sample Beach $id',
      'type': 'Beach Resort',
      'location': location,
      'short_description': 'A sample place.',
      'tourism_rating': 4.0,
      'review_count': 1,
      'yearly_arrivals': 12,
      'latitude': 14.18,
      'longitude': 121.73,
      if (price != 'absent') 'starting_price': price,
      if (upTo != 'absent') 'price_up_to': upTo,
    };

Destination place({Object? price = 'absent', Object? upTo = 'absent', String location = 'Sample Barangay', int id = 1}) =>
    Destination.fromJson(row(price: price, upTo: upTo, location: location, id: id));

const longLocation =
    'Barangay Sample Very Long Name, Municipality of Sample, Province of Sample Islands, Region of Sample';

Future<void> show(WidgetTester tester, Widget child, {double width = 360, double height = 800}) async {
  tester.view.physicalSize = Size(width, height);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  final previous = FlutterError.onError;
  FlutterError.onError = (details) {
    final text = details.exceptionAsString();
    if (text.contains('overflowed') || text.contains('Unable to load asset')) return;
    previous?.call(details);
  };
  addTearDown(() => FlutterError.onError = previous);
  await tester.pumpWidget(MaterialApp(home: Scaffold(body: Center(child: SizedBox(width: width, child: child)))));
  await tester.pump();
}

Widget hero(Destination d) => HeroCard(destination: d);
Widget listCard(Destination d) => DestinationListCard(destination: d, onTap: () {});
Widget slide(Destination d) => SizedBox(
      height: 240,
      child: FeaturedResortsSlideshow(destinations: [d], onTapDestination: (_) {}),
    );

final cards = <String, Widget Function(Destination)>{
  'HeroCard': hero,
  'DestinationListCard': listCard,
  'Most Popular slide': slide,
};

RenderParagraph paragraph(WidgetTester tester, Finder f) => tester.renderObject<RenderParagraph>(f);

void main() {
  group('Destination.fromJson reads starting_price', () {
    test('a decimal sent as text (how the server writes it)', () {
      expect(place(price: '1500.00').startingPrice, 1500.0);
      expect(place(price: '1500.50').startingPrice, 1500.5);
    });

    test('a number', () {
      expect(place(price: 1500).startingPrice, 1500.0);
      expect(place(price: 99.9).startingPrice, 99.9);
    });

    test('missing, null, empty, garbage or negative is no price (never 0)', () {
      expect(place().startingPrice, isNull);
      expect(place(price: null).startingPrice, isNull);
      expect(place(price: '').startingPrice, isNull);
      expect(place(price: '  ').startingPrice, isNull);
      expect(place(price: 'abc').startingPrice, isNull);
      expect(place(price: '-5').startingPrice, isNull);
      expect(place(price: -5).startingPrice, isNull);
    });

    test('a real zero is a price', () {
      expect(place(price: '0.00').startingPrice, 0.0);
      expect(place(price: 0).priceLabel, '₱0');
    });

    test('price_up_to is read the same way (text or number; null for missing, empty, garbage, negative)', () {
      expect(place(price: '1500.00', upTo: '2000.00').priceUpTo, 2000.0);
      expect(place(price: 1500, upTo: 2000.5).priceUpTo, 2000.5);
      expect(place(price: 1500).priceUpTo, isNull);
      for (final bad in <Object?>[null, '', '  ', 'abc', '-5', -5]) {
        expect(place(price: 1500, upTo: bad).priceUpTo, isNull, reason: '$bad');
      }
    });

    test('a range label: ₱1,500–₱2,000 (en dash), only when the upper price is above the start', () {
      expect(place(price: '1500.00', upTo: '2000.00').priceLabel, '₱1,500–₱2,000');
      expect(place(price: 1500, upTo: 2000.5).priceLabel, '₱1,500–₱2,000.50');
      expect(place(price: '1500.00', upTo: '1500.00').priceLabel, '₱1,500');
      expect(place(price: '1500.00', upTo: '1000.00').priceLabel, '₱1,500');
      expect(place(price: '1500.00').priceLabel, '₱1,500');
      expect(place(price: 0, upTo: 100).priceLabel, '₱0–₱100');
    });

    test('an upper price without a starting price is no price at all', () {
      expect(place(upTo: '2000.00').priceLabel, isNull);
      expect(place(price: null, upTo: 2000).priceLabel, isNull);
    });

    test('formatPriceRange is the one formatter', () {
      expect(formatPriceRange(1500, 2000), '₱1,500–₱2,000');
      expect(formatPriceRange(1500, null), '₱1,500');
      expect(formatPriceRange(1500, 1500), '₱1,500');
      expect(formatPriceRange(1500, 1200), '₱1,500');
      expect(formatPriceRange(null, 2000), isNull);
      expect(formatPriceRange(null, null), isNull);
    });

    test('the label: peso sign, thousands separators, cents only when there are some', () {
      expect(place(price: '1500.00').priceLabel, '₱1,500');
      expect(place(price: '250').priceLabel, '₱250');
      expect(place(price: '1234567').priceLabel, '₱1,234,567');
      expect(place(price: '1500.50').priceLabel, '₱1,500.50');
      expect(place(price: '99.9').priceLabel, '₱99.90');
      expect(place().priceLabel, isNull);
    });
  });

  for (final entry in cards.entries) {
    group('${entry.key}: the place line', () {
      testWidgets('with a price: location and price on ONE line, price as icon + amount only', (tester) async {
        await show(tester, entry.value(place(price: '1500.00')));
        final location = find.text('Sample Barangay');
        final price = find.text('₱1,500');
        expect(location, findsOneWidget);
        expect(price, findsOneWidget);
        expect(find.byIcon(Icons.sell_outlined), findsOneWidget, reason: 'the tag icon, not a word');
        expect(find.textContaining('Starting'), findsNothing, reason: 'no words');
        expect(find.textContaining('from'), findsNothing);
        final l = tester.getRect(location), p = tester.getRect(price);
        expect((l.center.dy - p.center.dy).abs(), lessThan(2), reason: 'same line: $l vs $p');
        expect(p.left, greaterThan(l.right), reason: 'the price is after the location');
      });

      testWidgets('same small font as the location', (tester) async {
        await show(tester, entry.value(place(price: '1500.00')));
        final locationStyle = tester.widget<Text>(find.text('Sample Barangay')).style;
        final priceStyle = tester.widget<Text>(find.text('₱1,500')).style;
        expect(priceStyle?.fontSize, locationStyle?.fontSize);
        expect(priceStyle?.color, locationStyle?.color);
      });

      testWidgets('with no price: the location alone, no tag, no separator', (tester) async {
        await show(tester, entry.value(place()));
        expect(find.text('Sample Barangay'), findsOneWidget);
        expect(find.byIcon(Icons.sell_outlined), findsNothing);
        expect(find.textContaining('₱'), findsNothing);
        expect(find.textContaining('·'), findsNothing);
      });

      testWidgets('a long location is ellipsized and the price is never cut', (tester) async {
        await show(tester, entry.value(place(price: '1500.00', location: longLocation)), width: 340);
        final location = find.text(longLocation);
        final price = find.text('₱1,500');
        expect(paragraph(tester, location).didExceedMaxLines, isTrue, reason: 'the location is the part that gives way');
        expect(paragraph(tester, price).didExceedMaxLines, isFalse);
        expect(paragraph(tester, price).size.width, greaterThan(20));
        // the whole price is on screen, inside the card
        expect(tester.getRect(price).right, lessThanOrEqualTo(340));
        final l = tester.getRect(location), p = tester.getRect(price);
        expect((l.center.dy - p.center.dy).abs(), lessThan(2));
      });

      testWidgets('a range: one price text "₱1,500–₱2,000", same line, same font, still icon + amount only', (tester) async {
        await show(tester, entry.value(place(price: '1500.00', upTo: '2000.00')));
        final location = find.text('Sample Barangay');
        final price = find.text('₱1,500–₱2,000');
        expect(price, findsOneWidget);
        expect(find.byIcon(Icons.sell_outlined), findsOneWidget);
        expect(find.textContaining('Starting'), findsNothing);
        final l = tester.getRect(location), p = tester.getRect(price);
        expect((l.center.dy - p.center.dy).abs(), lessThan(2));
        expect(tester.widget<Text>(price).style?.fontSize, tester.widget<Text>(location).style?.fontSize);
      });

      testWidgets('an upper price that is not above the start shows the start only', (tester) async {
        await show(tester, entry.value(place(price: '1500.00', upTo: '1500.00')));
        expect(find.text('₱1,500'), findsOneWidget);
        expect(find.textContaining('–'), findsNothing);
        await show(tester, entry.value(place(price: '1500.00', upTo: '900.00')));
        expect(find.text('₱1,500'), findsOneWidget);
        expect(find.textContaining('–'), findsNothing);
      });

      testWidgets('a long location is ellipsized and the WHOLE range stays', (tester) async {
        await show(tester, entry.value(place(price: '1500.00', upTo: '2000.00', location: longLocation)), width: 340);
        final location = find.text(longLocation);
        final price = find.text('₱1,500–₱2,000');
        expect(paragraph(tester, location).didExceedMaxLines, isTrue);
        expect(paragraph(tester, price).didExceedMaxLines, isFalse);
        expect(tester.getRect(price).right, lessThanOrEqualTo(340));
      });

      testWidgets('a long price still fits next to a short location', (tester) async {
        await show(tester, entry.value(place(price: '1234567.89')));
        final price = find.text('₱1,234,567.89');
        expect(price, findsOneWidget);
        expect(paragraph(tester, price).didExceedMaxLines, isFalse);
      });
    });
  }

  group('Destination details: Tourism Record', () {
    Future<void> panel(WidgetTester tester, Destination d) =>
        show(tester, DestinationFactsPanel(destination: d), width: 411, height: 1200);

    testWidgets('the FIRST row is Starting price, above Visitor arrivals', (tester) async {
      await panel(tester, place(price: '1500.00'));
      expect(find.text('Starting price'), findsOneWidget);
      expect(find.text('₱1,500'), findsOneWidget);
      final rows = find.byType(FactRow);
      final first = tester.widget<FactRow>(rows.first);
      expect(first.label, 'Starting price');
      expect(first.value, '₱1,500');
      expect(tester.getRect(find.text('Starting price')).top, lessThan(tester.getRect(find.text('Visitor arrivals')).top));
    });

    testWidgets('no price: the row is not there and Visitor arrivals is first', (tester) async {
      await panel(tester, place());
      expect(find.text('Starting price'), findsNothing);
      expect(find.textContaining('₱'), findsNothing);
      expect(tester.widget<FactRow>(find.byType(FactRow).first).label, 'Visitor arrivals');
    });

    testWidgets('a range: the first row says ₱1,500–₱2,000, label still Starting price', (tester) async {
      await panel(tester, place(price: '1500.00', upTo: '2000.00'));
      final first = tester.widget<FactRow>(find.byType(FactRow).first);
      expect(first.label, 'Starting price');
      expect(first.value, '₱1,500–₱2,000');
      expect(find.text('₱1,500–₱2,000'), findsOneWidget);
    });

    testWidgets('an upper price not above the start: the row says the start only', (tester) async {
      await panel(tester, place(price: '1500.00', upTo: '1500.00'));
      expect(tester.widget<FactRow>(find.byType(FactRow).first).value, '₱1,500');
    });

    testWidgets('an upper price alone: no row', (tester) async {
      await panel(tester, place(upTo: '2000.00'));
      expect(find.text('Starting price'), findsNothing);
      expect(tester.widget<FactRow>(find.byType(FactRow).first).label, 'Visitor arrivals');
    });

    testWidgets('the other rows keep their order after it', (tester) async {
      await panel(tester, place(price: 800));
      final labels = [for (final r in tester.widgetList<FactRow>(find.byType(FactRow))) r.label];
      expect(labels, ['Starting price', 'Visitor arrivals', 'Category', 'Permit status', 'Access']);
    });
  });

  // The map's bottom card (TourismMapPage) cannot be drawn without the whole map stack, so its wiring is checked in the source: every
  // place a destination card says its location goes through DestinationPlaceLine, none draws the location by itself.
  group('every card line goes through DestinationPlaceLine', () {
    test('tourism_screens.dart: the slide and the map card', () {
      final source = File('lib/screens/tourism_screens.dart').readAsStringSync();
      expect(RegExp(r'DestinationPlaceLine\(\s*destination:').allMatches(source).length, 2);
      expect(source.contains(RegExp(r'Text\(\s*destination\.location,')), isFalse);
    });

    test('widgets.dart: HeroCard and DestinationListCard', () {
      final source = File('lib/widgets/widgets.dart').readAsStringSync();
      expect(RegExp(r'DestinationPlaceLine\(\s*destination:').allMatches(source).length, 2);
      expect(source.contains(RegExp(r'Text\(\s*destination\.location,\s*maxLines: 1,\s*overflow: TextOverflow.ellipsis,\s*style: const')), isFalse);
    });
  });
}
