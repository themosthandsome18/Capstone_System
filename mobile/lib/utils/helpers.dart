part of '../main.dart';

const apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'https://capstone-backend-stzr.onrender.com/api',
);

const appModule = String.fromEnvironment('APP_MODULE', defaultValue: 'tourism');
const sanitationReportDraftsKey = 'sanitation_report_drafts';
const staffAuthTokenKey = 'staff_auth_token';

/// Token-free invalidation signal. All staff credential writes use this boundary.
final staffSessionRevision = ValueNotifier<int>(0);

Future<bool> setStaffSessionToken(SharedPreferences prefs, String? token) {
  final previous = prefs.getString(staffAuthTokenKey);
  // SharedPreferences updates its in-process cache synchronously.
  final write = token == null
      ? prefs.remove(staffAuthTokenKey)
      : prefs.setString(staffAuthTokenKey, token);
  if (previous != token || token == null) {
    staffSessionRevision.value++;
  }
  return write;
}
const staffAuthRoleKey = 'staff_auth_role';
const staffAuthUsernameKey = 'staff_auth_username';
const establishmentDataKey = 'establishment_data';

String conciseError(Object error) {
  final message = error.toString().replaceFirst('Exception: ', '');
  return message.length > 160 ? '${message.substring(0, 160)}...' : message;
}

/// The nine Boat Capacity and Fare tiers written in the code, with the empty "Select capacity and fare" choice first: what the booking form offers ONLY when the
/// server gives no tiers (it failed, the key is missing, the list is empty, or every entry is broken; see BoatCapacityFares.choices). When the server gives
/// tiers, its list replaces these. The ONLY copy; equal to the seed of backend migration 0056 (test/boat_capacity_fares_test.dart).
const boatCapacityFareOptions = [
  '',
  '1-2 pax (One-Way P1500, Two-way P2000)',
  '3-4 pax (One-Way P2000, Two-way P2,500)',
  '5-6 pax (One-Way P2,500, Two-way P3,000)',
  '7-8 pax (One-Way P3,000, Two-way P3,500)',
  '9-10 pax (One-Way P3,500, Two-way P4,000)',
  '11-12 pax (One-Way P4,000, Two-way P4,500)',
  '13-14 pax (One-Way P4,500, Two-way P5,000)',
  '15-17 pax (One-Way P5,000, Two-way P5,500)',
  '18-20 pax (One-Way P5,500, Two-way P6,000)',
];

extension FirstOrNull<T> on Iterable<T> {
  T? get firstOrNull => isEmpty ? null : first;

  T? firstWhereOrNull(bool Function(T item) test) {
    for (final item in this) {
      if (test(item)) return item;
    }
    return null;
  }
}

List<T> parseList<T>(Object? value, T Function(Map<String, dynamic>) parser) {
  if (value is! List) return [];
  return value
      .whereType<Map>()
      .map((item) => parser(Map<String, dynamic>.from(item)))
      .toList();
}

int jsonInt(Object? value, [int fallback = 0]) {
  if (value is int) return value;
  return int.tryParse('$value') ?? fallback;
}

int? jsonNullableInt(Object? value) {
  if (value == null) return null;
  if (value is int) return value;
  return int.tryParse('$value');
}

bool jsonBool(Object? value, [bool fallback = false]) {
  if (value is bool) return value;
  final text = '$value'.toLowerCase().trim();
  if (text == 'true' || text == '1' || text == 'yes') return true;
  if (text == 'false' || text == '0' || text == 'no') return false;
  return fallback;
}

double jsonDouble(Object? value, [double fallback = 0]) {
  if (value is num) return value.toDouble();
  return double.tryParse('$value') ?? fallback;
}

/// A price in pesos from the server: a number, or a decimal as text ("1500.00"). Anything else, and anything below 0, is no price (null).
double? jsonPrice(Object? value) {
  final price = value is num ? value.toDouble() : (value is String ? double.tryParse(value.trim()) : null);
  if (price == null || price.isNaN || price.isInfinite || price < 0) return null;
  return price;
}

/// The price as every screen says it: "₱1,500–₱2,000" (en dash) for a range, "₱1,500" for one price, null with no starting price. The upper price
/// counts only when it is above the starting price; an upper price without a starting price is nothing.
String? formatPriceRange(double? start, double? upTo) {
  if (start == null) return null;
  if (upTo != null && upTo > start) return '${formatPeso(start)}–${formatPeso(upTo)}';
  return formatPeso(start);
}

/// "₱1,500"; with cents only when there are some: "₱1,500.50".
String formatPeso(double value) {
  final cents = (value * 100).round();
  final whole = formatCount(cents ~/ 100);
  final rest = cents % 100;
  return rest == 0 ? '₱$whole' : '₱$whole.${rest.toString().padLeft(2, '0')}';
}

LatLng? latLngFromText(String latitude, String longitude) {
  final lat = double.tryParse(latitude.trim());
  final lng = double.tryParse(longitude.trim());
  if (lat == null || lng == null) return null;
  if (lat.abs() < 0.001 || lng.abs() < 0.001) return null;
  return LatLng(lat, lng);
}

int clampInt(int value, int min, int max) {
  if (value < min) return min;
  if (value > max) return max;
  return value;
}

String imageAssetFor(String imageKey) {
  final cleanKey = imageKey.toLowerCase().trim();

  if (cleanKey.contains('aguho')) {
    return 'assets/destinations/Aguho Playa Beach Resort - Cagbalete.jpg';
  }
  if (cleanKey.contains('aquazul')) {
    return 'assets/destinations/Aquazul Hotel and Resort - Cagbalete.jpg';
  }
  if (cleanKey.contains('dona-choleng')) {
    return 'assets/destinations/Dona Choleng Camping Resort - Cagbalete.jpg';
  }
  if (cleanKey.contains('jovencio')) {
    return "assets/destinations/Jovencio's Resort Cagbalete.jpg";
  }
  if (cleanKey.contains('nino')) {
    return 'assets/destinations/MVT Sto. Nino Beach Resort - Cagbalete.jpg';
  }
  if (cleanKey.contains('nenita')) {
    return 'assets/destinations/Nenita Del Sol - Cagbalete.jpg';
  }
  if (cleanKey.contains('nilandingan')) {
    return 'assets/destinations/Nilandingan Cove Resort - Cagbalete.jpg';
  }
  if (cleanKey.contains('orlan')) {
    return 'assets/destinations/Orlan Beach Resort - Cagbalete.jpg';
  }
  if (cleanKey.contains('rio-del-sol')) {
    return 'assets/destinations/Rio Del Sol Beach Resort - Cagbalete.jpg';
  }
  if (cleanKey.contains('tent')) {
    return 'assets/destinations/Tent Place - Cagbalete.jpg';
  }
  if (cleanKey.contains('pinay')) {
    return 'assets/destinations/Tita Pinay Beach Resort - Cagbalete.png';
  }
  if (cleanKey.contains('cleofas')) {
    return 'assets/destinations/Villa Cleofas Cagbalete.webp';
  }
  if (cleanKey.contains('escaparde')) {
    return 'assets/destinations/Villa Escaparde Camping and Beach Resort.jpg';
  }
  if (cleanKey.contains('noe-beach') || cleanKey.contains('villa-noe')) {
    return 'assets/destinations/Villa Noe Beach- Cagbalete.jpg';
  }
  if (cleanKey.contains('pilarosa')) {
    return 'assets/destinations/Villa Pilarosa Beach Resort - Cagbalete.png';
  }

  // No exact match: the logo, which is neutral. (It used to pick one of four real resorts by the length of the key, so a destination
  // with no photo of its own showed the photo of ANOTHER resort.)
  return 'assets/tourism_logo.png';
}

/// Where the server's media lives: the address of the API without its "/api" (the media is at /media/, not at /api/media/).
String get serverOrigin => apiBaseUrl.replaceFirst(RegExp(r'/api/?$'), '').replaceFirst(RegExp(r'/$'), '');

/// A photo the server holds, as a whole URL, or null when [path] is not one (an asset name, blank). The server now sends whole URLs;
/// a bare "/media/..." (an older server) is made whole on the server's own address.
String? serverImageUrl(String path) {
  final text = path.trim();
  if (text.startsWith('http://') || text.startsWith('https://')) return text;
  if (text.startsWith('/media/')) return '$serverOrigin$text';
  return null;
}

/// The address of a photo of a review, whole: the server's whole URL, or a bare "/media/..." made whole on the server's own address (as
/// [serverImageUrl] does for a destination's photos); anything else on the API's address, as the review card always did. The card and the photo
/// viewer use this, so they ask for the same address.
String reviewPhotoUrl(String path) => serverImageUrl(path) ?? '$apiBaseUrl$path';

/// The first photo that was uploaded for a destination (one the server holds), or null when it has none.
String? uploadedImageUrl(Destination destination) {
  for (final path in destination.images) {
    final url = serverImageUrl(path);
    if (url != null) return url;
  }
  return null;
}

String isoDate(DateTime date) {
  return '${date.year.toString().padLeft(4, '0')}-${date.month.toString().padLeft(2, '0')}-${date.day.toString().padLeft(2, '0')}';
}

String shortDate(DateTime date) {
  return '${date.month}/${date.day}/${date.year}';
}

/// A record field as text, or null when it is missing or blank. A bare `??`
/// lets a blank value ('' or spaces) straight through, and a blank is what the
/// server sends for a field that was left empty.
String? presentText(Object? value) {
  final text = value?.toString().trim() ?? '';
  return text.isEmpty ? null : text;
}

/// A count from a record as an int, or null when it is missing, blank or not
/// a number. A real 0 stays 0: "none" is a value, "not there" is not.
int? presentCount(Object? value) {
  if (value is int) return value;
  if (value is num) return value.toInt();
  final text = presentText(value);
  return text == null ? null : int.tryParse(text);
}

/// The visitor counts of a tourist record, as (record key, label staff see).
const touristRecordCounts = [
  ('total_visitors', 'Total guests'),
  ('filipino_count', 'Filipino'),
  ('foreigner_count', 'Foreigner'),
  ('total_male', 'Male'),
  ('total_female', 'Female'),
  ('age_0_7', 'Age 0-7'),
  ('age_8_59', 'Age 8-59'),
  ('age_60_above', 'Age 60+'),
];

/// What staff are told when a record is saved with counts missing.
String missingCountsMessage(List<String> missing) =>
    'Enter the missing count${missing.length == 1 ? '' : 's'} '
    'before saving: ${missing.join(', ')}.';

/// A count that is never below 0 (the web's `toCount`, which also turns a
/// value that is not a number into 0: here the counts are already ints).
int _toCount(int value) => value < 0 ? 0 : value;

/// How many of the visitors pay the discounted entrance fee. This is the web's
/// `suggestedDiscountedCount` in frontend/src/tourism/utils/entranceFee.js, as
/// written there:
///
///   visitors   = filipino_count + foreigner_count
///   suggestion = age_0_7 + age_60_above + special_group_count
///   result     = min(suggestion, visitors)
///
/// Children aged 0-7, seniors aged 60+ and special needs; capped at the
/// visitors because one person can be both a senior and special needs and
/// would otherwise be counted twice. The web follows this number until staff
/// type their own; the app has no field for it, so it always sends this one,
/// and a mobile registration is charged the same as the same group on the web.
int suggestedDiscountedCount({
  required int filipino,
  required int foreigner,
  required int age0To7,
  required int age60Above,
  required int specialGroup,
}) {
  final visitors = _toCount(filipino) + _toCount(foreigner);
  final suggestion =
      _toCount(age0To7) + _toCount(age60Above) + _toCount(specialGroup);
  return suggestion < visitors ? suggestion : visitors;
}

/// Whether a record from this country must name a region and province. Only a
/// country typed "foreign" may leave them empty; anything else (local, no type,
/// an unknown type) keeps them required. This is the backend's rule
/// (`country_requires_location` in backend/api/models.py).
bool countryRequiresLocation(RefItem? country) => country?.type != 'foreign';

/// The Boat Capacity and Fare field is for the boat types whose row says so
/// (`requires_capacity_fare`), not for a boat with a particular name. It is
/// shown only when the boat is known to take one, as on the web
/// (frontend/src/tourism/utils/boatCapacityFare.js).
bool boatRequiresCapacityFare(RefItem? boatType) =>
    boatType?.requiresCapacityFare == true;

/// The fare to keep for a boat type: only a boat known to take one keeps it.
/// For any other (no fare, or the rule unknown) it is cleared, because the
/// field is not shown and a fare nobody can see must not be sent. (The web
/// clears only for a boat known to take none and keeps the fare when the rule
/// is unknown, because its field stays visible but disabled.)
String capacityFareForBoatType(RefItem? boatType, String fare) =>
    boatRequiresCapacityFare(boatType) ? fare : '';

String formatProperName(String? text) {
  if (text == null || text.trim().isEmpty) return '';
  return text.trim().split(RegExp(r'\s+')).map((word) {
    if (word.isEmpty) return '';
    return word[0].toUpperCase() + word.substring(1).toLowerCase();
  }).join(' ');
}

String? cleanProfileValue(String? value) {
  final trimmed = value?.trim() ?? '';
  return trimmed.isEmpty ? null : trimmed;
}

String cleanDestinationName(String value) {
  var cleaned = value.trim().replaceAll(RegExp(r'\s+'), ' ');
  while (cleaned.endsWith('(') || cleaned.endsWith('[')) {
    cleaned = cleaned.substring(0, cleaned.length - 1).trim();
  }
  return cleaned.isEmpty ? 'Unnamed Destination' : cleaned;
}

String boatCapacityFareLabel(String value) {
  return value.isEmpty ? 'Select capacity and fare' : value;
}

String statusLabel(String value) {
  switch (value) {
    case 'pending':
      return 'Pending';
    case 'arrived':
      return 'Arrived';
    case 'no_show':
      return 'Cancelled';
    default:
      return value.isEmpty ? 'Pending' : value;
  }
}

String sanitationPriorityLabel(String value) {
  switch (value) {
    case 'high':
      return 'Urgent';
    case 'medium':
      return 'Medium';
    case 'low':
      return 'Low';
    default:
      return value.isEmpty ? 'Medium' : value;
  }
}

String sanitationStatusLabel(String value) {
  switch (value) {
    case 'not_yet_inspected':
      return 'Not Yet Inspected';
    case 'good_standing':
      return 'Good Standing';
    case 'upcoming':
      return 'Upcoming';
    case 'for_completion':
      return 'For Completion';
    case 'violation':
      return 'Non-Compliant';
    case 'no_permit':
      return 'No Permit';
    case 'active':
      return 'Active';
    case 'renewal_due':
      return 'Renewal Due';
    case 'conditional':
      return 'Conditional';
    case 'suspended':
      return 'Suspended';
    case 'pending':
      return 'Pending';
    case 'investigating':
      return 'Under Investigation';
    case 'resolved':
      return 'Resolved';
    case 'rejected':
      return 'Rejected';
    case 'high':
      return 'High';
    case 'medium':
      return 'Medium';
    case 'low':
      return 'Low';
    default:
      return value.isEmpty ? 'Pending' : value;
  }
}

String permitStatusLabel(String value) => sanitationStatusLabel(value);

// Household status: the stored server value, shown exactly as the web shows it
// (HouseholdRecords.js labels, Sanitation_index.css .status-pill colours and the
// SanitaryGISMap.js household colours). The app never recomputes it.
String householdStatusLabel(String value) {
  switch (value) {
    case 'good_standing':
      return 'Good Standing';
    case 'for_completion':
      return 'For Compliance';
    case 'violation':
      return 'Needs Assistance';
    default:
      return 'Unknown status';
  }
}

/// Status-pill text colour (web `.status-pill`).
Color householdStatusColor(String value) {
  switch (value) {
    case 'good_standing':
      return const Color(0xFF08683F);
    case 'for_completion':
      return const Color(0xFFC2410C);
    case 'violation':
      return const Color(0xFFC92A2A);
    default:
      return const Color(0xFF475569);
  }
}

/// Status-pill background (web `.status-pill`).
Color householdStatusBackground(String value) {
  switch (value) {
    case 'good_standing':
      return const Color(0xFFBFE2D1);
    case 'for_completion':
      return const Color(0xFFFFD3AD);
    case 'violation':
      return const Color(0xFFFFC1C1);
    default:
      return const Color(0xFFF1F5F9);
  }
}

/// Status-pill border (web `.status-pill`).
Color householdStatusBorder(String value) {
  switch (value) {
    case 'good_standing':
      return const Color(0xFF86EFAC);
    case 'for_completion':
      return const Color(0xFFFCD34D);
    case 'violation':
      return const Color(0xFFFCA5A5);
    default:
      return const Color(0xFFCBD5E1);
  }
}

/// Map pin and legend colour (web GIS household markers).
Color householdMapStatusColor(String value) {
  switch (value) {
    case 'good_standing':
      return const Color(0xFF16A34A);
    case 'for_completion':
      return const Color(0xFFF59E0B);
    case 'violation':
      return const Color(0xFFDC2626);
    default:
      return const Color(0xFF64748B);
  }
}

Color sanitationStatusColor(String value) {
  switch (value) {
    // No inspection finding yet, so no compliance colour. Stated explicitly
    // rather than relying on the fallback below.
    case 'not_yet_inspected':
      return AppColors.muted;
    case 'good_standing':
    case 'active':
    case 'low':
    case 'resolved':
      return AppColors.green;
    case 'upcoming':
    case 'for_completion':
    case 'renewal_due':
    case 'conditional':
    case 'medium':
    case 'pending':
    case 'investigating':
      return const Color(0xffd59b00);
    case 'violation':
    case 'no_permit':
    case 'suspended':
    case 'high':
    case 'rejected':
      return Colors.red;
    default:
      return AppColors.muted;
  }
}

String formatCount(int value) {
  final text = value.toString();
  final buffer = StringBuffer();
  for (var index = 0; index < text.length; index += 1) {
    final remaining = text.length - index;
    buffer.write(text[index]);
    if (remaining > 1 && remaining % 3 == 1) buffer.write(',');
  }
  return buffer.toString();
}

String householdToiletLabel(String value) {
  switch (value) {
    case 'water_sealed':
      return 'Water-sealed';
    case 'pour_flush':
      return 'Pour-flush';
    case 'pit_latrine':
      return 'Pit latrine';
    case 'none':
      return 'No toilet facility';
    default:
      return value;
  }
}

String householdWaterLabel(String value) {
  switch (value) {
    case 'level_1':
      return 'Level 1';
    case 'level_2':
      return 'Level 2';
    case 'level_3':
      return 'Level 3';
    default:
      return value;
  }
}

String householdWasteLabel(String value) {
  switch (value) {
    case 'collected':
      return 'Collected by LGU';
    case 'composted':
      return 'Composted';
    case 'burned':
      return 'Burned';
    case 'dumped':
      return 'Dumped';
    default:
      return value;
  }
}

void showAppMessage(BuildContext context, String message) {
  ScaffoldMessenger.of(context).showSnackBar(
    SnackBar(content: Text(message.replaceFirst('Exception: ', ''))),
  );
}

Future<void> showSubmissionDialog(
  BuildContext context, {
  required String title,
  required String referenceLabel,
  required String referenceValue,
  required String message,
  List<String> details = const [],
}) {
  return showDialog<void>(
    context: context,
    builder: (context) => AlertDialog(
      icon: const Icon(Icons.check_circle, color: AppColors.green, size: 34),
      title: Text(title),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(message),
          const SizedBox(height: 14),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: const Color(0xffecfdf3),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: const Color(0xffb7e8c6)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  referenceLabel,
                  style: const TextStyle(color: AppColors.muted, fontSize: 12),
                ),
                const SizedBox(height: 4),
                Text(
                  referenceValue,
                  style: const TextStyle(
                    fontWeight: FontWeight.w900,
                    fontSize: 18,
                  ),
                ),
              ],
            ),
          ),
          if (details.isNotEmpty) ...[
            const SizedBox(height: 12),
            ...details.map(
              (detail) => Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Icon(
                      Icons.check_circle_outline,
                      color: AppColors.green,
                      size: 16,
                    ),
                    const SizedBox(width: 6),
                    Expanded(child: Text(detail)),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
      actions: [
        FilledButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Done'),
        ),
      ],
    ),
  );
}

String getImageKeyFromName(String name) {
  return name
      .toLowerCase()
      .replaceAll('mt.', 'mt')
      .replaceAll(RegExp(r'[^a-z0-9]+'), '-')
      .replaceAll(RegExp(r'^-|-$'), '');
}

/// The Contact Number is `+63` and exactly 10 digits, the same as the admin's
/// Add Record form. These take whatever was typed, pasted or filled in and
/// return only the 10 digits that go in the box.
const contactDigitCount = 10;
const contactCountryCode = '+63';

String contactDigits(String raw) {
  var text = raw.trim();
  if (text.startsWith(contactCountryCode)) {
    text = text.substring(contactCountryCode.length);
  } else if (text.startsWith('0')) {
    text = text.substring(1);
  }
  final digits = text.replaceAll(RegExp(r'\D'), '');
  return digits.length > contactDigitCount
      ? digits.substring(0, contactDigitCount)
      : digits;
}

/// What is sent and saved: `+63` and the 10 digits, e.g. `+639171234567`.
String contactWithCountryCode(String raw) =>
    '$contactCountryCode${contactDigits(raw)}';

const contactNumberLengthMessage =
    'Contact Number must be exactly 10 digits (after +63).';

class TenDigitContactFormatter extends TextInputFormatter {
  const TenDigitContactFormatter();

  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final digits = contactDigits(newValue.text);
    return TextEditingValue(
      text: digits,
      selection: TextSelection.collapsed(offset: digits.length),
    );
  }
}
