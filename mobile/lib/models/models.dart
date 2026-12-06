part of '../main.dart';

enum InspectionRequirementsStatus { ready, unconfigured, failure }

enum InspectionRequirementsFailure {
  unauthenticated,
  forbidden,
  notFound,
  sessionChanged,
  contract,
  retrieval,
}

/// Interim catalogue verification data, not an on-site scoring definition.
class InspectionRequirement {
  const InspectionRequirement({
    required this.id,
    required this.businessTypeId,
    required this.permitSize,
    required this.requirementName,
    required this.isRequired,
  });
  final int id;
  final int businessTypeId;
  final String permitSize;
  final String requirementName;
  final bool isRequired;
}

class InspectionRequirementsContext {
  InspectionRequirementsContext._(
    this.establishmentId,
    this.businessTypeId,
    this.permitSize,
    List<InspectionRequirement> items,
  ) : requirements = List.unmodifiable(items);
  final int establishmentId;
  final int businessTypeId;
  final String permitSize;
  final List<InspectionRequirement> requirements;

  /// Strict only at this new boundary: legacy bootstrap models remain unchanged.
  factory InspectionRequirementsContext.fromResponses(
    int requestedId,
    Object? detail,
    Object? catalogue,
  ) {
    bool positive(Object? v) => v is int && v > 0;
    bool coverage(Object? v) => v == 'sp' || v == 'large';
    Never invalid() =>
        throw const FormatException('Invalid requirements contract.');
    if (detail is! Map ||
        detail['id'] != requestedId ||
        !positive(detail['id']) ||
        !positive(detail['business_type']) ||
        !coverage(detail['permit_size']) ||
        catalogue is! List) {
      invalid();
    }
    final typeId = detail['business_type'] as int;
    final size = detail['permit_size'] as String;
    final types = <int>{};
    Map? selected;
    for (final row in catalogue) {
      if (row is! Map || !positive(row['id']) || !types.add(row['id'] as int)) {
        invalid();
      }
      if (row['id'] == typeId) selected = row;
    }
    if (selected == null || selected['requirements'] is! List) invalid();
    final ids = <int>{};
    final items = <InspectionRequirement>[];
    for (final row in selected['requirements'] as List) {
      if (row is! Map ||
          !positive(row['id']) ||
          !ids.add(row['id'] as int) ||
          row['business_type'] != typeId ||
          row['business_type'] is! int ||
          !coverage(row['permit_size']) ||
          row['requirement_name'] is! String ||
          (row['requirement_name'] as String).trim().isEmpty ||
          row['is_required'] is! bool) {
        invalid();
      }
      if (row['permit_size'] == size) {
        items.add(
          InspectionRequirement(
            id: row['id'] as int,
            businessTypeId: typeId,
            permitSize: size,
            requirementName: row['requirement_name'] as String,
            isRequired: row['is_required'] as bool,
          ),
        );
      }
    }
    return InspectionRequirementsContext._(requestedId, typeId, size, items);
  }
}

class InspectionRequirementsResult {
  InspectionRequirementsResult.loaded(InspectionRequirementsContext value)
    : status = value.requirements.isEmpty
          ? InspectionRequirementsStatus.unconfigured
          : InspectionRequirementsStatus.ready,
      context = value,
      failure = null,
      httpStatus = null;
  const InspectionRequirementsResult.failed(this.failure, {this.httpStatus})
    : status = InspectionRequirementsStatus.failure,
      context = null;
  final InspectionRequirementsStatus status;
  final InspectionRequirementsContext? context;
  final InspectionRequirementsFailure? failure;
  final int? httpStatus;
}


class MobileBootstrap {
  const MobileBootstrap({
    required this.destinations,
    required this.featuredDestinations,
    this.hiddenGems = const [],
    required this.countries,
    required this.regions,
    required this.provinces,
    required this.itineraries,
    required this.travelModes,
    required this.boatTypes,
    required this.visitPurposes,
    required this.barangays,
    required this.notifications,
    this.isOffline = false,
    this.theme = TourismTheme.none,
    this.appContent = AppContent.none,
    this.emergencyContacts = AppContacts.none,
    this.boatCapacityFares = BoatCapacityFares.none,
  });

  final List<Destination> destinations;
  final List<Destination> featuredDestinations;

  /// The Hidden Gems of the Home, chosen by the server (its key `hiddenGems`): the destinations the featured list does not show, the least visited
  /// first. Empty when the server sends none or does not know the key (an older one): the Home then shows no Hidden Gems at all.
  final List<Destination> hiddenGems;
  final List<RefItem> countries;
  final List<RefItem> regions;
  final List<RefItem> provinces;
  final List<RefItem> itineraries;
  final List<RefItem> travelModes;
  final List<RefItem> boatTypes;
  final List<RefItem> visitPurposes;
  final List<BarangayItem> barangays;
  final List<AppNotification> notifications;
  final bool isOffline;

  /// The colour setting from the web admin. Read here, not applied anywhere
  /// yet: see theme/brand_theme.dart.
  final TourismTheme theme;

  /// The texts the web admin edits (Mobile App Content). Read here, not shown anywhere yet: see models/app_content.dart.
  final AppContent appContent;

  /// The hotlines the web admin edits (Emergency Hotlines). Read here and drawn on the Profile page: see models/app_contacts.dart.
  final AppContacts emergencyContacts;

  /// The Boat Capacity and Fare tiers the web admin edits (Registration Options). Read here and offered by the booking form: see models/boat_capacity_fares.dart.
  final BoatCapacityFares boatCapacityFares;

  /// What the "Boat Capacity & Fare" dropdown offers: the empty choice first, then the server's tiers; the written nine when the server gave none.
  List<String> get boatCapacityFareChoices => boatCapacityFares.choices(boatCapacityFareOptions);

  factory MobileBootstrap.fromJson(Map<String, dynamic> json) {
    final refs = json['referenceTables'] as Map<String, dynamic>? ?? {};
    return MobileBootstrap(
      destinations: parseList(json['destinations'], Destination.fromJson),
      featuredDestinations: parseList(
        json['featuredDestinations'],
        Destination.fromJson,
      ),
      hiddenGems: parseList(json['hiddenGems'], Destination.fromJson),
      countries: parseList(refs['countries'], RefItem.fromJson),
      regions: parseList(refs['regions'], RefItem.fromJson),
      provinces: parseList(refs['provinces'], RefItem.fromJson),
      itineraries: parseList(refs['itineraries'], RefItem.fromJson),
      travelModes: parseList(refs['travelModes'], RefItem.fromJson),
      boatTypes: parseList(refs['boatTypes'], RefItem.fromJson),
      visitPurposes: parseList(refs['visitPurposes'], RefItem.fromJson),
      barangays: parseList(json['barangays'], BarangayItem.fromJson),
      notifications: parseList(json['notifications'], AppNotification.fromJson),
      isOffline: false,
      theme: TourismTheme.fromJson(json['theme']),
      appContent: AppContent.fromJson(json['appContent']),
      emergencyContacts: AppContacts.fromJson(json['emergencyContacts']),
      boatCapacityFares: BoatCapacityFares.fromJson(refs['boatCapacityFares']),
    );
  }

  factory MobileBootstrap.fallback() {
    return MobileBootstrap(
      destinations: const [],
      featuredDestinations: const [],
      // The reference lists are EMPTY, not written out: an id here is a guess about the server's database (the province written as 1 "Quezon" is
      // Ilocos Norte on the live one), and the registration form, the only reader of these lists, will not run without them. Nothing is invented.
      countries: const [],
      regions: const [],
      provinces: const [],
      itineraries: const [],
      travelModes: const [],
      boatTypes: const [],
      visitPurposes: const [],
      // No tourism screen reads these. Names that are not the live ones
      // (there is no "Poblacion"; Cagsiay is I, II and III) are worse than none.
      barangays: const [],
      notifications: AppNotification.fallback(),
      isOffline: true,
    );
  }
}

enum TourismBootstrapStatus { loading, loaded, failed }

/// Where the tourism bootstrap is. Same shape as [SanitationDashboardState]:
/// only `loaded` carries data, and an empty list means something only then.
///
/// `loaded` is either fresh from the server, or [fromCache] (the saved copy,
/// [savedAt], [age] old at the time). A saved copy is shown at once while the
/// server is asked again: [refreshing] while it is, [refreshFailure] when the
/// server could not be reached and the saved copy stays on screen.
class TourismBootstrapState {
  const TourismBootstrapState.loading()
    : status = TourismBootstrapStatus.loading,
      data = null,
      error = null,
      failure = null,
      fromCache = false,
      age = null,
      savedAt = null,
      refreshFailure = null,
      refreshing = false;
  const TourismBootstrapState.loaded(
    MobileBootstrap this.data, {
    this.fromCache = false,
    this.age,
    this.savedAt,
    this.refreshFailure,
    this.refreshing = false,
  }) : status = TourismBootstrapStatus.loaded,
       error = null,
       failure = null;
  const TourismBootstrapState.failed(this.error, this.failure)
    : status = TourismBootstrapStatus.failed,
      data = null,
      fromCache = false,
      age = null,
      savedAt = null,
      refreshFailure = null,
      refreshing = false;

  final TourismBootstrapStatus status;
  final MobileBootstrap? data;
  final Object? error;

  /// What went wrong, in the two ways the user is told about. Set when failed.
  final BootstrapFailureKind? failure;
  final bool fromCache;
  final Duration? age;
  final DateTime? savedAt;

  /// Set when a saved copy is on screen and asking the server failed.
  final BootstrapFailureKind? refreshFailure;

  /// True while a saved copy is on screen and the server is being asked again
  /// by the user's Try again (the launch refresh stays silent).
  final bool refreshing;

  bool get isLoading => status == TourismBootstrapStatus.loading;
  bool get isLoaded => status == TourismBootstrapStatus.loaded;
  bool get isFailed => status == TourismBootstrapStatus.failed;

  /// The one small line over a saved copy: only when the saved copy is all
  /// there is (the server failed) or a retry of that is under way.
  bool get showsSavedNotice =>
      isLoaded &&
      fromCache &&
      savedAt != null &&
      (refreshing || refreshFailure != null);

  /// Empty until loaded, so a screen that has no data reads an empty list.
  List<Destination> get destinations => data?.destinations ?? const [];
  List<Destination> get featuredDestinations =>
      data?.featuredDestinations ?? const [];
  List<Destination> get hiddenGems => data?.hiddenGems ?? const [];
  List<AppNotification> get notifications => data?.notifications ?? const [];

  /// The texts of the web admin; [AppContent.none] until loaded, so a screen that has none shows the texts written in the code.
  AppContent get appContent => data?.appContent ?? AppContent.none;

  /// The hotlines; [AppContacts.none] until loaded, so a screen that has none shows the four written in the code.
  AppContacts get emergencyContacts => data?.emergencyContacts ?? AppContacts.none;
}

/// Staff records from `/mobile/sanitation/staff-bootstrap/` layered over the
/// public bootstrap, which keeps supplying business types and barangays.
SanitationBootstrap mergeSanitationStaffRecords(
  SanitationBootstrap base,
  Map<String, dynamic> staff,
) {
  return SanitationBootstrap(
    businessTypes: base.businessTypes,
    establishments: parseList(
      staff['establishments'],
      SanitationEstablishment.fromJson,
    ),
    inspections: parseList(
      staff['inspections'],
      SanitationInspectionItem.fromJson,
    ),
    complaints: parseList(
      (staff['complaintData'] as Map<String, dynamic>?)?['rows'],
      SanitationComplaintItem.fromJson,
    ),
    householdRecords: parseList(
      staff['householdRecords'],
      HouseholdSanitationItem.fromJson,
    ),
    barangays: base.barangays,
    notifications: parseList(staff['notifications'], AppNotification.fromJson),
    offlineMessage: base.offlineMessage,
    isOffline: base.isOffline,
  );
}

/// The 40 official Mauban barangays, spelled as in api_barangay and in its
/// display_order (backend/api/seed_data.py MAUBAN_BARANGAYS). Used only when
/// the server has not answered yet; ids are positions, not database ids.
const sanitationBarangayFallback = [
  BarangayItem(id: 1, name: 'Abo-abo'),
  BarangayItem(id: 2, name: 'Alitap'),
  BarangayItem(id: 3, name: 'Baao'),
  BarangayItem(id: 4, name: 'Bagong Bayan'),
  BarangayItem(id: 5, name: 'Balaybalay'),
  BarangayItem(id: 6, name: 'Bato'),
  BarangayItem(id: 7, name: 'Cagbalete I'),
  BarangayItem(id: 8, name: 'Cagbalete II'),
  BarangayItem(id: 9, name: 'Cagsiay I'),
  BarangayItem(id: 10, name: 'Cagsiay II'),
  BarangayItem(id: 11, name: 'Cagsiay III'),
  BarangayItem(id: 12, name: 'Concepcion'),
  BarangayItem(id: 13, name: 'Daungan'),
  BarangayItem(id: 14, name: 'Liwayway'),
  BarangayItem(id: 15, name: 'Lual'),
  BarangayItem(id: 16, name: 'Lual Rural'),
  BarangayItem(id: 17, name: 'Lucutan'),
  BarangayItem(id: 18, name: 'Luya-luya'),
  BarangayItem(id: 19, name: 'Mabato'),
  BarangayItem(id: 20, name: 'Macasin'),
  BarangayItem(id: 21, name: 'Polo'),
  BarangayItem(id: 22, name: 'Remedios I'),
  BarangayItem(id: 23, name: 'Remedios II'),
  BarangayItem(id: 24, name: 'Rizaliana'),
  BarangayItem(id: 25, name: 'Rosario'),
  BarangayItem(id: 26, name: 'Sadsaran'),
  BarangayItem(id: 27, name: 'San Gabriel'),
  BarangayItem(id: 28, name: 'San Isidro'),
  BarangayItem(id: 29, name: 'San Jose'),
  BarangayItem(id: 30, name: 'San Lorenzo'),
  BarangayItem(id: 31, name: 'San Miguel'),
  BarangayItem(id: 32, name: 'San Rafael'),
  BarangayItem(id: 33, name: 'San Roque'),
  BarangayItem(id: 34, name: 'San Vicente'),
  BarangayItem(id: 35, name: 'Santa Lucia'),
  BarangayItem(id: 36, name: 'Santo Angel'),
  BarangayItem(id: 37, name: 'Santo Niño'),
  BarangayItem(id: 38, name: 'Santol'),
  BarangayItem(id: 39, name: 'Soledad'),
  BarangayItem(id: 40, name: 'Tapucan'),
];

class SanitationBootstrap {
  const SanitationBootstrap({
    required this.businessTypes,
    required this.establishments,
    required this.inspections,
    required this.complaints,
    required this.householdRecords,
    required this.barangays,
    required this.notifications,
    this.offlineMessage = 'Only submitted reports in this session are visible.',
    this.isOffline = false,
  });

  final List<SanitationBusinessType> businessTypes;
  final List<SanitationEstablishment> establishments;
  final List<SanitationInspectionItem> inspections;
  final List<SanitationComplaintItem> complaints;
  final List<HouseholdSanitationItem> householdRecords;
  final List<BarangayItem> barangays;
  final List<AppNotification> notifications;
  final String offlineMessage;
  final bool isOffline;

  factory SanitationBootstrap.fromJson(Map<String, dynamic> json) {
    return SanitationBootstrap(
      businessTypes: parseList(
        json['businessTypes'],
        SanitationBusinessType.fromJson,
      ),
      establishments: parseList(
        json['establishments'],
        SanitationEstablishment.fromJson,
      ),
      inspections: parseList(
        json['inspections'],
        SanitationInspectionItem.fromJson,
      ),
      complaints: parseList(
        (json['complaintData'] as Map<String, dynamic>?)?['rows'],
        SanitationComplaintItem.fromJson,
      ),
      householdRecords: parseList(
        json['householdRecords'],
        HouseholdSanitationItem.fromJson,
      ),
      barangays: parseList(json['barangays'], BarangayItem.fromJson),
      notifications: parseList(json['notifications'], AppNotification.fromJson),
      isOffline: false,
    );
  }

  factory SanitationBootstrap.fallback({String? message}) {
    return SanitationBootstrap(
      businessTypes: const [],
      establishments: const [],
      inspections: const [],
      complaints: const [],
      householdRecords: const [],
      barangays: sanitationBarangayFallback,
      notifications: const [
        AppNotification(
          id: 'offline-sanitation',
          title: 'Cannot reach Sanitary Web System',
          message: 'Connect the backend API to load establishment records.',
          type: 'sanitation',
        ),
      ],
      offlineMessage:
          message ?? 'Only submitted reports in this session are visible.',
      isOffline: true,
    );
  }
}

enum SanitationDashboardStatus { loading, loaded, unavailable }

class SanitationDashboardState {
  const SanitationDashboardState.loading()
    : status = SanitationDashboardStatus.loading, data = null, error = null;
  const SanitationDashboardState.loaded(this.data)
    : status = SanitationDashboardStatus.loaded, error = null;
  const SanitationDashboardState.unavailable(this.error)
    : status = SanitationDashboardStatus.unavailable, data = null;

  final SanitationDashboardStatus status;
  final SanitationDashboardData? data;
  final Object? error;
}

/// Only complete, successfully loaded staff data becomes a dashboard snapshot.
class SanitationDashboardData {
  const SanitationDashboardData({
    required this.establishmentsCount,
    required this.newComplaintsCount,
    required this.newComplaints,
    required this.householdsThisMonthCount,
    required this.dueInspections,
  });

  final int establishmentsCount;
  final int newComplaintsCount;
  final List<SanitationComplaintItem> newComplaints;
  final int householdsThisMonthCount;
  final List<SanitationDueInspection> dueInspections;
  int get dueForInspectionCount => dueInspections.length;

  factory SanitationDashboardData.fromSources({
    required Map<String, dynamic> staff,
    required Map<String, dynamic> complaints,
    required List<Map<String, dynamic>> inspections,
    required DateTime now,
  }) {
    final establishments = sanitationDashboardRows(staff['establishments']);
    final households = sanitationDashboardRows(staff['householdRecords']);
    final summary = complaints['summary'];
    final pending = summary is Map ? summary['pending'] : null;
    if (pending is! int || pending < 0) {
      throw const FormatException('Pending complaint summary is unavailable.');
    }
    final pendingRows = sanitationDashboardRows(complaints['rows'])
        .where((row) => row['status'] == 'pending')
        .map(SanitationComplaintItem.fromJson).toList();
    pendingRows.sort((a, b) {
      if (a.createdAt == null && b.createdAt != null) return 1;
      if (b.createdAt == null && a.createdAt != null) return -1;
      final byTime = a.createdAt == null ? 0 : b.createdAt!.compareTo(a.createdAt!);
      return byTime != 0 ? byTime : a.reference.compareTo(b.reference);
    });

    final localNow = now.toLocal();
    final today = DateTime(localNow.year, localNow.month, localNow.day);
    final end = DateTime(today.year, today.month, today.day + 7);
    final latestSurveys = <String, DateTime>{};
    for (final row in households) {
      final date = sanitationDashboardDate(row['last_survey_date']);
      if (date == null) continue;
      final key = '${row['id'] ?? row['household_code'] ?? ''}';
      if (key.isEmpty) throw const FormatException('Household identifier is missing.');
      if (latestSurveys[key] == null || date.isAfter(latestSurveys[key]!)) {
        latestSurveys[key] = date;
      }
    }

    final latest = <int, SanitationDueInspection>{};
    for (final row in inspections) {
      if (row['is_draft'] == true) continue;
      if (row['is_draft'] != false) {
        throw const FormatException('Inspection finalization state is missing.');
      }
      final item = SanitationDueInspection.fromJson(row);
      final previous = latest[item.establishmentId];
      if (previous == null || item.inspectionDate.isAfter(previous.inspectionDate) ||
          (item.inspectionDate == previous.inspectionDate && item.inspectionId > previous.inspectionId)) {
        latest[item.establishmentId] = item;
      }
    }
    // Select latest finalized first, then evaluate its schedule. Never revive an older due date.
    final due = latest.values.where((item) =>
        item.nextDueDate != null && !item.nextDueDate!.isAfter(end)).toList();
    due.sort((a, b) {
      final byDate = a.nextDueDate!.compareTo(b.nextDueDate!);
      return byDate != 0 ? byDate : a.establishmentId.compareTo(b.establishmentId);
    });
    return SanitationDashboardData(
      establishmentsCount: establishments.length,
      newComplaintsCount: pending,
      newComplaints: List.unmodifiable(pendingRows),
      householdsThisMonthCount: latestSurveys.values.where((date) =>
          date.year == today.year && date.month == today.month).length,
      dueInspections: List.unmodifiable(due),
    );
  }
}

class SanitationDueInspection {
  const SanitationDueInspection({required this.inspectionId, required this.establishmentId,
    required this.establishmentName, required this.businessTypeName,
    required this.inspectionDate, required this.nextDueDate});
  final int inspectionId;
  final int establishmentId;
  final String establishmentName;
  final String businessTypeName;
  final DateTime inspectionDate;
  final DateTime? nextDueDate;

  factory SanitationDueInspection.fromJson(Map<String, dynamic> row) {
    final date = sanitationDashboardDate(row['inspection_date']);
    if (row['id'] is! int || row['establishment'] is! int || date == null) {
      throw const FormatException('Inspection identity/date is missing.');
    }
    return SanitationDueInspection(
      inspectionId: row['id'] as int, establishmentId: row['establishment'] as int,
      establishmentName: '${row['establishment_name'] ?? ''}',
      businessTypeName: '${row['business_type_name'] ?? ''}',
      inspectionDate: date, nextDueDate: sanitationDashboardDate(row['next_due_date']),
    );
  }
}

List<Map<String, dynamic>> sanitationDashboardRows(Object? value) {
  if (value is! List || value.any((row) => row is! Map<String, dynamic>)) {
    throw const FormatException('Expected a complete sanitation record list.');
  }
  return value.cast<Map<String, dynamic>>();
}

DateTime? sanitationDashboardDate(Object? value) {
  if (value == null || value == '') return null;
  final text = '$value';
  final parsed = DateTime.tryParse(text);
  if (!RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(text) || parsed == null ||
      parsed.year != int.parse(text.substring(0, 4)) ||
      parsed.month != int.parse(text.substring(5, 7)) ||
      parsed.day != int.parse(text.substring(8, 10))) {
    throw const FormatException('Invalid sanitation calendar date.');
  }
  return DateTime(parsed.year, parsed.month, parsed.day);
}

class SanitationBusinessType {
  const SanitationBusinessType({
    required this.id,
    required this.name,
    required this.inspectionFrequency,
    required this.requirements,
  });

  final int id;
  final String name;
  final String inspectionFrequency;
  final List<SanitationRequirement> requirements;

  factory SanitationBusinessType.fromJson(Map<String, dynamic> json) {
    return SanitationBusinessType(
      id: jsonInt(json['id']),
      name: '${json['name'] ?? ''}',
      inspectionFrequency: '${json['inspection_frequency'] ?? 'monthly'}',
      requirements: parseList(
        json['requirements'],
        SanitationRequirement.fromJson,
      ),
    );
  }
}

class SanitationRequirement {
  const SanitationRequirement({required this.requirementName});

  final String requirementName;

  factory SanitationRequirement.fromJson(Map<String, dynamic> json) {
    return SanitationRequirement(
      requirementName: '${json['requirement_name'] ?? ''}',
    );
  }
}

class SanitationEstablishment {
  const SanitationEstablishment({
    required this.id,
    required this.businessName,
    required this.ownerName,
    required this.businessTypeId,
    required this.businessTypeName,
    required this.inspectionFrequency,
    required this.barangay,
    required this.address,
    required this.permitNumber,
    required this.permitExpiryDate,
    required this.complianceStatus,
    required this.statusLabel,
    required this.permitStatus,
    required this.permitStatusLabel,
    required this.latitude,
    required this.longitude,
    this.contactNumber = '',
    this.locationDetails = const SanitationLocationDetails(),
    this.sitio = '',
    this.sitioReference,
    this.sitioSource = 'unknown',
    this.isArchived = false,
  });

  final int id;
  final String businessName;
  final String ownerName;
  /// An archived establishment stays viewable but takes no inspection (the staff list normally leaves it out).
  final bool isArchived;
  final int businessTypeId;
  final String businessTypeName;
  final String inspectionFrequency;
  final String barangay;
  final String address;
  final String permitNumber;
  final String permitExpiryDate;
  final String complianceStatus;
  final String statusLabel;
  final String permitStatus;
  final String permitStatusLabel;
  final double latitude;
  final double longitude;
  final String contactNumber;
  final SanitationLocationDetails locationDetails;
  final String sitio;
  final int? sitioReference;
  final String sitioSource;

  bool get hasCoordinates => latitude.abs() > 0.001 && longitude.abs() > 0.001;
  bool get hasPermit =>
      permitNumber.trim().isNotEmpty &&
      !permitNumber.toLowerCase().contains('unissued') &&
      permitStatus.toLowerCase() != 'unissued';

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'business_name': businessName,
      'owner_name': ownerName,
      'business_type': businessTypeId,
      'business_type_name': businessTypeName,
      'inspection_frequency': inspectionFrequency,
      'barangay': barangay,
      'address': address,
      'permit_number': permitNumber,
      'permit_expiry_date': permitExpiryDate,
      // Unavailable compliance is a read-side state, never a status update.
      if (complianceStatus.trim().isNotEmpty) ...{
        'compliance_status': complianceStatus,
        'compliance_status_label': statusLabel,
      },
      'permit_status': permitStatus,
      'permit_status_label': permitStatusLabel,
      'latitude': latitude,
      'longitude': longitude,
      'contact_number': contactNumber,
      'location_source': locationDetails.source,
      'location_accuracy_m': locationDetails.accuracy,
      'location_captured_at': locationDetails.capturedAt?.toUtc().toIso8601String(),
      'location_reported_mock': locationDetails.reportedMock,
      'sitio': sitio,
      'sitio_reference': sitioReference,
      'sitio_source': sitioSource,
    };
  }

  factory SanitationEstablishment.fromJson(Map<String, dynamic> json) {
    final rawStatus = json['compliance_status'];
    final status = rawStatus is String && rawStatus.trim().isNotEmpty
        ? rawStatus
        : '';
    final rawLabel = json['compliance_status_label'];
    final fallbackLabel = switch (status) {
      'good_standing' || 'upcoming' || 'for_completion' || 'violation' ||
      'no_permit' || 'not_yet_inspected' => sanitationStatusLabel(status),
      _ => status,
    };
    final label = status.isEmpty
        ? 'Status unavailable'
        : status == 'violation' ? 'Non-Compliant'
        : rawLabel is String && rawLabel.trim().isNotEmpty
        ? rawLabel
        : fallbackLabel;
    return SanitationEstablishment(
      id: jsonInt(json['id']),
      businessName: '${json['business_name'] ?? 'Establishment'}',
      ownerName: '${json['owner_name'] ?? ''}',
      businessTypeId: jsonInt(json['business_type']),
      businessTypeName: '${json['business_type_name'] ?? 'Establishment'}',
      inspectionFrequency: '${json['inspection_frequency'] ?? 'monthly'}',
      barangay: '${json['barangay'] ?? 'Unspecified'}',
      address: '${json['address'] ?? ''}',
      permitNumber: '${json['permit_number'] ?? ''}',
      permitExpiryDate: '${json['permit_expiry_date'] ?? ''}',
      complianceStatus: status,
      statusLabel: label,
      permitStatus: '${json['permit_status'] ?? 'renewal_due'}',
      permitStatusLabel: '${json['permit_status_label'] ?? 'Renewal Due'}',
      isArchived: json['is_archived'] == true,
      latitude: jsonDouble(json['latitude']),
      longitude: jsonDouble(json['longitude']),
      contactNumber: '${json['contact_number'] ?? ''}',
      locationDetails: SanitationLocationDetails.fromJson(json),
      sitio: '${json['sitio'] ?? ''}',
      sitioReference: json['sitio_reference'] is int ? json['sitio_reference'] as int : null,
      sitioSource: '${json['sitio_source'] ?? 'unknown'}',
    );
  }

  static SanitationEstablishment placeholder() {
    return const SanitationEstablishment(
      id: 0,
      businessName: 'No establishment loaded',
      ownerName: '',
      businessTypeId: 0,
      businessTypeName: 'Establishment',
      inspectionFrequency: 'monthly',
      barangay: 'Unspecified',
      address: '',
      permitNumber: '',
      permitExpiryDate: '',
      complianceStatus: '',
      statusLabel: 'Status unavailable',
      permitStatus: 'renewal_due',
      permitStatusLabel: 'Renewal Due',
      latitude: 0,
      longitude: 0,
      contactNumber: '',
    );
  }
}

class SanitationInspectionItem {
  const SanitationInspectionItem({
    required this.id,
    required this.establishmentName,
    required this.inspectorName,
    required this.inspectionDate,
    required this.status,
  });

  final int id;
  final String establishmentName;
  final String inspectorName;
  final String inspectionDate;
  final String status;

  factory SanitationInspectionItem.fromJson(Map<String, dynamic> json) {
    return SanitationInspectionItem(
      id: jsonInt(json['id']),
      establishmentName: '${json['establishment_name'] ?? 'Establishment'}',
      inspectorName: '${json['inspector_name'] ?? ''}',
      inspectionDate: '${json['inspection_date'] ?? ''}',
      status: '${json['status_after_inspection'] ?? 'upcoming'}',
    );
  }
}

/// "Barangay · typed location" for staff lists; just the barangay when the
/// report has no typed location (older reports).
String complaintLocationLine(SanitationComplaintItem item) {
  final address = item.locationAddress.trim();
  return address.isEmpty ? item.barangay : '${item.barangay} · $address';
}

/// One account of the inspector picker (`/sanitation/inspectors/`): its id and display name.
class SanitationInspectorOption {
  const SanitationInspectorOption(this.id, this.name);
  final int id;
  final String name;
}

/// The latest active reports, newest first by the report's own date (then id), at most [limit].
List<SanitationComplaintItem> latestActiveReports(List<SanitationComplaintItem> reports, {int? limit}) {
  final active = reports.where((item) => item.isActive).toList()
    ..sort((a, b) {
      final byDate = b.reportedDate.compareTo(a.reportedDate);
      return byDate != 0 ? byDate : (b.id ?? 0).compareTo(a.id ?? 0);
    });
  return List.unmodifiable(limit == null ? active : active.take(limit));
}

/// The active reports assigned to the signed-in account. The server's own rule (backend
/// `assigned_inspector_recipients`, services/notifications.py): a report's assigned inspector is a
/// display NAME; with an account id sent, that account must carry exactly that name; without one, the
/// name must belong to exactly one active inspector account. Two people with the same name: nobody.
/// Null [inspectors] (the list could not be read) or [accountId]: nothing is claimed.
List<SanitationComplaintItem> reportsAssignedTo({
  required int? accountId,
  required List<SanitationInspectorOption>? inspectors,
  required List<SanitationComplaintItem> reports,
}) {
  if (accountId == null || inspectors == null) return const [];
  bool mine(SanitationComplaintItem item) {
    final name = item.assignedInspector.trim();
    if (name.isEmpty) return false;
    final id = item.assignedInspectorId;
    if (id != null) {
      return id == accountId && inspectors.any((o) => o.id == id && o.name.trim() == name);
    }
    final matches = inspectors.where((o) => o.name.trim() == name).toList();
    return matches.length == 1 && matches.first.id == accountId;
  }
  return latestActiveReports(reports.where(mine).toList());
}

/// Map projection plus the profile fields of the report. The reporter's name and contact number are never retained.
class SanitationMapReport {
  const SanitationMapReport({required this.id, required this.reference,
    required this.category, required this.status, required this.locationSource,
    required this.mapLocationEligible, this.latitude, this.longitude, this.details});
  final int id;
  final String reference, category, status, locationSource;
  final bool mapLocationEligible;
  final double? latitude, longitude;

  /// What the read-only Report Profile shows (description, place, photos, schedule). Built by
  /// [SanitationComplaintItem.fromJson], which reads the reporter's name but never the contact number.
  final SanitationComplaintItem? details;

  factory SanitationMapReport.fromJson(Map<String, dynamic> row) {
    if (row['id'] is! int || (row['id'] as int) <= 0 ||
        row['complaint_id'] is! String || (row['complaint_id'] as String).trim().isEmpty ||
        row['location_source'] is! String || row['map_location_eligible'] is! bool ||
        !row.containsKey('latitude') || !row.containsKey('longitude')) {
      throw const FormatException('Report data contract is invalid.');
    }
    return SanitationMapReport(id: row['id'] as int, reference: row['complaint_id'] as String,
      category: row['category'] is String ? row['category'] as String : '',
      status: row['status'] is String ? row['status'] as String : '',
      locationSource: row['location_source'] as String,
      mapLocationEligible: row['map_location_eligible'] as bool,
      latitude: row['latitude'] is num ? (row['latitude'] as num).toDouble() : null,
      longitude: row['longitude'] is num ? (row['longitude'] as num).toDouble() : null,
      details: SanitationComplaintItem.fromJson(row));
  }
  bool get canMap => mapLocationEligible &&
    const {'reporter_provided','staff_provided'}.contains(locationSource) &&
    latitude != null && longitude != null && latitude!.isFinite && longitude!.isFinite &&
    latitude!.abs() >= 0.001 && latitude!.abs() <= 90 &&
    longitude!.abs() >= 0.001 && longitude!.abs() <= 180;
  String get provenanceLabel => locationSource == 'reporter_provided'
    ? 'Reporter-provided location' : 'Staff-provided location';
  String get statusLabel => const {'pending':'Pending','investigating':'Investigating',
    'resolved':'Resolved','rejected':'Rejected'}[status] ?? 'Status unavailable';
}

class SanitationComplaintItem {
  const SanitationComplaintItem({
    required this.reference,
    required this.category,
    required this.barangay,
    required this.description,
    required this.status,
    required this.statusLabel,
    required this.priority,
    required this.actionTaken,
    this.locationAddress = '',
    this.createdAt,
    this.id,
    this.latitude,
    this.longitude,
    this.mapLocationEligible = false,
    this.establishmentName = '',
    this.assignedInspector = '',
    this.scheduledDate = '',
    this.scheduledTime = '',
    this.scheduleNote = '',
    this.reportedDate = '',
    this.reportedTime = '',
    this.locationSource = '',
    this.photoUrls,
    this.assignedInspectorId,
    this.reporterName = '',
  });

  final String reference;
  final String category;
  final String barangay;
  final String locationAddress;
  final String description;
  final String status;
  final String statusLabel;
  final String priority;
  final String actionTaken;
  final DateTime? createdAt;

  // The schedule and location of the staff bootstrap rows (an assigned inspection opens them).
  final int? id;
  final double? latitude;
  final double? longitude;
  final bool mapLocationEligible;
  final String establishmentName;
  final String assignedInspector;
  final String scheduledDate;
  final String scheduledTime;
  final String scheduleNote;

  /// The report's own date ("2026-11-12") and 12-hour time ("9:30 AM"), as the server sends them.
  final String reportedDate;
  final String reportedTime;

  /// "reporter_provided", "staff_provided" or "unknown"; empty when the payload does not say.
  final String locationSource;

  /// The photo URLs the report carries; null when this payload does not say (the staff bootstrap
  /// has no photo field), so the profile can look them up instead of claiming there are none.
  final List<String>? photoUrls;

  /// The inspector account's id, when the payload carries it (today only the name is sent).
  final int? assignedInspectorId;

  /// Who reported it (the server's `complainant_name`). The contact number is never read.
  final String reporterName;

  /// This report after staff marked it resolved. [actionTaken], when given, is the new action-taken text.
  SanitationComplaintItem asResolved({String? actionTaken}) => SanitationComplaintItem(
    reference: reference, category: category, barangay: barangay, description: description,
    status: 'resolved', statusLabel: sanitationStatusLabel('resolved'), priority: priority,
    actionTaken: (actionTaken != null && actionTaken.trim().isNotEmpty) ? actionTaken.trim() : this.actionTaken,
    locationAddress: locationAddress, createdAt: createdAt, id: id,
    latitude: latitude, longitude: longitude, mapLocationEligible: mapLocationEligible,
    establishmentName: establishmentName, assignedInspector: assignedInspector,
    scheduledDate: scheduledDate, scheduledTime: scheduledTime, scheduleNote: scheduleNote,
    reportedDate: reportedDate, reportedTime: reportedTime, locationSource: locationSource,
    photoUrls: photoUrls, assignedInspectorId: assignedInspectorId, reporterName: reporterName,
  );

  /// Not resolved and not rejected: the reports staff still have to deal with.
  bool get isActive => status != 'resolved' && status != 'rejected';

  /// This row with what the other row knows and this one lacks (the staff reports list has the photos;
  /// the opening row may have fields the list does not).
  SanitationComplaintItem withFallbacks(SanitationComplaintItem other) => SanitationComplaintItem(
    reference: reference, category: category, barangay: barangay, description: description,
    status: status, statusLabel: statusLabel, priority: priority, actionTaken: actionTaken,
    locationAddress: locationAddress, createdAt: createdAt ?? other.createdAt, id: id ?? other.id,
    latitude: latitude, longitude: longitude, mapLocationEligible: mapLocationEligible,
    establishmentName: establishmentName, assignedInspector: assignedInspector,
    scheduledDate: scheduledDate, scheduledTime: scheduledTime, scheduleNote: scheduleNote,
    reportedDate: reportedDate, reportedTime: reportedTime,
    locationSource: locationSource.isEmpty ? other.locationSource : locationSource,
    photoUrls: photoUrls ?? other.photoUrls,
    assignedInspectorId: assignedInspectorId ?? other.assignedInspectorId,
    reporterName: reporterName.trim().isEmpty ? other.reporterName : reporterName,
  );

  /// A point the map may show: an eligible (reporter- or staff-provided) pair, never an approximation.
  bool get canMap =>
      mapLocationEligible && latitude != null && longitude != null &&
      latitude!.isFinite && longitude!.isFinite &&
      latitude!.abs() >= 0.001 && latitude!.abs() <= 90 &&
      longitude!.abs() >= 0.001 && longitude!.abs() <= 180;

  String get priorityTag => priority == 'high' ? 'URGENT' : 'STANDARD';

  factory SanitationComplaintItem.fromJson(Map<String, dynamic> json) {
    return SanitationComplaintItem(
      reference: '${json['complaint_id'] ?? json['id'] ?? ''}',
      category: '${json['category'] ?? 'Sanitation concern'}',
      barangay: '${json['barangay'] ?? 'Unspecified'}',
      locationAddress: '${json['location_address'] ?? ''}',
      description: '${json['description'] ?? ''}',
      status: '${json['status'] ?? 'pending'}',
      statusLabel:
          '${json['status_label'] ?? sanitationStatusLabel('${json['status'] ?? 'pending'}')}',
      priority: '${json['priority'] ?? 'medium'}',
      actionTaken: '${json['action_taken'] ?? ''}',
      createdAt: DateTime.tryParse('${json['created_at'] ?? ''}'),
      id: json['id'] is int ? json['id'] as int : null,
      latitude: json['latitude'] is num ? (json['latitude'] as num).toDouble() : null,
      longitude: json['longitude'] is num ? (json['longitude'] as num).toDouble() : null,
      mapLocationEligible: json['map_location_eligible'] == true,
      establishmentName: json['establishment_name'] is String ? json['establishment_name'] as String : '',
      assignedInspector: json['assigned_inspector'] is String ? json['assigned_inspector'] as String : '',
      scheduledDate: json['inspection_scheduled_date'] is String ? json['inspection_scheduled_date'] as String : '',
      scheduledTime: json['inspection_scheduled_time'] is String ? json['inspection_scheduled_time'] as String : '',
      scheduleNote: json['inspection_schedule_note'] is String ? json['inspection_schedule_note'] as String : '',
      reportedDate: json['reported_date'] is String ? json['reported_date'] as String : '',
      reportedTime: json['reported_time_12h'] is String ? json['reported_time_12h'] as String : '',
      locationSource: json['location_source'] is String ? json['location_source'] as String : '',
      assignedInspectorId: json['assigned_inspector_id'] is int ? json['assigned_inspector_id'] as int : null,
      reporterName: json['complainant_name'] is String ? (json['complainant_name'] as String).trim() : '',
      photoUrls: json.containsKey('photo_documentation')
          ? (json['photo_documentation'] is String
              ? (json['photo_documentation'] as String)
                  .split(',').map((u) => u.trim()).where((u) => u.isNotEmpty).toList()
              : <String>[])
          : null,
    );
  }
}

// Only authoritative household states may imply compliance.
String householdComplianceStatus(Object? value) {
  return const {'good_standing', 'for_completion', 'violation'}.contains(value)
      ? value as String
      : '';
}

class HouseholdSanitationItem {
  const HouseholdSanitationItem({
    required this.householdCode,
    required this.householdHead,
    required this.barangay,
    required this.status,
    required this.latitude,
    required this.longitude,
    this.surveyDate = '',
    this.waterAccessLevel = 'Level I',
    this.sanitaryToiletType = 'Pour Flush',
    this.toiletType,
    this.septicTankType,
    this.surveyValues,
    this.locationDetails = const SanitationLocationDetails(),
    this.sitioReference,
    this.sitioSource = 'unknown',
    this.remarks = '',
  });

  final String householdCode;
  final String householdHead;
  final String barangay;
  final String status;
  final double latitude;
  final double longitude;
  final String surveyDate;
  final String waterAccessLevel;
  final String sanitaryToiletType;
  final String? toiletType;
  final String? septicTankType;

  // Keep raw editable values separate from display fallbacks. Missing keys
  // must never become defaults when an existing record is submitted.
  final Map<String, dynamic>? surveyValues;
  final SanitationLocationDetails locationDetails;
  final int? sitioReference;
  final String sitioSource;

  /// Remarks entered on the web, exact text, for READ-ONLY display. Deliberately kept out
  /// of [surveyValues]: the staff app never sends remarks (client decision 2026-09-28).
  final String remarks;
  static const surveyFields = [
    'id',
    'household_code',
    'household_head',
    'barangay',
    'address',
    'male_count',
    'female_count',
    'toilet_type',
    'septic_tank_type',
    'water_source',
    'water_level',
    'waste_disposal',
    'latitude',
    'longitude',
  ];

  static const optionalAddressFields = ['house_number', 'sitio'];
  String get houseNumber => surveyValues?['house_number'] as String? ?? '';
  String get sitio => surveyValues?['sitio'] as String? ?? '';

  String? get editIncompatibility {
    final values = surveyValues;
    if (values == null) return 'stored household fields are unavailable';
    for (final key in surveyFields) {
      if (!values.containsKey(key)) return '$key is missing';
    }
    for (final key in optionalAddressFields) {
      if (values.containsKey(key) &&
          (values[key] is! String || (values[key] as String).length > 120)) {
        return '$key is invalid';
      }
    }
    if (values['id'] is! int || (values['id'] as int) <= 0) {
      return 'id is invalid';
    }
    for (final key in [
      'household_code', 'household_head', 'barangay', 'address', 'water_source',
    ]) {
      if (values[key] is! String) return '$key is missing or invalid';
    }
    for (final key in ['household_code', 'household_head', 'barangay']) {
      if ((values[key] as String).trim().isEmpty) return '$key is empty';
    }
    for (final key in ['male_count', 'female_count']) {
      final value = values[key];
      if (value is! int || value < 0 || value > 99) {
        return '$key cannot be represented by the 0-99 counter';
      }
    }
    for (final entry in {
      'toilet_type': ['water_sealed', 'pour_flush', 'pit_latrine', 'none'],
      'water_level': ['level_1', 'level_2', 'level_3'],
      'waste_disposal': ['collected', 'composted', 'burned', 'dumped'],
    }.entries) {
      if (!entry.value.contains(values[entry.key])) {
        return '${entry.key} is not supported by this form';
      }
    }
    final septic = values['septic_tank_type'];
    if (septic != null &&
        septic != '' &&
        !['septic_tank', 'bottomless', 'vault_sealed'].contains(septic)) {
      return 'septic_tank_type is not supported by this form';
    }
    if (['pit_latrine', 'none'].contains(values['toilet_type']) && septic != null) {
      return 'septic_tank_type conflicts with the stored toilet_type';
    }
    for (final key in ['latitude', 'longitude']) {
      final value = values[key];
      final limit = key == 'latitude' ? 90 : 180;
      if (value is! num ||
          !value.isFinite ||
          value.abs() < 0.001 ||
          value.abs() > limit) {
        return '$key is missing or cannot be safely preserved';
      }
    }
    return null;
  }

  bool get hasCoordinates => latitude.abs() > 0.001 && longitude.abs() > 0.001;

  factory HouseholdSanitationItem.fromJson(Map<String, dynamic> json) {
    return HouseholdSanitationItem(
      householdCode: '${json['household_code'] ?? ''}',
      householdHead: '${json['household_head'] ?? 'Household'}',
      barangay: '${json['barangay'] ?? 'Unspecified'}',
      status: householdComplianceStatus(json['status']),
      latitude: jsonDouble(json['latitude']),
      longitude: jsonDouble(json['longitude']),
      surveyDate: '${json['last_survey_date'] ?? ''}',
      waterAccessLevel:
          '${json['water_level'] ?? json['water_access_level'] ?? ''}',
      sanitaryToiletType:
          '${json['sanitary_toilet_type'] ?? json['toilet_type'] ?? 'Pour Flush'}',
      toiletType: json['toilet_type']?.toString(),
      septicTankType: json['septic_tank_type']?.toString(),
      surveyValues: Map<String, dynamic>.unmodifiable({
        for (final key in [...surveyFields, ...optionalAddressFields, 'sitio_reference'])
          if (json.containsKey(key)) key: json[key],
      }),
      locationDetails: SanitationLocationDetails.fromJson(json),
      sitioReference: json['sitio_reference'] is int ? json['sitio_reference'] as int : null,
      sitioSource: '${json['sitio_source'] ?? 'unknown'}',
      remarks: json['remarks'] is String ? json['remarks'] as String : '',
    );
  }
}

class InspectionChecklistDraft {
  const InspectionChecklistDraft(this.requirementName, this.isComplied, {this.id, this.notes = ''});

  final String requirementName;
  final bool isComplied;
  final int? id;
  final String notes;
  InspectionChecklistDraft copyWith({bool? isComplied, String? notes}) =>
      InspectionChecklistDraft(requirementName, isComplied ?? this.isComplied,
          id: id, notes: notes ?? this.notes);
  Map<String, dynamic> toJson() => {
    if (id != null) 'id': id, 'requirement_name': requirementName,
    'is_complied': isComplied, 'notes': notes,
  };
}

class MobileUserProfile {
  const MobileUserProfile({
    required this.name,
    required this.email,
    required this.contactNumber,
  });

  final String name;
  final String email;
  final String contactNumber;

  factory MobileUserProfile.guest() {
    return const MobileUserProfile(name: '', email: '', contactNumber: '');
  }

  bool get isGuest => name.trim().isEmpty;

  String get displayName => isGuest ? 'Guest' : name.trim();

  String get initials {
    if (isGuest) return 'G';
    final parts = name
        .trim()
        .split(RegExp(r'\s+'))
        .where((part) => part.isNotEmpty)
        .toList();
    if (parts.isEmpty) return 'G';
    return parts
        .take(2)
        .map((part) => part.characters.first.toUpperCase())
        .join();
  }

  Map<String, Object?> toStoredJson() => {'name': name, 'email': email, 'contact_number': contactNumber};

  /// The profile as it was kept; null when it is not a profile (the name is what makes it one: without it the tourist is a guest).
  static MobileUserProfile? fromStoredJson(Map<String, dynamic> json) {
    final name = '${json['name'] ?? ''}'.trim();
    if (name.isEmpty) return null;
    return MobileUserProfile(
      name: name,
      email: '${json['email'] ?? ''}'.trim(),
      contactNumber: '${json['contact_number'] ?? ''}'.trim(),
    );
  }

  MobileUserProfile copyWith({
    String? name,
    String? email,
    String? contactNumber,
  }) {
    return MobileUserProfile(
      name: cleanProfileValue(name) ?? this.name,
      email: cleanProfileValue(email) ?? this.email,
      contactNumber: cleanProfileValue(contactNumber) ?? this.contactNumber,
    );
  }
}

/// What a destination says when nobody has reviewed it yet, and when nobody has arrived this month.
const noRatingsLabel = 'No ratings yet';
const noArrivalsLabel = 'None recorded yet';

/// A rating as it is written: one decimal, or [noRatingsLabel] when there is nothing to show.
///
/// The decision is the number of reviews behind it: with none (0) there is no rating, whatever number is stored in the column. A server that does
/// not send the count (an older one: [reviewCount] is null) is read as before, by the rating itself: above 0 is a rating. This is the one place
/// that decides it.
String ratingText(double rating, {int? reviewCount}) {
  final hasRating = reviewCount != null ? reviewCount > 0 : rating > 0;
  return hasRating ? rating.toStringAsFixed(1) : noRatingsLabel;
}

class Destination {
  const Destination({
    required this.id,
    required this.name,
    required this.type,
    required this.location,
    required this.description,
    required this.rating,
    required this.imageKey,
    required this.monthlyArrivals,
    required this.hasMayorPermit,
    required this.access,
    required this.latitude,
    required this.longitude,
    this.images = const [],
    this.reviewCount,
    this.yearlyArrivals = 0,
    this.startingPrice,
    this.priceUpTo,
  });

  final int id;
  final String name;
  final String type;
  final String location;
  final String description;
  final double rating;

  /// The lowest price a visitor pays, in pesos (`starting_price`). null when the server does not say (an older one) or nobody has set one:
  /// the screens then show nothing. It is never 0 by default; a real 0 is a price.
  final double? startingPrice;

  /// The top of a price range (`price_up_to`), read like [startingPrice]. Shown only when it is above the starting price.
  final double? priceUpTo;

  /// "₱1,500–₱2,000" for a range, "₱1,500" for one price; null when there is no starting price (see [formatPriceRange]).
  String? get priceLabel => formatPriceRange(startingPrice, priceUpTo);

  /// How many reviews the rating is the average of (`review_count`); null when the server does not say (an older one).
  final int? reviewCount;
  final String imageKey;

  /// People who arrived this MONTH (`monthly_arrivals`). It starts again at 0 every month, so no screen shows it as the destination's count.
  final int monthlyArrivals;

  /// People who arrived this calendar YEAR (`yearly_arrivals`): the count every card and the details show. 0 when the server does not send it.
  final int yearlyArrivals;
  final bool hasMayorPermit;
  final String access;
  final double latitude;
  final double longitude;
  final List<String> images;

  bool get hasCoordinates => latitude.abs() > 0.001 && longitude.abs() > 0.001;
  String get permitLabel =>
      hasMayorPermit ? 'Mayor\'s permit verified' : 'Permit not verified';
  String get visitorsLabel => yearlyArrivals > 0
      ? '${formatCount(yearlyArrivals)} visitor arrivals'
      : noArrivalsLabel;

  /// Whether there is a count to show on a card. With none, the card shows no count at all (it never shows something else in its place).
  bool get hasVisitors => yearlyArrivals > 0;

  /// The count as the pill of a card says it: "1 visitor", "12 visitors".
  String get visitorCountLabel => yearlyArrivals == 1 ? '1 visitor' : '${formatCount(yearlyArrivals)} visitors';

  /// The rating is the average of the reviews, so a destination with none has no rating to show: not "0.0".
  String get ratingLabel => ratingText(rating, reviewCount: reviewCount);

  factory Destination.fromJson(Map<String, dynamic> json) {
    final name = cleanDestinationName('${json['resort_name'] ?? 'Destination'}');
    final rawKey = '${json['image_key'] ?? ''}'.trim();
    final imageKey = rawKey.isNotEmpty ? rawKey : getImageKeyFromName(name);

    return Destination(
      id: jsonInt(json['resort_id']),
      name: name,
      type: '${json['type'] ?? 'Tourism Site'}',
      location: '${json['location'] ?? 'Mauban, Quezon'}',
      description: '${json['short_description'] ?? ''}',
      rating: jsonDouble(json['tourism_rating'], 4.5),
      reviewCount: json['review_count'] is num ? (json['review_count'] as num).toInt() : null,
      imageKey: imageKey,
      monthlyArrivals: jsonInt(json['monthly_arrivals']),
      yearlyArrivals: jsonInt(json['yearly_arrivals']),
      startingPrice: jsonPrice(json['starting_price']),
      priceUpTo: jsonPrice(json['price_up_to']),
      hasMayorPermit: jsonBool(json['with_mayors_permit']),
      access: '${json['access'] ?? ''}',
      latitude: jsonDouble(json['latitude'], 14.18),
      longitude: jsonDouble(json['longitude'], 121.73),
      images: json['images'] is List
          ? (json['images'] as List)
              .map((e) => '$e'.trim())
              .where((e) => e.isNotEmpty)
              .toList()
          : const [],
    );
  }

  static Destination placeholder() {
    return const Destination(
      id: 0,
      name: 'No destination loaded',
      type: 'Tourism Site',
      location: 'Mauban, Quezon',
      description: 'Connect to the web system to load ranked destinations.',
      rating: 0,
      imageKey: '',
      monthlyArrivals: 0,
      hasMayorPermit: false,
      access: '',
      latitude: 14.185,
      longitude: 121.731,
      images: [],
    );
  }
}

class RefItem {
  const RefItem({
    required this.id,
    required this.name,
    this.regionId,
    this.code = '',
    this.requiresCapacityFare,
    this.type = '',
  });

  final int id;
  final String name;
  final int? regionId;
  final String code;

  /// Countries only: "local" or "foreign", as the server types them.
  final String type;

  /// Boat types only: whether a booking on this boat takes a Boat Capacity and
  /// Fare. null = the server did not say, which is not the same as false.
  final bool? requiresCapacityFare;

  factory RefItem.fromJson(Map<String, dynamic> json) {
    final requires = json['requires_capacity_fare'];
    return RefItem(
      id: jsonInt(json['id']),
      name: '${json['name'] ?? ''}',
      regionId: jsonNullableInt(json['region_id']),
      code: '${json['code'] ?? ''}',
      requiresCapacityFare: requires is bool ? requires : null,
      type: '${json['type'] ?? ''}',
    );
  }

  @override
  bool operator ==(Object other) {
    return other is RefItem &&
        other.id == id &&
        other.regionId == regionId &&
        other.name == name &&
        other.requiresCapacityFare == requiresCapacityFare &&
        other.type == type;
  }

  @override
  int get hashCode =>
      Object.hash(id, regionId, name, requiresCapacityFare, type);
}

class BarangayItem {
  const BarangayItem({required this.id, required this.name});

  final int id;
  final String name;

  factory BarangayItem.fromJson(Map<String, dynamic> json) {
    return BarangayItem(id: jsonInt(json['id']), name: '${json['name'] ?? ''}');
  }
}

class AppNotification {
  const AppNotification({
    required this.id,
    required this.title,
    required this.message,
    required this.type,
    this.severity = 'info',
    this.createdAt,
    this.feedbackReference,
    this.passReference,
    this.passStatus,
  });

  /// The notice that one of the tourist's own passes changed: it was scanned on arrival (arrived) or it was cancelled (no_show). Made on the phone from the
  /// pass, only for a CHANGE that the app saw when it brought the pass up to date (see _MobileShellState._refreshPassStatuses); null for a pass in any other
  /// status (a pass that is still pending is no news). Its id has the status in it, so a pass that goes on from one to the other is a new notice.
  static AppNotification? passChanged(MobileVisitReceipt pass) {
    final resort = pass.destination.name;
    if (pass.status == 'arrived') {
      return AppNotification(
        id: 'pass-${pass.reference}-arrived',
        title: 'Your arrival was recorded',
        message: 'Your visit to $resort was scanned when you arrived.',
        type: 'pass',
        passReference: pass.reference,
        passStatus: 'arrived',
      );
    }
    if (pass.status == 'no_show') {
      return AppNotification(
        id: 'pass-${pass.reference}-no_show',
        title: 'Your visit was cancelled',
        message: 'Your visit to $resort on ${_dayLabel(pass.arrivalDate)} was marked cancelled.',
        type: 'pass',
        passReference: pass.reference,
        passStatus: 'no_show',
      );
    }
    return null;
  }

  static String _dayLabel(DateTime day) => '${day.day} ${_months[day.month - 1]} ${day.year}';

  /// The notice that the Tourism Office has answered one of the tourist's own reviews. It is made on the phone from the review it answers: its id has
  /// the answer in it (a changed answer is a new notice, a seen or removed one stays so), and it has no date (the server does not say when).
  factory AppNotification.replyTo(MobileFeedbackReceipt receipt) => AppNotification(
    id: 'reply-${receipt.reference}-${stableTextHash(receipt.reply.trim())}',
    title: 'The Tourism Office answered your review',
    message: 'Your review of ${receipt.destination.name} has a reply. Open it to read it.',
    type: 'reply',
    feedbackReference: receipt.reference,
  );

  final String id;
  final String title;
  final String message;
  final String type;

  /// For a notice that is an answer to a review: the reference (the number) of that review. Null for an advisory.
  final String? feedbackReference;
  bool get isReply => feedbackReference != null;

  /// For a notice that a pass changed: the survey ID (the reference) of that pass, and its new status (arrived or no_show). Null for any other notice.
  final String? passReference;
  final String? passStatus;
  bool get isPass => passReference != null;

  /// When the notice was written (`created_at`); null when the server did not say, or said something that is not a date.
  final DateTime? createdAt;

  /// How much it matters, as the Tourism Office chose it: `info`, `warning` or `critical` (`severity`). A notice without one, or with one this app does
  /// not know, is `info`.
  final String severity;

  /// The colour of the line down the side of a notice (the Tourism Office's Notifications): the status colours the app already has, not the brand colour.
  /// info: the blue [colorFor] gives any other notice; warning: [AppColors.amber]; critical: [AppColors.red].
  Color get severityColor {
    if (isPass) return passStatus == 'no_show' ? AppColors.red : AppColors.green; // the colours the pass status pills have
    if (severity == 'critical') return AppColors.red;
    if (severity == 'warning') return AppColors.amber;
    return Colors.blue;
  }

  /// The word for the weight, under the message: Info, Advisory, Urgent.
  String get severityLabel {
    if (isReply) return 'Reply';
    if (isPass) return 'Pass';
    if (severity == 'critical') return 'Urgent';
    if (severity == 'warning') return 'Advisory';
    return 'Info';
  }

  /// The colour of that word: the ink of the app, the same for the three (17.7:1 on the white box). The LINE carries the colour of the weight, not the
  /// word (the line of info is 3.1:1 and of warning 2.5:1 on white, too little for text).
  Color get severityTextColor => AppColors.ink;

  static const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  /// When it was written, in the words under the message, from [now]: "Just now" (under an hour), "Today", "Yesterday", "3 days ago" (under seven days),
  /// "2 Nov", and "28 Oct 2025" for another year. Null when there is no date: the page then shows no date at all.
  String? whenLabel(DateTime now) {
    final at = createdAt?.toLocal();
    if (at == null) return null;
    if (now.difference(at) < const Duration(hours: 1)) return 'Just now'; // (a date a little ahead of this clock is "just now" too)
    final days = DateTime.utc(now.year, now.month, now.day).difference(DateTime.utc(at.year, at.month, at.day)).inDays;
    if (days <= 0) return 'Today';
    if (days == 1) return 'Yesterday';
    if (days < 7) return '$days days ago';
    final day = '${at.day} ${_months[at.month - 1]}';
    return at.year == now.year ? day : '$day ${at.year}';
  }

  IconData get icon {
    if (type == 'reply') return Icons.reply_outlined;
    if (type == 'pass') return Icons.confirmation_number_outlined;
    if (type == 'approval') return Icons.verified_outlined;
    if (type == 'sanitation') return Icons.health_and_safety_outlined;
    if (type == 'tourism') return Icons.explore_outlined;
    return Icons.info_outline;
  }

  /// Only a tourism notification takes the app's brand colour; the others are
  /// status colours and stay fixed.
  Color colorFor(BuildContext context) {
    if (type == 'approval') return const Color(0xFF10B981);
    if (type == 'sanitation') return Colors.orange;
    if (type == 'tourism') return context.brand.primary;
    return Colors.blue;
  }

  factory AppNotification.fromJson(Map<String, dynamic> json) {
    return AppNotification(
      id: '${json['id'] ?? ''}',
      title: '${json['title'] ?? 'Notification'}',
      message: '${json['message'] ?? ''}',
      type: '${json['type'] ?? 'info'}',
      severity: '${json['severity'] ?? 'info'}',
      createdAt: DateTime.tryParse('${json['created_at'] ?? ''}'),
    );
  }

  static List<AppNotification> fallback() {
    return const [
      AppNotification(
        id: 'welcome',
        title: 'Welcome to Mauban',
        message:
            'Explore destinations, guides, maps, and registration services.',
        type: 'tourism',
      ),
      AppNotification(
        id: 'report',
        title: 'Community Report Available',
        message: 'Residents can submit sanitation concerns to the LGU.',
        type: 'sanitation',
      ),
    ];
  }
}

class MobileVisitReceipt {
  const MobileVisitReceipt({
    required this.reference,
    required this.destination,
    required this.arrivalDate,
    required this.totalVisitors,
    required this.status,
    required this.fullName,
    required this.contactNumber,
    required this.email,
    this.checkedInAt,
  });

  final String reference;
  final Destination destination;
  final DateTime arrivalDate;
  final int totalVisitors;

  /// pending, arrived or no_show. As the server said when the pass was made, until [withStatus] brings it up to date (see MobilePassStatus).
  final String status;
  final String fullName;
  final String contactNumber;
  final String email;

  /// When the tourist was scanned on arrival (the server's time, as it sent it); null until they are.
  final String? checkedInAt;
  String get displayStatus => statusLabel(status);

  /// The same pass with the status the server gave now.
  MobileVisitReceipt withStatus(String newStatus, String? newCheckedInAt) => MobileVisitReceipt(
    reference: reference,
    destination: destination,
    arrivalDate: arrivalDate,
    totalVisitors: totalVisitors,
    status: newStatus,
    fullName: fullName,
    contactNumber: contactNumber,
    email: email,
    checkedInAt: newCheckedInAt,
  );

  /// What is kept on the phone: the destination as its id and its NAME (the name is what a pass shows, and what is left if the destination is
  /// ever no longer in the bootstrap).
  Map<String, Object?> toStoredJson() => {
    'reference': reference,
    'destination_id': destination.id,
    'destination_name': destination.name,
    'arrival_date': arrivalDate.toIso8601String(),
    'total_visitors': totalVisitors,
    'status': status,
    'full_name': fullName,
    'contact_number': contactNumber,
    'email': email,
    'checked_in_at': checkedInAt,
  };

  /// A pass as it was kept; null when it is incomplete (no reference, no destination name or no date): it is left out, not guessed.
  static MobileVisitReceipt? fromStoredJson(Map<String, dynamic> json) {
    final reference = '${json['reference'] ?? ''}'.trim();
    final destinationName = '${json['destination_name'] ?? ''}'.trim();
    final arrival = DateTime.tryParse('${json['arrival_date'] ?? ''}');
    if (reference.isEmpty || destinationName.isEmpty || arrival == null) return null;
    return MobileVisitReceipt(
      reference: reference,
      destination: keptDestination(jsonInt(json['destination_id'], -1), destinationName),
      arrivalDate: arrival,
      totalVisitors: jsonInt(json['total_visitors'], 0),
      status: '${json['status'] ?? 'pending'}',
      fullName: '${json['full_name'] ?? ''}',
      contactNumber: '${json['contact_number'] ?? ''}',
      email: '${json['email'] ?? ''}',
      checkedInAt: cleanProfileValue('${json['checked_in_at'] ?? ''}'),
    );
  }

  /// The same pass with another destination object (the bootstrap's, once it is known).
  MobileVisitReceipt withDestination(Destination other) => MobileVisitReceipt(
    reference: reference,
    destination: other,
    arrivalDate: arrivalDate,
    totalVisitors: totalVisitors,
    status: status,
    fullName: fullName,
    contactNumber: contactNumber,
    email: email,
    checkedInAt: checkedInAt,
  );

  factory MobileVisitReceipt.fromResponse(
    Map<String, dynamic> json, {
    required Destination destination,
    required DateTime arrivalDate,
    required int totalVisitors,
  }) {
    return MobileVisitReceipt(
      reference: '${json['survey_id'] ?? 'Pending sync'}',
      destination: destination,
      arrivalDate: arrivalDate,
      totalVisitors: jsonInt(json['total_visitors'], totalVisitors),
      status: '${json['status'] ?? 'pending'}',
      fullName: '${json['full_name'] ?? ''}',
      contactNumber: '${json['contact_number'] ?? ''}',
      email: '${json['email'] ?? ''}',
    );
  }
}

/// Where a pass stands NOW, as the server says it (POST /mobile/tourism/records/status/): the status, when the tourist was checked in, and the
/// destination. The answer has no name, email or contact number.
class MobilePassStatus {
  const MobilePassStatus({required this.status, this.checkedInAt, this.destinationName = ''});

  final String status;
  final String? checkedInAt;
  final String destinationName;

  /// Null when the row has no status (it is not an answer to use).
  static MobilePassStatus? tryParse(Map<String, dynamic> json) {
    final status = '${json['status'] ?? ''}'.trim();
    if (status.isEmpty) return null;
    return MobilePassStatus(
      status: status,
      checkedInAt: cleanProfileValue('${json['checked_in_at'] ?? ''}'),
      destinationName: '${json['destination_name'] ?? ''}',
    );
  }
}

class MobileFeedbackReceipt {
  const MobileFeedbackReceipt({
    required this.reference,
    required this.destination,
    required this.reviewer,
    required this.rating,
    required this.message,
    required this.reply,
    required this.date,
    this.photos = const [],
    this.surveyId = '',
    this.contactNumber = '',
  });

  final String reference;
  final Destination destination;
  final String reviewer;
  final int rating;
  final String message;

  /// The Tourism Office's answer, as the server last said (empty until it has answered). Brought up to date when the app is opened, see MobileFeedbackReply.
  final String reply;
  final String date;
  final List<String> photos;

  /// The survey ID and the contact number of the pass this review was written with, kept so that the app can ask, with nothing typed, whether the office
  /// has answered it. EMPTY for a review kept before they were kept: such a review is never asked about (nobody is guessed to be its writer), and it
  /// shows what it always showed.
  final String surveyId;
  final String contactNumber;

  bool get canAskForReply => surveyId.trim().isNotEmpty && contactNumber.trim().isNotEmpty;

  Map<String, Object?> toStoredJson() => {
    'reference': reference,
    'destination_id': destination.id,
    'destination_name': destination.name,
    'reviewer': reviewer,
    'rating': rating,
    'message': message,
    'reply': reply,
    'date': date,
    'photos': photos,
    'survey_id': surveyId,
    'contact_number': contactNumber,
  };

  /// Feedback as it was kept; null when it is incomplete (no reference or no destination name): it is left out, not guessed.
  static MobileFeedbackReceipt? fromStoredJson(Map<String, dynamic> json) {
    final reference = '${json['reference'] ?? ''}'.trim();
    final destinationName = '${json['destination_name'] ?? ''}'.trim();
    if (reference.isEmpty || destinationName.isEmpty) return null;
    final rawPhotos = json['photos'];
    return MobileFeedbackReceipt(
      reference: reference,
      destination: keptDestination(jsonInt(json['destination_id'], -1), destinationName),
      reviewer: '${json['reviewer'] ?? ''}',
      rating: jsonInt(json['rating'], 5),
      message: '${json['message'] ?? ''}',
      reply: '${json['reply'] ?? ''}',
      date: '${json['date'] ?? ''}',
      photos: rawPhotos is List ? rawPhotos.map((e) => '$e'.trim()).where((e) => e.isNotEmpty).toList() : const [],
      surveyId: '${json['survey_id'] ?? ''}'.trim(),
      contactNumber: '${json['contact_number'] ?? ''}'.trim(),
    );
  }

  MobileFeedbackReceipt withDestination(Destination other) => MobileFeedbackReceipt(
    reference: reference,
    destination: other,
    reviewer: reviewer,
    rating: rating,
    message: message,
    reply: reply,
    date: date,
    photos: photos,
    surveyId: surveyId,
    contactNumber: contactNumber,
  );

  MobileFeedbackReceipt withReply(String newReply) => MobileFeedbackReceipt(
    reference: reference,
    destination: destination,
    reviewer: reviewer,
    rating: rating,
    message: message,
    reply: newReply,
    date: date,
    photos: photos,
    surveyId: surveyId,
    contactNumber: contactNumber,
  );

  factory MobileFeedbackReceipt.fromResponse(
    Map<String, dynamic> json, {
    required Destination destination,
    required String reviewer,
    required int rating,
    String surveyId = '',
    String contactNumber = '',
  }) {
    final rawPhotos = json['photos'];
    final List<String> photos = rawPhotos is List
        ? rawPhotos.map((e) => '$e'.trim()).where((e) => e.isNotEmpty).toList()
        : const [];

    return MobileFeedbackReceipt(
      reference: '${json['id'] ?? 'Pending sync'}',
      destination: destination,
      reviewer: '${json['reviewer'] ?? reviewer}',
      rating: jsonInt(json['rating'], rating),
      message: '${json['message'] ?? ''}',
      reply: '${json['reply'] ?? ''}',
      date: '${json['date'] ?? ''}',
      photos: photos,
      surveyId: surveyId.trim(),
      contactNumber: contactNumber.trim(),
    );
  }
}

/// What the server says now about one of the reviews written with a pass (POST /mobile/tourism/feedback/replies/): which review, where, and the
/// office's words ("" when it has not answered). Nothing else is in the answer.
class MobileFeedbackReply {
  const MobileFeedbackReply({required this.id, required this.destinationId, required this.reply});

  final int id;
  final int destinationId;
  final String reply;

  /// Null when the row is not understood (no id): it is left out, not guessed.
  static MobileFeedbackReply? tryParse(Map<String, dynamic> json) {
    final id = jsonInt(json['id'], -1);
    if (id < 0) return null;
    return MobileFeedbackReply(id: id, destinationId: jsonInt(json['destination_id'], -1), reply: '${json['reply'] ?? ''}');
  }
}

/// A short number made of a text, the same on every phone and every run (String.hashCode is not promised to be): it tells one answer of the office
/// from another, so that an answer that was CHANGED is a new notice.
int stableTextHash(String text) {
  var hash = 0x811c9dc5;
  for (final unit in text.codeUnits) {
    hash ^= unit;
    hash = (hash * 0x01000193) & 0xffffffff;
  }
  return hash;
}

class MobileSanitationReceipt {
  const MobileSanitationReceipt({
    required this.reference,
    required this.category,
    required this.barangay,
    required this.status,
    required this.statusLabel,
    required this.priority,
    required this.priorityLabel,
    required this.actionTaken,
    required this.reportedDate,
  });

  final String reference;
  final String category;
  final String barangay;
  final String status;
  final String statusLabel;
  final String priority;
  final String priorityLabel;
  final String actionTaken;
  final String reportedDate;

  factory MobileSanitationReceipt.fromResponse(
    Map<String, dynamic> json, {
    required String category,
    required String barangay,
  }) {
    return MobileSanitationReceipt.fromJson(
      json,
      fallbackCategory: category,
      fallbackBarangay: barangay,
    );
  }

  factory MobileSanitationReceipt.fromJson(
    Map<String, dynamic> json, {
    String fallbackCategory = 'Sanitation concern',
    String fallbackBarangay = 'Unspecified',
  }) {
    final status = '${json['status'] ?? 'pending'}';
    final priority = '${json['priority'] ?? 'medium'}';
    return MobileSanitationReceipt(
      reference: '${json['complaint_id'] ?? 'Pending sync'}',
      category: '${json['category'] ?? fallbackCategory}',
      barangay: '${json['barangay'] ?? fallbackBarangay}',
      status: status,
      statusLabel: '${json['status_label'] ?? sanitationStatusLabel(status)}',
      priority: priority,
      priorityLabel:
          '${json['priority_label'] ?? sanitationPriorityLabel(priority)}',
      actionTaken: '${json['action_taken'] ?? ''}',
      reportedDate: '${json['reported_date'] ?? ''}',
    );
  }
}

class SanitationReportDraft {
  const SanitationReportDraft({
    required this.id,
    required this.name,
    required this.contactNumber,
    required this.category,
    required this.priority,
    required this.barangay,
    required this.description,
    required this.latitude,
    required this.longitude,
    required this.isAnonymous,
    required this.createdAt,
    this.address = '',
  });

  final String id;
  final String name;
  final String contactNumber;
  final String category;
  final String priority;
  final String barangay;
  final String description;
  final String address;
  final String latitude;
  final String longitude;
  // Kept so drafts saved by older builds still load; new drafts are never anonymous.
  final bool isAnonymous;
  final String createdAt;

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'name': name,
      'contact_number': contactNumber,
      'category': category,
      'priority': priority,
      'barangay': barangay,
      'description': description,
      'address': address,
      'latitude': latitude,
      'longitude': longitude,
      'is_anonymous': isAnonymous,
      'created_at': createdAt,
    };
  }

  factory SanitationReportDraft.fromJson(Map<String, dynamic> json) {
    return SanitationReportDraft(
      id: '${json['id'] ?? DateTime.now().millisecondsSinceEpoch}',
      name: '${json['name'] ?? ''}',
      contactNumber: '${json['contact_number'] ?? ''}',
      category: '${json['category'] ?? sanitationReportCategories.first}',
      priority: '${json['priority'] ?? 'medium'}',
      barangay: '${json['barangay'] ?? ''}',
      description: '${json['description'] ?? ''}',
      address: '${json['address'] ?? ''}',
      latitude: '${json['latitude'] ?? ''}',
      longitude: '${json['longitude'] ?? ''}',
      isAnonymous: json['is_anonymous'] == true,
      createdAt: '${json['created_at'] ?? ''}',
    );
  }

  SanitationReportDraft copyWith({
    String? id,
    String? name,
    String? contactNumber,
    String? category,
    String? priority,
    String? barangay,
    String? description,
    String? address,
    String? latitude,
    String? longitude,
    bool? isAnonymous,
    String? createdAt,
  }) {
    return SanitationReportDraft(
      id: id ?? this.id,
      name: name ?? this.name,
      contactNumber: contactNumber ?? this.contactNumber,
      category: category ?? this.category,
      priority: priority ?? this.priority,
      barangay: barangay ?? this.barangay,
      description: description ?? this.description,
      address: address ?? this.address,
      latitude: latitude ?? this.latitude,
      longitude: longitude ?? this.longitude,
      isAnonymous: isAnonymous ?? this.isAnonymous,
      createdAt: createdAt ?? this.createdAt,
    );
  }
}

class SanitationDraftStore {
  const SanitationDraftStore._();

  static Future<List<SanitationReportDraft>> loadReports() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getStringList(sanitationReportDraftsKey) ?? [];
    return raw
        .map((item) {
          try {
            return SanitationReportDraft.fromJson(
              Map<String, dynamic>.from(jsonDecode(item) as Map),
            );
          } catch (_) {
            return null;
          }
        })
        .whereType<SanitationReportDraft>()
        .toList();
  }

  static Future<void> saveReports(List<SanitationReportDraft> drafts) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(
      sanitationReportDraftsKey,
      drafts.map((item) => jsonEncode(item.toJson())).toList(),
    );
  }

  static Future<void> upsertReport(SanitationReportDraft draft) async {
    final drafts = await loadReports();
    final index = drafts.indexWhere((item) => item.id == draft.id);
    if (index >= 0) {
      drafts[index] = draft;
    } else {
      drafts.insert(0, draft);
    }
    await saveReports(drafts);
  }

  static Future<void> removeReport(String id) async {
    final drafts = await loadReports();
    drafts.removeWhere((item) => item.id == id);
    await saveReports(drafts);
  }
}

class PermitVerificationResult {
  const PermitVerificationResult({
    required this.verified,
    required this.code,
    required this.establishment,
    required this.permitStatusLabel,
    required this.issuedDate,
    required this.expiryDate,
  });

  final bool verified;
  final String code;
  final SanitationEstablishment establishment;
  final String permitStatusLabel;
  final String issuedDate;
  final String expiryDate;

  factory PermitVerificationResult.fromJson(Map<String, dynamic> json) {
    final permit = Map<String, dynamic>.from(json['permit'] as Map? ?? {});
    final permitStatus = '${permit['permit_status'] ?? ''}';
    return PermitVerificationResult(
      verified: jsonBool(json['verified']),
      code: '${json['code'] ?? ''}',
      establishment: SanitationEstablishment.fromJson(
        Map<String, dynamic>.from(json['establishment'] as Map? ?? {}),
      ),
      permitStatusLabel:
          '${permit['permit_status_label'] ?? sanitationStatusLabel(permitStatus)}',
      issuedDate: '${permit['permit_issued_date'] ?? ''}',
      expiryDate: '${permit['permit_expiry_date'] ?? ''}',
    );
  }
}

class MobileSanitationInspectionReceipt {
  const MobileSanitationInspectionReceipt({
    required this.reference,
    required this.establishmentName,
    required this.inspectorName,
    required this.inspectionDate,
    required this.status,
  });

  final String reference;
  final String establishmentName;
  final String inspectorName;
  final String inspectionDate;
  final String status;

  factory MobileSanitationInspectionReceipt.fromResponse(
    Map<String, dynamic> json, {
    required SanitationEstablishment establishment,
    required String inspectorName,
    required String status,
    required String inspectionDate,
  }) {
    return MobileSanitationInspectionReceipt(
      reference: '${json['id'] ?? 'Saved'}',
      establishmentName:
          '${json['establishment_name'] ?? establishment.businessName}',
      inspectorName: '${json['inspector_name'] ?? inspectorName}',
      inspectionDate: '${json['inspection_date'] ?? inspectionDate}',
      status: '${json['status_after_inspection'] ?? status}',
    );
  }
}

class MobileHouseholdSurveyReceipt {
  const MobileHouseholdSurveyReceipt({
    required this.householdCode,
    required this.householdHead,
    required this.barangay,
    required this.status,
    required this.inspectionDate,
    required this.waterSource,
    required this.toiletType,
  });

  final String householdCode;
  final String householdHead;
  final String barangay;
  final String status;
  final String inspectionDate;
  final String waterSource;
  final String toiletType;

  factory MobileHouseholdSurveyReceipt.fromResponse(
    Map<String, dynamic> json, {
    required String head,
    required String barangay,
    required String waterSource,
    required String toiletType,
  }) {
    final now = DateTime.now();
    final dateStr = '${now.year}-${now.month.toString().padLeft(2, '0')}-${now.day.toString().padLeft(2, '0')}';
    return MobileHouseholdSurveyReceipt(
      householdCode: '${json['household_code'] ?? 'HH-SAVED'}',
      householdHead: head,
      barangay: barangay,
      status: householdComplianceStatus(json['status']),
      inspectionDate: dateStr,
      waterSource: waterSource,
      toiletType: toiletType,
    );
  }

  factory MobileHouseholdSurveyReceipt.fromRecord(HouseholdSanitationItem record) {
    return MobileHouseholdSurveyReceipt(
      householdCode: record.householdCode,
      householdHead: record.householdHead,
      barangay: record.barangay,
      status: record.status,
      inspectionDate: record.surveyDate,
      waterSource: '${record.surveyValues?['water_source'] ?? ''}',
      toiletType: record.sanitaryToiletType,
    );
  }
}

class IntroItem {
  const IntroItem({
    required this.icon,
    required this.title,
    required this.text,
    this.color,
  });

  final IconData icon;
  final String title;
  final String text;

  /// A fixed colour, or null to take the app's brand colour (the slide is
  /// declared `const`, before there is a theme to ask).
  final Color? color;

  Color colorOf(BuildContext context) => color ?? context.brand.primary;
}


Object? _freezeInspectionJson(Object? value) {
  if (value is Map) return Map<String, dynamic>.unmodifiable(value.map(
      (key, value) => MapEntry(key as String, _freezeInspectionJson(value))));
  if (value is List) return List<Object?>.unmodifiable(value.map(_freezeInspectionJson));
  return value;
}

int _inspectionId(Object? value) {
  if (value is! int || value <= 0) throw const FormatException('Invalid inspection identity.');
  return value;
}
String _inspectionString(Object? value) {
  if (value is! String) throw const FormatException('Invalid inspection text.');
  return value;
}
String _inspectionTimestamp(Object? value) {
  final text = _inspectionString(value);
  if (DateTime.tryParse(text) == null || !RegExp(r'(Z|[+-]\d{2}:\d{2})$').hasMatch(text)) {
    throw const FormatException('Invalid inspection timestamp.');
  }
  return text;
}

class InspectionStateRequirement {
  const InspectionStateRequirement(this.id, this.name, this.isComplied, this.fromBase, {this.note = ''});
  final int id;
  final String name;
  final bool isComplied, fromBase;

  /// The previous inspection's note for this requirement, when it may be carried forward.
  final String note;
}

class SanitationRequirementState {
  SanitationRequirementState.fromJson(Map<String, dynamic> json) {
    establishmentId = _inspectionId(json['establishment_id']);
    if (!json.containsKey('base_inspection_id')) throw const FormatException('Missing inspection base.');
    baseInspectionId = json['base_inspection_id'] == null ? null : _inspectionId(json['base_inspection_id']);
    baseInspectionDate = json['base_inspection_date'] as String?;
    if (json['zero_requirements'] is! bool || json['requirements'] is! List) {
      throw const FormatException('Invalid authoritative requirement state.');
    }
    zeroRequirements = json['zero_requirements'] as bool;
    final ids = <int>{};
    requirements = List.unmodifiable((json['requirements'] as List).map((raw) {
      if (raw is! Map || raw['is_complied'] is! bool || raw['from_base'] is! bool) {
        throw const FormatException('Invalid requirement observation.');
      }
      final id = _inspectionId(raw['requirement_id']);
      if (!ids.add(id)) throw const FormatException('Duplicate catalogue identity.');
      // An older server sends no `note`: absent or null is an empty note.
      final note = raw['note'] == null ? '' : _inspectionString(raw['note']);
      return InspectionStateRequirement(id, _inspectionString(raw['name']), raw['is_complied'] as bool,
          raw['from_base'] as bool, note: note);
    }));
    if (zeroRequirements != requirements.isEmpty) throw const FormatException('Inconsistent zero requirements.');
  }
  late final int establishmentId;
  late final int? baseInspectionId;
  late final String? baseInspectionDate;
  late final bool zeroRequirements;
  late final List<InspectionStateRequirement> requirements;
}

class SanitationInspectionRecord {
  SanitationInspectionRecord.fromJson(Map<String, dynamic> json) {
    id = _inspectionId(json['id']); establishmentId = _inspectionId(json['establishment']);
    if (json['is_draft'] is! bool || json['base_inspection_known_empty'] is! bool ||
        !json.containsKey('base_inspection_id') || json['checklist_items'] is! List) {
      throw const FormatException('Incomplete saved inspection contract.');
    }
    isDraft = json['is_draft'] as bool;
    status = _inspectionString(json['status_after_inspection']);
    if (!['good_standing','for_completion','violation','upcoming','no_permit','not_yet_inspected'].contains(status)) {
      throw const FormatException('Missing server inspection result.');
    }
    inspectionDate = _inspectionString(json['inspection_date']);
    if (DateTime.tryParse(inspectionDate) == null) throw const FormatException('Invalid inspection date.');
    createdAt = _inspectionTimestamp(json['created_at']);
    finalizedAt = json['finalized_at'] == null ? null : _inspectionTimestamp(json['finalized_at']);
    baseInspectionId = json['base_inspection_id'] == null ? null : _inspectionId(json['base_inspection_id']);
    baseInspectionKnownEmpty = json['base_inspection_known_empty'] as bool;
    if (baseInspectionId != null && baseInspectionKnownEmpty) throw const FormatException('Ambiguous inspection base.');
    final catalogue = json['expected_requirement_catalogue'];
    if (catalogue != null) {
      if (catalogue is! Map || catalogue['version'] != 1 || catalogue['requirements'] is! List) {
        throw const FormatException('Invalid saved catalogue.');
      }
      _inspectionId(catalogue['business_type_id']);
      if (!['sp','large'].contains(catalogue['permit_size'])) throw const FormatException('Invalid saved size.');
      final ids = <int>{};
      for (final row in catalogue['requirements'] as List) {
        if (row is! List || row.length != 3 || row[1] is! String || row[2] is! bool ||
            !ids.add(_inspectionId(row[0]))) throw const FormatException('Invalid catalogue row.');
      }
    }
    expectedRequirementCatalogue = _freezeInspectionJson(catalogue) as Map<String, dynamic>?;
    nextDueDate = json['next_due_date'] as String? ?? '';
    inspectorName = json['inspector_name'] as String? ?? '';
    findings = _inspectionString(json['findings']); remarks = _inspectionString(json['remarks']);
    // Display only: a missing or unusable value is no photo, never a broken record.
    final photo = json['photo_documentation'];
    photoDocumentation = photo is String ? photo.trim() : '';
    final rowIds = <int>{};
    checklistItems = List.unmodifiable((json['checklist_items'] as List).map((raw) {
      if (raw is! Map || raw['is_complied'] is! bool) throw const FormatException('Invalid saved observation.');
      final rowId = _inspectionId(raw['id']);
      if (!rowIds.add(rowId)) throw const FormatException('Duplicate saved row identity.');
      return InspectionChecklistDraft(_inspectionString(raw['requirement_name']), raw['is_complied'] as bool,
          id: rowId, notes: _inspectionString(raw['notes']));
    }));
  }
  late final int id, establishmentId;
  late final bool isDraft, baseInspectionKnownEmpty;
  late final int? baseInspectionId;
  late final String status, inspectionDate, createdAt, nextDueDate, inspectorName, findings, remarks;
  late final String photoDocumentation;
  late final String? finalizedAt;
  late final Map<String, dynamic>? expectedRequirementCatalogue;
  late final List<InspectionChecklistDraft> checklistItems;
  bool get baseKnown => baseInspectionId != null || baseInspectionKnownEmpty;
  /// Any General Findings, Follow-up Instructions or requirement note.
  bool get hasNotes => findings.isNotEmpty || remarks.isNotEmpty ||
      checklistItems.any((row) => row.notes.isNotEmpty);
}

int compareFinalizedSanitationInspections(SanitationInspectionRecord a, SanitationInspectionRecord b) {
  final date = b.inspectionDate.compareTo(a.inspectionDate);
  if (date != 0) return date;
  final time = DateTime.parse(b.finalizedAt ?? b.createdAt).compareTo(DateTime.parse(a.finalizedAt ?? a.createdAt));
  return time != 0 ? time : b.id.compareTo(a.id);
}
