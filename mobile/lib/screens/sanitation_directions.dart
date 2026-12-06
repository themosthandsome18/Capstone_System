part of '../main.dart';

/// Opens an address outside the app; true when something took it. A test gives its own.
typedef MapsLauncher = Future<bool> Function(Uri uri);

Future<bool> _launchExternal(Uri uri) => launchUrl(uri, mode: LaunchMode.externalApplication);

/// Google Maps' own "directions to this point" address (the phone opens the Maps app when it has one).
Uri googleMapsDirectionsUri(LatLng destination) => Uri.https('www.google.com', '/maps/dir/', {
      'api': '1',
      'destination': '${destination.latitude},${destination.longitude}',
      'travelmode': 'driving',
    });

/// "850 m" under a kilometre, "1.2 km" from a kilometre up.
String formatDistance(double metres) {
  final whole = metres.round();
  if (whole < 1000) return '$whole m';
  return '${(metres / 1000).toStringAsFixed(1)} km';
}

/// A rough compass word for a bearing in degrees (eight points).
String bearingLabel(double degrees) {
  const names = [
    'North', 'North-east', 'East', 'South-east', 'South', 'South-west', 'West', 'North-west',
  ];
  final normal = ((degrees % 360) + 360) % 360;
  return names[((normal + 22.5) ~/ 45) % 8];
}

/// How close counts as having arrived, and how far away the arrival banner clears again (a gap, so a
/// position that wobbles around 50 m does not make the banner flicker or buzz twice).
const sanitationArrivedMetres = 50.0;
const sanitationArrivedClearMetres = 80.0;

/// A live, foreground-only walk to a report's location: the phone's position as a blue dot, the
/// report's megaphone pin, a straight line, the distance and a rough bearing. It is NOT a road
/// route and says so. The position stream runs only while this page is open and the app is in front.
class SanitationDirectionsPage extends StatefulWidget {
  const SanitationDirectionsPage({
    super.key,
    required this.reference,
    required this.destination,
    this.statusColor = AppColors.green,
    this.location = const HouseholdLocationAdapter(),
    this.launcher,
  });

  final String reference;
  final LatLng destination;
  final Color statusColor;
  final HouseholdLocationAdapter location;
  final MapsLauncher? launcher;

  @override
  State<SanitationDirectionsPage> createState() => _SanitationDirectionsPageState();
}

class _SanitationDirectionsPageState extends State<SanitationDirectionsPage> with WidgetsBindingObserver {
  static const _distance = Distance();
  final MapController _map = MapController();
  StreamSubscription<Position>? _subscription;
  int _attempt = 0;
  LatLng? _me;
  bool _fitted = false;
  bool _arrived = false;
  bool _suspended = false;
  String? _message;
  String? _launchMessage;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(_start());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _attempt++;
    unawaited(_subscription?.cancel());
    _subscription = null;
    _map.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused || state == AppLifecycleState.hidden) {
      // Foreground only: nothing tracks the phone while the app is out of sight.
      if (_subscription != null) {
        _attempt++;
        unawaited(_subscription!.cancel());
        _subscription = null;
        _suspended = true;
      }
    } else if (state == AppLifecycleState.resumed && _suspended) {
      _suspended = false;
      unawaited(_start());
    }
  }

  Future<void> _start() async {
    final attempt = ++_attempt;
    await _subscription?.cancel();
    _subscription = null;
    if (!mounted) return;
    setState(() => _message = null);
    String? problem;
    try {
      final adapter = widget.location;
      if (!await adapter.isLocationServiceEnabled()) {
        problem = 'Location services are off. Turn them on, then tap Retry.';
      } else {
        var permission = await adapter.checkPermission();
        if (permission == LocationPermission.denied) permission = await adapter.requestPermission();
        if (permission == LocationPermission.deniedForever) {
          problem = 'Location permission is blocked. Enable it in app settings, then tap Retry.';
        } else if (permission == LocationPermission.denied) {
          problem = 'Location permission was denied. Allow location access, then tap Retry.';
        } else if (permission != LocationPermission.always && permission != LocationPermission.whileInUse) {
          problem = 'Could not get your GPS location. Check location services and tap Retry.';
        }
      }
      if (!mounted || attempt != _attempt) return;
      if (problem == null) {
        _subscription = adapter.positionStream().listen(
          _onPosition,
          onError: (Object _) {
            if (mounted) setState(() => _message = 'Your location stopped updating. Tap Retry.');
          },
        );
        // A first fix without waiting for the phone to move; the stream carries on from there.
        unawaited(adapter.getCurrentPosition().then(_onPosition).catchError((Object _) {}));
      }
    } catch (_) {
      if (!mounted || attempt != _attempt) return;
      problem = 'Could not get your GPS location. Check location services and tap Retry.';
    }
    if (problem != null && mounted) setState(() => _message = problem);
  }

  void _onPosition(Position position) {
    if (!mounted || _subscription == null) return;
    final me = LatLng(position.latitude, position.longitude);
    final metres = _distance(me, widget.destination);
    final nowArrived = _arrived ? metres <= sanitationArrivedClearMetres : metres <= sanitationArrivedMetres;
    final justArrived = nowArrived && !_arrived;
    setState(() {
      _me = me;
      _arrived = nowArrived;
      _message = null;
    });
    if (justArrived) unawaited(HapticFeedback.mediumImpact());
    if (!_fitted || justArrived) {
      // Fit once on the first fix, and again on arrival so the last metres are zoomed in; otherwise the camera is the user's.
      _fitted = true;
      _fit();
    }
  }

  void _fit() {
    final me = _me;
    if (me == null) return;
    if (_distance(me, widget.destination) < 10) {
      _map.move(widget.destination, 18);
      return;
    }
    _map.fitCamera(CameraFit.coordinates(
      coordinates: [me, widget.destination],
      // Room above for the recenter button, so the report pin never hides under it.
      padding: const EdgeInsets.fromLTRB(56, 110, 56, 56),
      maxZoom: 18,
    ));
  }

  Future<void> _openMaps() async {
    var opened = false;
    try {
      opened = await (widget.launcher ?? _launchExternal)(googleMapsDirectionsUri(widget.destination));
    } catch (_) {}
    if (mounted) {
      setState(() => _launchMessage = opened ? null : 'Could not open Google Maps on this phone.');
    }
  }

  Widget _blueDot() => Container(
        key: const ValueKey('directions-me'),
        decoration: BoxDecoration(
          color: const Color(0xFF1A73E8),
          shape: BoxShape.circle,
          border: Border.all(color: Colors.white, width: 3),
          boxShadow: const [BoxShadow(color: Color(0x551A73E8), blurRadius: 8, spreadRadius: 3)],
        ),
      );

  Widget _panel(BuildContext context) {
    final me = _me;
    final metres = me == null ? null : _distance(me, widget.destination);
    final bearing = me == null ? null : _distance.bearing(me, widget.destination);
    return Material(
      elevation: 8,
      color: Colors.white,
      borderRadius: const BorderRadius.vertical(top: Radius.circular(20)),
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(18, 14, 18, 12),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (_message != null) ...[
              Row(key: const ValueKey('directions-message'), crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Icon(Icons.location_off_outlined, color: AppColors.amber),
                const SizedBox(width: 10),
                Expanded(child: Text(_message!)),
              ]),
              const SizedBox(height: 8),
              Align(
                alignment: Alignment.centerLeft,
                child: OutlinedButton.icon(
                  key: const ValueKey('directions-retry'),
                  onPressed: _start,
                  icon: const Icon(Icons.refresh),
                  label: const Text('Retry'),
                ),
              ),
            ] else if (metres == null) ...[
              Row(children: const [
                SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
                SizedBox(width: 12),
                Expanded(child: Text('Finding your location…')),
              ]),
            ] else ...[
              if (_arrived)
                Container(
                  key: const ValueKey('directions-arrived'),
                  margin: const EdgeInsets.only(bottom: 10),
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(color: const Color(0xFFDCFCE7), borderRadius: BorderRadius.circular(12)),
                  child: Row(children: const [
                    Icon(Icons.check_circle, color: AppColors.green),
                    SizedBox(width: 8),
                    Text('You have arrived', style: TextStyle(fontWeight: FontWeight.w800, color: AppColors.green)),
                  ]),
                ),
              Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                Container(
                  key: const ValueKey('directions-distance'),
                  child: Text(formatDistance(metres),
                      style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w900)),
                ),
                const SizedBox(width: 12),
                Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Row(key: const ValueKey('directions-bearing'), mainAxisSize: MainAxisSize.min, children: [
                    const Icon(Icons.navigation_outlined, size: 16, color: AppColors.muted),
                    const SizedBox(width: 4),
                    Text(bearingLabel(bearing!), style: const TextStyle(fontWeight: FontWeight.w700)),
                  ]),
                ),
              ]),
            ],
            const SizedBox(height: 4),
            const Text('Straight-line distance — not a road route',
                style: TextStyle(color: AppColors.muted, fontSize: 12)),
            if (_launchMessage != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(_launchMessage!, style: const TextStyle(color: Color(0xFF9F2922), fontSize: 12)),
              ),
            const SizedBox(height: 10),
            OutlinedButton.icon(
              key: const ValueKey('directions-open-maps'),
              onPressed: _openMaps,
              icon: const Icon(Icons.map_outlined),
              label: const Text('Open in Google Maps'),
            ),
          ]),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final me = _me;
    return Scaffold(
      appBar: AppBar(title: const Text('Directions')),
      body: Column(children: [
        Expanded(
          child: Stack(children: [
            Positioned.fill(
              child: FlutterMap(
                key: const ValueKey('directions-map'),
                mapController: _map,
                options: MapOptions(
                  initialCenter: widget.destination,
                  initialZoom: 16,
                  minZoom: 3,
                  maxZoom: 19,
                ),
                children: [
                  TileLayer(
                    urlTemplate: sanitationOsmTileUrl,
                    userAgentPackageName: sanitationOsmUserAgentPackageName,
                  ),
                  if (me != null)
                    PolylineLayer(polylines: [
                      Polyline(points: [me, widget.destination], strokeWidth: 4, color: const Color(0xFF1A73E8)),
                    ]),
                  MarkerLayer(markers: [
                    Marker(
                      point: widget.destination,
                      width: MapMarker.markerBox,
                      height: MapMarker.markerBox,
                      alignment: Alignment.topCenter,
                      child: Semantics(
                        label: 'Report ${widget.reference}',
                        child: Align(
                          alignment: Alignment.bottomCenter,
                          child: MegaphoneMarker(color: widget.statusColor),
                        ),
                      ),
                    ),
                    if (me != null)
                      Marker(point: me, width: 24, height: 24, child: Semantics(label: 'Your location', child: _blueDot())),
                  ]),
                  const RichAttributionWidget(
                    alignment: AttributionAlignment.bottomLeft,
                    attributions: [TextSourceAttribution('© OpenStreetMap contributors')],
                  ),
                ],
              ),
            ),
            Positioned(
              right: 12,
              top: 12,
              child: FloatingActionButton.small(
                key: const ValueKey('directions-recenter'),
                heroTag: 'directions-recenter',
                tooltip: 'Show both points',
                onPressed: me == null ? () => _map.move(widget.destination, 16) : _fit,
                child: const Icon(Icons.my_location),
              ),
            ),
          ]),
        ),
        _panel(context),
      ]),
    );
  }
}
