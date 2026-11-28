import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_landing_test.dart' show emptyBootstrap;

class RejectedLoginApi extends TourismApi {
  int attempts = 0;
  String? submittedPassword;

  @override
  Future<Map<String, dynamic>> login({
    required String username,
    required String password,
  }) async {
    attempts++;
    submittedPassword = password;
    throw Exception('Synthetic authentication rejection');
  }
}

Finder get passwordField => find.byWidgetPredicate(
  (widget) => widget is TextField && widget.decoration?.labelText == 'Password',
);

Future<void> openLogin(
  WidgetTester tester,
  RejectedLoginApi api, {
  double width = 360,
}) async {
  tester.view.physicalSize = Size(width, 800);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    MaterialApp(
      home: SanitationAccessGateway(
        api: api,
        bootstrap: emptyBootstrap(),
        onRefresh: () async => emptyBootstrap(),
      ),
    ),
  );
  await tester.pumpAndSettle();
  await tester.tap(find.text('Staff Sign In'));
  await tester.pumpAndSettle();
}

void visibilityTest(
  String name,
  Future<void> Function(WidgetTester, RejectedLoginApi) body,
) {
  testWidgets(name, (tester) async {
    SharedPreferences.setMockInitialValues({});
    final api = RejectedLoginApi();
    var requests = 0;
    await http.runWithClient(
      () async {
        await body(tester, api);
      },
      () => MockClient((_) async {
        requests++;
        throw StateError('Unexpected network request blocked');
      }),
    );
    expect(requests, 0);
  });
}

void main() {
  visibilityTest('keyboard can focus and activate the visibility action', (
    tester,
    api,
  ) async {
    await openLogin(tester, api);
    await tester.showKeyboard(passwordField);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(passwordField).obscureText, isFalse);
    expect(find.byTooltip('Hide password'), findsOneWidget);
    expect(api.attempts, 0);
  });

  visibilityTest(
    'password starts hidden with accessible show control inside field',
    (tester, api) async {
      await openLogin(tester, api);
      expect(tester.widget<TextField>(passwordField).obscureText, isTrue);
      expect(
        find.descendant(
          of: passwordField,
          matching: find.byTooltip('Show password'),
        ),
        findsOneWidget,
      );
      expect(find.byIcon(Icons.visibility_outlined), findsOneWidget);
      final semantics = tester.ensureSemantics();
      expect(
        tester
            .getSemantics(find.byTooltip('Show password'))
            .getSemanticsData()
            .flagsCollection
            .isButton,
        isTrue,
      );
      semantics.dispose();
      expect(api.attempts, 0);
    },
  );

  visibilityTest(
    'show and hide preserve exact editing value, focus and keyboard',
    (tester, api) async {
      await openLogin(tester, api);
      await tester.showKeyboard(passwordField);
      final controller = tester.widget<TextField>(passwordField).controller!;
      const value = TextEditingValue(
        text: '  Synthetic Only  ',
        selection: TextSelection(baseOffset: 3, extentOffset: 8),
      );
      controller.value = value;
      await tester.pump();
      final editable = tester.widget<EditableText>(
        find.descendant(of: passwordField, matching: find.byType(EditableText)),
      );
      for (final label in ['Show password', 'Hide password']) {
        await tester.tap(find.byTooltip(label));
        await tester.pumpAndSettle();
        expect(controller.value, value);
        expect(
          tester.widget<TextField>(passwordField).controller,
          same(controller),
        );
        expect(editable.focusNode.hasFocus, isTrue);
        expect(tester.testTextInput.isVisible, isTrue);
      }
      expect(tester.widget<TextField>(passwordField).obscureText, isTrue);
      expect(api.attempts, 0);
    },
  );

  visibilityTest(
    'toggle changes masking and its accessible action without submission',
    (tester, api) async {
      await openLogin(tester, api);
      await tester.tap(find.byTooltip('Show password'));
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(passwordField).obscureText, isFalse);
      expect(find.byTooltip('Hide password'), findsOneWidget);
      expect(find.byIcon(Icons.visibility_off_outlined), findsOneWidget);
      expect(api.attempts, 0);
    },
  );

  visibilityTest('empty validation is unchanged after toggling', (
    tester,
    api,
  ) async {
    await openLogin(tester, api);
    await tester.tap(find.byTooltip('Show password'));
    await tester.ensureVisible(find.text('Sign in as Inspector / Admin'));
    await tester.tap(find.text('Sign in as Inspector / Admin'));
    await tester.pumpAndSettle();
    expect(find.text('Enter username and password.'), findsOneWidget);
    expect(api.attempts, 0);
  });

  visibilityTest(
    'explicit rejected login receives unchanged password and retains form',
    (tester, api) async {
      await openLogin(tester, api);
      await tester.enterText(
        find.byWidgetPredicate(
          (w) =>
              w is TextField && w.decoration?.labelText == 'Username or Email',
        ),
        'synthetic-user',
      );
      const value = '  Synthetic Only  ';
      await tester.enterText(passwordField, value);
      await tester.tap(find.byTooltip('Show password'));
      await tester.ensureVisible(find.text('Sign in as Inspector / Admin'));
      await tester.tap(find.text('Sign in as Inspector / Admin'));
      await tester.pumpAndSettle();
      expect(api.attempts, 1);
      expect(api.submittedPassword, value);
      expect(tester.widget<TextField>(passwordField).controller!.text, value);
      await tester.tap(find.byTooltip('Hide password'));
      await tester.pumpAndSettle();
      expect(api.attempts, 1);
    },
  );

  for (final systemBack in [false, true]) {
    visibilityTest(
      'reopened login resets masking after ${systemBack ? 'system' : 'form'} back',
      (tester, api) async {
        await openLogin(tester, api);
        await tester.tap(find.byTooltip('Show password'));
        await tester.pumpAndSettle();
        if (systemBack) {
          await tester.binding.handlePopRoute();
        } else {
          await tester.ensureVisible(find.text('Back to Options'));
          await tester.tap(find.text('Back to Options'));
        }
        await tester.pumpAndSettle();
        await tester.tap(find.text('Staff Sign In'));
        await tester.pumpAndSettle();
        expect(tester.widget<TextField>(passwordField).obscureText, isTrue);
        expect(find.byTooltip('Show password'), findsOneWidget);
        expect(api.attempts, 0);
      },
    );
  }

  for (final width in [320.0, 430.0]) {
    visibilityTest(
      'visibility control fits ${width.toInt()}px with keyboard inset',
      (tester, api) async {
        await openLogin(tester, api, width: width);
        tester.view.viewInsets = const FakeViewPadding(bottom: 300);
        addTearDown(tester.view.resetViewInsets);
        await tester.showKeyboard(passwordField);
        await tester.ensureVisible(find.byTooltip('Show password'));
        await tester.pumpAndSettle();
        final rect = tester.getRect(find.byTooltip('Show password'));
        expect(rect.left, greaterThanOrEqualTo(0));
        expect(rect.right, lessThanOrEqualTo(width));
        expect(rect.width, greaterThanOrEqualTo(48));
        expect(rect.height, greaterThanOrEqualTo(48));
        await tester.tap(find.byTooltip('Show password'));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        expect(api.attempts, 0);
      },
    );
  }
}
