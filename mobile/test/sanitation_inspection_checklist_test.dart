// The inspection checklist must come from the requirements the Sanitation
// Section configured for the business type.
//
// A type such as Ambulant Food Vendor has none configured yet, so the app
// must show nothing rather than invent a generic list. Types that do have
// requirements keep their existing behaviour.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'sanitation_inspection_drafts_api_test.dart' show savedInspection;

/// The generic list the app used to substitute when a type had no requirements.
const oldFabricatedChecklist = [
  'Proper waste disposal system',
  'Clean water supply available',
  'Functional toilet facilities',
  'Food handling area is clean',
  'Valid sanitary permit displayed',
];

SanitationBusinessType businessType(
  int id,
  String name,
  List<String> requirementNames,
) {
  return SanitationBusinessType(
    id: id,
    name: name,
    inspectionFrequency: 'monthly',
    requirements: requirementNames
        .map((item) => SanitationRequirement(requirementName: item))
        .toList(),
  );
}

// Ambulant Food Vendor is configured in production with no requirements.
final ambulant = businessType(24, 'Ambulant Food Vendor', const []);
final waterStation = businessType(8, 'Water Refilling Station', const [
  'Water Potability Certificate',
  'Health Certificate of Staff',
  'water potability certificate',
  '  ',
]);

final allTypes = [ambulant, waterStation];

SanitationEstablishment establishment(int id, String name, int typeId) {
  return SanitationEstablishment.fromJson({
    'id': id,
    'business_name': name,
    'business_type': typeId,
  });
}

final fishballCart = establishment(701, 'Fishball Cart', ambulant.id);
final aquaStation = establishment(702, 'Aqua Station', waterStation.id);

SanitationBootstrap bootstrapWith(SanitationEstablishment record) {
  return SanitationBootstrap(
    businessTypes: allTypes,
    establishments: [record],
    inspections: const [],
    complaints: const [],
    householdRecords: const [],
    barangays: const [],
    notifications: const [],
  );
}

/// Records what the inspection form would send, without touching the network.
class FakeSanitationApi extends TourismApi {
  FakeSanitationApi();
  @override
  Future<Map<String, dynamic>> fetchSanitationStaffIdentity({
    String? expectedSessionToken,
  }) async => {
    'user': {'display_name': 'Juan Dela Cruz', 'username': 'jdelacruz'},
  };

  int reads=0, writes=0;
  SanitationRequirementState? lastState;
  List<InspectionChecklistDraft>? sentChecklist;
  String? sentStatus;
  SanitationInspectionRecord? saved;
  final List<SanitationInspectionRecord> history=[];
  @override
  Future<SanitationRequirementState> fetchSanitationRequirementState(int id,{required String expectedSessionToken}) async {
    reads++;
    return lastState=SanitationRequirementState.fromJson({'establishment_id':id,'base_inspection_id':null,'base_inspection_date':null,
      'zero_requirements':id!=702,'requirements':id==702?[
        {'requirement_id':3,'name':'Water Potability Certificate','from_base':true,'is_complied':true},
        {'requirement_id':4,'name':'Health Certificate of Staff','from_base':false,'is_complied':false},
      ]:[]});
  }
  @override
  Future<List<SanitationInspectionRecord>> fetchSanitationInspections(int id,{required String expectedSessionToken}) async => history;
  @override
  Future<SanitationInspectionRecord> fetchSanitationInspection(int id,{required String expectedSessionToken}) async => history.firstWhere((r)=>r.id==id);
  Map<String,dynamic> result(int id,List<InspectionChecklistDraft> rows,{bool draft=true}) {
    final json=savedInspection(base:null,knownEmpty:true,draft:draft);
    json['establishment']=id;json['inspector_name']='Juan Dela Cruz';
    json['expected_requirement_catalogue']={'version':1,'business_type_id':id==702?8:24,'permit_size':'sp','requirements':lastState?.requirements.map((r)=>[r.id,r.name,true]).toList()??[]};
    json['checklist_items']=[for(var i=0;i<rows.length;i++){'id':rows[i].id??81+i,'requirement_name':rows[i].requirementName,'is_complied':rows[i].isComplied,'notes':rows[i].notes}];
    return json;
  }
  @override
  Future<SanitationInspectionRecord> createSanitationInspectionDraft({required int establishmentId,required int? baseInspectionId,
      required String inspectionDate,required String nextDueDate,required String findings,required String remarks,
      required List<InspectionChecklistDraft> checklistItems,required String expectedSessionToken}) async {
    writes++;sentChecklist=checklistItems;
    saved=SanitationInspectionRecord.fromJson(result(establishmentId,checklistItems)..['findings']=findings..['remarks']=remarks);
    history.add(saved!);return saved!;
  }
  @override
  Future<SanitationInspectionRecord> saveSanitationInspectionDraft(SanitationInspectionRecord original,{
      String? inspectionDate,String? nextDueDate,String? findings,String? remarks,List<InspectionChecklistDraft>? checklistItems,
      bool finalize=false,required String expectedSessionToken}) async {
    writes++;sentChecklist=checklistItems??original.checklistItems;sentStatus=finalize?'for_completion':null;
    saved=SanitationInspectionRecord.fromJson(result(original.establishmentId,sentChecklist!,draft:!finalize)
      ..['findings']=findings??original.findings..['remarks']=remarks??original.remarks);
    return saved!;
  }

}

Future<FakeSanitationApi> pumpInspectionForm(
  WidgetTester tester,
  SanitationEstablishment record,
) async {
  // Tall surface so the whole scrolling form, submit button included, builds.
  tester.view.physicalSize = const Size(1200, 4000);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);

  final api = FakeSanitationApi();
  await tester.pumpWidget(
    MaterialApp(
      home: SanitationInspectionPage(
        api: api,
        bootstrap: bootstrapWith(record),
        initialEstablishment: record,
      ),
    ),
  );
  await tester.pump();
  return api;
}

Future<void> submitForm(WidgetTester tester) async {
  await tester.pump();
  final button = find.text('Submit Inspection');
  await tester.tap(button);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 100));
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({
    staffAuthTokenKey: 'test-session',
  }));

  group('buildInspectionChecks', () {
    test('a type with no configured requirements yields no checklist', () {
      final checks = buildInspectionChecks(allTypes, ambulant.id);

      expect(checks, isEmpty);
      final names = checks.map((item) => item.requirementName).toList();
      for (final fabricated in oldFabricatedChecklist) {
        expect(names, isNot(contains(fabricated)));
      }
    });

    test('a configured type yields its own requirements, unchecked', () {
      final checks = buildInspectionChecks(allTypes, waterStation.id);

      expect(
        checks.map((item) => item.requirementName).toList(),
        const ['Water Potability Certificate', 'Health Certificate of Staff'],
      );
      expect(checks.any((item) => item.isComplied), isFalse);
    });

    test('an unknown business type yields no checklist', () {
      expect(buildInspectionChecks(allTypes, 999), isEmpty);
      expect(buildInspectionChecks(const [], waterStation.id), isEmpty);
    });
  });

  group('Inspection form', () {
    testWidgets('shows an empty state for a type with no requirements', (
      tester,
    ) async {
      await pumpInspectionForm(tester, fishballCart);

      expect(find.textContaining('No requirements are configured for this classification/permit size.'), findsOneWidget);
      expect(find.byType(CheckboxListTile), findsNothing);
      for (final fabricated in oldFabricatedChecklist) {
        expect(find.text(fabricated), findsNothing);
      }
    });

    testWidgets('automatic status has no manual selection', (tester) async {
      await pumpInspectionForm(tester,fishballCart);
      expect(find.text('Select status'),findsNothing);
      expect(find.text('Inspection status'),findsNothing);
    });
    testWidgets('zero requirements block finalization but allow draft preservation', (tester) async {
      final api=await pumpInspectionForm(tester,fishballCart);
      await submitForm(tester);
      expect(api.writes,0);
      expect(find.textContaining('cannot be finalized'),findsWidgets);
      await tester.tap(find.text('Save Draft'));await tester.pumpAndSettle();
      expect(api.saved!.isDraft,isTrue);expect(api.sentChecklist,isEmpty);
    });
    testWidgets('prefill retains observed compliance and current row order', (tester) async {
      final api=await pumpInspectionForm(tester,aquaStation);
      final rows=tester.widgetList<CheckboxListTile>(find.byType(CheckboxListTile)).toList();
      expect(rows.map((row)=>row.value),[true,false]);expect(api.writes,0);
      await tester.tap(find.text('Save Draft'));await tester.pumpAndSettle();
      expect(api.sentChecklist!.map((row)=>row.requirementName),['Water Potability Certificate','Health Certificate of Staff']);
      expect(api.sentChecklist!.map((row)=>row.isComplied),[true,false]);
    });
  });
}
