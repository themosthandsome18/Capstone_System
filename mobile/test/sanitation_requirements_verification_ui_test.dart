import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mauban_mobile_app/main.dart';
import 'sanitation_inspection_checklist_test.dart'
    show
        FakeSanitationApi,
        aquaStation,
        fishballCart,
        bootstrapWith,
        submitForm;

SanitationRequirementState configured(int id,{bool empty=false}) => SanitationRequirementState.fromJson({
  'establishment_id':id,'base_inspection_id':null,'base_inspection_date':null,'zero_requirements':empty,'requirements':empty?[]:[
    {'requirement_id':31,'name':'Same requirement','is_complied':false,'from_base':false},
    {'requirement_id':32,'name':'Same requirement','is_complied':false,'from_base':false},
  ]});

class VerificationApi extends FakeSanitationApi {
  Future<SanitationRequirementState> Function(int)? handler;
  final loaded=<int>[];
  @override
  Future<SanitationRequirementState> fetchSanitationRequirementState(int id,{required String expectedSessionToken}) async {
    loaded.add(id);final result=await (handler?.call(id)??Future.value(configured(id)));lastState=result;return result;
  }
}

Future<void> open(
  WidgetTester tester,
  VerificationApi api, {
  bool multiple = false,
}) async {
  tester.view.physicalSize = const Size(1200, 5000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  final base = bootstrapWith(aquaStation);
  final bootstrap = SanitationBootstrap(
    businessTypes: base.businessTypes,
    establishments: multiple ? [aquaStation, fishballCart] : [aquaStation],
    inspections: [],
    complaints: [],
    householdRecords: [],
    barangays: [],
    notifications: [],
  );
  await tester.pumpWidget(
    MaterialApp(
      home: SanitationInspectionPage(api: api, bootstrap: bootstrap),
    ),
  );
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 100));
}

void main() {
  setUp(
    () => SharedPreferences.setMockInitialValues({
      staffAuthTokenKey: 'test-session',
    }),
  );
  testWidgets(
    'loading is explicit and submit disabled; no bootstrap checklist fallback',
    (tester) async {
      final pending = Completer<SanitationRequirementState>();
      final api = VerificationApi()..handler = (_) => pending.future;
      await open(tester, api);
      expect(find.text('Loading requirements...'), findsOneWidget);
      expect(find.byType(CheckboxListTile), findsNothing);
      expect(
        tester
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Submit Inspection'),
            )
            .onPressed,
        isNull,
      );
      expect(api.loaded, [aquaStation.id]);
      pending.complete(configured(aquaStation.id));
      await tester.pump();
    },
  );
  testWidgets(
    'ready shows distinct IDs without inventing classification or grades',
    (tester) async {
      await open(tester, VerificationApi());
      expect(find.text('Requirements Verification'), findsOneWidget);
      expect(find.text('Sanitation Checklist & Score'), findsNothing);
      expect(find.textContaining('Grade'), findsNothing);
      expect(find.textContaining('%'), findsNothing);
      expect(find.text('Same requirement'), findsNWidgets(2));
      expect(find.text('Other coverage'), findsNothing);
      expect(find.text('Required'), findsNothing);
      expect(find.text('Optional'), findsNothing);
      expect(find.byKey(const ValueKey('requirement-31')), findsOneWidget);
      expect(find.byKey(const ValueKey('requirement-32')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('requirement-31')));
      await tester.pump();
      expect(
        tester
            .widget<CheckboxListTile>(
              find.byKey(const ValueKey('requirement-31')),
            )
            .value,
        isTrue,
      );
      expect(
        tester
            .widget<CheckboxListTile>(
              find.byKey(const ValueKey('requirement-32')),
            )
            .value,
        isFalse,
      );
    },
  );
  testWidgets(
    'two same-name observations submit separately under the existing payload',
    (tester) async {
      final api = VerificationApi();
      await open(tester, api);
      await tester.tap(find.byKey(const ValueKey('requirement-31')));
      await tester.pump();
      await submitForm(tester);
      expect(api.sentChecklist!.map((x) => x.requirementName).toList(), [
        'Same requirement',
        'Same requirement',
      ]);
      expect(api.sentChecklist!.map((x) => x.isComplied).toList(), [
        true,
        false,
      ]);
      expect(api.sentStatus, 'for_completion');
    },
  );
  testWidgets(
    'unconfigured blocks finalization and preserves an empty draft',
    (tester) async {
      final api = VerificationApi()
        ..handler = (id) => Future.value(configured(id, empty: true));
      await open(tester, api);
      expect(
        find.textContaining(
          'No requirements are configured for this classification/permit size',
        ),
        findsOneWidget,
      );
      expect(
        find.textContaining('cannot be finalized'),
        findsOneWidget,
      );
      await submitForm(tester);
      expect(api.sentChecklist,isNull);
      await tester.tap(find.text('Save Draft'));await tester.pumpAndSettle();
      expect(api.saved!.isDraft,isTrue);expect(api.sentChecklist,isEmpty);
    },
  );
  for (final failure in InspectionRequirementsFailure.values) {
    testWidgets('$failure remains an error with Retry, never unconfigured', (
      tester,
    ) async {
      final api = VerificationApi()
        ..handler = (_) =>
            Future<SanitationRequirementState>.error(ApiException(statusCode:failure==InspectionRequirementsFailure.forbidden?403:503,message:'Synthetic requirements failure'));
      await open(tester, api);
      expect(find.text('Retry requirements'), findsOneWidget);
      expect(
        find.textContaining('No requirements are configured'),
        findsNothing,
      );
      expect(find.byType(CheckboxListTile), findsNothing);
      expect(
        tester
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Submit Inspection'),
            )
            .onPressed,
        isNull,
      );
    });
  }
  testWidgets(
    'same-record Retry preserves findings and remarks without manual status',
    (tester) async {
      final api = VerificationApi()
        ..handler = (_) => Future<SanitationRequirementState>.error(const ApiException(statusCode:503,message:'Synthetic requirements failure'));
      await open(tester, api);
      await tester.enterText(
        find.widgetWithText(TextField, 'Findings'),
        'Exact findings',
      );
      await tester.enterText(
        find.widgetWithText(TextField, 'Remarks / observations'),
        'Exact remarks',
      );
      api.handler = (id) => Future.value(configured(id));
      await tester.tap(find.text('Retry requirements'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.text('Exact findings'), findsOneWidget);
      expect(find.text('Exact remarks'), findsOneWidget);
      expect(find.text('Select status'), findsNothing);
      expect(find.byType(CheckboxListTile), findsNWidgets(2));
    },
  );
  testWidgets(
    'session invalidation clears selections and rejects delayed result',
    (tester) async {
      final pending = Completer<SanitationRequirementState>();
      final api = VerificationApi()..handler = (_) => pending.future;
      await open(tester, api);
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(staffAuthTokenKey, 'other-session');
      pending.complete(configured(aquaStation.id));
      await tester.pump(const Duration(seconds: 1));
      expect(find.byType(CheckboxListTile), findsNothing);
      expect(find.textContaining('Staff session changed'), findsOneWidget);
      expect(api.sentChecklist, isNull);
    },
  );
  testWidgets('changing establishment ignores previous late requirements', (
    tester,
  ) async {
    final pending = Completer<SanitationRequirementState>();
    final api = VerificationApi()
      ..handler = (id) => id == aquaStation.id
          ? pending.future
          : Future.value(configured(id, empty: true));
    await open(tester, api, multiple: true);
    await tester.tap(
      find.byType(DropdownButtonFormField<SanitationEstablishment>),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text(fishballCart.businessName).last);
    await tester.pumpAndSettle();
    pending.complete(configured(aquaStation.id));
    await tester.pump();
    expect(find.byType(CheckboxListTile), findsNothing);
    expect(api.loaded, [aquaStation.id, fishballCart.id]);
    expect(
      find.textContaining('No requirements are configured'),
      findsOneWidget,
    );
  });

  for (final logout in [true, false]) {
    testWidgets(
      'ready selections clear on ${logout ? 'logout' : 'account switch'}',
      (tester) async {
        final api = VerificationApi();
        await open(tester, api);
        await tester.tap(find.byKey(const ValueKey('requirement-31')));
        await tester.pump();
        final prefs = await SharedPreferences.getInstance();
        if (logout) {
          await prefs.remove(staffAuthTokenKey);
        } else {
          await prefs.setString(staffAuthTokenKey, 'new-session');
        }
        await tester.pump(const Duration(seconds: 1));
        expect(find.byType(CheckboxListTile), findsNothing);
        expect(
          tester
              .widget<FilledButton>(
                find.widgetWithText(FilledButton, 'Submit Inspection'),
              )
              .onPressed,
          isNull,
        );
        expect(api.sentChecklist, isNull);
      },
    );
  }
}
