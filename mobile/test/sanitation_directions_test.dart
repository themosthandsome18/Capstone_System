// Fix #20: the in-app directions page — a live foreground position, a straight line, distance and
// bearing, an arrival banner, and an "Open in Google Maps" shortcut. The position stream is fake.
import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';
import 'package:mauban_mobile_app/main.dart';

import 'sanitation_household_access_photo_test.dart' show settle;

const dest = LatLng(14.185, 121.731);

Position at(double lat, double lng) => Position(
      latitude: lat, longitude: lng, timestamp: DateTime(2026, 12, 6), accuracy: 5, altitude: 0,
      altitudeAccuracy: 0, heading: 0, headingAccuracy: 0, speed: 0, speedAccuracy: 0);

class StreamLocation extends HouseholdLocationAdapter {
  bool enabled = true;
  LocationPermission permission = LocationPermission.whileInUse;
  LocationPermission requested = LocationPermission.denied;
  int listens = 0, cancels = 0;
  StreamController<Position>? _controller;

  StreamController<Position> _make() => StreamController<Position>(
      onListen: () => listens++, onCancel: () => cancels++);

  void push(Position p) => _controller!.add(p);
  bool get listening => _controller != null && _controller!.hasListener;

  @override
  Future<bool> isLocationServiceEnabled() async => enabled;
  @override
  Future<LocationPermission> checkPermission() async => permission;
  @override
  Future<LocationPermission> requestPermission() async => permission = requested;
  @override
  Future<Position> getCurrentPosition() async => throw TimeoutException('no first fix yet');
  @override
  Stream<Position> positionStream() => (_controller = _make()).stream;
}

Future<void> openDirections(WidgetTester tester, StreamLocation location,
    {MapsLauncher? launcher}) async {
  tester.view.physicalSize = const Size(412, 915);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: Builder(builder: (context) => Scaffold(
      body: Center(child: TextButton(
        onPressed: () => Navigator.of(context).push<void>(MaterialPageRoute(
            builder: (_) => SanitationDirectionsPage(
                reference: 'CMP-2026-0001', destination: dest, location: location, launcher: launcher))),
        child: const Text('open')))),
    ),
  ));
  await tester.tap(find.text('open'));
  await settle(tester);
}

Finder key(String k) => find.byKey(ValueKey(k));

void main() {
  final haptics = <String>[];
  setUp(() {
    haptics.clear();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('plugins.flutter.io/path_provider'), (call) async => Directory.systemTemp.path);
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'HapticFeedback.vibrate') haptics.add('${call.arguments}');
      return null;
    });
  });
  tearDown(() {
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'), null);
    messenger.setMockMethodCallHandler(SystemChannels.platform, null);
  });

  group('formatting', () {
    test('distances read as metres under a kilometre and kilometres above', () {
      expect(formatDistance(850), '850 m');
      expect(formatDistance(849.6), '850 m');
      expect(formatDistance(999), '999 m');
      expect(formatDistance(1000), '1.0 km');
      expect(formatDistance(1234), '1.2 km');
      expect(formatDistance(12500), '12.5 km');
      expect(formatDistance(0), '0 m');
    });

    test('bearings read as eight compass words', () {
      expect(bearingLabel(0), 'North');
      expect(bearingLabel(44), 'North-east');
      expect(bearingLabel(90), 'East');
      expect(bearingLabel(135), 'South-east');
      expect(bearingLabel(180), 'South');
      expect(bearingLabel(225), 'South-west');
      expect(bearingLabel(270), 'West');
      expect(bearingLabel(315), 'North-west');
      expect(bearingLabel(359), 'North');
      expect(bearingLabel(-45), 'North-west');
    });

    test('the Google Maps address asks for directions to the report location', () {
      final uri = googleMapsDirectionsUri(dest);
      expect(uri.scheme, 'https');
      expect(uri.host, 'www.google.com');
      expect(uri.path, '/maps/dir/');
      expect(uri.queryParameters['api'], '1');
      expect(uri.queryParameters['destination'], '14.185,121.731');
    });
  });

  group('page', () {
    testWidgets('before the first fix it shows the report pin, the honest label and no distance', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location);
      expect(key('directions-map'), findsOneWidget);
      expect(find.byType(MegaphoneMarker), findsOneWidget);
      expect(find.text('Straight-line distance — not a road route'), findsOneWidget);
      expect(key('directions-distance'), findsNothing);
      expect(key('directions-me'), findsNothing);
      expect(location.listens, 1);
    });

    testWidgets('a position shows the blue dot, the line, the distance and the bearing, and both fit the camera', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location);
      location.push(at(14.185 - 0.0108, 121.731 - 0.0108));
      await settle(tester);
      expect(key('directions-me'), findsOneWidget);
      expect(find.byType(PolylineLayer), findsOneWidget);
      final line = tester.widget<PolylineLayer>(find.byType(PolylineLayer)).polylines.single.points;
      expect(line.first.latitude, closeTo(14.185 - 0.0108, 1e-9));
      expect(line.last, dest);
      expect(find.descendant(of: key('directions-distance'), matching: find.textContaining(' km')), findsOneWidget);
      expect(find.descendant(of: key('directions-bearing'), matching: find.text('North-east')), findsOneWidget);
      final camera = tester.widget<FlutterMap>(find.byType(FlutterMap)).mapController!.camera;
      expect(camera.visibleBounds.contains(dest), isTrue);
      expect(camera.visibleBounds.contains(LatLng(14.185 - 0.0108, 121.731 - 0.0108)), isTrue);
    });

    testWidgets('the line and the distance follow each new position', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location);
      location.push(at(14.185 - 0.0108, 121.731));
      await settle(tester);
      expect(find.descendant(of: key('directions-distance'), matching: find.text('1.2 km')), findsOneWidget);
      location.push(at(14.185 - 0.00768, 121.731));
      await settle(tester);
      expect(find.descendant(of: key('directions-distance'), matching: find.text('850 m')), findsOneWidget);
      final line = tester.widget<PolylineLayer>(find.byType(PolylineLayer)).polylines.single.points;
      expect(line.first.latitude, closeTo(14.185 - 0.00768, 1e-9));
      expect(find.descendant(of: key('directions-bearing'), matching: find.text('North')), findsOneWidget);
    });

    testWidgets('within 50 m "You have arrived" appears once, with one short haptic', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location);
      location.push(at(14.185 - 0.0108, 121.731));
      await settle(tester);
      expect(key('directions-arrived'), findsNothing);
      location.push(at(14.185 - 0.0003, 121.731)); // about 33 m
      await settle(tester);
      expect(key('directions-arrived'), findsOneWidget);
      expect(find.text('You have arrived'), findsOneWidget);
      location.push(at(14.185 - 0.0002, 121.731));
      await settle(tester);
      expect(haptics, hasLength(1), reason: 'one buzz per arrival, not one per fix');
      location.push(at(14.185 - 0.0030, 121.731)); // about 333 m: walked away again
      await settle(tester);
      expect(key('directions-arrived'), findsNothing);
    });

    testWidgets('just outside 50 m is not arrival', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location);
      location.push(at(14.185 - 0.00055, 121.731)); // about 61 m
      await settle(tester);
      expect(key('directions-arrived'), findsNothing);
      expect(haptics, isEmpty);
    });

    testWidgets('closing the page cancels the position stream', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location);
      expect(location.listening, isTrue);
      await tester.pageBack();
      await settle(tester);
      expect(location.cancels, 1);
      expect(location.listening, isFalse);
    });

    testWidgets('going to the background stops the stream and coming back restarts it', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await settle(tester);
      expect(location.cancels, 1);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await settle(tester);
      expect(location.listens, 2);
      expect(location.listening, isTrue);
    });

    testWidgets('permission denied shows a clear message with Retry, and Retry works once allowed', (tester) async {
      final location = StreamLocation()..permission = LocationPermission.denied;
      await openDirections(tester, location);
      expect(find.descendant(of: key('directions-message'),
          matching: find.textContaining('Location permission was denied')), findsOneWidget);
      expect(location.listens, 0);
      location.permission = LocationPermission.whileInUse;
      await tester.tap(key('directions-retry'));
      await settle(tester);
      expect(key('directions-message'), findsNothing);
      expect(location.listens, 1);
    });

    testWidgets('permission blocked for good points the user to settings', (tester) async {
      final location = StreamLocation()..permission = LocationPermission.deniedForever;
      await openDirections(tester, location);
      expect(find.descendant(of: key('directions-message'),
          matching: find.textContaining('blocked')), findsOneWidget);
      expect(key('directions-retry'), findsOneWidget);
    });

    testWidgets('GPS off shows its own message with Retry', (tester) async {
      final location = StreamLocation()..enabled = false;
      await openDirections(tester, location);
      expect(find.descendant(of: key('directions-message'),
          matching: find.textContaining('Location services are off')), findsOneWidget);
      location.enabled = true;
      await tester.tap(key('directions-retry'));
      await settle(tester);
      expect(location.listens, 1);
    });

    testWidgets('the recenter button fits both points again after the map was moved', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location);
      location.push(at(14.185 - 0.0108, 121.731));
      await settle(tester);
      final controller = tester.widget<FlutterMap>(find.byType(FlutterMap)).mapController!;
      controller.move(const LatLng(14.0, 121.0), 10);
      await settle(tester);
      expect(controller.camera.visibleBounds.contains(dest), isFalse);
      await tester.tap(key('directions-recenter'));
      await settle(tester);
      expect(controller.camera.visibleBounds.contains(dest), isTrue);
    });

    testWidgets('Open in Google Maps hands the directions address to the launcher', (tester) async {
      final opened = <Uri>[];
      final location = StreamLocation();
      await openDirections(tester, location, launcher: (uri) async { opened.add(uri); return true; });
      await tester.tap(key('directions-open-maps'));
      await settle(tester);
      expect(opened, [googleMapsDirectionsUri(dest)]);
    });

    testWidgets('when nothing can open Google Maps the page says so', (tester) async {
      final location = StreamLocation();
      await openDirections(tester, location, launcher: (uri) async => false);
      await tester.tap(key('directions-open-maps'));
      await settle(tester);
      expect(find.textContaining('Could not open Google Maps'), findsOneWidget);
    });
  });
}
