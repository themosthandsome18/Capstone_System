part of '../main.dart';

/// The details of a tapped household pin, over the lower part of the GIS map: the key facts and a
/// small house photo. Only the selected household's photo is read. Tapping the card opens the
/// Household Profile. The map closes the card on a staff-session change.
class HouseholdMapCard extends StatefulWidget {
  const HouseholdMapCard({
    super.key,
    required this.api,
    required this.household,
    required this.onOpen,
    required this.onClose,
    this.onSessionError,
  });

  final TourismApi api;
  final HouseholdSanitationItem household;
  final VoidCallback onOpen;
  final VoidCallback onClose;

  /// A rejected sign-in, for the staff shell to handle.
  final ValueChanged<ApiException>? onSessionError;

  @override
  State<HouseholdMapCard> createState() => _HouseholdMapCardState();
}

class _HouseholdMapCardState extends State<HouseholdMapCard> {
  Uint8List? _photo;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _loadPhoto();
  }

  @override
  void dispose() {
    _photo = null;
    super.dispose();
  }

  Future<void> _loadPhoto() async {
    final id = widget.household.surveyValues?['id'];
    // Held now: a rejected sign-in closes the card before the error is handled.
    final onSessionError = widget.onSessionError;
    Uint8List? photo;
    try {
      final prefs = await SharedPreferences.getInstance();
      final token = prefs.getString(staffAuthTokenKey);
      if (!mounted) return;
      if (id is int && id > 0 && token != null && token.isNotEmpty) {
        photo = await widget.api.fetchHouseholdFrontPhoto(id, expectedSessionToken: token);
        if (prefs.getString(staffAuthTokenKey) != token) photo = null;
      }
    } catch (error) {
      // The card may already be gone: a rejected sign-in clears the session, which closes it.
      if (error is ApiException && error.isUnauthorized) onSessionError?.call(error);
    }
    if (!mounted) return;
    setState(() {
      _photo = photo;
      _loading = false;
    });
  }

  Widget _thumbnail() {
    final placeholder = Container(
      key: const ValueKey('household-map-card-placeholder'),
      color: AppColors.canvas,
      alignment: Alignment.center,
      child: Icon(Icons.home_outlined,
          color: AppColors.deepGreen, semanticLabel: _loading ? 'Loading house photo' : 'No house photo'),
    );
    return ClipRRect(
      borderRadius: BorderRadius.circular(10),
      child: SizedBox(
        width: 76,
        height: 76,
        child: _photo == null
            ? placeholder
            : Image.memory(_photo!,
                fit: BoxFit.cover,
                semanticLabel: 'House photo thumbnail',
                errorBuilder: (_, _, _) => placeholder),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.household;
    final values = item.surveyValues ?? const <String, dynamic>{};
    final male = values['male_count'], female = values['female_count'];
    String dash(String value) => value.trim().isEmpty ? '—' : value.trim();
    const muted = TextStyle(color: AppColors.muted, fontSize: 12.5);
    return Material(
      key: const ValueKey('household-map-card'),
      elevation: 6,
      color: Colors.white,
      borderRadius: BorderRadius.circular(14),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxHeight: 230),
        child: SingleChildScrollView(
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(
              child: InkWell(
                key: const ValueKey('household-map-card-open'),
                borderRadius: BorderRadius.circular(14),
                onTap: widget.onOpen,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(12, 12, 4, 12),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    _thumbnail(),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Text(item.householdHead,
                            style: const TextStyle(fontWeight: FontWeight.w900, color: AppColors.ink)),
                        const SizedBox(height: 4),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                          decoration: BoxDecoration(
                            color: householdStatusBackground(item.status),
                            border: Border.all(color: householdStatusBorder(item.status)),
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Text(householdStatusLabel(item.status),
                              style: TextStyle(
                                  color: householdStatusColor(item.status), fontWeight: FontWeight.w700, fontSize: 12)),
                        ),
                        const SizedBox(height: 4),
                        Text(dash(item.barangay), style: muted),
                        Text('House No. ${dash(item.houseNumber)}', style: muted),
                        Text('Members: ${male is int && female is int ? male + female : '—'}', style: muted),
                        Text('Last survey: ${dash(item.surveyDate)}', style: muted),
                        const SizedBox(height: 4),
                        const Text('View profile ›',
                            style: TextStyle(color: AppColors.deepGreen, fontWeight: FontWeight.w700, fontSize: 12.5)),
                      ]),
                    ),
                  ]),
                ),
              ),
            ),
            IconButton(tooltip: 'Close details', onPressed: widget.onClose, icon: const Icon(Icons.close)),
          ]),
        ),
      ),
    );
  }
}
