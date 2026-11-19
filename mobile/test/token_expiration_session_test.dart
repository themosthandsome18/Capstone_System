import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mauban_mobile_app/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sanitation_staff_bootstrap_test.dart' show publicBootstrap;
import 'sanitation_staff_identity_test.dart' show IdentityTestApi;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({
    staffAuthTokenKey: 'synthetic-session-A',
    staffAuthRoleKey: 'sanitation',
    staffAuthUsernameKey: 'synthetic.staff',
  }));

  test('local rejection cleanup cannot clear login started during preferences await', () async {
    final prefs = await SharedPreferences.getInstance();
    final cleanup = expireRejectedStaffSession(const ApiException(
      statusCode: 401, message: 'Your session expired, please sign in again.'));
    await setStaffSessionToken(prefs, 'synthetic-session-B');
    expect(await cleanup, isFalse);
    expect(prefs.getString(staffAuthTokenKey), 'synthetic-session-B');
  });

  test('protected 401 removes the rejected session and prevents another HTTP use', () async {
    var calls = 0;
    final client = MockClient((request) async {
      calls++;
      return http.Response('{"detail":"Token has expired."}', 401);
    });
    addTearDown(client.close);
    await http.runWithClient(() async {
      final api = TourismApi();
      await expectLater(api.fetchSanitationStaffIdentity(), throwsA(isA<ApiException>()
        .having((error) => error.statusCode, 'status', 401)));
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(staffAuthTokenKey), isNull);
      expect(prefs.getString(staffAuthRoleKey), isNull);
      expect(prefs.getString(staffAuthUsernameKey), isNull);
      await expectLater(api.fetchSanitationStaffIdentity(), throwsA(isA<ApiException>()
        .having((error) => error.statusCode, 'status', 401)));
      expect(calls, 1);
    }, () => client);
  });

  test('scanner 401 stops subsequent history requests using rejected credentials', () async {
    var calls = 0;
    final client = MockClient((request) async {
      calls++;
      return http.Response('{"detail":"Invalid token."}', 401);
    });
    addTearDown(client.close);
    await http.runWithClient(() async {
      final api = TourismApi();
      await expectLater(api.lookupTouristRecord('synthetic-survey'), throwsA(isA<ApiException>()));
      await expectLater(api.fetchTouristRecordHistory(), throwsA(isA<ApiException>()));
      expect(calls, 1);
      expect((await SharedPreferences.getInstance()).getString(staffAuthTokenKey), isNull);
    }, () => client);
  });

  test('late rejected A response preserves replacement B and reports session change', () async {
    final prefs = await SharedPreferences.getInstance();
    final client = MockClient((request) async {
      await setStaffSessionToken(prefs, 'synthetic-session-B');
      await prefs.setString(staffAuthRoleKey, 'tourism');
      await prefs.setString(staffAuthUsernameKey, 'synthetic.replacement');
      return http.Response('{"detail":"Token has expired."}', 401);
    });
    addTearDown(client.close);
    await http.runWithClient(() async {
      await expectLater(TourismApi().fetchSanitationStaffIdentity(), throwsA(isA<ApiException>()
        .having((error) => error.statusCode, 'status', 409)));
      expect(prefs.getString(staffAuthTokenKey), 'synthetic-session-B');
      expect(prefs.getString(staffAuthRoleKey), 'tourism');
      expect(prefs.getString(staffAuthUsernameKey), 'synthetic.replacement');
    }, () => client);
  });

  test('logout and relogin with a reused shared token is not erased by old 401', () async {
    final prefs = await SharedPreferences.getInstance();
    final client = MockClient((request) async {
      await setStaffSessionToken(prefs, null);
      await setStaffSessionToken(prefs, 'synthetic-session-A');
      return http.Response('{"detail":"Invalid token."}', 401);
    });
    addTearDown(client.close);
    await http.runWithClient(() async {
      await expectLater(TourismApi().fetchSanitationStaffIdentity(), throwsA(isA<ApiException>()
        .having((error) => error.statusCode, 'status', 409)));
      expect(prefs.getString(staffAuthTokenKey), 'synthetic-session-A');
    }, () => client);
  });

  test('public login rejection does not remove an existing staff session', () async {
    final client = MockClient((request) async => http.Response('{"detail":"Invalid credentials."}', 401));
    addTearDown(client.close);
    await http.runWithClient(() async {
      await expectLater(TourismApi().login(username: 'synthetic', password: 'synthetic-invalid-input'),
        throwsA(isA<ApiException>().having((error) => error.statusCode, 'status', 401)));
      expect((await SharedPreferences.getInstance()).getString(staffAuthTokenKey), 'synthetic-session-A');
    }, () => client);
  });

  test('valid protected response preserves credentials without retry', () async {
    var calls = 0;
    final client = MockClient((request) async {
      calls++;
      expect(request.headers['Authorization'], 'Token synthetic-session-A');
      return http.Response('{"user":{"username":"synthetic.staff"}}', 200);
    });
    addTearDown(client.close);
    await http.runWithClient(() async {
      final result = await TourismApi().fetchSanitationStaffIdentity();
      expect((result['user'] as Map)['username'], 'synthetic.staff');
      expect((await SharedPreferences.getInstance()).getString(staffAuthTokenKey), 'synthetic-session-A');
      expect(calls, 1);
    }, () => client);
  });

  test('authorization denial preserves a valid token', () async {
    final client = MockClient((request) async => http.Response('{"detail":"Permission denied."}', 403));
    addTearDown(client.close);
    await http.runWithClient(() async {
      await expectLater(TourismApi().fetchSanitationStaffIdentity(), throwsA(isA<ApiException>()
        .having((error) => error.statusCode, 'status', 403)));
      expect((await SharedPreferences.getInstance()).getString(staffAuthTokenKey), 'synthetic-session-A');
    }, () => client);
  });

  test('expired session can authenticate again and use replacement token', () async {
    var calls = 0;
    final client = MockClient((request) async {
      calls++;
      if (request.url.path.endsWith('/auth/login/')) {
        expect(request.headers.containsKey('Authorization'), isFalse);
        return http.Response(jsonEncode({'token':'synthetic-session-B','user':{'username':'synthetic.staff'}}), 200);
      }
      if (request.headers['Authorization'] == 'Token synthetic-session-A') {
        return http.Response('{"detail":"Token has expired."}', 401);
      }
      expect(request.headers['Authorization'], 'Token synthetic-session-B');
      return http.Response('{"user":{"username":"synthetic.staff"}}', 200);
    });
    addTearDown(client.close);
    await http.runWithClient(() async {
      final api = TourismApi();
      await expectLater(api.fetchSanitationStaffIdentity(), throwsA(isA<ApiException>()));
      final login = await api.login(username:'synthetic.staff',password:'synthetic-input');
      await setStaffSessionToken(await SharedPreferences.getInstance(), login['token'] as String);
      await api.fetchSanitationStaffIdentity();
      expect(calls, 3);
    }, () => client);
  });

  test('non-JSON protected 401 is still a session rejection, not server outage', () async {
    final client = MockClient((request) async => http.Response('<html>Unauthorized</html>', 401));
    addTearDown(client.close);
    await http.runWithClient(() async {
      await expectLater(TourismApi().fetchSanitationStaffIdentity(), throwsA(isA<ApiException>()
        .having((error) => error.statusCode, 'status', 401)
        .having((error) => error.message, 'message', contains('session expired'))));
      expect((await SharedPreferences.getInstance()).getString(staffAuthTokenKey), isNull);
    }, () => client);
  });

  testWidgets('late identity rejection does not sign out a replacement session', (tester) async {
    var expired = 0;
    final prefs = await SharedPreferences.getInstance();
    final client = MockClient((request) async {
      await setStaffSessionToken(prefs, 'synthetic-session-B');
      await prefs.setString(staffAuthRoleKey, 'sanitation');
      await prefs.setString(staffAuthUsernameKey, 'synthetic.replacement');
      return http.Response('{"detail":"Invalid token."}', 401);
    });
    addTearDown(client.close);
    await http.runWithClient(() async {
      await tester.pumpWidget(MaterialApp(home: SanitationMobileShell(
        api: IdentityTestApi(),
        bootstrap: publicBootstrap(),
        onRefresh: () async => publicBootstrap(),
        onSessionExpired: () => expired++,
      )));
      await tester.pumpAndSettle();
      expect(expired, 0);
      expect(find.text('Could not load staff identity.'), findsNothing);
      expect(prefs.getString(staffAuthTokenKey), 'synthetic-session-B');
      expect(prefs.getString(staffAuthUsernameKey), 'synthetic.replacement');
    }, () => client);
  });
}
