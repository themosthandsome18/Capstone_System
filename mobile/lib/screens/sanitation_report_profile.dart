part of '../main.dart';

/// Profile of one community report: its status and urgency, the photo evidence, what was reported
/// (and by whom: the NAME only) and where, the scheduled inspection and the action taken. It offers
/// Directions to the location and, while the report is open, "Mark as resolved".
///
/// The reporter's contact number is never shown: the staff app's report models never read it (see
/// [SanitationComplaintItem.fromJson]). The staff bootstrap rows carry no photo field, so
/// when [report] does not say whether it has photos, the page looks the report up in the staff
/// reports list in the background and discards the result on a staff-session change.
class SanitationReportProfilePage extends StatefulWidget {
  const SanitationReportProfilePage({
    super.key,
    required this.report,
    this.api,
    this.onResolved,
    this.location = const HouseholdLocationAdapter(),
    this.mapsLauncher,
  });

  /// Called after the server accepted "resolved", with the report as it now stands.
  final ValueChanged<SanitationComplaintItem>? onResolved;

  /// Device-location access for the directions page (a test gives a fake).
  final HouseholdLocationAdapter location;

  /// Opens Google Maps from the directions page (a test gives its own).
  final MapsLauncher? mapsLauncher;

  final SanitationComplaintItem report;

  /// Used only to look up photos the opening row did not carry. Null: no lookup.
  final TourismApi? api;

  @override
  State<SanitationReportProfilePage> createState() => _SanitationReportProfilePageState();
}

class _SanitationReportProfilePageState extends State<SanitationReportProfilePage> {
  late SanitationComplaintItem _item = widget.report;
  SharedPreferences? _prefs;
  String? _token;
  bool _photosLoading = false;
  bool _photosFailed = false;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    staffSessionRevision.addListener(_invalidate);
    if (_item.photoUrls == null && widget.api != null && _item.id != null) {
      _photosLoading = true;
      unawaited(_loadPhotos());
    }
  }

  @override
  void dispose() {
    staffSessionRevision.removeListener(_invalidate);
    _generation++;
    super.dispose();
  }

  /// A different staff account: nothing of this report stays on screen.
  void _invalidate() {
    if (!mounted) return;
    _generation++;
    if (ModalRoute.of(context)?.isCurrent ?? false) Navigator.of(context).pop();
  }

  Future<void> _loadPhotos() async {
    final generation = ++_generation;
    try {
      final prefs = await SharedPreferences.getInstance();
      if (!mounted || generation != _generation) return;
      _prefs = prefs;
      _token = prefs.getString(staffAuthTokenKey);
      if (_token == null || _token!.isEmpty) throw StateError('no session');
      final rows = await widget.api!.fetchSanitationMapReports(expectedSessionToken: _token!);
      if (!mounted || generation != _generation || _prefs?.getString(staffAuthTokenKey) != _token) return;
      final match = rows.where((row) => row.id == _item.id).firstOrNull?.details;
      setState(() {
        _photosLoading = false;
        _photosFailed = match == null;
        if (match != null) _item = match.withFallbacks(_item);
      });
    } catch (_) {
      if (!mounted || generation != _generation) return;
      setState(() {
        _photosLoading = false;
        _photosFailed = true;
      });
    }
  }

  /// "14:05" / "09:00:00" -> "2:05 PM" / "9:00 AM"; text that is already 12-hour, or not a time, is left as it is.
  static String time12(String raw) {
    final text = raw.trim();
    final match = RegExp(r'^(\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?$').firstMatch(text);
    if (match == null) return text;
    final hour = int.parse(match.group(1)!);
    final minute = match.group(2)!;
    if (hour > 23 || int.parse(minute) > 59) return text;
    final suffix = hour >= 12 ? 'PM' : 'AM';
    final shown = hour % 12 == 0 ? 12 : hour % 12;
    return '$shown:$minute $suffix';
  }

  Widget _section(IconData icon, String title, List<Widget> children, {Key? key}) => Card(
        key: key,
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(key: ValueKey('section-title-$title'), children: [
              Icon(icon, size: 18, color: AppColors.green),
              const SizedBox(width: 8),
              Expanded(child: Text(title, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15))),
            ]),
            const SizedBox(height: 12),
            ...children,
          ]),
        ),
      );

  Widget _muted(String text) => Text(text, style: const TextStyle(color: AppColors.muted));

  /// A small muted label over its value; the two are separate texts so each reads on its own.
  Widget _field(String label, String value, {Key? key}) => Padding(
        key: key,
        padding: const EdgeInsets.only(bottom: 10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: const TextStyle(color: AppColors.muted, fontSize: 12, fontWeight: FontWeight.w600)),
          const SizedBox(height: 2),
          Text(value, style: const TextStyle(fontSize: 14.5)),
        ]),
      );

  Color get _statusColor => switch (_item.status) {
        'pending' => AppColors.amber,
        'investigating' => Colors.blue,
        'resolved' => AppColors.green,
        _ => AppColors.muted,
      };

  Widget _header() {
    final urgent = _item.priorityTag == 'URGENT';
    return Card(
      key: const ValueKey('report-profile-header'),
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(_item.reference, style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 20)),
          const SizedBox(height: 4),
          Text(_item.category.trim().isEmpty ? '—' : _item.category,
              style: const TextStyle(color: AppColors.muted, fontSize: 14)),
          const SizedBox(height: 12),
          Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            StatusPill(text: _item.statusLabel, color: _statusColor),
            Container(
              key: const ValueKey('report-profile-urgency'),
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              decoration: BoxDecoration(
                color: urgent ? const Color(0xFFFCE8E6) : const Color(0xFFF1F4F3),
                borderRadius: BorderRadius.circular(16),
              ),
              child: Text(_item.priorityTag,
                  style: TextStyle(
                      fontWeight: FontWeight.w700,
                      fontSize: 12,
                      color: urgent ? const Color(0xFF9F2922) : AppColors.ink)),
            ),
          ]),
        ]),
      ),
    );
  }

  Widget _photos() {
    final urls = _item.photoUrls ?? const <String>[];
    // Photos: the Fix #5b section already is a wide card with its own caption ("Tap the photo to view it full screen.").
    if (!_photosLoading && urls.isNotEmpty) {
      return KeyedSubtree(
        key: const ValueKey('report-profile-photo-card'),
        child: Column(children: [
          for (final url in urls)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: KeyedSubtree(
                key: const ValueKey('report-profile-photos'),
                child: serverImageUrl(url) == null
                    ? _muted('A photo reference is recorded but cannot be displayed.')
                    : InspectionPhotoSection(stored: url),
              ),
            ),
        ]),
      );
    }
    return Card(
      key: const ValueKey('report-profile-photo-card'),
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: _photosLoading
            ? const Center(child: CircularProgressIndicator())
            : _item.photoUrls == null
                ? _muted(_photosFailed ? 'Photo evidence could not be loaded.' : 'Photo evidence is not available.')
                : _muted('No photo was attached to this report.'),
      ),
    );
  }

  /// Directions need a point the map would also draw: eligible, finite, in range and not the 0,0 placeholder.
  bool get _canDirect => _item.canMap;

  Widget _location() {
    final point = _item.canMap ? LatLng(_item.latitude!, _item.longitude!) : null;
    final reporter = _item.locationSource == 'reporter_provided';
    return _section(Icons.place_outlined, 'Location', [
      _field('Barangay', _item.barangay.trim().isEmpty ? '—' : _item.barangay),
      _field('Address', _item.locationAddress.trim().isEmpty ? '—' : _item.locationAddress),
      if (reporter)
        const Padding(
          padding: EdgeInsets.only(bottom: 10),
          child: Text('Reporter-provided location — not independently GPS-verified',
              key: ValueKey('report-profile-provenance'),
              style: TextStyle(color: AppColors.muted, fontSize: 12)),
        )
      else if (_item.locationSource == 'staff_provided')
        const Padding(
          padding: EdgeInsets.only(bottom: 10),
          child: Text('Staff-provided location — not independently GPS-verified',
              key: ValueKey('report-profile-provenance'),
              style: TextStyle(color: AppColors.muted, fontSize: 12)),
        ),
      if (point == null)
        _muted('No location recorded')
      else ...[
        KeyedSubtree(
          key: const ValueKey('report-profile-map'),
          child: SanitationOsmMapFrame(
            mapHeight: 200,
            borderRadius: 12,
            map: FlutterMap(
              options: MapOptions(
                initialCenter: point,
                initialZoom: 17,
                interactionOptions: const InteractionOptions(flags: InteractiveFlag.none),
              ),
              children: [
                TileLayer(
                  urlTemplate: sanitationOsmTileUrl,
                  userAgentPackageName: sanitationOsmUserAgentPackageName,
                ),
                MarkerLayer(markers: [
                  Marker(
                    point: point,
                    width: MapMarker.markerBox,
                    height: MapMarker.markerBox,
                    alignment: Alignment.topCenter,
                    // The report's id and status only: never the reporter.
                    child: Semantics(
                      label: '${_item.reference} — ${_item.statusLabel}',
                      child: Align(
                        alignment: Alignment.bottomCenter,
                        child: MegaphoneMarker(color: _statusColor),
                      ),
                    ),
                  ),
                ]),
              ],
            ),
          ),
        ),
        if (_canDirect) ...[
          const SizedBox(height: 12),
          FilledButton.icon(
            key: const ValueKey('report-profile-directions'),
            onPressed: () => Navigator.of(context).push<void>(MaterialPageRoute(
                builder: (_) => SanitationDirectionsPage(
                      reference: _item.reference,
                      destination: point,
                      statusColor: _statusColor,
                      location: widget.location,
                      launcher: widget.mapsLauncher,
                    ))),
            icon: const Icon(Icons.directions),
            label: const Text('Directions'),
          ),
        ],
      ],
    ], key: const ValueKey('report-profile-location'));
  }

  bool get _canResolve => widget.api != null && _item.id != null && _item.isActive;

  /// Asks first; on a yes, PATCHes "resolved" (with the optional note as the action taken) through
  /// the staff endpoint the web uses. A refusal stays in the dialog, in the server's own words.
  Future<void> _resolve() async {
    final note = TextEditingController();
    var saving = false;
    String? error;
    final done = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => StatefulBuilder(builder: (dialogContext, setDialog) {
        Future<void> submit() async {
          setDialog(() {
            saving = true;
            error = null;
          });
          try {
            final prefs = await SharedPreferences.getInstance();
            final token = prefs.getString(staffAuthTokenKey);
            if (token == null || token.isEmpty) {
              throw const ApiException(statusCode: 401, message: 'Your staff session has ended. Sign in again.');
            }
            final typed = note.text.trim();
            final existing = _item.actionTaken.trim();
            // The server has one action-taken field: a new note is added after what is already there, never over it.
            final combined = typed.isEmpty ? null : (existing.isEmpty ? typed : '$existing\n$typed');
            await widget.api!.resolveSanitationComplaint(_item.id!, actionTaken: combined, expectedSessionToken: token);
            if (!mounted) return;
            final updated = _item.asResolved(actionTaken: combined);
            setState(() => _item = updated);
            widget.onResolved?.call(updated);
            if (dialogContext.mounted) Navigator.of(dialogContext).pop(true);
          } catch (caught) {
            if (!dialogContext.mounted) return;
            setDialog(() {
              saving = false;
              error = caught is ApiException
                  ? caught.message
                  : 'Could not reach the server. Check the connection and try again.';
            });
          }
        }

        return AlertDialog(
          key: const ValueKey('report-resolve-dialog'),
          title: const Text('Mark as resolved?'),
          content: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${_item.reference} will leave the active community reports and your assigned list.'),
              const SizedBox(height: 12),
              TextField(
                key: const ValueKey('report-resolve-note'),
                controller: note,
                enabled: !saving,
                minLines: 2,
                maxLines: 4,
                textCapitalization: TextCapitalization.sentences,
                decoration: const InputDecoration(
                  labelText: 'Resolution note (optional)',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 8),
              const Text(
                'This note is added to Action taken and is visible to the reporter in the public report lookup. Do not include private information.',
                key: ValueKey('report-resolve-note-helper'),
                style: TextStyle(color: AppColors.muted, fontSize: 12),
              ),
              if (error != null) ...[
                const SizedBox(height: 10),
                Text(error!, key: const ValueKey('report-resolve-error'), style: const TextStyle(color: Color(0xFF9F2922))),
              ],
            ]),
          ),
          actions: [
            TextButton(
              key: const ValueKey('report-resolve-cancel'),
              onPressed: saving ? null : () => Navigator.of(dialogContext).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              key: const ValueKey('report-resolve-confirm'),
              onPressed: saving ? null : submit,
              child: saving
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Text('Mark as resolved'),
            ),
          ],
        );
      }),
    );
    // The note's controller is left to the garbage collector: the dialog is still animating out here, and it has no listeners to release.
    if (done == true && mounted) showAppMessage(context, 'Report marked as resolved.');
  }

  @override
  Widget build(BuildContext context) {
    final reported = [_item.reportedDate, _item.reportedTime].where((p) => p.trim().isNotEmpty).join(' · ');
    final hasSchedule = _item.scheduledDate.trim().isNotEmpty ||
        _item.scheduledTime.trim().isNotEmpty ||
        _item.assignedInspector.trim().isNotEmpty ||
        _item.scheduleNote.trim().isNotEmpty;
    final reporterName = _item.reporterName.trim();
    return FormPageScaffold(
      key: const ValueKey('report-profile'),
      title: 'Community Report',
      subtitle: 'Sanitation complaint',
      leading: IconButton(
        icon: const Icon(Icons.arrow_back),
        tooltip: 'Back',
        onPressed: () => Navigator.of(context).maybePop(),
      ),
      children: [
        _header(),
        _photos(),
        _section(Icons.description_outlined, 'Report details', [
          // The reporter's NAME only. The contact number is never read, let alone shown.
          _field('Reported by', reporterName.isNotEmpty ? reporterName : (_photosLoading ? 'Loading…' : 'Not provided'),
              key: const ValueKey('report-profile-reporter')),
          _field('Reported', reported.isEmpty ? '—' : reported),
          if (_item.establishmentName.trim().isNotEmpty) _field('Establishment', _item.establishmentName),
          _field('Description', _item.description.trim().isEmpty ? '—' : _item.description),
        ], key: const ValueKey('report-profile-details')),
        _location(),
        if (hasSchedule)
          _section(Icons.event_outlined, 'Scheduled inspection', [
            _field('Date', _item.scheduledDate.trim().isEmpty ? '—' : _item.scheduledDate),
            _field('Time', _item.scheduledTime.trim().isEmpty ? '—' : time12(_item.scheduledTime)),
            _field('Inspector', _item.assignedInspector.trim().isEmpty ? '—' : _item.assignedInspector),
            if (_item.scheduleNote.trim().isNotEmpty) _field('Note', _item.scheduleNote),
          ], key: const ValueKey('report-profile-schedule')),
        if (_item.actionTaken.trim().isNotEmpty)
          _section(Icons.task_alt_outlined, 'Action taken', [Text(_item.actionTaken)],
              key: const ValueKey('report-profile-action')),
        if (_canResolve)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: FilledButton.icon(
              key: const ValueKey('report-profile-resolve'),
              onPressed: _resolve,
              icon: const Icon(Icons.check_circle_outline),
              label: const Text('Mark as resolved'),
            ),
          ),
      ],
    );
  }
}
