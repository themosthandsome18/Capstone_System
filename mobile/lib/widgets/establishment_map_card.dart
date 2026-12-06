part of '../main.dart';

/// The details of a tapped building pin, over the lower part of the GIS map: the key facts, the next
/// inspection and a small front photo. Only the selected establishment's photo and inspections are
/// read. Tapping the card opens the Establishment Profile. The map closes the card on a staff-session change.
class EstablishmentMapCard extends StatefulWidget {
  const EstablishmentMapCard({
    super.key,
    required this.api,
    required this.establishment,
    required this.onOpen,
    required this.onClose,
    this.onSessionError,
  });

  final TourismApi api;
  final SanitationEstablishment establishment;
  final VoidCallback onOpen;
  final VoidCallback onClose;

  /// A rejected sign-in, for the staff shell to handle.
  final ValueChanged<ApiException>? onSessionError;

  @override
  State<EstablishmentMapCard> createState() => _EstablishmentMapCardState();
}

class _EstablishmentMapCardState extends State<EstablishmentMapCard> {
  Uint8List? _photo;
  bool _loading = true;
  String? _next;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _photo = null;
    super.dispose();
  }

  Future<void> _load() async {
    final id = widget.establishment.id;
    // Held now: a rejected sign-in closes the card before the error is handled.
    final onSessionError = widget.onSessionError;
    Uint8List? photo;
    String? next;
    try {
      final prefs = await SharedPreferences.getInstance();
      final token = prefs.getString(staffAuthTokenKey);
      if (!mounted) return;
      if (id > 0 && token != null && token.isNotEmpty) {
        try {
          photo = await widget.api.fetchEstablishmentFrontPhoto(id, expectedSessionToken: token);
        } catch (error) {
          if (error is ApiException && error.isUnauthorized) rethrow;
        }
        final rows = await widget.api.fetchSanitationInspections(id, expectedSessionToken: token);
        final finalized = rows.where((row) => !row.isDraft).toList()..sort(compareFinalizedSanitationInspections);
        next = finalized.firstOrNull?.nextDueDate;
        if (prefs.getString(staffAuthTokenKey) != token) {
          photo = null;
          next = null;
        }
      }
    } catch (error) {
      // The card may already be gone: a rejected sign-in clears the session, which closes it.
      if (error is ApiException && error.isUnauthorized) onSessionError?.call(error);
    }
    if (!mounted) return;
    setState(() {
      _photo = photo;
      _next = next;
      _loading = false;
    });
  }

  Widget _thumbnail() {
    final placeholder = Container(
      key: const ValueKey('establishment-map-card-placeholder'),
      color: AppColors.canvas,
      alignment: Alignment.center,
      child: Icon(Icons.apartment_outlined,
          color: AppColors.deepGreen, semanticLabel: _loading ? 'Loading front photo' : 'No front photo'),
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
                semanticLabel: 'Front photo thumbnail',
                errorBuilder: (_, _, _) => placeholder),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.establishment;
    final status = sanitationEstablishmentMapStatus(item.complianceStatus);
    String dash(String? value) => value == null || value.trim().isEmpty ? '—' : value.trim();
    const muted = TextStyle(color: AppColors.muted, fontSize: 12.5);
    return Material(
      key: const ValueKey('establishment-map-card'),
      elevation: 6,
      color: Colors.white,
      borderRadius: BorderRadius.circular(14),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxHeight: 230),
        child: SingleChildScrollView(
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(
              child: InkWell(
                key: const ValueKey('establishment-map-card-open'),
                borderRadius: BorderRadius.circular(14),
                onTap: widget.onOpen,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(12, 12, 4, 12),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    _thumbnail(),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Text(item.businessName,
                            style: const TextStyle(fontWeight: FontWeight.w900, color: AppColors.ink)),
                        const SizedBox(height: 4),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                          decoration: BoxDecoration(
                            color: status.color.withValues(alpha: 0.14),
                            border: Border.all(color: status.color.withValues(alpha: 0.5)),
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Text(status.label,
                              style: TextStyle(color: status.color, fontWeight: FontWeight.w700, fontSize: 12)),
                        ),
                        const SizedBox(height: 4),
                        Text(dash(item.businessTypeName), style: muted),
                        Text(dash(item.barangay), style: muted),
                        Text('Next inspection: ${_loading ? '…' : dash(_next)}', style: muted),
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
