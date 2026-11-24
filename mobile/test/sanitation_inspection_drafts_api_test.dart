import 'dart:async';
import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

Map<String, dynamic> savedInspection({bool draft = true, int? base = 9,
    bool knownEmpty = false, bool catalogue = true, int id = 30}) => {
  'id': id, 'establishment': 71, 'establishment_name': 'Synthetic establishment',
  'inspector_name': 'Synthetic Inspector', 'inspection_date': '2026-11-20',
  'next_due_date': '2027-11-20', 'findings': ' Exact findings\nsecond line ',
  'remarks': ' Exact remarks ', 'status_after_inspection': 'for_completion',
  'is_draft': draft, 'created_at': '2026-11-20T01:02:03.123456Z',
  'finalized_at': draft ? null : '2026-11-20T01:02:03.123457Z',
  'base_inspection_id': base, 'base_inspection_known_empty': knownEmpty,
  'expected_requirement_catalogue': catalogue ? {
    'version': 1, 'business_type_id': 8, 'permit_size': 'sp',
    'requirements': [[3, ' Duplicate ', true], [4, ' Duplicate ', true]],
  } : null,
  'checklist_items': [
    {'id': 81, 'requirement_name': ' Duplicate ', 'is_complied': true,
     'notes': '  Exact note\nsecond line\n  '},
    {'id': 82, 'requirement_name': ' Duplicate ', 'is_complied': false,
     'notes': ' second row '},
  ],
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const api = TourismApi();
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'synthetic-A'}));

  test('authoritative state GET is read only and preserves duplicate names by catalogue ID', () async {
    var requests = 0;
    final client = MockClient((request) async {
      requests++;
      expect(request.method, 'GET');
      expect(request.url.path, '/api/sanitation/establishments/71/requirement-state/');
      expect(request.headers['Authorization'], 'Token synthetic-A');
      return http.Response(jsonEncode({'establishment_id':71,'base_inspection_id':9,
        'base_inspection_date':'2026-11-19','zero_requirements':false,'requirements':[
          {'requirement_id':3,'name':'Duplicate','from_base':true,'is_complied':true},
          {'requirement_id':4,'name':'Duplicate','from_base':false,'is_complied':false},
        ]}),200);
    });
    addTearDown(client.close);
    final state = await http.runWithClient(() => api.fetchSanitationRequirementState(71,
        expectedSessionToken:'synthetic-A'), () => client);
    expect(requests,1); expect(state.baseInspectionId,9);
    expect(state.requirements.map((row) => row.isComplied),[true,false]);
    expect(state.requirements.map((row) => row.id),[3,4]);
  });
  test('known empty state and invalid zero flag remain distinct', () {
    final raw = <String,dynamic>{'establishment_id':71,'base_inspection_id':null,
        'base_inspection_date':null,'zero_requirements':true,'requirements':[]};
    expect(SanitationRequirementState.fromJson(raw).baseInspectionId,isNull);
    expect(() => SanitationRequirementState.fromJson({...raw,'zero_requirements':false}),throwsFormatException);
    expect(() => SanitationRequirementState.fromJson({...raw}..remove('base_inspection_id')),throwsFormatException);
  });
  test('finalized ordering retains microseconds and numeric ID tie break', () {
    final a = SanitationInspectionRecord.fromJson(savedInspection(draft:false,id:9));
    final b = SanitationInspectionRecord.fromJson(savedInspection(draft:false,id:10));
    final c = SanitationInspectionRecord.fromJson(savedInspection(draft:false,id:1)
      ..['finalized_at']='2026-11-20T01:02:03.123458Z');
    final records=[a,b,c]..sort(compareFinalizedSanitationInspections);
    expect(records.map((row) => row.id),[1,10,9]);
  });

  test('rich saved record retains exact evidence and provenance immutably', () {
    final record = SanitationInspectionRecord.fromJson(savedInspection());
    expect(record.id, 30);
    expect(record.baseInspectionId, 9);
    expect(record.baseInspectionKnownEmpty, isFalse);
    expect(record.createdAt, '2026-11-20T01:02:03.123456Z');
    expect(record.checklistItems.map((row) => row.id), [81, 82]);
    expect(record.checklistItems.first.notes, '  Exact note\nsecond line\n  ');
    expect(record.checklistItems.map((row) => row.requirementName), [' Duplicate ', ' Duplicate ']);
    expect(record.findings, ' Exact findings\nsecond line ');
    expect(() => record.checklistItems.clear(), throwsUnsupportedError);
    expect(() => record.expectedRequirementCatalogue!['version'] = 2, throwsUnsupportedError);
    expect(() => (record.expectedRequirementCatalogue!['requirements'] as List).clear(), throwsUnsupportedError);
  });

  test('known empty, known existing and unknown legacy are distinct', () {
    expect(SanitationInspectionRecord.fromJson(savedInspection(base: null, knownEmpty: true)).baseKnown, isTrue);
    expect(SanitationInspectionRecord.fromJson(savedInspection()).baseKnown, isTrue);
    expect(SanitationInspectionRecord.fromJson(savedInspection(base: null, catalogue: false)).baseKnown, isFalse);
    expect(() => SanitationInspectionRecord.fromJson(savedInspection(knownEmpty: true)), throwsFormatException);
  });

  test('missing automatic result or malformed evidence cannot fabricate success', () {
    for (final key in ['status_after_inspection', 'is_draft', 'created_at', 'base_inspection_id', 'base_inspection_known_empty', 'checklist_items']) {
      expect(() => SanitationInspectionRecord.fromJson(savedInspection()..remove(key)), throwsFormatException);
    }
    final duplicateId = savedInspection();
    (duplicateId['checklist_items'] as List)[1]['id'] = 81;
    expect(() => SanitationInspectionRecord.fromJson(duplicateId), throwsFormatException);
  });

  test('authenticated detail GET preserves row identities with no write', () async {
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      return http.Response(jsonEncode(savedInspection()), 200);
    });
    addTearDown(client.close);
    final record = await http.runWithClient(() => api.fetchSanitationInspection(30,
        expectedSessionToken: 'synthetic-A'), () => client);
    expect(requests.single.method, 'GET');
    expect(requests.single.url.path, '/api/sanitation/inspections/30/');
    expect(requests.single.headers['authorization'], 'Token synthetic-A');
    expect(record.checklistItems.first.id, 81);
  });

  test('inspection list filters selected establishment without merging drafts', () async {
    final other = savedInspection(id: 31)..['establishment'] = 72;
    final client = MockClient((request) async => http.Response(jsonEncode([
      savedInspection(), savedInspection(draft: false, id: 32), other]), 200));
    addTearDown(client.close);
    final records = await http.runWithClient(() => api.fetchSanitationInspections(71,
        expectedSessionToken: 'synthetic-A'), () => client);
    expect(records.map((record) => record.id), [30, 32]);
    expect(records.map((record) => record.isDraft), [true, false]);
  });

  test('explicit create sends captured base and exact notes, never catalogue or result', () async {
    Map<String, dynamic>? sent;
    final client = MockClient((request) async {
      expect(request.method, 'POST');
      expect(request.url.path, '/api/mobile/sanitation/inspections/');
      sent = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response(jsonEncode(savedInspection(base: null, knownEmpty: true)), 201);
    });
    addTearDown(client.close);
    final record = await http.runWithClient(() => api.createSanitationInspectionDraft(
      establishmentId: 71, baseInspectionId: null, inspectionDate: '2026-11-20',
      nextDueDate: '2027-11-20', findings: ' Findings ', remarks: ' Remarks ',
      checklistItems: [const InspectionChecklistDraft(' Duplicate ', true, notes: '  Note\n  ')],
      expectedSessionToken: 'synthetic-A'), () => client);
    expect(record.baseInspectionKnownEmpty, isTrue);
    expect(sent!['is_draft'], isTrue);
    expect(sent!.containsKey('base_inspection_id'), isTrue);
    expect(sent!['base_inspection_id'], isNull);
    expect(sent!['findings'], ' Findings ');
    expect((sent!['checklist_items'] as List).single['notes'], '  Note\n  ');
    for (final key in ['status_after_inspection', 'expected_requirement_catalogue', 'base_inspection_known_empty']) {
      expect(sent!.containsKey(key), isFalse);
    }
  });

  test('resumed save retains original base, IDs, retired names and exact notes', () async {
    final original = SanitationInspectionRecord.fromJson(savedInspection());
    Map<String, dynamic>? sent;
    final client = MockClient((request) async {
      expect(request.method, 'PATCH');
      expect(request.url.path, '/api/sanitation/inspections/30/');
      sent = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response(jsonEncode(savedInspection()), 200);
    });
    addTearDown(client.close);
    await http.runWithClient(() => api.saveSanitationInspectionDraft(original,
        checklistItems: original.checklistItems, expectedSessionToken: 'synthetic-A'), () => client);
    expect(sent!['base_inspection_id'], 9);
    expect(sent!['checklist_items'], savedInspection()['checklist_items']);
    expect(sent!.containsKey('expected_requirement_catalogue'), isFalse);
  });

  test('legacy unknown base is omitted, never converted to known empty', () async {
    final original = SanitationInspectionRecord.fromJson(savedInspection(base: null, catalogue: false));
    final client = MockClient((request) async {
      expect((jsonDecode(request.body) as Map).containsKey('base_inspection_id'), isFalse);
      return http.Response(jsonEncode(savedInspection(base: null, catalogue: false)), 200);
    });
    addTearDown(client.close);
    await http.runWithClient(() => api.saveSanitationInspectionDraft(original,
        expectedSessionToken: 'synthetic-A'), () => client);
  });

  test('finalization uses saved draft, exact base and server-calculated status', () async {
    final original = SanitationInspectionRecord.fromJson(savedInspection());
    final client = MockClient((request) async {
      final body = jsonDecode(request.body) as Map;
      expect(body['is_draft'], isFalse);
      expect(body['base_inspection_id'], 9);
      expect(body.containsKey('status_after_inspection'), isFalse);
      return http.Response(jsonEncode(savedInspection(draft: false)), 200);
    });
    addTearDown(client.close);
    final finalRecord = await http.runWithClient(() => api.saveSanitationInspectionDraft(original,
        finalize: true, expectedSessionToken: 'synthetic-A'), () => client);
    expect(finalRecord.isDraft, isFalse);
    expect(finalRecord.status, 'for_completion');
    expect(finalRecord.finalizedAt, '2026-11-20T01:02:03.123457Z');
  });

  for (final code in ['inspection_state_changed', 'requirements_changed']) {
    test('$code is retained for explicit conflict handling without retries', () async {
      var requests = 0;
      final client = MockClient((request) async {
        requests++;
        return http.Response(jsonEncode({'code': code, 'detail': ' Preserve entered notes. '}), 409);
      });
      addTearDown(client.close);
      await http.runWithClient(() => expectLater(api.saveSanitationInspectionDraft(
          SanitationInspectionRecord.fromJson(savedInspection()), finalize: true,
          expectedSessionToken: 'synthetic-A'), throwsA(isA<ApiException>()
              .having((error) => error.code, 'code', code)
              .having((error) => error.statusCode, 'status', 409))), () => client);
      expect(requests, 1);
    });
  }

  test('finalized record cannot be edited or finalized again', () async {
    var calls = 0;
    final client = MockClient((request) async { calls++; return http.Response('{}', 200); });
    addTearDown(client.close);
    await http.runWithClient(() => expectLater(api.saveSanitationInspectionDraft(
        SanitationInspectionRecord.fromJson(savedInspection(draft: false)),
        expectedSessionToken: 'synthetic-A'), throwsA(isA<ApiException>())), () => client);
    expect(calls, 0);
  });

  test('replacement session rejects response and cannot expose old record', () async {
    final pending = Completer<http.Response>();
    final started = Completer<void>();
    final client = MockClient((request) { started.complete(); return pending.future; });
    addTearDown(client.close);
    await http.runWithClient(() async {
      final result = api.fetchSanitationInspection(30, expectedSessionToken: 'synthetic-A');
      await started.future;
      final prefs = await SharedPreferences.getInstance();
      await setStaffSessionToken(prefs, 'synthetic-B');
      pending.complete(http.Response(jsonEncode(savedInspection()), 200));
      await expectLater(result, throwsA(isA<ApiException>().having((error) => error.statusCode, 'status', 409)));
      expect(prefs.getString(staffAuthTokenKey), 'synthetic-B');
    }, () => client);
  });
}
