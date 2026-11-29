import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'sanitation_inspection_checklist_test.dart' show pumpInspectionForm, fishballCart, aquaStation, FakeSanitationApi, bootstrapWith;
import 'sanitation_inspection_drafts_api_test.dart' show savedInspection;

class ConflictApi extends FakeSanitationApi {
  ConflictApi(this.code);
  final String code;
  int attempts=0;
  @override
  Future<SanitationInspectionRecord> saveSanitationInspectionDraft(SanitationInspectionRecord original,{
    String? inspectionDate,String? nextDueDate,String? findings,String? remarks,List<InspectionChecklistDraft>? checklistItems,
    bool finalize=false,required String expectedSessionToken})async{
    attempts++;throw ApiException(statusCode:409,code:code,message:'Synthetic conflict');
  }
}
Future<void> mount(WidgetTester tester,FakeSanitationApi api,{double width=1200})async{
  tester.view.physicalSize=Size(width,5000);tester.view.devicePixelRatio=1;
  addTearDown(tester.view.resetPhysicalSize);addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(MaterialApp(home:SanitationInspectionPage(api:api,bootstrap:bootstrapWith(aquaStation))));
  await tester.pumpAndSettle();
}

Future<void> openItemNote(WidgetTester tester, {int index=0}) async {
  final editor=find.byWidgetPredicate((widget) {
    final key=widget.key;
    return key is ValueKey<String> && key.value.startsWith('inspection-note-') &&
        (key.value.contains('-catalogue-') || key.value.contains('-saved-'));
  }).at(index);
  final button=find.descendant(of:editor,matching:find.byType(TextButton));
  await tester.ensureVisible(button);await tester.tap(button);await tester.pumpAndSettle();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({staffAuthTokenKey: 'test-session'}));
  testWidgets('server authority removes manual result selection', (tester) async {
    await pumpInspectionForm(tester, aquaStation);
    expect(find.text('Inspection status'), findsNothing);
    expect(find.text('Select status'), findsNothing);
  });
  testWidgets('draft preservation is an explicit action', (tester) async {
    await pumpInspectionForm(tester, aquaStation);
    expect(find.text('Save Draft'), findsOneWidget);
  });
  testWidgets('zero catalogue blocks finalization rather than promising submission', (tester) async {
    await pumpInspectionForm(tester, fishballCart);
    expect(find.textContaining('may be submitted without requirements'), findsNothing);
    expect(find.textContaining('cannot be finalized'), findsOneWidget);
  });
  testWidgets('each checklist row accepts notes', (tester) async {
    await pumpInspectionForm(tester, aquaStation);
    expect(find.byType(TextFormField),findsNothing);
    await openItemNote(tester);await openItemNote(tester,index:1);
    expect(find.widgetWithText(TextFormField, 'Note'), findsNWidgets(2));
  });
  testWidgets('opening remains read only', (tester) async {
    final api = await pumpInspectionForm(tester, aquaStation);
    expect(api.sentChecklist, isNull);
  });
  testWidgets('save and resume retain exact notes and stable row IDs',(tester)async{
    final api=FakeSanitationApi();await mount(tester,api);
    await openItemNote(tester);
    await tester.enterText(find.byType(TextFormField).first,'  Exact note\nsecond line  ');
    await tester.tap(find.text('Save Draft'));await tester.pumpAndSettle();
    expect(api.saved!.checklistItems.first.notes,'  Exact note\nsecond line  ');
    final ids=api.saved!.checklistItems.map((r)=>r.id).toList();
    await tester.tap(find.text('Saved inspections'));await tester.pumpAndSettle();
    await tester.tap(find.text('Resume Draft #30'));await tester.pumpAndSettle();
    await openItemNote(tester);
    expect(tester.widget<TextFormField>(find.byType(TextFormField).first).controller!.text,'  Exact note\nsecond line  ');
    expect(api.saved!.checklistItems.map((r)=>r.id),ids);
  });
  for(final code in ['inspection_state_changed','requirements_changed']){
    testWidgets('$code preserves input, blocks retries and warns before leaving',(tester)async{
      final api=ConflictApi(code);await mount(tester,api);
      await openItemNote(tester);
      await tester.enterText(find.byType(TextFormField).first,' Keep this exact note ');
      await tester.tap(find.text('Submit Inspection'));await tester.pumpAndSettle();
      final feedback=tester.widget<SelectableText>(find.byKey(const ValueKey('inspection-feedback'))).data!;
      expect(feedback,contains('Copy unsaved notes before leaving'));
      await openItemNote(tester);
      expect(tester.widget<TextFormField>(find.byType(TextFormField).first).controller!.text,' Keep this exact note ');
      expect(api.attempts,1);
      expect(tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton,'Save Draft')).onPressed,isNull);
      await tester.pump(const Duration(minutes:2));expect(api.attempts,1);
      await tester.tap(find.byTooltip('Back'));await tester.pumpAndSettle();
      expect(find.textContaining('Entered checklist answers and notes will be discarded'),findsOneWidget);
      await tester.tap(find.text('Keep editing'));await tester.pumpAndSettle();
      expect(find.byType(SanitationInspectionPage),findsOneWidget);expect(api.attempts,1);
    });
  }
  testWidgets('legacy unknown provenance stays readable but cannot finalize',(tester)async{
    final api=FakeSanitationApi();
    api.history.add(SanitationInspectionRecord.fromJson(savedInspection(base:null,catalogue:false)..['establishment']=702));
    await mount(tester,api);await tester.tap(find.text('Saved inspections'));await tester.pumpAndSettle();
    await tester.tap(find.text('Resume Draft #30'));await tester.pumpAndSettle();
    expect(find.textContaining('Legacy draft provenance'),findsOneWidget);
    await tester.tap(find.text('Submit Inspection'));await tester.pumpAndSettle();
    expect(api.writes,0);expect(find.textContaining('cannot be reconstructed'),findsOneWidget);
  });
  testWidgets('finalized history is read only and does not save',(tester)async{
    final api=FakeSanitationApi();api.history.add(SanitationInspectionRecord.fromJson(savedInspection(draft:false)..['establishment']=702));
    await mount(tester,api);await tester.tap(find.text('Saved inspections'));await tester.pumpAndSettle();
    await tester.tap(find.text('View #30'));await tester.pumpAndSettle();
    expect(find.text('Save Draft'),findsNothing);expect(find.text('Submit Inspection'),findsNothing);
    expect(tester.widget<CheckboxListTile>(find.byType(CheckboxListTile).first).onChanged,isNull);
    // Notes are shown as text on a finalized inspection (no editable field at all).
    expect(find.byKey(const ValueKey('inspection-note-text-saved-81')),findsOneWidget);
    expect(find.byType(TextFormField),findsNothing);expect(api.writes,0);
  });
  testWidgets('history shows recorded inspector and no invented due date',(tester)async{
    final api=FakeSanitationApi();api.history.add(SanitationInspectionRecord.fromJson(savedInspection(draft:false)
      ..['establishment']=702..['next_due_date']=null..['inspector_name']='Recorded Inspector'));
    await mount(tester,api);await tester.tap(find.text('Saved inspections'));await tester.pumpAndSettle();
    await tester.tap(find.text('View #30'));await tester.pumpAndSettle();
    expect(find.text('Recorded inspector: Recorded Inspector'),findsOneWidget);
    expect(find.text('Not recorded'),findsOneWidget);expect(api.writes,0);
  });
  testWidgets('360px form keeps checklist and notes usable',(tester)async{
    await mount(tester,FakeSanitationApi(),width:360);
    await openItemNote(tester);
    await tester.enterText(find.byType(TextFormField).first,'Mobile notes');await tester.pump();
    expect(tester.takeException(),isNull);
    expect(find.text('Mobile notes'),findsOneWidget);
  });

}
