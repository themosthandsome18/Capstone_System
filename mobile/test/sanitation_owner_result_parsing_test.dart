// Establishment Portal: reading inspection_result (main app model and public client).
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/sanitation_public/owner_lookup_client.dart';
import 'package:mauban_mobile_app/sanitation_public/owner_models.dart';

import 'sanitation_owner_portal_result_test.dart' show payload;

void main() {
  test('the model reads inspection_result and tolerates its absence or a bad value', () {
    final full = OwnerPermitStatus.fromJson(payload());
    expect(full.hasInspectionResult, isTrue);
    expect(full.inspectionResult!.code, 'for_completion');
    expect(full.inspectionResult!.label, 'For Completion');
    expect(full.inspectionResult!.inspectionDate, '2026-11-20');

    final none = OwnerPermitStatus.fromJson(payload(changes: {'inspection_result': null}));
    expect(none.hasInspectionResult, isTrue);
    expect(none.inspectionResult, isNull);

    for (final json in [
      payload(withResult: false),
      payload(changes: {'inspection_result': 'good_standing'}),
      payload(changes: {'inspection_result': {'code': 'good_standing'}}),
    ]) {
      final status = OwnerPermitStatus.fromJson(json);
      expect(status.hasInspectionResult, isFalse);
      expect(status.inspectionResult, isNull);
      expect(status.requirements.map((item) => item.submitted), [true, false, null]);
    }
  });

  Future<OwnerPermitStatus> viaPublicClient(Map<String, dynamic> json) => OwnerLookupClient(
        apiBase: 'http://127.0.0.1:8765/api/',
        transport: _Reply(jsonEncode(json)),
      ).lookup('MBN-7KQ4-XP2M');

  test('the public app keeps inspection_result; without it the lookup still works', () async {
    final kept = await viaPublicClient(payload());
    expect(kept.hasInspectionResult, isTrue);
    expect(kept.inspectionResult!.label, 'For Completion');
    final none = await viaPublicClient(payload(changes: {'inspection_result': null}));
    expect(none.hasInspectionResult, isTrue);
    expect(none.inspectionResult, isNull);
    final old = await viaPublicClient(payload(withResult: false));
    expect(old.hasInspectionResult, isFalse);
    expect(old.businessName, 'Synthetic Carinderia');
    final bad = await viaPublicClient(payload(changes: {'inspection_result': 5}));
    expect(bad.hasInspectionResult, isFalse);
    expect(bad.requirements, hasLength(3));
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
