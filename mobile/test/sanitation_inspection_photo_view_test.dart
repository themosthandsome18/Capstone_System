// Staff inspection screen: the photo saved with an inspection is shown, view only, on a finalized
// inspection and on a resumed draft; tapping it opens it full screen. Nothing is fetched from a real
// server: the network is faked.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_inspection_checklist_test.dart' show FakeSanitationApi;
import 'sanitation_inspection_drafts_api_test.dart' show savedInspection;
import 'sanitation_inspection_workflow_test.dart' show mount;

/// A plain 40x30 green PNG.
final smallPng = base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAACgAAAAeCAIAAADRv8uKAAAAK0lEQVR42u3NMQ0AAAgDsMlBDnKQjww4mvRvavpExGKxWCwWi8VisVj8N145FWU9OH/Q0wAAAABJRU5ErkJggg==');

class FakeImageServer implements HttpClient {
  FakeImageServer({this.status = 200, List<int>? body, this.offline = false}) : body = body ?? smallPng;
  final int status;
  final List<int> body;
  final bool offline;
  final asked = <String>[];

  @override
  Future<HttpClientRequest> getUrl(Uri url) async {
    asked.add('$url');
    if (offline) throw const SocketException('synthetic: no network');
    return _Request(this);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Request implements HttpClientRequest {
  _Request(this.server);
  final FakeImageServer server;

  @override
  Future<HttpClientResponse> close() async => _Response(server);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Response extends Stream<List<int>> implements HttpClientResponse {
  _Response(this.server);
  final FakeImageServer server;

  @override
  int get statusCode => server.status;

  @override
  int get contentLength => server.body.length;

  @override
  HttpClientResponseCompressionState get compressionState => HttpClientResponseCompressionState.notCompressed;

  @override
  StreamSubscription<List<int>> listen(void Function(List<int>)? onData,
          {Function? onError, void Function()? onDone, bool? cancelOnError}) =>
      Stream<List<int>>.value(server.body)
          .listen(onData, onError: onError, onDone: onDone, cancelOnError: cancelOnError);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

final section = find.byKey(const ValueKey('inspection-photo-section'));
final thumbnail = find.byKey(const ValueKey('inspection-photo-thumbnail'));
final viewer = find.byKey(const ValueKey('inspection-photo-viewer'));
final closeViewer = find.byKey(const ValueKey('inspection-photo-viewer-close'));

const unshowable = "Photo can't be shown on this device";
const notLoaded = 'The photo could not be loaded.';
const badReference = 'A photo reference is recorded but cannot be displayed.';
const stored = '/media/sanitation_inspections/synthetic.jpg';

/// Real time for the image bytes to arrive and be decoded (or refused).
Future<void> loadImages(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 40)));
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// Opens saved inspection #30 whose record holds [photo]; [omit] leaves the field out altogether.
Future<FakeSanitationApi> open(WidgetTester tester, Object? photo,
    {bool draft = false, bool omit = false}) async {
  final api = FakeSanitationApi();
  final json = savedInspection(draft: draft)..['establishment'] = 702;
  if (!omit) json['photo_documentation'] = photo;
  api.history.add(SanitationInspectionRecord.fromJson(json));
  await mount(tester, api);
  await tester.tap(find.text('Saved inspections'));
  await tester.pumpAndSettle();
  await tester.tap(find.text(draft ? 'Resume Draft #30' : 'View #30'));
  await tester.pump();
  await loadImages(tester);
  return api;
}

void photoTest(String name, FakeImageServer Function() server,
    Future<void> Function(WidgetTester tester, FakeImageServer server) body) {
  testWidgets(name, (tester) async {
    final fake = server();
    debugNetworkImageHttpClientProvider = () => fake;
    try {
      await body(tester, fake);
    } finally {
      debugNetworkImageHttpClientProvider = null;
      PaintingBinding.instance.imageCache.clear();
      PaintingBinding.instance.imageCache.clearLiveImages();
    }
  });
}

bool pictureDrawn(WidgetTester tester, Finder within) => tester
    .widgetList<RawImage>(find.descendant(of: within, matching: find.byType(RawImage)))
    .any((raw) => raw.image != null);

Future<void> openViewer(WidgetTester tester) async {
  await tester.ensureVisible(thumbnail);
  await tester.tap(thumbnail);
  await tester.pumpAndSettle();
  await loadImages(tester);
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'test-session'}));

  photoTest('a finalized inspection shows its photo, from the server address of the API', FakeImageServer.new,
      (tester, server) async {
    final api = await open(tester, stored);
    expect(section, findsOneWidget);
    expect(find.descendant(of: section, matching: find.text('Photo Documentation')), findsOneWidget);
    expect(server.asked, ['$serverOrigin$stored']);
    expect(server.asked.single, isNot(contains('/api/media/')));
    expect(pictureDrawn(tester, thumbnail), isTrue);
    // View only: nothing to add, replace or remove, and nothing written.
    expect(find.textContaining(RegExp('upload|camera|gallery|replace|remove', caseSensitive: false)), findsNothing);
    expect(api.writes, 0);
  });

  photoTest('a whole https address is used exactly as the server sent it', FakeImageServer.new,
      (tester, server) async {
    const whole = 'https://storage.test/sanitation_inspections/whole.jpg';
    await open(tester, whole);
    expect(server.asked, [whole]);
    expect(pictureDrawn(tester, thumbnail), isTrue);
  });

  photoTest('a resumed draft with a photo shows it, and a new inspection does not', FakeImageServer.new,
      (tester, server) async {
    await open(tester, stored, draft: true);
    expect(section, findsOneWidget);
    expect(pictureDrawn(tester, thumbnail), isTrue);
    await tester.ensureVisible(find.text('Start new inspection'));
    await tester.tap(find.text('Start new inspection'));
    await tester.pumpAndSettle();
    expect(section, findsNothing);
  });

  for (final (name, value, omit) in [
    ('no field', null, true),
    ('null', null, false),
    ('an empty value', '', false),
    ('a blank value', '   ', false),
  ]) {
    photoTest('no photo section for $name', FakeImageServer.new, (tester, server) async {
      await open(tester, value, omit: omit);
      expect(find.text('Finalized inspection #30'), findsOneWidget);
      expect(section, findsNothing);
      expect(find.text('Photo Documentation'), findsNothing);
      expect(server.asked, isEmpty);
    });
  }

  for (final value in [
    'sanitation_inspections/loose.jpg',
    'media/sanitation_inspections/loose.jpg',
    '//elsewhere.test/photo.jpg',
    '/etc/photo.jpg',
    'javascript:alert(1)',
    'data:image/png;base64,AAAA',
    'file:///sdcard/photo.jpg',
  ]) {
    photoTest('"$value" is not requested', FakeImageServer.new, (tester, server) async {
      await open(tester, value);
      expect(find.descendant(of: section, matching: find.text(badReference)), findsOneWidget);
      expect(thumbnail, findsNothing);
      expect(server.asked, isEmpty);
    });
  }

  for (final (name, server) in [
    ('the server refuses it', () => FakeImageServer(status: 404)),
    ('there is no network', () => FakeImageServer(offline: true)),
  ]) {
    for (final file in ['synthetic.jpg', 'synthetic.heic']) {
      photoTest('$file: a placeholder when $name', server, (tester, fake) async {
        await open(tester, '/media/sanitation_inspections/$file');
        expect(find.descendant(of: section, matching: find.text(notLoaded)), findsOneWidget);
        expect(find.text(unshowable), findsNothing);
        await tester.tap(find.text(notLoaded));
        await tester.pumpAndSettle();
        expect(viewer, findsNothing);
      });
    }
  }

  for (final file in ['synthetic.heic', 'SYNTHETIC.HEIF']) {
    photoTest('$file that arrives but cannot be decoded says so', () => FakeImageServer(body: utf8.encode('not a picture')),
        (tester, server) async {
      await open(tester, '/media/sanitation_inspections/$file');
      expect(find.descendant(of: section, matching: find.text(unshowable)), findsOneWidget);
      expect(find.text(notLoaded), findsNothing);
    });
  }

  photoTest('a damaged jpg gets the ordinary placeholder', () => FakeImageServer(body: utf8.encode('not a picture')),
      (tester, server) async {
    await open(tester, stored);
    expect(find.descendant(of: section, matching: find.text(notLoaded)), findsOneWidget);
  });

  photoTest('tapping opens the photo full screen; Close returns to the inspection', FakeImageServer.new,
      (tester, server) async {
    final api = await open(tester, stored);
    await openViewer(tester);
    expect(viewer, findsOneWidget);
    expect(tester.getSize(viewer), const Size(1200, 5000));
    expect(pictureDrawn(tester, viewer), isTrue);
    await tester.tap(closeViewer);
    await tester.pumpAndSettle();
    expect(viewer, findsNothing);
    expect(find.text('Finalized inspection #30'), findsOneWidget);
    expect(section, findsOneWidget);
    expect(api.writes, 0);
  });

  photoTest('the phone Back closes only the full-screen photo', FakeImageServer.new, (tester, server) async {
    await open(tester, stored, draft: true);
    await openViewer(tester);
    expect(viewer, findsOneWidget);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(viewer, findsNothing);
    expect(find.text('Draft #30'), findsOneWidget);
    expect(find.text('Leave entered inspection?'), findsNothing);
  });

  photoTest('the full-screen photo can be pinched larger', FakeImageServer.new, (tester, server) async {
    await open(tester, stored);
    await openViewer(tester);
    final picture = find.descendant(of: viewer, matching: find.byType(RawImage));
    double scale() => tester.renderObject(picture).getTransformTo(null).getMaxScaleOnAxis();
    final before = scale();
    final centre = tester.getCenter(viewer);
    final first = await tester.startGesture(centre - const Offset(60, 0), pointer: 1);
    final second = await tester.startGesture(centre + const Offset(60, 0), pointer: 2);
    for (var i = 0; i < 5; i++) {
      await first.moveBy(const Offset(-50, 0));
      await second.moveBy(const Offset(50, 0));
      await tester.pump();
    }
    await first.up();
    await second.up();
    await tester.pumpAndSettle();
    expect(scale(), greaterThan(before * 1.5));
    expect(viewer, findsOneWidget);
  });
}
