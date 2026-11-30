// Archive instead of delete (backend 0087): the installed Sanitation 1.2.7+17 (mobile/lib unchanged
// since d99748f) must show an archived establishment safely, with no app change:
// - Establishment Portal: the closed answer (same keys, no permit validity, the message in
//   suspended_notice, no inspection_result) renders the message, a grey "Closed" chip, no expiry
//   and no result card.
// - Public permit verification: 410 with detail "Not valid: establishment record closed" is shown
//   as the result message, never as a confirmed permit.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';

import 'sanitation_owner_portal_result_test.dart' show show;

const closedMessage = 'This establishment record is closed. Please contact the Sanitation Section.';

// Exactly what backend closed_owner_status_payload() answers.
Map<String, dynamic> closedPayload() => {
      'business_name': 'Synthetic Archived Bakery',
      'business_type': 'Food Establishment',
      'barangay': 'Daungan',
      'permit_number': 'SYN-ARCH-001',
      'permit_status': 'closed',
      'permit_status_label': 'Closed',
      'permit_expiry_date': null,
      'days_left': null,
      'is_expired': false,
      'renewal_notice': null,
      'expired_notice': null,
      'suspended_notice': closedMessage,
      'requirements': <Map<String, dynamic>>[],
      'requirements_note': closedMessage,
      'is_closed': true,
      'closed_notice': closedMessage,
    };

void main() {
  test('the installed parser reads the closed portal answer with no permit validity', () {
    final status = OwnerPermitStatus.fromJson(closedPayload());
    expect(status.permitStatus, 'closed');
    expect(status.permitStatusLabel, 'Closed');
    expect((status.permitExpiryDate, status.daysLeft, status.isExpired), (null, null, false));
    expect((status.renewalNotice, status.expiredNotice), (null, null));
    expect(status.suspendedNotice, closedMessage);
    expect(status.requirements, isEmpty);
    expect(status.requirementsNote, closedMessage);
    expect(status.hasInspectionResult, isFalse);
  });

  testWidgets('the installed portal screen shows the closed message and no validity', (tester) async {
    await show(tester, closedPayload());
    expect(tester.takeException(), isNull);
    expect(find.text('Synthetic Archived Bakery'), findsOneWidget);
    expect(find.textContaining(closedMessage), findsWidgets);
    final chip = find.byKey(const ValueKey('owner-status-chip'));
    expect(find.descendant(of: chip, matching: find.text('Closed')), findsOneWidget);
    expect(find.text('No date'), findsOneWidget);
    expect(find.textContaining('Good Standing'), findsNothing);
    expect(find.textContaining('Active'), findsNothing);
  });

  test('the installed permit verification shows 410 as "Not valid", never as a permit', () async {
    final client = MockClient((request) async {
      expect(request.url.path, '/api/mobile/sanitation/permits/verify/');
      return http.Response(jsonEncode({
        'verified': false,
        'status': 'closed',
        'detail': 'Not valid: establishment record closed',
      }), 410);
    });
    addTearDown(client.close);
    Object? failure;
    await http.runWithClient(() async {
      try {
        await const TourismApi().verifySanitaryPermit('SYN-ARCH-001');
      } catch (error) {
        failure = error;
      }
    }, () => client);
    expect(failure, isA<ApiException>());
    expect((failure! as ApiException).statusCode, 410);
    expect(conciseError(failure!), 'Not valid: establishment record closed');
  });
}
