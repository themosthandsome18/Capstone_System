import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mauban_mobile_app/main_sanitation.dart' as sanitation;

void main() {
  // Deliberately use a plain test, not testWidgets/ensureInitialized: an
  // existing test binding would hide the real cold-entrypoint failure.
  test(
    'cold Sanitation entrypoint initializes before platform branding',
    () async {
      expect(() => ServicesBinding.instance, throwsA(isA<Error>()));
      final errors = <Object>[];
      await runZonedGuarded<Future<void>>(() async {
        await HttpOverrides.runZoned(
          () async {
            sanitation.main();
            // Exercise the real entrypoint, then replace its root. Startup may
            // schedule bootstrap work, so forbid HTTP rather than relying on timing.
            runApp(const SizedBox.shrink());
            await Future<void>.delayed(const Duration(milliseconds: 50));
          },
          createHttpClient: (_) =>
              throw StateError('Startup test forbids HTTP'),
        );
      }, (error, stack) => errors.add(error));
      expect(WidgetsBinding.instance, isA<WidgetsBinding>());
      expect(
        errors,
        isEmpty,
        reason: 'Cold startup must not emit initialization exceptions',
      );
    },
  );
}
