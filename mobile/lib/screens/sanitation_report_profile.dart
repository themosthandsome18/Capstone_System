part of '../main.dart';

/// Read-only profile of one community report: its status and urgency, the photo evidence, what was
/// reported and where, the scheduled inspection and the action taken. It offers no action.
///
/// The reporter's name and contact number are NOT shown: the staff app's report models never read
/// them (see [SanitationComplaintItem.fromJson]). The staff bootstrap rows carry no photo field, so
/// when [report] does not say whether it has photos, the page looks the report up in the staff
/// reports list in the background and discards the result on a staff-session change.
class SanitationReportProfilePage extends StatefulWidget {
  const SanitationReportProfilePage({super.key, required this.report, this.api});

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

  Widget _card(String title, List<Widget> children, {Key? key}) => Card(
        key: key,
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(title, style: const TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 10),
            ...children,
          ]),
        ),
      );

  Widget _muted(String text) => Text(text, style: const TextStyle(color: AppColors.muted));

  Widget _field(String label, String value) => Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Text.rich(TextSpan(children: [
          TextSpan(text: '$label: ', style: const TextStyle(fontWeight: FontWeight.w700)),
          TextSpan(text: value),
        ])),
      );

  Color get _pinColor => switch (_item.status) {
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
          Text(_item.reference, style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 18)),
          const SizedBox(height: 10),
          Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            StatusPill(text: _item.statusLabel),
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
                      color: urgent ? const Color(0xFF9F2922) : AppColors.ink)),
            ),
          ]),
        ]),
      ),
    );
  }

  Widget _photos() {
    final urls = _item.photoUrls ?? const <String>[];
    return _card('Photo evidence', [
      if (_photosLoading)
        const Center(child: Padding(padding: EdgeInsets.all(8), child: CircularProgressIndicator()))
      else if (_item.photoUrls == null)
        _muted(_photosFailed ? 'Photo evidence could not be loaded.' : 'Photo evidence is not available.')
      else if (urls.isEmpty)
        _muted('No photo was attached to this report.')
      else
        for (final url in urls)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            // The Fix #5b viewer: a tap opens the photo full screen; a photo that fails shows its placeholder.
            child: serverImageUrl(url) == null
                ? _muted('A photo reference is recorded but cannot be displayed.')
                : InspectionPhotoSection(stored: url),
          ),
    ], key: const ValueKey('report-profile-photos'));
  }

  Widget _location() {
    final point = _item.canMap ? LatLng(_item.latitude!, _item.longitude!) : null;
    final reporter = _item.locationSource == 'reporter_provided';
    return _card('Location', [
      _field('Barangay', _item.barangay.trim().isEmpty ? '—' : _item.barangay),
      _field('Address', _item.locationAddress.trim().isEmpty ? '—' : _item.locationAddress),
      if (reporter)
        const Text('Reporter-provided location — not independently GPS-verified',
            key: ValueKey('report-profile-provenance'),
            style: TextStyle(color: AppColors.muted, fontSize: 12))
      else if (_item.locationSource == 'staff_provided')
        const Text('Staff-provided location — not independently GPS-verified',
            key: ValueKey('report-profile-provenance'),
            style: TextStyle(color: AppColors.muted, fontSize: 12)),
      const SizedBox(height: 10),
      if (point == null)
        _muted('No location recorded')
      else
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
                    child: Semantics(
                      label: '${_item.reference} — ${_item.statusLabel}',
                      child: Align(
                        alignment: Alignment.bottomCenter,
                        child: MegaphoneMarker(color: _pinColor),
                      ),
                    ),
                  ),
                ]),
              ],
            ),
          ),
        ),
    ], key: const ValueKey('report-profile-location'));
  }

  @override
  Widget build(BuildContext context) {
    final reported = [_item.reportedDate, _item.reportedTime].where((p) => p.trim().isNotEmpty).join(' · ');
    final hasSchedule = _item.scheduledDate.trim().isNotEmpty ||
        _item.scheduledTime.trim().isNotEmpty ||
        _item.assignedInspector.trim().isNotEmpty ||
        _item.scheduleNote.trim().isNotEmpty;
    return FormPageScaffold(
      key: const ValueKey('report-profile'),
      title: 'Community Report',
      subtitle: _item.reference,
      leading: IconButton(
        icon: const Icon(Icons.arrow_back),
        tooltip: 'Back',
        onPressed: () => Navigator.of(context).maybePop(),
      ),
      children: [
        _header(),
        _photos(),
        _card('Report', [
          _field('Category', _item.category.trim().isEmpty ? '—' : _item.category),
          _field('Reported', reported.isEmpty ? '—' : reported),
          if (_item.establishmentName.trim().isNotEmpty) _field('Establishment', _item.establishmentName),
          const SizedBox(height: 4),
          const Text('Description', style: TextStyle(fontWeight: FontWeight.w700)),
          const SizedBox(height: 4),
          Text(_item.description.trim().isEmpty ? '—' : _item.description),
        ], key: const ValueKey('report-profile-details')),
        _location(),
        if (hasSchedule)
          _card('Scheduled inspection', [
            _field('Date', _item.scheduledDate.trim().isEmpty ? '—' : _item.scheduledDate),
            _field('Time', _item.scheduledTime.trim().isEmpty ? '—' : _item.scheduledTime),
            _field('Inspector', _item.assignedInspector.trim().isEmpty ? '—' : _item.assignedInspector),
            if (_item.scheduleNote.trim().isNotEmpty) _field('Note', _item.scheduleNote),
          ], key: const ValueKey('report-profile-schedule')),
        if (_item.actionTaken.trim().isNotEmpty)
          _card('Action taken', [Text(_item.actionTaken)], key: const ValueKey('report-profile-action')),
      ],
    );
  }
}
