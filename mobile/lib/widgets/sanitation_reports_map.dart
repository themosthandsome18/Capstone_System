part of '../main.dart';

/// Authorized report locations and the profile fields of each report; never the reporter's contact number.
class SanitationReportsMap extends StatefulWidget {
  const SanitationReportsMap({super.key, required this.api});
  final TourismApi api;
  @override
  State<SanitationReportsMap> createState() => _SanitationReportsMapState();
}

class _SanitationReportsMapState extends State<SanitationReportsMap> {
  SharedPreferences? _prefs;
  String? _token;
  int _request = 0;
  bool _loading = true;
  String? _error;
  List<SanitationMapReport> _reports = const [];
  int? _selected;

  /// Resolved reports are done with: hidden from the map until staff ask to see them.
  bool _showResolved = false;

  @override
  void initState() {
    super.initState();
    staffSessionRevision.addListener(_invalidateSession);
    reload();
  }

  void _invalidateSession() {
    if (!mounted) return;
    ++_request;
    setState(() {
      _reports = const [];
      _selected = null;
      _loading = false;
      _token = null;
      _error =
          'Staff session changed. Reload reports under the current account.';
    });
  }

  bool _sameSession() {
    if (_token == null || _prefs?.getString(staffAuthTokenKey) != _token) {
      _invalidateSession();
      return false;
    }
    return true;
  }

  Future<void> reload() async {
    final request = ++_request;
    setState(() {
      _loading = true;
      _error = null;
      _reports = const [];
      _selected = null;
    });
    try {
      final prefs = await SharedPreferences.getInstance();
      if (!mounted || request != _request) return;
      _prefs = prefs;
      _token = prefs.getString(staffAuthTokenKey);
      if (_token == null || _token!.isEmpty) {
        throw const ApiException(
          statusCode: 401,
          message: 'Authentication required.',
        );
      }
      final reports = await widget.api.fetchSanitationMapReports(
        expectedSessionToken: _token!,
      );
      if (!mounted || request != _request || !_sameSession()) return;
      setState(() {
        _reports = reports;
        _loading = false;
      });
    } catch (error) {
      if (!mounted || request != _request) return;
      if (_token != null && !_sameSession()) return;
      setState(() {
        _loading = false;
        _reports = const [];
        _selected = null;
        _error = error is FormatException
            ? 'Report data contract unavailable. Reload or check backend compatibility.'
            : error is ApiException
            ? 'Reports unavailable (HTTP ${error.statusCode}).'
            : 'Reports unavailable. Check the connection and retry.';
      });
    }
  }

  @override
  void dispose() {
    ++_request;
    staffSessionRevision.removeListener(_invalidateSession);
    _reports = const [];
    _selected = null;
    super.dispose();
  }

  /// The server accepted "resolved" for a report opened from the map: it leaves the map's open pins
  /// now, without waiting for a reload.
  void _markResolved(SanitationComplaintItem updated) {
    if (!mounted) return;
    setState(() {
      _reports = [
        for (final report in _reports)
          report.id == updated.id
              ? SanitationMapReport(
                  id: report.id, reference: report.reference, category: report.category, status: 'resolved',
                  locationSource: report.locationSource, mapLocationEligible: report.mapLocationEligible,
                  latitude: report.latitude, longitude: report.longitude, details: updated)
              : report,
      ];
      if (_selected == updated.id && !_showResolved) _selected = null;
    });
  }

  Color _color(SanitationMapReport report) => switch (report.status) {
    'pending' => AppColors.amber,
    'investigating' => Colors.blue,
    'resolved' => AppColors.green,
    'rejected' => AppColors.muted,
    _ => AppColors.muted,
  };

  Widget _legendItem(Color color, String label) => Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          MegaphoneMarker(color: color, width: 18),
          const SizedBox(width: 6),
          Flexible(child: Text(label, style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600))),
        ],
      );

  Widget _legend() => Container(
        width: double.infinity,
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: const Color(0xffe2e8f0)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Community Report GIS Status Legend',
              style: TextStyle(fontSize: 12, fontWeight: FontWeight.bold, color: AppColors.muted),
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 16,
              runSpacing: 6,
              children: [
                _legendItem(_color(const SanitationMapReport(id: 0, reference: '', category: '', status: 'pending',
                    locationSource: '', mapLocationEligible: false)), 'Pending'),
                _legendItem(Colors.blue, 'Investigating'),
                _legendItem(AppColors.green, 'Resolved'),
                _legendItem(AppColors.muted, 'Rejected / Other'),
              ],
            ),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Padding(
        padding: EdgeInsets.all(24),
        child: Text('Loading reports...'),
      );
    }
    if (_error != null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(_error!),
          TextButton(onPressed: reload, child: const Text('Retry reports')),
        ],
      );
    }
    final mappable = _reports.where((report) => report.canMap).toList();
    final hiddenResolved = _showResolved ? 0 : mappable.where((report) => report.status == 'resolved').length;
    final pins = _showResolved ? mappable : mappable.where((report) => report.status != 'resolved').toList();
    final selected = pins.firstWhereOrNull((report) => report.id == _selected);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Card(
          margin: const EdgeInsets.symmetric(vertical: 8),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 16,
                  runSpacing: 4,
                  children: [
                    Text('Total: ${_reports.length}'),
                    Text('Mapped: ${mappable.length}'),
                    Text('Unmapped: ${_reports.length - mappable.length}'),
                    if (hiddenResolved > 0) Text('Resolved hidden: $hiddenResolved'),
                  ],
                ),
                const SizedBox(height: 6),
                if (_reports.isEmpty)
                  const Text('No community reports found.')
                else if (mappable.isEmpty)
                  Text(
                    'No eligible report locations',
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                if (_reports.isNotEmpty)
                  Text(mappable.isEmpty
                      ? 'These reports have no eligible map points. Unknown and approximate locations stay unmapped.'
                      : 'Unknown and approximate locations stay unmapped. Reported locations are not independently GPS-verified.'),
              ],
            ),
          ),
        ),
        TextButton(onPressed: reload, child: const Text('Refresh reports')),
        if (_reports.any((report) => report.status == 'resolved'))
          SwitchListTile(
            key: const ValueKey('report-map-show-resolved'),
            dense: true,
            contentPadding: const EdgeInsets.symmetric(horizontal: 4),
            title: const Text('Show resolved'),
            subtitle: const Text('Resolved reports are hidden from the map by default.'),
            value: _showResolved,
            onChanged: (value) => setState(() {
              _showResolved = value;
              if (!value && _reports.any((r) => r.id == _selected && r.status == 'resolved')) _selected = null;
            }),
          ),
        if (_reports.isNotEmpty)
          SanitationOsmMapFrame(
            mapHeight: 360,
            borderRadius: 18,
            // The details open ON the map (a sheet over its lower part): drawn below the map, as
            // before, they were off the screen of a phone, so a tap seemed to do nothing.
            map: Stack(
              children: [
                Positioned.fill(
                  child: FlutterMap(
                    options: const MapOptions(
                      initialCenter: LatLng(14.185, 121.731),
                      initialZoom: 12,
                      minZoom: 8,
                      maxZoom: 18,
                    ),
                    children: [
                      TileLayer(
                        urlTemplate: sanitationOsmTileUrl,
                        userAgentPackageName: sanitationOsmUserAgentPackageName,
                      ),
                      MarkerLayer(
                        // A megaphone stands on its location (its bottom centre); the chosen one is drawn last, on top.
                        markers: [
                          ...pins.where((report) => report.id != _selected),
                          ...pins.where((report) => report.id == _selected),
                        ]
                            .map(
                              (report) => Marker(
                                point: LatLng(report.latitude!, report.longitude!),
                                width: MapMarker.markerBox,
                                height: MapMarker.markerBox,
                                alignment: Alignment.topCenter,
                                child: Semantics(
                                  button: true,
                                  // The report's id and status only: never the reporter.
                                  label: '${report.reference} — ${report.statusLabel}',
                                  child: GestureDetector(
                                    key: ValueKey('report-map-pin-${report.id}'),
                                    behavior: HitTestBehavior.opaque,
                                    onTap: () {
                                      if (_sameSession()) {
                                        setState(() => _selected = report.id);
                                      }
                                    },
                                    child: Align(
                                      alignment: Alignment.bottomCenter,
                                      child: MegaphoneMarker(
                                        color: _color(report),
                                        selected: report.id == _selected,
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            )
                            .toList(),
                      ),
                    ],
                  ),
                ),
                if (selected != null)
                  Positioned(
                    left: 8,
                    right: 8,
                    bottom: 8,
                    child: _ReportDetailsSheet(
                      report: selected,
                      onClose: () => setState(() => _selected = null),
                      // The profile opens over the map; back returns to it with this card still shown.
                      onOpen: selected.details == null
                          ? null
                          : () => Navigator.of(context).push<void>(MaterialPageRoute(
                              builder: (_) => SanitationReportProfilePage(
                                  report: selected.details!, api: widget.api, onResolved: _markResolved))),
                    ),
                  ),
              ],
            ),
          ),
        if (_reports.isNotEmpty) const SizedBox(height: 12),
        if (_reports.isNotEmpty) _legend(),
      ],
    );
  }
}

/// The details of a tapped report, over the lower part of the map (reference, category, status,
/// where the location came from), with a way into the Report Profile. Never the reporter's name or contact.
class _ReportDetailsSheet extends StatelessWidget {
  const _ReportDetailsSheet({required this.report, required this.onClose, this.onOpen});

  final SanitationMapReport report;
  final VoidCallback onClose;

  /// Opens the read-only Report Profile; null when the report carries no profile data.
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) {
    return Material(
      key: const ValueKey('report-map-details-sheet'),
      elevation: 6,
      color: Colors.white,
      borderRadius: BorderRadius.circular(14),
      child: InkWell(
        key: const ValueKey('report-map-details-tap'),
        borderRadius: BorderRadius.circular(14),
        onTap: onOpen,
        child: ConstrainedBox(
        constraints: const BoxConstraints(maxHeight: 260),
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(14, 6, 6, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.only(top: 10),
                      child: Text('Report: ${report.reference}',
                          style: const TextStyle(fontWeight: FontWeight.w900)),
                    ),
                  ),
                  IconButton(tooltip: 'Close details', onPressed: onClose, icon: const Icon(Icons.close)),
                ],
              ),
              Text('Category: ${report.category.isEmpty ? 'Unavailable' : report.category}'),
              Text('Status: ${report.statusLabel}'),
              Text(report.provenanceLabel),
              const Text('Location is not independently GPS-verified.',
                  style: TextStyle(color: AppColors.muted, fontSize: 12)),
              if (onOpen != null)
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton.icon(
                    key: const ValueKey('report-map-details-open'),
                    onPressed: onOpen,
                    icon: const Icon(Icons.article_outlined),
                    label: const Text('View report profile'),
                  ),
                ),
            ],
          ),
        ),
      ),
      ),
    );
  }
}
