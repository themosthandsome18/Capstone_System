/// Trimmed, upper-case and without spaces; dashes stay (the server accepts
/// the code with or without them).
String normalizeOwnerTrackingCode(String value) =>
    value.trim().toUpperCase().replaceAll(RegExp(r'\s+'), '');

/// The tracking-code alphabet: digits and capitals without 0/O, 1/I and L.
/// Must match ALPHABET in backend/api/services/tracking_codes.py.
const ownerTrackingCodeAlphabet = '23456789ABCDEFGHJKMNPQRSTUVWXYZ';

final _scannedTrackingCode = RegExp(
  '^MBN([$ownerTrackingCodeAlphabet]{4})([$ownerTrackingCodeAlphabet]{4})\$',
);

/// The tracking code read from a printout's QR (payload: the plain code,
/// e.g. "MBN-7KQ4-XP2M"), as "MBN-XXXX-XXXX", or null when the QR is
/// anything else (a URL, JSON, a permit number, look-alike characters...).
/// Case, spaces and dashes do not matter; the MBN prefix is required.
String? parseOwnerTrackingCodeQr(String? raw) {
  if (raw == null || raw.length > 40) return null;
  final compact = raw.trim().toUpperCase().replaceAll(RegExp(r'[\s-]+'), '');
  final match = _scannedTrackingCode.firstMatch(compact);
  return match == null ? null : 'MBN-${match[1]}-${match[2]}';
}

const _ownerMonths = [
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
];

/// "Nov 11, 2026", or null when the ISO date is missing or unreadable.
String? ownerDateText(String? isoDate) {
  final date = isoDate == null ? null : DateTime.tryParse(isoDate);
  if (date == null) return null;
  return '${_ownerMonths[date.month - 1]} ${date.day}, ${date.year}';
}

/// "Nov 11, 2026 · 45 days", or "No date" without an expiry date.
String ownerExpiryText(String? isoDate, int? daysLeft) {
  final dateText = ownerDateText(isoDate);
  if (dateText == null) return 'No date';
  if (daysLeft == null) return dateText;
  if (daysLeft == 0) return '$dateText · today';
  if (daysLeft < 0) return '$dateText · ${_days(-daysLeft)} ago';
  return '$dateText · ${_days(daysLeft)}';
}

String _days(int count) => count == 1 ? '1 day' : '$count days';
