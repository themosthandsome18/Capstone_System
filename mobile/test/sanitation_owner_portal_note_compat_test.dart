// Old app compatibility: the portal parser shipped in Sanitation 1.2.6+16 (cd7be1e) must
// accept the additive per-requirement "note" key. Run on unchanged 1.2.6 code first.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/sanitation_public/owner_lookup_client.dart';
import 'package:mauban_mobile_app/sanitation_public/owner_models.dart';

import 'sanitation_owner_portal_result_test.dart' show payload, show;

const noteA = '  Replace the expired\ncertificate  ';

Map<String, dynamic> withNotes() => payload(changes: {
      'requirements': [
        {'name': 'Health Certificate', 'submitted': true, 'note': noteA},
        {'name': 'Water Potability Test', 'submitted': false, 'note': null},
        {'name': 'Pest Control Record', 'submitted': null, 'note': null},
        {'name': 'Fire Safety', 'submitted': false, 'note': '   '},
      ],
    });

void main() {
  group('old app compatibility (the parser shipped in 1.2.6+16 ignores note)', () {
    test('the model reads a payload carrying note keys', () {
      final status = OwnerPermitStatus.fromJson(withNotes());
      expect(status.requirements.map((item) => item.submitted), [true, false, null, false]);
      expect(status.requirements.map((item) => item.name), contains('Fire Safety'));
    });

    test('the public client accepts a payload carrying note keys', () async {
      final status = await OwnerLookupClient(
        apiBase: 'http://127.0.0.1:8765/api/',
        transport: _Reply(jsonEncode(withNotes())),
      ).lookup('MBN-7KQ4-XP2M');
      expect(status.requirements, hasLength(4));
      expect(status.businessName, 'Synthetic Carinderia');
    });
  });

  testWidgets('the 1.2.6 portal screen renders a payload carrying note keys', (tester) async {
    await show(tester, withNotes());
    expect(tester.takeException(), isNull);
    expect(find.text('Fire Safety'), findsOneWidget);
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
