part of '../main.dart';

class _InspectionRequirementsSessionChanged implements Exception {
  const _InspectionRequirementsSessionChanged();
}

/// What the user is told when the bootstrap fails. They see two answers only:
/// the connection (timeout, network) or the server (a bad status, or an
/// answer the app cannot read).
enum BootstrapFailureKind { timeout, network, server }

BootstrapFailureKind classifyBootstrapFailure(Object error) {
  if (error is TimeoutException) return BootstrapFailureKind.timeout;
  if (error is ApiException || error is FormatException) {
    return BootstrapFailureKind.server;
  }
  return BootstrapFailureKind.network;
}

const _unreadableResponse = 'The server sent a response the app could not read.';

/// UI cleanup may run later than the rejected request. Never clear a newer login.
Future<bool> expireRejectedStaffSession(ApiException error) async {
  final entryRevision = staffSessionRevision.value;
  final prefs = await SharedPreferences.getInstance();
  if (entryRevision != staffSessionRevision.value || !error.targetsCurrentStaffSession) return false;
  if (error.rejectedStaffRevision != null) {
    return prefs.getString(staffAuthTokenKey) == null;
  }
  // Compatibility with callers that produce a local, pre-dispatch 401.
  final writes = [
    prefs.remove(staffAuthRoleKey),
    prefs.remove(staffAuthUsernameKey),
    setStaffSessionToken(prefs, null),
  ];
  final revision = staffSessionRevision.value;
  await Future.wait(writes);
  return revision == staffSessionRevision.value &&
      prefs.getString(staffAuthTokenKey) == null;
}

/// The bootstrap as the server sent it: the JSON text, and a time in epoch
/// milliseconds. Public data only (destinations, reference lists, barangays,
/// public notices, theme colours); there is no visitor record in it.
const tourismBootstrapCacheKey = 'tourism_bootstrap_v1';
const tourismBootstrapSavedAtKey = 'tourism_bootstrap_saved_at';

/// A saved copy older than this is not used at all. The app still asks the
/// server on every launch; this only bounds how stale a copy can be when the
/// server cannot be reached (notices are time-sensitive).
const tourismBootstrapCacheMaxAge = Duration(days: 7);

/// When the app comes back to the foreground it asks the server again, quietly, but not if the last good answer is younger than this (so that switching
/// between apps does not become a request each time).
const tourismBootstrapQuietRefreshAfter = Duration(minutes: 5);

/// Reads bootstrap JSON text into the model. Anything that is not a JSON
/// object the model can read is an [ApiException], whoever it came from.
MobileBootstrap parseBootstrapRaw(String raw) {
  try {
    final decoded = jsonDecode(raw);
    if (decoded is! Map<String, dynamic>) throw const FormatException();
    return MobileBootstrap.fromJson(decoded);
  } catch (_) {
    throw const ApiException(statusCode: 200, message: _unreadableResponse);
  }
}

class CachedBootstrap {
  const CachedBootstrap(this.bootstrap, this.savedAt, this.age);

  final MobileBootstrap bootstrap;
  final DateTime savedAt;
  final Duration age;
}

class TourismBootstrapCache {
  const TourismBootstrapCache();

  /// The saved copy, or null when there is none, it is older than
  /// [tourismBootstrapCacheMaxAge], or it cannot be read (a bad copy is
  /// thrown away). Never throws.
  Future<CachedBootstrap?> read({DateTime? now}) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(tourismBootstrapCacheKey);
      final savedMs = prefs.getInt(tourismBootstrapSavedAtKey);
      if (raw == null || savedMs == null) return null;
      final savedAt = DateTime.fromMillisecondsSinceEpoch(savedMs);
      final age = (now ?? DateTime.now()).difference(savedAt);
      if (age.isNegative || age > tourismBootstrapCacheMaxAge) {
        await _discard(prefs);
        return null;
      }
      try {
        return CachedBootstrap(parseBootstrapRaw(raw), savedAt, age);
      } catch (_) {
        await _discard(prefs);
        return null;
      }
    } catch (_) {
      return null;
    }
  }

  /// Saves [raw] (the response text, already known to parse). Never throws.
  Future<void> write(String raw, {DateTime? now}) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(tourismBootstrapCacheKey, raw);
      await prefs.setInt(
        tourismBootstrapSavedAtKey,
        (now ?? DateTime.now()).millisecondsSinceEpoch,
      );
    } catch (_) {
      // A cache that cannot be written is just no cache.
    }
  }

  Future<void> _discard(SharedPreferences prefs) async {
    await prefs.remove(tourismBootstrapCacheKey);
    await prefs.remove(tourismBootstrapSavedAtKey);
  }
}

class TourismApi {
  const TourismApi();
  static const Duration _requestTimeout = Duration(seconds: 90);
  static const Duration _uploadTimeout = Duration(seconds: 120);

  /// The response text, for the cache. Throws on any failure (a bad status,
  /// or a body that is not a JSON object); the caller turns that into a state.
  Future<String> fetchBootstrapRaw() async {
    final response = await http
        .get(Uri.parse('$apiBaseUrl/mobile/tourism/bootstrap/'))
        .timeout(_requestTimeout);
    _decode(response);
    return response.body.isEmpty ? '{}' : response.body;
  }

  /// Throws on any failure; the caller turns that into a `failed` state.
  Future<MobileBootstrap> fetchBootstrap() async =>
      parseBootstrapRaw(await fetchBootstrapRaw());

  Future<Map<String, dynamic>> fetchDestinationDetail(int resortId) async {
    return _get('/mobile/tourism/destinations/$resortId/');
  }

  Future<Map<String, dynamic>> registerTourist({
    required String fullName,
    required String email,
    required String password,
    String? username,
    String? contactNumber,
  }) async {
    return _post('/mobile/tourism/register/', {
      'full_name': fullName.trim(),
      'email': email.trim(),
      'password': password,
      if (username != null && username.trim().isNotEmpty)
        'username': username.trim(),
      if (contactNumber != null && contactNumber.trim().isNotEmpty)
        'contact_number': contactNumber.trim(),
    });
  }

  Future<Map<String, dynamic>> login({
    required String username,
    required String password,
  }) async {
    return _post('/auth/login/', {
      'username': username.trim(),
      'password': password,
    });
  }

  Future<SanitationBootstrap> fetchSanitationBootstrap() async {
    try {
      final data = await _get('/mobile/sanitation/bootstrap/');
      return SanitationBootstrap.fromJson(data);
    } catch (error) {
      debugPrint('Sanitation bootstrap failed: $error');
      return SanitationBootstrap.fallback(
        message: 'Connection failed. Please ensure the backend server is running.',
      );
    }
  }

  /// Current sanitation staff identity using the existing authenticated session.
  Future<Map<String, dynamic>> fetchSanitationStaffIdentity({
    String? expectedSessionToken,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final activeToken = prefs.getString(staffAuthTokenKey);
    if (expectedSessionToken != null && activeToken != expectedSessionToken) {
      throw const ApiException(
        statusCode: 409,
        message: 'Staff session changed. Reopen the inspection form.',
      );
    }
    final token = _requireStaffToken(expectedSessionToken ?? activeToken);
    return _getWithQuery(
      '/auth/me/',
      const {},
      headers: {'Authorization': 'Token $token'},
    );
  }

  /// Staff-only sanitation records (establishments, inspections, complaints,
  /// households, staff notifications). Requires a signed-in admin or
  /// sanitation account; throws [ApiException] (401/403) otherwise.
  Future<Map<String, dynamic>> fetchSanitationStaffRecords() async {
    final token = await _getStaffAuthToken();
    if (token == null || token.isEmpty) {
      throw const ApiException(
        statusCode: 401,
        message: 'Your session expired, please sign in again.',
      );
    }
    return _getWithQuery(
      '/mobile/sanitation/staff-bootstrap/',
      const {},
      headers: {'Authorization': 'Token $token'},
    );
  }

  /// N3: the signed-in staff account's own Sanitation notifications (the latest [limit]; limit 1
  /// for the badge, which reads only the unread count).
  Future<Map<String, dynamic>> fetchSanitationNotifications({int limit = 30}) async {
    final token = await _getStaffAuthToken();
    return _getWithQuery(
      '/notifications/',
      {'module': 'sanitation', 'limit': '$limit'},
      headers: {'Authorization': 'Token $token'},
    );
  }

  Future<Map<String, dynamic>> markSanitationNotificationRead(int id) async {
    final token = await _getStaffAuthToken();
    final revision = staffSessionRevision.value;
    final response = await http.patch(
      Uri.parse('$apiBaseUrl/notifications/$id/read/'),
      headers: {'Authorization': 'Token $token'},
    ).timeout(_requestTimeout);
    return _decodeProtected(response, token, revision);
  }

  Future<Map<String, dynamic>> markAllSanitationNotificationsRead() async {
    final token = await _getStaffAuthToken();
    return _post('/notifications/mark-all-read/?module=sanitation', const {},
        headers: {'Authorization': 'Token $token'});
  }

  Future<Object?> _inspectionRequest(String method, String path,
      String expectedSessionToken, [Map<String, dynamic>? body]) async {
    final prefs = await SharedPreferences.getInstance();
    final revision = staffSessionRevision.value;
    void check() {
      if (expectedSessionToken.isEmpty || prefs.getString(staffAuthTokenKey) != expectedSessionToken ||
          staffSessionRevision.value != revision) {
        throw const ApiException(statusCode: 409, message: 'Staff session changed. Reopen the inspection form.');
      }
    }
    check();
    final uri = Uri.parse('$apiBaseUrl$path');
    final headers = {'Authorization': 'Token $expectedSessionToken', 'Content-Type': 'application/json'};
    final response = await (method == 'GET' ? http.get(uri, headers: headers)
        : method == 'PATCH' ? http.patch(uri, headers: headers, body: jsonEncode(body))
        : http.post(uri, headers: headers, body: jsonEncode(body))).timeout(_requestTimeout);
    check();
    if (response.statusCode == 401) await _rejectStaffResponse(response, expectedSessionToken, revision);
    if (response.statusCode < 200 || response.statusCode >= 300) _decode(response);
    return jsonDecode(response.body);
  }

  Future<SanitationRequirementState> fetchSanitationRequirementState(int establishmentId,
      {required String expectedSessionToken}) async {
    _inspectionId(establishmentId);
    final raw = await _inspectionRequest('GET', '/sanitation/establishments/$establishmentId/requirement-state/', expectedSessionToken);
    final result = SanitationRequirementState.fromJson(Map<String, dynamic>.from(raw as Map));
    if (result.establishmentId != establishmentId) throw const FormatException('Wrong establishment state.');
    return result;
  }

  Future<SanitationInspectionRecord> fetchSanitationInspection(int id,
      {required String expectedSessionToken}) async {
    _inspectionId(id);
    final raw = await _inspectionRequest('GET', '/sanitation/inspections/$id/', expectedSessionToken);
    final result = SanitationInspectionRecord.fromJson(Map<String, dynamic>.from(raw as Map));
    if (result.id != id) throw const FormatException('Wrong inspection identity.');
    return result;
  }

  Future<List<SanitationInspectionRecord>> fetchSanitationInspections(int establishmentId,
      {required String expectedSessionToken}) async {
    final raw = await _inspectionRequest('GET', '/sanitation/inspections/', expectedSessionToken);
    if (raw is! List) throw const FormatException('Invalid inspection list.');
    return raw.map((row) => SanitationInspectionRecord.fromJson(Map<String, dynamic>.from(row as Map)))
        .where((row) => row.establishmentId == establishmentId).toList();
  }

  Future<SanitationInspectionRecord> createSanitationInspectionDraft({
    required int establishmentId, required int? baseInspectionId,
    required String inspectionDate, required String nextDueDate,
    required String findings, required String remarks,
    required List<InspectionChecklistDraft> checklistItems, required String expectedSessionToken,
  }) async {
    if (checklistItems.any((row) => row.id != null)) throw const FormatException('New inspections cannot reuse saved row IDs.');
    final raw = await _inspectionRequest('POST','/mobile/sanitation/inspections/', expectedSessionToken, {
      'establishment': establishmentId, 'base_inspection_id': baseInspectionId,
      'inspection_date': inspectionDate, 'next_due_date': nextDueDate.isEmpty ? null : nextDueDate,
      'findings': findings, 'remarks': remarks, 'is_draft': true,
      'checklist_items': checklistItems.map((row) => row.toJson()).toList(),
      // Create only: the form showed the previous requirement notes, so a blank one was removed.
      'notes_prefilled': true,
    });
    final result = SanitationInspectionRecord.fromJson(Map<String, dynamic>.from(raw as Map));
    if (result.establishmentId != establishmentId || !result.isDraft ||
        result.baseInspectionId != baseInspectionId || !result.baseKnown) {
      throw const FormatException('Invalid created draft response.');
    }
    return result;
  }

  Future<SanitationInspectionRecord> saveSanitationInspectionDraft(SanitationInspectionRecord original, {
    String? inspectionDate, String? nextDueDate, String? findings, String? remarks,
    List<InspectionChecklistDraft>? checklistItems, bool finalize = false,
    required String expectedSessionToken,
  }) async {
    if (!original.isDraft || (finalize && (!original.baseKnown || original.expectedRequirementCatalogue == null))) {
      throw const ApiException(statusCode: 409, message: 'This inspection cannot be finalized. Preserve its evidence and record a new inspection.');
    }
    final raw = await _inspectionRequest('PATCH','/sanitation/inspections/${original.id}/', expectedSessionToken, {
      if (original.baseKnown) 'base_inspection_id': original.baseInspectionId,
      'inspection_date': inspectionDate ?? original.inspectionDate,
      'next_due_date': (nextDueDate ?? original.nextDueDate).isEmpty ? null : nextDueDate ?? original.nextDueDate,
      'findings': findings ?? original.findings, 'remarks': remarks ?? original.remarks,
      'is_draft': !finalize, 'checklist_items': (checklistItems ?? original.checklistItems).map((row) => row.toJson()).toList(),
    });
    final result = SanitationInspectionRecord.fromJson(Map<String, dynamic>.from(raw as Map));
    if (result.id != original.id || result.establishmentId != original.establishmentId || result.isDraft == finalize ||
        result.baseInspectionId != original.baseInspectionId || result.baseInspectionKnownEmpty != original.baseInspectionKnownEmpty ||
        jsonEncode(result.expectedRequirementCatalogue) != jsonEncode(original.expectedRequirementCatalogue)) {
      throw const FormatException('Invalid saved inspection response.');
    }
    return result;
  }

  /// Reads the actual record and uncached staff catalogue; never falls back to
  /// public bootstrap data or interprets a failed request as empty configuration.
  Future<InspectionRequirementsResult> fetchInspectionRequirements(
    int establishmentId, {
    String? expectedSessionToken,
  }) async {
    if (establishmentId <= 0) {
      return const InspectionRequirementsResult.failed(
        InspectionRequirementsFailure.contract,
      );
    }
    try {
      final prefs = await SharedPreferences.getInstance();
      final active = prefs.getString(staffAuthTokenKey);
      if (active == null || active.isEmpty) {
        return const InspectionRequirementsResult.failed(
          InspectionRequirementsFailure.unauthenticated,
          httpStatus: 401,
        );
      }
      final token = expectedSessionToken ?? active;
      void checkSession() {
        if (token.isEmpty || prefs.getString(staffAuthTokenKey) != token) {
          throw const _InspectionRequirementsSessionChanged();
        }
      }

      Future<Object?> getJson(String path) async {
        checkSession();
        final revision = staffSessionRevision.value;
        final response = await http
            .get(
              Uri.parse('$apiBaseUrl$path'),
              headers: {'Authorization': 'Token $token'},
            )
            .timeout(_requestTimeout);
        checkSession();
        if (response.statusCode == 401) await _rejectStaffResponse(response, token, revision);
        if (response.statusCode != 200) {
          throw ApiException(
            statusCode: response.statusCode,
            message: 'Requirements retrieval failed.',
          );
        }
        return jsonDecode(response.body);
      }

      final detail = await getJson(
        '/sanitation/establishments/$establishmentId/',
      );
      // Fail malformed establishment detail before making the catalogue request.
      if (detail is! Map ||
          detail['id'] != establishmentId ||
          detail['id'] is! int ||
          detail['business_type'] is! int ||
          (detail['business_type'] as int) <= 0 ||
          !['sp', 'large'].contains(detail['permit_size'])) {
        throw const FormatException(
          'Invalid establishment requirements context.',
        );
      }
      final catalogue = await getJson('/sanitation/business-types/');
      checkSession();
      return InspectionRequirementsResult.loaded(
        InspectionRequirementsContext.fromResponses(
          establishmentId,
          detail,
          catalogue,
        ),
      );
    } on _InspectionRequirementsSessionChanged {
      return const InspectionRequirementsResult.failed(
        InspectionRequirementsFailure.sessionChanged,
      );
    } on ApiException catch (error) {
      final failure = switch (error.statusCode) {
        401 => InspectionRequirementsFailure.unauthenticated,
        403 => InspectionRequirementsFailure.forbidden,
        404 => InspectionRequirementsFailure.notFound,
        _ => InspectionRequirementsFailure.retrieval,
      };
      return InspectionRequirementsResult.failed(
        failure,
        httpStatus: error.statusCode,
      );
    } on FormatException {
      return const InspectionRequirementsResult.failed(
        InspectionRequirementsFailure.contract,
      );
    } catch (_) {
      return const InspectionRequirementsResult.failed(
        InspectionRequirementsFailure.retrieval,
      );
    }
  }

  Future<Map<String, dynamic>> fetchSanitationPendingComplaints() async {
    return _getWithQuery('/sanitation/complaints/', {'status': 'pending'},
        headers: await _sanitationDashboardHeaders());
  }

  /// Unfiltered staff endpoint: rows contains the complete dataset, not the
  /// mobile bootstrap's 50 open reports. Fail closed if that contract changes.
  Future<List<SanitationMapReport>> fetchSanitationMapReports({required String expectedSessionToken}) async {
    final prefs = await SharedPreferences.getInstance();
    final revision = staffSessionRevision.value;
    void checkSession() {
      if (expectedSessionToken.isEmpty || prefs.getString(staffAuthTokenKey) != expectedSessionToken ||
          revision != staffSessionRevision.value) {
        throw const ApiException(statusCode: 409, message: 'Staff session changed.');
      }
    }
    checkSession();
    final response = await http.get(Uri.parse('$apiBaseUrl/sanitation/complaints/'),
      headers: {'Authorization': 'Token $expectedSessionToken'}).timeout(_requestTimeout);
    checkSession();
    if (response.statusCode == 401) await _rejectStaffResponse(response, expectedSessionToken, revision);
    if (response.statusCode != 200) {
      throw ApiException(statusCode: response.statusCode, message: 'Reports retrieval failed.');
    }
    final data = jsonDecode(response.body);
    if (data is! Map || data['rows'] is! List || data['summary'] is! Map ||
        data['summary']['total'] is! int || data['summary']['total'] != (data['rows'] as List).length ||
        data['next'] != null) {
      throw const FormatException('Report data contract is incomplete.');
    }
    final ids = <int>{};
    return List.unmodifiable((data['rows'] as List).map((row) {
      if (row is! Map) throw const FormatException('Report data contract is invalid.');
      final report = SanitationMapReport.fromJson(Map<String,dynamic>.from(row));
      if (!ids.add(report.id)) throw const FormatException('Report data contract contains duplicate IDs.');
      return report;
    }));
  }

  /// This endpoint returns an uncapped JSON array, unlike the shared object decoder.
  Future<List<Map<String, dynamic>>> fetchSanitationDashboardInspections() async {
    final headers = await _sanitationDashboardHeaders();
    final revision = staffSessionRevision.value;
    final response = await http.get(
      Uri.parse('$apiBaseUrl/sanitation/inspections/'),
      headers: headers,
    ).timeout(_requestTimeout);
    if (response.statusCode == 401) await _rejectStaffResponse(response, headers['Authorization']!.replaceFirst('Token ', ''), revision);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      _decode(response); // Preserve existing ApiException/401 behavior on errors.
    }
    return sanitationDashboardRows(jsonDecode(response.body));
  }

  /// Marks a community report resolved with the existing staff endpoint (PATCH `/sanitation/complaints/<id>/`; the
  /// server stamps `resolved_date`). [note], when given, is sent as `action_taken`: the server has no separate
  /// field for a resolution note. A refusal comes back as an [ApiException] carrying the server's own message.
  Future<void> resolveSanitationComplaint(int id, {String? actionTaken, required String expectedSessionToken}) async {
    if (id <= 0) throw ArgumentError('A saved report ID is required.');
    await _inspectionRequest('PATCH', '/sanitation/complaints/$id/', expectedSessionToken, {
      'status': 'resolved',
      if (actionTaken != null && actionTaken.trim().isNotEmpty) 'action_taken': actionTaken.trim(),
    });
  }

  /// The inspector picker's accounts (`{id, name}`: active sanitation and admin accounts), the list the
  /// server itself uses to turn a report's assigned inspector name into one account.
  Future<List<Map<String, dynamic>>> fetchSanitationInspectors() async {
    final headers = await _sanitationDashboardHeaders();
    final revision = staffSessionRevision.value;
    final response = await http.get(
      Uri.parse('$apiBaseUrl/sanitation/inspectors/'),
      headers: headers,
    ).timeout(_requestTimeout);
    if (response.statusCode == 401) await _rejectStaffResponse(response, headers['Authorization']!.replaceFirst('Token ', ''), revision);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      _decode(response);
    }
    return sanitationDashboardRows(jsonDecode(response.body));
  }

  Future<Map<String, String>> _sanitationDashboardHeaders() async {
    final token = await _getStaffAuthToken();
    if (token == null || token.isEmpty) {
      throw const ApiException(statusCode: 401,
          message: 'Your session expired, please sign in again.');
    }
    return {'Authorization': 'Token $token'};
  }

  /// Subscribe once per load/refresh. An error has no data, never fabricated zeros.
  /// Optional staffRecords must be a successfully loaded authenticated staff payload.
  Stream<SanitationDashboardState> loadSanitationDashboard({
    DateTime? now,
    Map<String, dynamic>? staffRecords,
  }) async* {
    yield const SanitationDashboardState.loading();
    try {
      final staff = staffRecords ?? await fetchSanitationStaffRecords();
      final complaints = await fetchSanitationPendingComplaints();
      final inspections = await fetchSanitationDashboardInspections();
      yield SanitationDashboardState.loaded(SanitationDashboardData.fromSources(
        staff: staff, complaints: complaints, inspections: inspections,
        now: now ?? DateTime.now(),
      ));
    } catch (error) {
      yield SanitationDashboardState.unavailable(error);
    }
  }

  Future<List<MobileSanitationReceipt>> fetchSanitationReportHistory({
    required String contact,
    required String reference,
  }) async {
    final data = await _getWithQuery('/mobile/sanitation/reports/history/', {
      if (contact.trim().isNotEmpty) 'contact': contact.trim(),
      if (reference.trim().isNotEmpty) 'reference': reference.trim(),
    });
    return parseList(data['rows'], MobileSanitationReceipt.fromJson);
  }

  /// Establishment Portal: the owner's permit status by private tracking code.
  /// No login; nothing is stored on the phone.
  Future<OwnerPermitStatus> fetchOwnerPermitStatus(String code) async {
    final data = await _post('/mobile/sanitation/establishment-status/', {
      'code': code,
    });
    return OwnerPermitStatus.fromJson(data);
  }

  Future<PermitVerificationResult> verifySanitaryPermit(String code) async {
    final data = await _getWithQuery('/mobile/sanitation/permits/verify/', {
      'code': code.trim(),
    });
    return PermitVerificationResult.fromJson(data);
  }

  Future<Map<String, dynamic>> lookupTouristRecord(String query) async {
    final token = await _getStaffAuthToken();
    return _getWithQuery(
      '/mobile/tourism/records/lookup/',
      {'query': query.trim()},
      headers: (token != null && token.isNotEmpty)
          ? {'Authorization': 'Token $token'}
          : null,
    );
  }

  Future<Map<String, dynamic>> checkInTouristRecord(Map<String, dynamic> payload) async {
    final token = await _getStaffAuthToken();
    return _post(
      '/mobile/tourism/records/check-in/',
      payload,
      headers: (token != null && token.isNotEmpty)
          ? {'Authorization': 'Token $token'}
          : null,
    );
  }

  /// Where a pass stands now. Asked with the survey ID and the contact number that are ON the pass: the tourist types nothing. It is a POST so that
  /// the number is in the body and not in the address (and so not in the server's log), as [fetchFeedbackReplies] is. (Build 9 asked with a GET, and the
  /// server still answers one.) Null ONLY when the server answered, well, that it has no such pass for that number
  /// (an empty list of rows; it does not say which was wrong): the caller may then stop asking about that pass. Throws when the server cannot be reached
  /// (no network, a timeout), refuses (429, a 5xx) or does not answer in a way that can be read (rows missing, a row that is not a status): that is a
  /// failure and NOT "not known", and the caller keeps what it knew and asks again the next time.
  Future<MobilePassStatus?> fetchPassStatus({required String reference, required String contact}) async {
    final data = await _post('/mobile/tourism/records/status/', {
      'reference': reference.trim(),
      'contact': contact.trim(),
    });
    final rows = data['rows'];
    if (rows is! List) throw const ApiException(statusCode: 200, message: _unreadableResponse);
    if (rows.isEmpty) return null;
    final status = rows.first is Map ? MobilePassStatus.tryParse(Map<String, dynamic>.from(rows.first as Map)) : null;
    if (status == null) throw const ApiException(statusCode: 200, message: _unreadableResponse);
    return status;
  }

  /// What the office has said to the reviews written with this pass. Asked with the survey ID and the contact number that are on the pass (the tourist
  /// types nothing), in a POST so that the number is not in the address (and so not in the server's log). Empty when the pass has no reviews, and also
  /// when the server does not know the pass or the number does not fit: it does not say which. Throws when the server cannot be reached or does not
  /// answer well: the caller keeps what it knew.
  Future<List<MobileFeedbackReply>> fetchFeedbackReplies({required String reference, required String contact}) async {
    final data = await _post('/mobile/tourism/feedback/replies/', {
      'reference': reference.trim(),
      'contact': contact.trim(),
    });
    final rows = data['rows'];
    if (rows is! List) return const [];
    return [
      for (final row in rows)
        if (row is Map) ?MobileFeedbackReply.tryParse(Map<String, dynamic>.from(row)),
    ];
  }

  Future<List<Map<String, dynamic>>> fetchTouristRecordHistory({
    String? search,
    int? resortId,
  }) async {
    final token = await _getStaffAuthToken();
    final data = await _getWithQuery(
      '/mobile/tourism/records/history/',
      {
        if (search != null && search.trim().isNotEmpty) 'search': search.trim(),
        if (resortId != null) 'resort_id': resortId.toString(),
      },
      headers: (token != null && token.isNotEmpty)
          ? {'Authorization': 'Token $token'}
          : null,
    );
    return (data['records'] as List? ?? []).cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> registerVisit({
    required String firstName,
    required String lastName,
    String? fullName,
    required String contactNumber,
    required String email,
    required bool consentConfirmed,
    required String arrivalDate,
    required int countryId,
    // Null for a foreign visitor: the server accepts a record without them.
    int? regionId,
    int? provinceId,
    required int resortId,
    required int itineraryId,
    required int travelModeId,
    required int boatTypeId,
    required String boatCapacityFare,
    required String parkingSpace,
    required int visitPurposeId,
    required int totalVisitors,
    required int totalMale,
    required int totalFemale,
    required int filipinoCount,
    required int maubaninCount,
    required int foreignerCount,
    required int specialGroupCount,
    // The people who pay the discounted entrance fee (see
    // suggestedDiscountedCount). Without it the server saves 0 and charges
    // every visitor the regular fee.
    required int discountedCount,
    required int age0To7,
    required int age8To59,
    required int age60Above,
  }) {
    final computedFullName = (fullName != null && fullName.trim().isNotEmpty)
        ? fullName.trim()
        : '$firstName $lastName'.trim();

    return _post('/mobile/tourism/register-visit/', {
      'first_name': firstName.trim(),
      'last_name': lastName.trim(),
      'full_name': computedFullName,
      'contact_number': contactNumber,
      'email': email,
      'consent_confirmed': consentConfirmed,
      'arrival_date': arrivalDate,
      'country_id': countryId,
      // Left out, not sent as null, when there is none (a foreign visitor).
      'region_id': ?regionId,
      'province_id': ?provinceId,
      'resort_id': resortId,
      'itinerary_id': itineraryId,
      'travel_mode_id': travelModeId,
      'boat_type_id': boatTypeId,
      'boat_capacity_fare': boatCapacityFare,
      'parking_space': parkingSpace,
      'visit_purpose_id': visitPurposeId,
      'total_visitors': totalVisitors,
      'total_male': totalMale,
      'total_female': totalFemale,
      'filipino_count': filipinoCount,
      'maubanin_count': maubaninCount,
      'foreigner_count': foreignerCount,
      'special_group_count': specialGroupCount,
      'discounted_count': discountedCount,
      'age_0_7': age0To7,
      'age_8_59': age8To59,
      'age_60_above': age60Above,
    });
  }

  /// A review is for someone who has been there: it carries the survey ID and the contact number of the visit (the pass), and the server takes it
  /// only if that visit is at this destination and was scanned on arrival.
  Future<Map<String, dynamic>> submitFeedback({
    required int destinationId,
    required String surveyId,
    required String contactNumber,
    required String reviewer,
    required int rating,
    required String message,
    required int cleanlinessRating,
    required String sanitationComment,
    List<XFile> photos = const [],
  }) {
    final fields = {
      'destination_id': '$destinationId',
      'survey_id': surveyId,
      'contact_number': contactNumber,
      'reviewer': reviewer,
      'rating': '$rating',
      'message': message,
      'cleanliness_rating': '$cleanlinessRating',
      'sanitation_comment': sanitationComment,
    };

    if (photos.isNotEmpty) {
      return _multipartPost('/mobile/tourism/feedback/', fields, photos);
    }

    return _post('/mobile/tourism/feedback/', fields);
  }

  Future<Map<String, dynamic>> submitSanitationReport({
    required String name,
    required String contactNumber,
    required String category,
    required String priority,
    required String barangay,
    required String locationAddress,
    required String description,
    List<XFile> photos = const [],
    required String latitude,
    required String longitude,
    String clientSubmissionId = '',
  }) {
    final fields = {
      'complainant_name': name,
      'contact_number': contactNumber,
      'category': category,
      'priority': priority,
      'barangay': barangay,
      'location_address': locationAddress,
      'description': description,
      'latitude': latitude,
      'longitude': longitude,
      if (clientSubmissionId.isNotEmpty) 'client_submission_id': clientSubmissionId,
    };

    if (photos.isNotEmpty) {
      return _multipartPost('/mobile/sanitation/reports/', fields, photos);
    }

    return _post('/mobile/sanitation/reports/', fields);
  }

  Future<Map<String, dynamic>> submitSanitationReportDraft(
    SanitationReportDraft draft,
  ) {
    return submitSanitationReport(
      name: draft.name,
      contactNumber: normalizePhMobileNumber(draft.contactNumber),
      category: draft.category,
      priority: draft.priority,
      barangay: draft.barangay,
      locationAddress: draft.address,
      description: draft.description,
      latitude: draft.latitude,
      longitude: draft.longitude,
    );
  }

  Future<Map<String, dynamic>> _sanitationLocationRequest(String path, {
    required String expectedSessionToken, Map<String, dynamic>? changes,
  }) async {
    final revision = staffSessionRevision.value;
    final prefs = await SharedPreferences.getInstance();
    void checkSession() {
      if (expectedSessionToken.isEmpty || prefs.getString(staffAuthTokenKey) != expectedSessionToken ||
          staffSessionRevision.value != revision) {
        throw const ApiException(statusCode: 409, message: 'Staff session changed. Reopen this record.');
      }
    }
    checkSession();
    final headers = {'Authorization': 'Token $expectedSessionToken', 'Content-Type': 'application/json'};
    final uri = Uri.parse('$apiBaseUrl$path');
    final response = await (changes == null ? http.get(uri, headers: headers)
        : http.patch(uri, headers: headers, body: jsonEncode(changes))).timeout(_requestTimeout);
    checkSession();
    return _decodeProtected(response, expectedSessionToken, revision);
  }

  Future<List<SanitationSitioChoice>> fetchSanitationSitios(int barangayId, {
    required String expectedSessionToken,
  }) async {
    if (barangayId <= 0) throw ArgumentError('A saved Barangay ID is required.');
    final data = await _sanitationLocationRequest('/sanitation/sitios/?barangay_id=$barangayId',
      expectedSessionToken: expectedSessionToken);
    if (data['barangay_id'] != barangayId || data['rows'] is! List) {
      throw const FormatException('Sitio response did not match the selected Barangay.');
    }
    final ids = <int>{};
    return List.unmodifiable((data['rows'] as List).map((row) {
      if (row is! Map || row['id'] is! int || row['id'] <= 0 ||
          row['barangay_id'] != barangayId || row['is_active'] != true ||
          row['name'] is! String || (row['name'] as String).trim().isEmpty || !ids.add(row['id'])) {
        throw const FormatException('The Sitio choices are invalid. Reload to retry.');
      }
      return SanitationSitioChoice(row['id'], row['name'], barangayId);
    }));
  }

  String _sanitationLocationPath(int id, bool household) {
    if (id <= 0) throw ArgumentError('A saved record ID is required.');
    return household ? '/households/records/$id/' : '/sanitation/establishments/$id/';
  }

  Future<Map<String, dynamic>> fetchSanitationLocationRecord(int id, {
    required bool household, required String expectedSessionToken,
  }) => _sanitationLocationRequest(_sanitationLocationPath(id, household),
      expectedSessionToken: expectedSessionToken);

  Future<Map<String, dynamic>> patchSanitationLocationRecord(int id, Map<String, dynamic> changes, {
    required bool household, required String expectedSessionToken,
  }) {
    const allowed = {'latitude', 'longitude', 'location_capture', 'barangay', 'sitio', 'sitio_reference'};
    if (changes.keys.any((key) => !allowed.contains(key))) {
      throw ArgumentError('Unsupported location editor field.');
    }
    return _sanitationLocationRequest(_sanitationLocationPath(id, household),
      expectedSessionToken: expectedSessionToken, changes: changes);
  }

  Future<Map<String, dynamic>> submitHouseholdSurvey({
    String? expectedSessionToken,
    HouseholdSanitationItem? originalHousehold,
    String? householdCode,
    String? septicTankType,
    required String householdHead,
    required String barangay,
    required String address,
    String? houseNumber,
    String? sitio,
    Map<String, dynamic> sitioChanges = const {},
    Map<String, dynamic>? locationCapture,
    required int maleCount,
    required int femaleCount,
    required String toiletType,
    required String waterLevel,
    required String waterSource,
    required String wasteDisposal,
    required String latitude,
    required String longitude,
  }) async {
    final body = <String, dynamic>{
      'household_head': householdHead,
      'barangay': barangay,
      'address': address,
      'house_number': ?houseNumber,
      'sitio': ?sitio,
      'male_count': maleCount,
      'female_count': femaleCount,
      'toilet_type': toiletType,
      if ((toiletType == 'water_sealed' || toiletType == 'pour_flush') &&
          septicTankType != null)
        'septic_tank_type': septicTankType,
      'water_level': waterLevel,
      'water_source': waterSource,
      'waste_disposal': wasteDisposal,
      // Omit remarks: updates must preserve notes entered through the web.
      'latitude': latitude,
      'longitude': longitude,
      ...sitioChanges,
      'location_capture': ?locationCapture,
    };
    if (householdCode != null) {
      body['household_code'] = householdCode;
    }
    final prefs = await SharedPreferences.getInstance();
    final activeToken = prefs.getString(staffAuthTokenKey);
    if (expectedSessionToken != null &&
        (expectedSessionToken.isEmpty || activeToken != expectedSessionToken)) {
      throw const ApiException(
        statusCode: 409,
        message: 'Staff session changed. Reopen and review the household form under the current account.',
      );
    }
    // Validate before the no-change return as well as POST/PATCH dispatch.
    // No await before dispatch; never substitute a replacement session.
    final token = _requireStaffToken(expectedSessionToken ?? activeToken);
    if (originalHousehold != null) {
      final problem = originalHousehold.editIncompatibility;
      if (problem != null || householdCode != originalHousehold.householdCode) {
        throw StateError(
          'Cannot safely edit household: ${problem ?? 'household_code differs'}',
        );
      }
      final stored = originalHousehold.surveyValues!;
      // The mobile POST endpoint inserts defaults even for omitted fields.
      // Existing records use the existing partial-update contract instead.
      final changes = <String, dynamic>{};
      for (final entry in body.entries) {
        final value = entry.key == 'latitude' || entry.key == 'longitude'
            ? double.parse(entry.value as String)
            : entry.value;
        if (value != stored[entry.key]) changes[entry.key] = value;
      }
      if (locationCapture != null) {
        changes['latitude'] = double.parse(latitude);
        changes['longitude'] = double.parse(longitude);
      }
      if (changes.isEmpty) return {...stored, 'status': originalHousehold.status};
      final revision = staffSessionRevision.value;
      final response = await http.patch(
        Uri.parse('$apiBaseUrl/households/records/${stored['id']}/'),
        headers: {
          'Content-Type': 'application/json',
          if (token != null && token.isNotEmpty) 'Authorization': 'Token $token',
        },
        body: jsonEncode(changes),
      ).timeout(_requestTimeout);
      return _decodeProtected(response, token, revision);
    }
    return _post(
      '/mobile/sanitation/household-surveys/',
      body,
      headers: (token != null && token.isNotEmpty)
          ? {'Authorization': 'Token $token'}
          : null,
    );
  }

  Future<Map<String, dynamic>> submitSanitationInspection({
    String? expectedSessionToken,
    required int establishmentId,
    required String inspectorName,
    required String inspectionDate,
    required String nextDueDate,
    required String findings,
    required String remarks,
    required String statusAfterInspection,
    required List<InspectionChecklistDraft> checklistItems,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final activeToken = prefs.getString(staffAuthTokenKey);
    if (expectedSessionToken != null &&
        (expectedSessionToken.isEmpty || activeToken != expectedSessionToken)) {
      throw const ApiException(
        statusCode: 409,
        message: 'Staff session changed. Reopen the inspection form.',
      );
    }
    // No await between validation and dispatch; never substitute another session.
    final token = _requireStaffToken(expectedSessionToken ?? activeToken);
    return _post(
      '/mobile/sanitation/inspections/',
      {
        'establishment': establishmentId,
        'inspector_name': inspectorName,
        'inspection_date': inspectionDate,
        'next_due_date': nextDueDate,
        'findings': findings,
        'remarks': remarks,
        'status_after_inspection': statusAfterInspection,
        'is_draft': false,
        'checklist_items': checklistItems
            .map(
              (item) => {
                'requirement_name': item.requirementName,
                'is_complied': item.isComplied,
                'notes': '',
              },
            )
            .toList(),
      },
      headers: (token != null && token.isNotEmpty)
          ? {'Authorization': 'Token $token'}
          : null,
    );
  }

  Future<String?> _getStaffAuthToken() async {
    final prefs = await SharedPreferences.getInstance();
    return _requireStaffToken(prefs.getString(staffAuthTokenKey));
  }

  String _requireStaffToken(String? token) {
    if (token == null || token.isEmpty) {
      throw ApiException(statusCode: 401,
        message: 'Your session expired, please sign in again.',
        rejectedStaffRevision: staffSessionRevision.value);
    }
    return token;
  }

  Future<void> _rejectStaffResponse(http.Response response, String? token, int revision) async {
    if (response.statusCode != 401 || token == null) return;
    final prefs = await SharedPreferences.getInstance();
    if (prefs.getString(staffAuthTokenKey) != token || staffSessionRevision.value != revision) {
      throw const ApiException(statusCode: 409, message: 'Staff session changed. Reopen this screen.');
    }
    // Update all cached keys before yielding; do not erase a concurrent new login.
    final writes = [prefs.remove(staffAuthRoleKey), prefs.remove(staffAuthUsernameKey),
      setStaffSessionToken(prefs, null)];
    final rejectedRevision = staffSessionRevision.value;
    await Future.wait(writes);
    if (staffSessionRevision.value != rejectedRevision || prefs.getString(staffAuthTokenKey) != null) {
      throw const ApiException(statusCode: 409, message: 'Staff session changed. Reopen this screen.');
    }
    throw ApiException(statusCode: 401,
      message: 'Your session expired, please sign in again.',
      rejectedStaffRevision: rejectedRevision);
  }

  Future<Map<String, dynamic>> _decodeProtected(http.Response response, String? token, int revision) async {
    if (response.statusCode == 401 && token != null) {
      await _rejectStaffResponse(response, token, revision);
    }
    return _decode(response);
  }

  void _checkPhotoSession(String expectedToken, SharedPreferences prefs, [String kind = 'household']) {
    if (expectedToken.isEmpty || prefs.getString(staffAuthTokenKey) != expectedToken) {
      throw ApiException(statusCode: 409, message: 'Staff session changed. Reopen the $kind profile.');
    }
  }

  /// Private front photo of a server record; the URL is built from its server id only.
  Future<Uint8List?> _fetchFrontPhoto(String kind, String path, int id, String expectedSessionToken) async {
    if (id <= 0) throw ApiException(statusCode: 400, message: '${kind[0].toUpperCase()}${kind.substring(1)} photo is unavailable.');
    final prefs = await SharedPreferences.getInstance();
    _checkPhotoSession(expectedSessionToken, prefs, kind);
    final revision = staffSessionRevision.value;
    final response = await http.get(Uri.parse('$apiBaseUrl$path'),
      headers: {'Authorization': 'Token $expectedSessionToken'}).timeout(_requestTimeout);
    _checkPhotoSession(expectedSessionToken, prefs, kind);
    if (response.statusCode == 401) await _rejectStaffResponse(response, expectedSessionToken, revision);
    if (response.statusCode == 404) return null;
    if (response.statusCode != 200) { _decode(response); }
    final mime = response.headers['content-type']?.split(';').first;
    if (!['image/jpeg', 'image/png'].contains(mime) || response.bodyBytes.isEmpty || response.bodyBytes.length > 5 * 1024 * 1024) {
      throw const ApiException(statusCode: 200, message: 'The photo response is invalid.');
    }
    return response.bodyBytes;
  }

  Future<bool> _uploadFrontPhoto(String kind, String path, int id, Uint8List bytes, String expectedSessionToken) async {
    if (id <= 0 || bytes.isEmpty || bytes.length > 5 * 1024 * 1024) {
      throw const ApiException(statusCode: 400, message: 'Choose a JPEG or PNG up to 5 MiB.');
    }
    final png = bytes.length >= 8 && listEquals(bytes.sublist(0, 8), [137, 80, 78, 71, 13, 10, 26, 10]);
    final jpeg = bytes.length >= 3 && bytes[0] == 255 && bytes[1] == 216 && bytes[2] == 255;
    if (!png && !jpeg) throw const ApiException(statusCode: 400, message: 'Choose a JPEG or PNG up to 5 MiB.');
    final prefs = await SharedPreferences.getInstance();
    _checkPhotoSession(expectedSessionToken, prefs, kind);
    final revision = staffSessionRevision.value;
    final request = http.MultipartRequest('PUT', Uri.parse('$apiBaseUrl$path'))
      ..headers['Authorization'] = 'Token $expectedSessionToken'
      ..files.add(http.MultipartFile.fromBytes('photo', bytes, filename: png ? 'front.png' : 'front.jpg',
        contentType: MediaType('image', png ? 'png' : 'jpeg')));
    final response = await http.Response.fromStream(await request.send().timeout(_uploadTimeout)).timeout(_uploadTimeout);
    _checkPhotoSession(expectedSessionToken, prefs, kind);
    final result = await _decodeProtected(response, expectedSessionToken, revision);
    if (result['has_front_photo'] != true) throw const ApiException(statusCode: 200, message: 'Photo save could not be confirmed. Reload the profile.');
    return result['cleanup_pending'] == true;
  }

  Future<Uint8List?> fetchHouseholdFrontPhoto(int householdId, {required String expectedSessionToken}) =>
      _fetchFrontPhoto('household', '/households/records/$householdId/front-photo/', householdId, expectedSessionToken);

  Future<bool> uploadHouseholdFrontPhoto(int householdId, Uint8List bytes, {required String expectedSessionToken}) =>
      _uploadFrontPhoto('household', '/households/records/$householdId/front-photo/', householdId, bytes, expectedSessionToken);

  Future<Uint8List?> fetchEstablishmentFrontPhoto(int establishmentId, {required String expectedSessionToken}) =>
      _fetchFrontPhoto('establishment', '/sanitation/establishments/$establishmentId/front-photo/', establishmentId, expectedSessionToken);

  Future<bool> uploadEstablishmentFrontPhoto(int establishmentId, Uint8List bytes, {required String expectedSessionToken}) =>
      _uploadFrontPhoto('establishment', '/sanitation/establishments/$establishmentId/front-photo/', establishmentId, bytes, expectedSessionToken);

  Future<Map<String, dynamic>> _get(String path) async {
    final response = await http
        .get(Uri.parse('$apiBaseUrl$path'))
        .timeout(_requestTimeout);
    return _decode(response);
  }

  Future<Map<String, dynamic>> _getWithQuery(
    String path,
    Map<String, String> query, {
    Map<String, String>? headers,
  }) async {
    final uri = Uri.parse('$apiBaseUrl$path').replace(queryParameters: query);
    final revision = staffSessionRevision.value;
    final response = await http
        .get(uri, headers: headers)
        .timeout(_requestTimeout);
    return _decodeProtected(response, headers?['Authorization']?.replaceFirst('Token ', ''), revision);
  }

  Future<Map<String, dynamic>> _post(
    String path,
    Map<String, Object?> body, {
    Map<String, String>? headers,
  }) async {
    final revision = staffSessionRevision.value;
    final response = await http
        .post(
          Uri.parse('$apiBaseUrl$path'),
          headers: {
            'Content-Type': 'application/json',
            ...?headers,
          },
          body: jsonEncode(body),
        )
        .timeout(_requestTimeout);
    return _decodeProtected(response, headers?['Authorization']?.replaceFirst('Token ', ''), revision);
  }

  Future<Map<String, dynamic>> _multipartPost(
    String path,
    Map<String, String> fields,
    List<XFile> photos,
  ) async {
    final request = http.MultipartRequest(
      'POST',
      Uri.parse('$apiBaseUrl$path'),
    );
    request.fields.addAll(fields);
    final timestamp = DateTime.now().millisecondsSinceEpoch;
    for (var i = 0; i < photos.length; i++) {
      final photo = photos[i];
      final bytes = await photo.readAsBytes();
      final originalName = photo.name.trim();
      final ext = originalName.contains('.')
          ? originalName.split('.').last.toLowerCase()
          : 'jpg';
      final validExt = ['jpg', 'jpeg', 'png', 'webp', 'heic', 'heif'].contains(ext)
          ? ext
          : 'jpg';
      final filename = 'report_${timestamp}_$i.$validExt';

      final mediaType = switch (validExt) {
        'png' => MediaType('image', 'png'),
        'webp' => MediaType('image', 'webp'),
        'heic' => MediaType('image', 'heic'),
        'heif' => MediaType('image', 'heif'),
        _ => MediaType('image', 'jpeg'),
      };

      request.files.add(
        http.MultipartFile.fromBytes(
          'photo',
          bytes,
          filename: filename,
          contentType: mediaType,
        ),
      );
    }

    final streamed = await request.send().timeout(_uploadTimeout);
    final response = await http.Response.fromStream(streamed).timeout(_uploadTimeout);
    return _decode(response);
  }

  Map<String, dynamic> _decode(http.Response response) {
    dynamic decoded;
    try {
      decoded = jsonDecode(response.body.isEmpty ? '{}' : response.body);
    } catch (_) {
      decoded = null;
    }

    if (response.statusCode >= 200 && response.statusCode < 300) {
      if (decoded is Map<String, dynamic>) return decoded;
      // Not an object (or not JSON): never pass that off as an empty answer.
      throw ApiException(
        statusCode: response.statusCode,
        message: _unreadableResponse,
      );
    }

    String? errorMessage;
    if (decoded is Map<String, dynamic> && decoded['detail'] != null) {
      errorMessage = decoded['detail'].toString();
    } else if (decoded is Map<String, dynamic>) {
      final errors = decoded.entries
          .map((entry) {
            final value = entry.value;
            if (value is List) return '${entry.key}: ${value.join(', ')}';
            return '${entry.key}: $value';
          })
          .join('\n');
      if (errors.isNotEmpty) {
        errorMessage = errors;
      }
    }

    errorMessage ??= 'Request failed with status ${response.statusCode}.';

    throw ApiException(
      statusCode: response.statusCode,
      message: errorMessage,
      code: decoded is Map && decoded['code'] is String ? decoded['code'] as String : null,
    );
  }
}

class ApiException implements Exception {
  final int statusCode;
  final String message;
  final int? rejectedStaffRevision;
  final String? code;

  const ApiException({
    required this.statusCode,
    required this.message,
    this.rejectedStaffRevision,
    this.code,
  });

  bool get isUnauthorized => statusCode == 401;
  bool get isForbidden => statusCode == 403;
  bool get targetsCurrentStaffSession => rejectedStaffRevision == null ||
      rejectedStaffRevision == staffSessionRevision.value;

  @override
  String toString() => message;
}
