/// One line of the finalized-inspection requirement projection. The legacy
/// wire key [submitted] means observed compliance; null means not yet observed.
class OwnerRequirementItem {
  const OwnerRequirementItem({required this.name, required this.submitted, this.note});

  final String name;
  final bool? submitted;

  /// The inspector's note for this requirement from the current finalized
  /// inspection, exact text; null when there is none (or an older server).
  final String? note;

  /// Whether there is a note worth showing (blank text is not shown).
  bool get hasNote => note != null && note!.trim().isNotEmpty;

  factory OwnerRequirementItem.fromJson(Map<String, dynamic> json) {
    final submitted = json['submitted'];
    final note = json['note'];
    return OwnerRequirementItem(
      name: '${json['name'] ?? ''}',
      submitted: submitted is bool ? submitted : null,
      note: note is String ? note : null,
    );
  }
}

/// The result of the establishment's current finalized inspection, as the
/// server computed it (wire key `inspection_result`). Not the permit status.
class OwnerInspectionResult {
  const OwnerInspectionResult({
    required this.code,
    required this.label,
    required this.inspectionDate,
  });

  final String code;
  final String label;
  final String inspectionDate;

  /// Null unless every field is a non-empty string.
  static OwnerInspectionResult? tryParse(Object? json) {
    if (json is! Map) return null;
    final code = json['code'], label = json['label'], date = json['inspection_date'];
    if (code is! String || label is! String || date is! String) return null;
    if (code.trim().isEmpty || label.trim().isEmpty || date.trim().isEmpty) return null;
    return OwnerInspectionResult(code: code.trim(), label: label.trim(), inspectionDate: date.trim());
  }
}

/// The Establishment Portal answer (POST /mobile/sanitation/establishment-status/).
class OwnerPermitStatus {
  const OwnerPermitStatus({
    required this.businessName,
    required this.businessType,
    required this.barangay,
    required this.permitNumber,
    required this.permitStatus,
    required this.permitStatusLabel,
    required this.permitExpiryDate,
    required this.daysLeft,
    required this.isExpired,
    required this.renewalNotice,
    required this.expiredNotice,
    required this.suspendedNotice,
    required this.requirements,
    required this.requirementsNote,
    this.hasInspectionResult = false,
    this.inspectionResult,
  });

  final String businessName;
  final String businessType;
  final String barangay;
  final String? permitNumber;
  final String permitStatus;
  final String permitStatusLabel;
  final String? permitExpiryDate;
  final int? daysLeft;
  final bool isExpired;
  final String? renewalNotice;
  final String? expiredNotice;
  final String? suspendedNotice;
  final List<OwnerRequirementItem> requirements;
  final String? requirementsNote;

  /// False when the server sent no usable `inspection_result` (an older
  /// backend): the screen then hides the result card instead of guessing.
  final bool hasInspectionResult;

  /// Null with [hasInspectionResult] true: no finalized inspection yet.
  final OwnerInspectionResult? inspectionResult;

  factory OwnerPermitStatus.fromJson(Map<String, dynamic> json) {
    String? text(String key) {
      final value = json[key];
      if (value == null) return null;
      final trimmed = '$value'.trim();
      return trimmed.isEmpty ? null : trimmed;
    }

    final days = json['days_left'];
    final rawResult = json['inspection_result'];
    final result = OwnerInspectionResult.tryParse(rawResult);
    final hasResult = json.containsKey('inspection_result') && (rawResult == null || result != null);
    return OwnerPermitStatus(
      businessName: text('business_name') ?? '',
      businessType: text('business_type') ?? '',
      barangay: text('barangay') ?? '',
      permitNumber: text('permit_number'),
      permitStatus: text('permit_status') ?? '',
      permitStatusLabel: text('permit_status_label') ?? '',
      permitExpiryDate: text('permit_expiry_date'),
      daysLeft: days is int ? days : int.tryParse('${days ?? ''}'),
      isExpired: json['is_expired'] == true,
      renewalNotice: text('renewal_notice'),
      expiredNotice: text('expired_notice'),
      suspendedNotice: text('suspended_notice'),
      requirements: (json['requirements'] as List? ?? const [])
          .whereType<Map>()
          .map((item) => OwnerRequirementItem.fromJson(Map<String, dynamic>.from(item)))
          .toList(),
      requirementsNote: text('requirements_note'),
      hasInspectionResult: hasResult,
      inspectionResult: result,
    );
  }
}
