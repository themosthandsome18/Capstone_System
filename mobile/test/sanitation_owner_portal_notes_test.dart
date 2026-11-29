// Establishment Portal: each requirement's note under its row (owner decision 2026-11-29).
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/sanitation_public/owner_lookup_client.dart';
import 'package:mauban_mobile_app/sanitation_public/owner_models.dart';

import 'sanitation_owner_portal_note_compat_test.dart' show noteA, withNotes;
import 'sanitation_owner_portal_result_test.dart' show payload, show;

Finder noteOf(int index) => find.byKey(ValueKey('owner-requirement-note-$index'));

void main() {
  group('requirement notes', () {
    test('the model keeps the exact note, or null', () {
      final items = OwnerPermitStatus.fromJson(withNotes()).requirements;
      expect(items.map((item) => item.note), [noteA, null, null, '   ']);
      final old = OwnerPermitStatus.fromJson(payload()).requirements;
      expect(old.every((item) => item.note == null), isTrue);
    });

    test('the public client keeps a valid note and drops a malformed one', () async {
      final json = withNotes();
      (json['requirements'] as List)[1] = {'name': 'Water Potability Test', 'submitted': false, 'note': 5};
      final status = await OwnerLookupClient(
        apiBase: 'http://127.0.0.1:8765/api/',
        transport: _Reply(jsonEncode(json)),
      ).lookup('MBN-7KQ4-XP2M');
      expect(status.requirements.map((item) => item.note), [noteA, null, null, '   ']);
    });

    testWidgets('a note shows under its requirement, exactly; empty or blank notes show nothing',
        (tester) async {
      await show(tester, withNotes());
      expect(noteOf(0), findsOneWidget);
      final text = tester.widget<Text>(find.descendant(of: noteOf(0), matching: find.byType(Text)).last);
      expect(text.data, noteA);
      expect(find.descendant(of: noteOf(0), matching: find.text('Note')), findsOneWidget);
      for (final index in [1, 2, 3]) {
        expect(noteOf(index), findsNothing, reason: 'item $index has no note');
      }
    });

    testWidgets('without note keys (older server) nothing changes', (tester) async {
      await show(tester, payload());
      expect(find.byWidgetPredicate((widget) =>
          widget.key is ValueKey<String> &&
          (widget.key as ValueKey<String>).value.startsWith('owner-requirement-note-')), findsNothing);
      expect(find.text('Health Certificate'), findsOneWidget);
    });

    testWidgets('a long note at 2x text on a 360 px screen does not overflow', (tester) async {
      final json = withNotes();
      (json['requirements'] as List)[0] = {
        'name': 'Health Certificate',
        'submitted': true,
        'note': 'Bring the renewed certificate to the Sanitation Office before the next visit. ' * 3,
      };
      await show(tester, json, size: const Size(360, 4000), textScale: 2);
      expect(tester.takeException(), isNull);
      expect(noteOf(0), findsOneWidget);
    });
  });
}

class _Reply implements OwnerLookupTransport, OwnerLookupOperation {
  _Reply(this.body);
  final String body;

  @override
  Future<OwnerLookupResponse> get response => Future.value(OwnerLookupResponse(200, body));

  @override
  OwnerLookupOperation post(Uri uri, String json) => this;

  @override
  void abort() {}
}
