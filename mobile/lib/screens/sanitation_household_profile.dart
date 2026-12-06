part of '../main.dart';

const _householdSepticLabels = {
  'bottomless': 'Bottomless',
  'vault_sealed': 'Vault-sealed',
  'septic_tank': 'Septic tank (legacy)',
};

/// Read-only profile of one saved household: photo, map, details and web remarks. It opens with
/// the list data at once (also for records the edit form rejects), refreshes the record in the
/// background, and discards everything on a staff-session change. Editing stays in the existing
/// survey form, reached through "Edit Household".
class HouseholdProfilePage extends StatefulWidget {
  const HouseholdProfilePage({
    super.key,
    required this.api,
    required this.household,
    required this.onEdit,
    this.onSessionExpired,
    this.onLogout,
  });

  final TourismApi api;

  /// The record as the list holds it.
  final HouseholdSanitationItem household;

  /// Opens the existing edit form for the record; completes when the user is back.
  final Future<void> Function(HouseholdSanitationItem current) onEdit;
  final VoidCallback? onSessionExpired;
  final VoidCallback? onLogout;

  @override
  State<HouseholdProfilePage> createState() => _HouseholdProfilePageState();
}

class _HouseholdProfilePageState extends State<HouseholdProfilePage> {
  late HouseholdSanitationItem _item = widget.household;
  SharedPreferences? _prefs;
  String? _token;
  int _generation = 0;
  bool _invalid = false, _leaving = false, _editing = false, _refreshFailed = false;
  bool _photoLoading = true;
  Uint8List? _photo;
  String? _photoError;

  int? get _id {
    final id = widget.household.surveyValues?['id'];
    return id is int && id > 0 ? id : null;
  }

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
    unawaited(_loadRecord(generation));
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

  Future<void> _loadRecord(int generation) async {
    final id = _id;
    if (id == null || !_current(generation)) return;
    try {
      final record = await widget.api.fetchSanitationLocationRecord(id,
          household: true, expectedSessionToken: _token!);
      if (!_current(generation)) return;
      if (record['id'] != id) throw const FormatException('Record ID did not match.');
      setState(() {
        _item = HouseholdSanitationItem.fromJson(record);
        _refreshFailed = false;
      });
    } catch (error) {
      if (await _handledExpiry(error)) return;
      if (_current(generation)) setState(() => _refreshFailed = true);
    }
  }

  Future<void> _loadPhoto(int generation) async {
    if (!_current(generation)) return;
    final id = _id;
    setState(() {
      _photo = null;
      _photoError = null;
      _photoLoading = id != null;
    });
    if (id == null) return;
    try {
      final photo = await widget.api.fetchHouseholdFrontPhoto(id, expectedSessionToken: _token!);
      if (!_current(generation)) return;
      setState(() {
        _photo = photo;
        _photoLoading = false;
      });
    } catch (error) {
      if (await _handledExpiry(error)) return;
      if (!_current(generation)) return;
      setState(() {
        _photoLoading = false;
        _photoError = error is ApiException && error.statusCode == 403
            ? 'You are not authorized to view household photos.'
            : 'The photo could not be loaded.';
      });
    }
  }

  Future<void> _edit() async {
    if (_editing || _invalid) return;
    _editing = true;
    try {
      await widget.onEdit(_item);
    } finally {
      _editing = false;
    }
    if (mounted && !_invalid) _reload();
  }

  @override
  Widget build(BuildContext context) => KeyedSubtree(
        key: const ValueKey('household-profile'),
        child: FormPageScaffold(
          title: 'Household Profile',
          subtitle: 'Saved household sanitation record',
          // The labelled back button: the scaffold's own arrow has no name for screen readers.
          leading: Navigator.of(context).canPop() ? const BackButton() : null,
          children: _invalid
              ? [
                  _card(const Text('Staff session changed. Reopen the household profile.',
                      key: ValueKey('household-profile-session'))),
                ]
              : [
                  if (_refreshFailed) _refreshNotice(),
                  _header(),
                  _photoSection(),
                  _mapSection(),
                  _details(),
                  HouseholdRemarksView(remarks: _item.remarks),
                  const SizedBox(height: 4),
                  FilledButton.icon(
                    key: const ValueKey('household-profile-edit'),
                    style: FilledButton.styleFrom(
                        backgroundColor: AppColors.deepGreen,
                        foregroundColor: Colors.white,
                        minimumSize: const Size.fromHeight(48)),
                    onPressed: _edit,
                    icon: const Icon(Icons.edit_outlined),
                    label: const Text('Edit Household'),
                  ),
                ],
        ),
      );

  Widget _card(Widget child) => Card(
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

  Widget _refreshNotice() => _card(Row(children: [
        Expanded(child: _muted('Showing the saved list details. Could not refresh this record.')),
        TextButton(
          key: const ValueKey('household-profile-retry'),
          onPressed: () => _loadRecord(_generation),
          child: const Text('Retry'),
        ),
      ]));

  Widget _header() => _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(_item.householdHead,
            style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 20, color: AppColors.ink)),
        const SizedBox(height: 2),
        _muted(_item.householdCode),
        const SizedBox(height: 8),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
          decoration: BoxDecoration(
            color: householdStatusBackground(_item.status),
            border: Border.all(color: householdStatusBorder(_item.status)),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Text(householdStatusLabel(_item.status),
              style: TextStyle(color: householdStatusColor(_item.status), fontWeight: FontWeight.w700)),
        ),
      ]));

  Widget _photoSection() {
    final Widget content;
    if (_photoLoading) {
      content = _muted('Loading house photo…');
    } else if (_photoError != null) {
      content = Row(children: [
        Expanded(child: _muted(_photoError!)),
        TextButton(
          key: const ValueKey('household-profile-photo-retry'),
          onPressed: () => _loadPhoto(_generation),
          child: const Text('Retry photo'),
        ),
      ]);
    } else if (_photo == null) {
      content = _muted('No front photo saved.');
    } else {
      content = ClipRRect(
        borderRadius: BorderRadius.circular(12),
        // The whole picture, never cropped: phone photos are often portrait.
        child: ColoredBox(
          color: const Color(0xFFF8FAFC),
          child: Image.memory(
            _photo!,
            width: double.infinity,
            height: 260,
            fit: BoxFit.contain,
            semanticLabel: 'Saved household front photo',
            errorBuilder: (_, _, _) => _muted('The photo could not be shown.'),
          ),
        ),
      );
    }
    return _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [_title('House photo'), content]));
  }

  Widget _mapSection() {
    final point = _item.hasCoordinates
        ? sanitationCoordinatePair('${_item.latitude}', '${_item.longitude}')
        : null;
    return _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _title('Location'),
      if (point == null)
        _muted('No location recorded')
      else
        SanitationOsmMapFrame(
          mapHeight: 200,
          borderRadius: 12,
          map: FlutterMap(
            // A refreshed position needs a new map: the centre is only read once.
            key: ValueKey('household-profile-map-${point.latitude}-${point.longitude}'),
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
                  width: HouseMarker.markerBox,
                  height: HouseMarker.markerBox,
                  alignment: Alignment.topCenter,
                  child: Semantics(
                    label: 'Location of ${_item.householdHead}',
                    child: Align(
                      alignment: Alignment.bottomCenter,
                      child: HouseMarker(color: householdMapStatusColor(_item.status)),
                    ),
                  ),
                ),
              ]),
            ],
          ),
        ),
    ]));
  }

  Widget _details() {
    final values = _item.surveyValues ?? const <String, dynamic>{};
    String text(Object? value) => value is String && value.trim().isNotEmpty ? value.trim() : '—';
    String labelled(Object? value, String Function(String) label) =>
        value is String && value.isNotEmpty ? label(value) : '—';
    final male = values['male_count'], female = values['female_count'];
    final rows = <(String, String)>[
      ('Barangay', text(_item.barangay)),
      ('Address', text(values['address'])),
      ('House number', text(_item.houseNumber)),
      ('Male', male is int ? '$male' : '—'),
      ('Female', female is int ? '$female' : '—'),
      ('Total members', male is int && female is int ? '${male + female}' : '—'),
      ('Toilet type', labelled(values['toilet_type'], householdToiletLabel)),
      ('Septic type', labelled(values['septic_tank_type'], (v) => _householdSepticLabels[v] ?? v)),
      ('Water source', text(values['water_source'])),
      ('Water level', labelled(values['water_level'], householdWaterLabel)),
      ('Waste disposal', labelled(values['waste_disposal'], householdWasteLabel)),
      ('Last survey date', text(_item.surveyDate)),
    ];
    return _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _title('Household details'),
      for (final (label, value) in rows)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(label, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
            Text(value, key: ValueKey('household-detail-$label'), style: const TextStyle(color: AppColors.ink)),
          ]),
        ),
    ]));
  }
}
