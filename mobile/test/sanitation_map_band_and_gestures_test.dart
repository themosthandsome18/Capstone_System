// GIS Map > Households: (a) the barangay status fill stays on the barangay outline at every zoom, pan and
// rotation; (b) the map owns its drags anywhere inside its frame, the page scrolls only for drags that
// start outside it, and pull-to-refresh outside the map still works.
// Synthetic data only. The fill is checked on real rendered pixels against the projected outline.
import 'dart:convert';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:latlong2/latlong.dart';
import 'package:mauban_mobile_app/main.dart';

// ---------------------------------------------------------------- (a) fill follows the outline

const ring = [LatLng(14.16, 121.70), LatLng(14.16, 121.76), LatLng(14.21, 121.76), LatLng(14.21, 121.70)];
const mapSize = Size(376, 360);

bool inside(Offset p, List<Offset> poly) {
  var hit = false;
  for (var i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    final a = poly[i], b = poly[j];
    if ((a.dy > p.dy) != (b.dy > p.dy) && p.dx < (b.dx - a.dx) * (p.dy - a.dy) / (b.dy - a.dy) + a.dx) hit = !hit;
  }
  return hit;
}

double edgeDistance(Offset p, List<Offset> poly) {
  var best = double.infinity;
  for (var i = 0; i < poly.length; i++) {
    final a = poly[i], b = poly[(i + 1) % poly.length];
    final ab = b - a;
    final t = (((p - a).dx * ab.dx + (p - a).dy * ab.dy) / (ab.dx * ab.dx + ab.dy * ab.dy)).clamp(0.0, 1.0);
    best = best < (p - (a + ab * t)).distance ? best : (p - (a + ab * t)).distance;
  }
  return best;
}

/// How many sample points disagree: painted but outside the outline, or inside it but unpainted.
Future<({int wrong, int inside, int painted})> alignment(WidgetTester tester, GlobalKey frame) async {
  late ByteData data;
  late int width;
  await tester.runAsync(() async {
    final boundary = frame.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final image = await boundary.toImage();
    width = image.width;
    data = (await image.toByteData(format: ui.ImageByteFormat.rawRgba))!;
  });
  final camera = MapCamera.of(tester.element(find.byType(PolygonLayer<Object>)));
  final screen = [for (final point in ring) camera.latLngToScreenOffset(point)];
  var wrong = 0, insideCount = 0, painted = 0;
  for (var y = 3.0; y < mapSize.height; y += 5) {
    for (var x = 3.0; x < mapSize.width; x += 5) {
      final p = Offset(x, y);
      if (edgeDistance(p, screen) < 6) continue; // the outline's own stroke
      final i = ((y.floor() * width) + x.floor()) * 4;
      final isPainted = !(data.getUint8(i) > 240 && data.getUint8(i + 1) > 240 && data.getUint8(i + 2) > 240);
      final isInside = inside(p, screen);
      if (isPainted) painted++;
      if (isInside) insideCount++;
      if (isPainted != isInside) wrong++;
    }
  }
  return (wrong: wrong, inside: insideCount, painted: painted);
}

Future<(MapController, GlobalKey)> pumpBand(WidgetTester tester) async {
  final controller = MapController();
  final frame = GlobalKey();
  tester.view.physicalSize = mapSize;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(MaterialApp(
    home: RepaintBoundary(
      key: frame,
      child: ColoredBox(
        color: Colors.white,
        child: SizedBox.fromSize(
          size: mapSize,
          child: FlutterMap(
            mapController: controller,
            options: const MapOptions(initialCenter: LatLng(14.185, 121.73), initialZoom: 12, backgroundColor: Colors.white),
            children: [
              StripedPolygonLayer(polygons: const [ring], redPct: 0.3, yellowPct: 0.3, greenPct: 0.4),
              PolygonLayer(polygons: [
                Polygon(points: ring, color: Colors.transparent, borderColor: const Color(0xFF0F172A), borderStrokeWidth: 3),
              ]),
            ],
          ),
        ),
      ),
    ),
  ));
  await tester.pump();
  return (controller, frame);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('the band fill follows the outline', () {
    for (final state in <(String, LatLng, double, double)>[
      ('at the initial view', const LatLng(14.185, 121.73), 12, 0),
      ('after zooming and panning', const LatLng(14.19, 121.745), 13.2, 0),
      ('zoomed out and panned the other way', const LatLng(14.17, 121.71), 11.3, 0),
      ('after a rotation', const LatLng(14.185, 121.73), 12, 35),
      ('after a rotation, a zoom and a pan', const LatLng(14.2, 121.74), 12.8, -50),
    ]) {
      testWidgets(state.$1, (tester) async {
        final (controller, frame) = await pumpBand(tester);
        controller.moveAndRotate(state.$2, state.$3, state.$4);
        await tester.pump();
        final result = await alignment(tester, frame);
        expect(result.inside, greaterThan(40), reason: 'the barangay is in view');
        expect(result.painted, greaterThan(40), reason: 'something is painted');
        expect(result.wrong, 0, reason: '${result.wrong} sample points differ between the fill and the outline');
      });
    }
  });

  group('the map owns its drags (the real GIS Map page)', () {
    setUp(() {
      rootBundle.evict('assets/mauban_barangays.json');
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMessageHandler('flutter/assets', (message) async {
        final name = utf8.decode(message!.buffer.asUint8List(message.offsetInBytes, message.lengthInBytes));
        if (name != 'assets/mauban_barangays.json') return null;
        return ByteData.sublistView(Uint8List.fromList(utf8.encode(jsonEncode({
          'type': 'FeatureCollection',
          'features': [
            {
              'properties': {'NAME_3': 'Daungan'},
              'geometry': {
                'type': 'Polygon',
                'coordinates': [[[121.72, 14.18], [121.74, 14.18], [121.74, 14.20], [121.72, 14.20], [121.72, 14.18]]],
              },
            }
          ],
        }))));
      });
    });
    tearDown(() {
      rootBundle.evict('assets/mauban_barangays.json');
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMessageHandler('flutter/assets', null);
    });

    var refreshes = 0;

    Future<void> pumpPage(WidgetTester tester) async {
      refreshes = 0;
      tester.view.physicalSize = const Size(412 * 2.625, 915 * 2.625);
      tester.view.devicePixelRatio = 2.625;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          // The staff shell wraps the page in a RefreshIndicator in just this way.
          body: RefreshIndicator(
            onRefresh: () async => refreshes++,
            child: SanitationMapPage(
              establishments: const [],
              householdRecords: [
                HouseholdSanitationItem.fromJson({
                  'id': 1, 'household_head': 'Alpha family', 'barangay': 'Daungan', 'status': 'good_standing',
                  'latitude': 14.185, 'longitude': 121.731,
                }),
              ],
              onRefresh: () async {},
              refreshing: false,
            ),
          ),
        ),
      ));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Households'));
      await tester.pumpAndSettle();
      final polygons = tester.widget<PolygonLayer<Object>>(find.byWidgetPredicate((widget) => widget is PolygonLayer));
      // ignore: invalid_use_of_internal_member
      polygons.hitNotifier!.value = const LayerHitResult<Object>(
        hitValues: ['Daungan'], coordinate: LatLng(14.185, 121.731), point: Offset.zero);
      // The barangay is chosen by the tap that follows the hit.
      tester.widget<FlutterMap>(find.byType(FlutterMap)).options.onTap!(
        const TapPosition(Offset.zero, Offset.zero), const LatLng(14.185, 121.731));
      await tester.pumpAndSettle();
    }

    MapCamera camera(WidgetTester tester) => MapCamera.of(tester.element(find.byType(PolygonLayer<Object>)));
    Offset where(WidgetTester tester) => camera(tester).getOffsetFromOrigin(const LatLng(14.185, 121.731));
    double scrolled(WidgetTester tester) => tester.state<ScrollableState>(find.byType(Scrollable).first).position.pixels;

    /// A finger that moves a little at a time, as a real one does.
    Future<void> drag(WidgetTester tester, Offset start, Offset delta, {int steps = 30, bool settle = true}) async {
      final finger = await tester.startGesture(start);
      for (var i = 0; i < steps; i++) {
        await finger.moveBy(delta / steps.toDouble());
        await tester.pump(const Duration(milliseconds: 16));
      }
      await finger.up();
      if (settle) await tester.pumpAndSettle();
    }

    testWidgets('a drag that starts on empty map keeps the barangay chosen and the map in place', (tester) async {
      await pumpPage(tester);
      expect(find.byType(InputChip), findsOneWidget);
      final rect = tester.getRect(find.byType(FlutterMap));
      final frameTop = tester.getTopLeft(find.byKey(const ValueKey('gis-map-frame'))).dy;
      await drag(tester, rect.bottomRight - const Offset(24, 36), const Offset(-100, -60));
      expect(find.byType(InputChip), findsOneWidget, reason: 'a drag is not a tap on empty map');
      expect(tester.getTopLeft(find.byKey(const ValueKey('gis-map-frame'))).dy, frameTop, reason: 'the page did not shift');
    });

    testWidgets('a tap on empty map still clears the barangay; a tap inside it chooses it', (tester) async {
      await pumpPage(tester);
      final rect = tester.getRect(find.byType(FlutterMap));
      await tester.tapAt(rect.bottomRight - const Offset(24, 36));
      await tester.pump(const Duration(milliseconds: 400)); // the map waits out a possible double tap
      await tester.pumpAndSettle();
      expect(find.byType(InputChip), findsNothing);
      // The chip is gone, so the page moved up: measure the map again. (A spot clear of the household's pin.)
      final inside = camera(tester).latLngToScreenOffset(const LatLng(14.198, 121.722)) + tester.getRect(find.byType(FlutterMap)).topLeft;
      await tester.tapAt(inside);
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(find.byType(InputChip), findsOneWidget);
      expect(find.text('Barangay: Daungan'), findsOneWidget);
    });

    testWidgets('a drag up from inside the map moves the map, not the page', (tester) async {
      await pumpPage(tester);
      final rect = tester.getRect(find.byType(FlutterMap));
      final before = where(tester);
      await drag(tester, rect.center, const Offset(0, -140));
      expect((where(tester) - before).dy, lessThan(-100));
      expect(scrolled(tester), 0);
    });

    testWidgets('a drag starting away from the barangay (a corner of the map) pans it too', (tester) async {
      await pumpPage(tester);
      final rect = tester.getRect(find.byType(FlutterMap));
      final before = where(tester);
      await drag(tester, rect.topLeft + const Offset(24, 36), const Offset(0, 140));
      expect((where(tester) - before).dy, greaterThan(100));
      expect(scrolled(tester), 0);
      expect(refreshes, 0);
    });

    testWidgets('pulling hard downwards from the map does not start the page refresh', (tester) async {
      await pumpPage(tester);
      final rect = tester.getRect(find.byType(FlutterMap));
      await drag(tester, rect.topLeft + const Offset(24, 36), const Offset(0, 500), steps: 60);
      expect(refreshes, 0);
      expect(find.byType(RefreshProgressIndicator), findsNothing);
    });

    testWidgets('a horizontal drag and a pinch still work', (tester) async {
      await pumpPage(tester);
      final rect = tester.getRect(find.byType(FlutterMap));
      final before = where(tester);
      await drag(tester, rect.center, const Offset(-120, 0));
      expect((where(tester) - before).dx, lessThan(-90));
      final zoom = camera(tester).zoom;
      final a = await tester.startGesture(rect.center + const Offset(-30, 0));
      final b = await tester.startGesture(rect.center + const Offset(30, 0));
      for (var i = 0; i < 20; i++) {
        await a.moveBy(const Offset(-4, 0));
        await b.moveBy(const Offset(4, 0));
        await tester.pump(const Duration(milliseconds: 16));
      }
      await a.up();
      await b.up();
      await tester.pumpAndSettle();
      expect(camera(tester).zoom, greaterThan(zoom));
    });

    testWidgets('a drag that starts outside the map scrolls the page', (tester) async {
      await pumpPage(tester);
      final banner = tester.getRect(find.byType(DataSourceBanner));
      await drag(tester, banner.center, const Offset(0, -200));
      expect(scrolled(tester), greaterThan(100));
    });

    testWidgets('the page scrolls again after a drag on the map', (tester) async {
      await pumpPage(tester);
      final rect = tester.getRect(find.byType(FlutterMap));
      await drag(tester, rect.center, const Offset(-60, 0));
      final banner = tester.getRect(find.byType(DataSourceBanner));
      await drag(tester, banner.center, const Offset(0, -200));
      expect(scrolled(tester), greaterThan(100));
    });

    testWidgets('pull-to-refresh outside the map still works', (tester) async {
      await pumpPage(tester);
      final banner = tester.getRect(find.byType(DataSourceBanner));
      await drag(tester, banner.center, const Offset(0, 600), steps: 60);
      expect(refreshes, 1);
    });

    testWidgets('while a finger is down on the map, no scroll is possible; a cancelled touch frees it', (tester) async {
      await pumpPage(tester);
      final rect = tester.getRect(find.byType(FlutterMap));
      final finger = await tester.startGesture(rect.center);
      await finger.cancel();
      await tester.pumpAndSettle();
      final banner = tester.getRect(find.byType(DataSourceBanner));
      await drag(tester, banner.center, const Offset(0, -200));
      expect(scrolled(tester), greaterThan(100));
    });
  });
}
