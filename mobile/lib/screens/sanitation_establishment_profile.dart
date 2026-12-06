part of '../main.dart';

/// Read-only profile of one establishment: its saved record, the latest finalized inspection with its
/// requirements, notes and photo, and the actions the Records card has (inspect, front photo,
/// location). It opens with the list data at once, reads the inspections and the front photo in the
/// background, and discards everything on a staff-session change. Nothing here edits a record.
class EstablishmentProfilePage extends StatefulWidget {
  const EstablishmentProfilePage({
    super.key,
    required this.api,
    required this.establishment,
    this.latest,
    this.onInspect,
    this.onFrontPhoto,
    this.onLocation,
    this.onSessionExpired,
    this.onLogout,
  });

  final TourismApi api;

  /// The record as the list holds it.
  final SanitationEstablishment establishment;

  /// The record as the staff shell holds it now, once an action has refreshed the list.
  final SanitationEstablishment Function(SanitationEstablishment current)? latest;

  /// The Records card's own actions; each completes when the user is back. Null hides the action.
  final Future<void> Function(SanitationEstablishment)? onInspect;
  final Future<void> Function(SanitationEstablishment)? onFrontPhoto;
  final Future<void> Function(SanitationEstablishment)? onLocation;
  final VoidCallback? onSessionExpired;
  final VoidCallback? onLogout;

  @override
  State<EstablishmentProfilePage> createState() => _EstablishmentProfilePageState();
}

class _EstablishmentProfilePageState extends State<EstablishmentProfilePage> {
  late SanitationEstablishment _item = widget.establishment;
  SharedPreferences? _prefs;
  String? _token;
  int _generation = 0;
  bool _invalid = false, _leaving = false, _acting = false;
  bool _inspectionLoading = true;
  String? _inspectionError;
  SanitationInspectionRecord? _latestInspection;
  Uint8List? _photo;

  @override
  void initState() {
    super.initState();
    staffSessionRevision.addListener(_invalidate);
    _open();
  }

  @override
  void dispose() {
    staffSessionRevision.removeListener(_invalidate);
    _generation++;
    _photo = null;
    super.dispose();
  }

  Future<void> _open() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted || _invalid) return;
    _prefs = prefs;
    _token = prefs.getString(staffAuthTokenKey);
    if (_token == null || _token!.isEmpty) {
      _invalidate();
      return;
    }
    _reload();
  }

  void _invalidate() {
    if (!mounted) return;
    setState(() {
      _generation++;
      _invalid = true;
      _photo = null;
      _latestInspection = null;
    });
  }

  bool _current(int generation) {
    if (!mounted || _invalid || generation != _generation) return false;
    if (_prefs?.getString(staffAuthTokenKey) != _token) {
      _invalidate();
      return false;
    }
    return true;
  }

  void _reload() {
    final generation = ++_generation;
    unawaited(_loadInspection(generation));
    unawaited(_loadPhoto(generation));
  }

  /// A rejected sign-in leaves the page the same way the other staff pages do.
  Future<bool> _handledExpiry(Object error) async {
    if (!mounted || error is! ApiException || !error.isUnauthorized) return false;
    if (!await expireRejectedStaffSession(error) || !mounted || _leaving ||
        !error.targetsCurrentStaffSession) {
      return true;
    }
    _leaving = true;
    if (ModalRoute.of(context)?.isCurrent ?? false) Navigator.of(context).pop();
    if (widget.onSessionExpired != null) {
      widget.onSessionExpired!();
    } else {
      widget.onLogout?.call();
    }
    return true;
  }

  Future<void> _loadInspection(int generation) async {
    if (!_current(generation)) return;
    if (_item.id <= 0) {
      setState(() => _inspectionLoading = false);
      return;
    }
    setState(() {
      _inspectionLoading = true;
      _inspectionError = null;
    });
    try {
      final rows = await widget.api.fetchSanitationInspections(_item.id, expectedSessionToken: _token!);
      if (!_current(generation)) return;
      final finalized = rows.where((row) => !row.isDraft).toList()..sort(compareFinalizedSanitationInspections);
      setState(() {
        _latestInspection = finalized.firstOrNull;
        _inspectionLoading = false;
      });
    } catch (error) {
      if (await _handledExpiry(error)) return;
      if (!_current(generation)) return;
      setState(() {
        _inspectionLoading = false;
        _inspectionError = 'The latest inspection could not be loaded.';
      });
    }
  }

  Future<void> _loadPhoto(int generation) async {
    if (!_current(generation) || _item.id <= 0) return;
    try {
      final photo = await widget.api.fetchEstablishmentFrontPhoto(_item.id, expectedSessionToken: _token!);
      if (!_current(generation)) return;
      setState(() => _photo = photo);
    } catch (error) {
      if (await _handledExpiry(error)) return;
      // No photo to show: the section is simply left out.
      if (_current(generation)) setState(() => _photo = null);
    }
  }

  /// One of the card's actions; the profile re-reads what it shows when the user is back.
  Future<void> _act(Future<void> Function(SanitationEstablishment)? action) async {
    if (action == null || _acting || _invalid) return;
    _acting = true;
    try {
      await action(_item);
    } finally {
      _acting = false;
    }
    if (!mounted || _invalid) return;
    setState(() => _item = widget.latest?.call(_item) ?? _item);
    _reload();
  }

  @override
  Widget build(BuildContext context) => KeyedSubtree(
        key: const ValueKey('establishment-profile'),
        child: FormPageScaffold(
          title: 'Establishment Profile',
          subtitle: 'Saved establishment record',
          // The labelled back button: the scaffold's own arrow has no name for screen readers.
          leading: Navigator.of(context).canPop() ? const BackButton() : null,
          children: _invalid
              ? [
                  _card(const Text('Staff session changed. Reopen the establishment profile.',
                      key: ValueKey('establishment-profile-session'))),
                ]
              : [
                  _header(),
                  if (_item.isArchived) _archivedBanner(),
                  if (_photo != null) _photoSection(),
                  _mapSection(),
                  _details(),
                  _latestInspectionCard(),
                  if (_latestInspection != null && _latestInspection!.photoDocumentation.isNotEmpty)
                    InspectionPhotoSection(stored: _latestInspection!.photoDocumentation),
                  const SizedBox(height: 4),
                  ..._actions(),
                ],
        ),
      );

  Widget _card(Widget child, {Key? key}) => Card(
        key: key,
        elevation: 0,
        color: Colors.white,
        margin: const EdgeInsets.only(bottom: 10),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: SizedBox(width: double.infinity, child: child),
        ),
      );

  Widget _title(String text) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(text, style: const TextStyle(fontWeight: FontWeight.w900)),
      );

  Widget _muted(String text) => Text(text, style: const TextStyle(color: AppColors.muted));

  Widget _pill(String label, Color color) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: color.withValues(alpha: 0.14),
          border: Border.all(color: color.withValues(alpha: 0.5)),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Text(label, style: TextStyle(color: color, fontWeight: FontWeight.w700)),
      );

  Widget _header() {
    final status = sanitationEstablishmentMapStatus(_item.complianceStatus);
    return _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(_item.businessName,
          style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 20, color: AppColors.ink)),
      const SizedBox(height: 2),
      _muted(_item.businessTypeName),
      const SizedBox(height: 8),
      _pill(status.label, status.color),
    ]));
  }

  Widget _archivedBanner() => _card(
        Row(children: [
          const Icon(Icons.inventory_2_outlined, color: AppColors.muted),
          const SizedBox(width: 10),
          Expanded(
            child: _muted('This establishment is archived. Its records stay viewable, but it cannot be changed.'),
          ),
        ]),
        key: const ValueKey('establishment-profile-archived'),
      );

  Widget _photoSection() => _card(
        Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _title('Front photo'),
          ClipRRect(
            borderRadius: BorderRadius.circular(12),
            // The whole picture, never cropped: phone photos are often portrait.
            child: ColoredBox(
              color: const Color(0xFFF8FAFC),
              child: Image.memory(
                _photo!,
                width: double.infinity,
                height: 260,
                fit: BoxFit.contain,
                semanticLabel: 'Saved establishment front photo',
                errorBuilder: (_, _, _) => _muted('The photo could not be shown.'),
              ),
            ),
          ),
        ]),
        key: const ValueKey('establishment-profile-photo'),
      );

  Widget _mapSection() {
    final point = _item.hasCoordinates
        ? sanitationCoordinatePair('${_item.latitude}', '${_item.longitude}')
        : null;
    final status = sanitationEstablishmentMapStatus(_item.complianceStatus);
    return _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _title('Location'),
      if (point == null)
        _muted('No location recorded')
      else
        KeyedSubtree(
          key: const ValueKey('establishment-profile-map'),
          child: SanitationOsmMapFrame(
            mapHeight: 200,
            borderRadius: 12,
            map: FlutterMap(
              // A refreshed position needs a new map: the centre is only read once.
              key: ValueKey('establishment-profile-map-${point.latitude}-${point.longitude}'),
              options: MapOptions(
                initialCenter: point,
                initialZoom: 17,
                // The small map never captures the page's scrolling.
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
                      label: '${_item.businessName} — ${status.label}',
                      child: Align(
                        alignment: Alignment.bottomCenter,
                        child: BuildingMarker(color: status.color),
                      ),
                    ),
                  ),
                ]),
              ],
            ),
          ),
        ),
    ]));
  }

  Widget _details() {
    String text(String value) => value.trim().isEmpty ? '—' : value.trim();
    final latest = _latestInspection;
    // The model fills a missing permit status with a default: shown only when a permit is recorded.
    final hasPermitData = _item.permitNumber.trim().isNotEmpty || _item.permitExpiryDate.trim().isNotEmpty;
    final rows = <(String, String)>[
      ('Owner', text(_item.ownerName)),
      ('Barangay', text(_item.barangay)),
      ('Address', text(_item.address)),
      ('Permit number', text(_item.permitNumber)),
      ('Permit status', hasPermitData ? text(_item.permitStatusLabel) : '—'),
      ('Permit expiry', text(_item.permitExpiryDate)),
      ('Last inspection', latest == null ? '—' : text(latest.inspectionDate)),
      ('Next inspection', latest == null ? '—' : text(latest.nextDueDate)),
    ];
    return _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _title('Establishment details'),
      for (final (label, value) in rows)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(label, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
            Text(value, key: ValueKey('establishment-detail-$label'), style: const TextStyle(color: AppColors.ink)),
          ]),
        ),
    ]));
  }

  Widget _latestInspectionCard() {
    final latest = _latestInspection;
    final Widget content;
    if (_inspectionLoading) {
      content = _muted('Loading the latest inspection…');
    } else if (_inspectionError != null) {
      content = Row(children: [
        Expanded(child: _muted(_inspectionError!)),
        TextButton(
          key: const ValueKey('establishment-profile-retry'),
          onPressed: () => _loadInspection(_generation),
          child: const Text('Retry'),
        ),
      ]);
    } else if (latest == null) {
      content = _muted('No finalized inspection yet.');
    } else {
      final result = sanitationEstablishmentMapStatus(latest.status);
      content = Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 10, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
          _pill(result.label, result.color),
          Text(latest.inspectionDate, style: const TextStyle(color: AppColors.muted)),
        ]),
        const SizedBox(height: 10),
        const Text('Requirements', style: TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: 6),
        if (latest.checklistItems.isEmpty) _muted('No requirements were recorded.'),
        for (final (index, row) in latest.checklistItems.indexed)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Column(
              key: ValueKey('establishment-requirement-$index'),
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Icon(row.isComplied ? Icons.check_circle_outline : Icons.cancel_outlined,
                      size: 18, color: row.isComplied ? AppColors.green : AppColors.red),
                  const SizedBox(width: 8),
                  Expanded(child: Text(row.requirementName.trim(), style: const TextStyle(color: AppColors.ink))),
                  const SizedBox(width: 8),
                  Text(row.isComplied ? 'Complied' : 'Not complied',
                      style: TextStyle(
                          fontSize: 12.5,
                          fontWeight: FontWeight.w700,
                          color: row.isComplied ? AppColors.green : AppColors.red)),
                ]),
                if (row.notes.trim().isNotEmpty)
                  Container(
                    width: double.infinity,
                    margin: const EdgeInsets.only(left: 26, top: 4),
                    padding: const EdgeInsets.fromLTRB(10, 6, 10, 6),
                    decoration: const BoxDecoration(
                      color: Color(0xFFF4FBF7),
                      border: Border(left: BorderSide(color: AppColors.deepGreen, width: 3)),
                    ),
                    child: Text(row.notes,
                        key: ValueKey('establishment-requirement-note-$index'),
                        style: const TextStyle(fontSize: 12.5, color: AppColors.ink)),
                  ),
              ],
            ),
          ),
      ]);
    }
    return _card(
      Column(crossAxisAlignment: CrossAxisAlignment.start, children: [_title('Latest inspection'), content]),
      key: const ValueKey('establishment-latest-inspection'),
    );
  }

  List<Widget> _actions() => [
        if (widget.onInspect != null && !_item.isArchived)
          FilledButton.icon(
            key: const ValueKey('establishment-profile-inspect'),
            style: FilledButton.styleFrom(
                backgroundColor: AppColors.deepGreen,
                foregroundColor: Colors.white,
                minimumSize: const Size.fromHeight(48)),
            onPressed: () => _act(widget.onInspect),
            icon: const Icon(Icons.fact_check_outlined),
            label: const Text('Inspect'),
          ),
        if (widget.onFrontPhoto != null && _item.id > 0) ...[
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const ValueKey('establishment-profile-front-photo'),
            style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            onPressed: () => _act(widget.onFrontPhoto),
            icon: const Icon(Icons.photo_camera_outlined),
            label: const Text('Front Photo'),
          ),
        ],
        if (widget.onLocation != null && _item.id > 0) ...[
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const ValueKey('establishment-profile-location'),
            style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            onPressed: () => _act(widget.onLocation),
            icon: const Icon(Icons.location_on_outlined),
            label: const Text('Location'),
          ),
        ],
      ];
}
