// T1: a destination's STARTING PRICE in the Tourism app (synthetic data only).
//  - The model reads `starting_price` (a decimal as text or a number), null-safe: missing, null, empty, garbage and negative all mean "none".
//  - The cards say it on the SAME line as the location, same small font, icon + price only: "📍 <location> · 🏷 ₱<price>". The location is
//    ellipsized, never the price. With no price the line is the location alone.
//  - Destination details, "Tourism Record": the FIRST row is "Starting price" (hidden with none), above "Visitor arrivals".
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';

Map<String, dynamic> row({Object? price = 'absent', String location = 'Sample Barangay', int id = 1}) => {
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
    };

Destination place({Object? price = 'absent', String location = 'Sample Barangay', int id = 1}) =>
    Destination.fromJson(row(price: price, location: location, id: id));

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
      expect(place(price: 0).startingPriceLabel, '₱0');
    });

    test('the label: peso sign, thousands separators, cents only when there are some', () {
      expect(place(price: '1500.00').startingPriceLabel, '₱1,500');
      expect(place(price: '250').startingPriceLabel, '₱250');
      expect(place(price: '1234567').startingPriceLabel, '₱1,234,567');
      expect(place(price: '1500.50').startingPriceLabel, '₱1,500.50');
      expect(place(price: '99.9').startingPriceLabel, '₱99.90');
      expect(place().startingPriceLabel, isNull);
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
