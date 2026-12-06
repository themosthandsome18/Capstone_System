part of '../main.dart';

// N3: the staff app's in-app notifications (backend N1; field accounts since the pre-defense change).
// Only the signed-in staff shell creates a [SanitationNotificationCenter]: the public screens and the
// public owner app never call these endpoints. The staff bootstrap's computed notification list is
// left unchanged for older APKs; this app no longer shows it (public advisories stay on the page).

/// How often the badge asks the server (one row plus the unread count), only while the app is in the
/// foreground and signed in.
const sanitationNotificationPollInterval = Duration(seconds: 60);
const sanitationNotificationListLimit = 30;

/// One notice of the signed-in staff account (its own row on the server).
class StaffNotification {
  const StaffNotification({
    required this.id,
    required this.title,
    required this.message,
    this.notificationType = '',
    this.relatedModel = '',
    this.relatedObjectId = '',
    this.actionUrl = '',
    this.isRead = false,
    this.createdAt,
  });

  final int id;
  final String title;
  final String message;
  final String notificationType;
  final String relatedModel;
  final String relatedObjectId;
  final String actionUrl;
  final bool isRead;
  final DateTime? createdAt;

  static StaffNotification? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['id'];
    if (id is! int) return null;
    String text(String key) => raw[key] is String ? raw[key] as String : '';
    return StaffNotification(
      id: id,
      title: text('title'),
      message: text('message'),
      notificationType: text('notification_type'),
      relatedModel: text('related_model'),
      relatedObjectId: raw['related_object_id'] == null ? '' : '${raw['related_object_id']}',
      actionUrl: text('action_url'),
      isRead: raw['is_read'] == true,
      createdAt: raw['created_at'] is String ? DateTime.tryParse(raw['created_at'] as String) : null,
    );
  }

  StaffNotification read() => StaffNotification(
        id: id, title: title, message: message, notificationType: notificationType, relatedModel: relatedModel,
        relatedObjectId: relatedObjectId, actionUrl: actionUrl, isRead: true, createdAt: createdAt);
}

int sanitationUnreadOf(Map<String, dynamic> answer) {
  final value = answer['module_unread_count'] ?? answer['unread_count'];
  return value is int && value > 0 ? value : 0;
}

String sanitationBadgeText(int count) => count > 99 ? '99+' : '$count';

/// The kind of a notice, from what the server says it is about (like the web bell): the violation
/// alert by its type, then related_model; the N1 titles only when related_model is missing.
String staffNoticeKind(StaffNotification notice) {
  if (notice.notificationType == 'violation_alert') return 'violation';
  const byModel = {
    'SanitaryComplaint': 'report',
    'HouseholdSurveyDay': 'household',
    'SanitaryEstablishment': 'establishment',
  };
  if (notice.relatedModel.isNotEmpty) return byModel[notice.relatedModel] ?? 'other';
  final title = notice.title;
  if (title.startsWith('Sanitary Violation')) return 'violation';
  if (title.startsWith('New community report')) return 'report';
  if (title.startsWith('Households surveyed')) return 'household';
  if (title.startsWith('New establishment') || title.startsWith('Establishment ')) return 'establishment';
  return 'other';
}

/// Icon, colour and tint of a kind: violation red, community report amber, household blue,
/// establishment green, others neutral.
({IconData icon, Color color, Color tint}) staffNoticeLook(String kind) {
  switch (kind) {
    case 'violation':
      return (icon: Icons.warning_amber_rounded, color: const Color(0xFFC81E1E), tint: const Color(0xFFFDE8E8));
    case 'report':
      return (icon: Icons.chat_bubble_outline, color: const Color(0xFFB45309), tint: const Color(0xFFFFF3D6));
    case 'household':
      return (icon: Icons.home_outlined, color: const Color(0xFF1D5FC2), tint: const Color(0xFFE3EFFF));
    case 'establishment':
      return (icon: Icons.storefront_outlined, color: AppColors.deepGreen, tint: const Color(0xFFE2F4EA));
    default:
      return (icon: Icons.notifications_none, color: const Color(0xFF55635B), tint: const Color(0xFFEEF1EF));
  }
}

/// "just now", "5 min ago", "2 hours ago", "3 days ago", then the date.
String staffNoticeAgo(DateTime? at, DateTime now) {
  if (at == null) return '';
  final elapsed = now.difference(at.toLocal());
  if (elapsed.inMinutes < 1) return 'just now';
  if (elapsed.inMinutes < 60) return '${elapsed.inMinutes} min ago';
  if (elapsed.inHours < 24) return '${elapsed.inHours} ${elapsed.inHours == 1 ? 'hour' : 'hours'} ago';
  if (elapsed.inDays < 7) return '${elapsed.inDays} ${elapsed.inDays == 1 ? 'day' : 'days'} ago';
  return shortDate(at.toLocal());
}

enum StaffNoticeListState { idle, loading, ready, error }

/// The badge count and the list, for one signed-in staff session. Polls only while the app is in the
/// foreground; an answer is used only if it still belongs to the state it was asked from (the same
/// session, and nothing done by the person since), so a late poll never undoes a mark-read.
class SanitationNotificationCenter extends ChangeNotifier with WidgetsBindingObserver {
  SanitationNotificationCenter(this.api, {this.onUnauthorized});

  final TourismApi api;
  final Future<void> Function(ApiException error)? onUnauthorized;

  int unread = 0;
  List<StaffNotification> items = const [];
  StaffNoticeListState listState = StaffNoticeListState.idle;
  String problem = '';

  int _changes = 0;
  Timer? _timer;
  bool _foreground = true;
  bool _started = false;
  bool _disposed = false;

  void start() {
    if (_started || _disposed) return;
    _started = true;
    WidgetsBinding.instance.addObserver(this);
    final state = WidgetsBinding.instance.lifecycleState;
    _foreground = state == null || state == AppLifecycleState.resumed;
    if (_foreground) {
      poll();
      _schedule();
    }
  }

  void _schedule() {
    _timer?.cancel();
    _timer = null;
    if (_foreground && !_disposed) {
      _timer = Timer.periodic(sanitationNotificationPollInterval, (_) => poll());
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      if (_foreground) return;
      _foreground = true;
      poll(); // refresh on resume
      _schedule();
    } else if (state == AppLifecycleState.paused || state == AppLifecycleState.hidden ||
        state == AppLifecycleState.detached) {
      _foreground = false;
      _timer?.cancel();
      _timer = null;
    }
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  Future<String?> _token() async => (await SharedPreferences.getInstance()).getString(staffAuthTokenKey);

  Future<bool> _stillCurrent(String token, int revision, int started) async {
    if (_disposed || _changes != started || staffSessionRevision.value != revision) return false;
    return await _token() == token;
  }

  Future<void> _rejected(Object error) async {
    if (error is ApiException && error.isUnauthorized && !_disposed) await onUnauthorized?.call(error);
  }

  /// The badge: one row plus the unread count.
  Future<void> poll() async {
    if (!_foreground || _disposed) return;
    final token = await _token();
    if (token == null || token.isEmpty) return;
    final revision = staffSessionRevision.value;
    final started = _changes;
    try {
      final answer = await api.fetchSanitationNotifications(limit: 1);
      if (!await _stillCurrent(token, revision, started)) return;
      unread = sanitationUnreadOf(answer);
      _notify();
    } catch (error) {
      await _rejected(error);
    }
  }

  /// The latest 30, when the page opens and on pull-to-refresh.
  Future<void> loadList() async {
    if (_disposed) return;
    final token = await _token();
    if (token == null || token.isEmpty) return;
    final revision = staffSessionRevision.value;
    final started = _changes;
    if (listState != StaffNoticeListState.ready) {
      listState = StaffNoticeListState.loading;
      _notify();
    }
    try {
      final answer = await api.fetchSanitationNotifications(limit: sanitationNotificationListLimit);
      if (_disposed || staffSessionRevision.value != revision || await _token() != token) return;
      if (_changes != started) {
        await loadList(); // something was done meanwhile: ask again
        return;
      }
      final results = answer['results'];
      items = [
        if (results is List)
          for (final raw in results)
            if (StaffNotification.fromJson(raw) case final StaffNotification notice) notice,
      ];
      unread = sanitationUnreadOf(answer);
      listState = StaffNoticeListState.ready;
      _notify();
    } catch (error) {
      if (_disposed) return;
      if (listState != StaffNoticeListState.ready || items.isEmpty) listState = StaffNoticeListState.error;
      _notify();
      await _rejected(error);
    }
  }

  void _replace(StaffNotification notice) {
    items = [for (final item in items) item.id == notice.id ? notice : item];
  }

  /// Shown at once; put back if the server refuses.
  Future<void> markRead(StaffNotification notice) async {
    if (notice.isRead || _disposed) return;
    _changes++;
    problem = '';
    _replace(notice.read());
    unread = unread > 0 ? unread - 1 : 0;
    _notify();
    try {
      await api.markSanitationNotificationRead(notice.id);
    } catch (error) {
      if (_disposed) return;
      _changes++;
      _replace(notice);
      unread += 1;
      _notify();
      await _rejected(error);
    }
  }

  Future<void> markAllRead() async {
    if (_disposed) return;
    final before = items;
    final unreadBefore = unread;
    _changes++;
    problem = '';
    items = [for (final item in items) item.read()];
    unread = 0;
    _notify();
    try {
      await api.markAllSanitationNotificationsRead();
    } catch (error) {
      if (_disposed) return;
      _changes++;
      items = before;
      unread = unreadBefore;
      problem = 'The notifications could not be marked as read. Try again.';
      _notify();
      await _rejected(error);
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    if (_started) WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }
}

/// Gives the bells of the staff screens the center and the way to open the page.
class SanitationNotificationScope extends InheritedNotifier<SanitationNotificationCenter> {
  const SanitationNotificationScope({
    super.key,
    required SanitationNotificationCenter center,
    required this.open,
    required super.child,
  }) : super(notifier: center);

  final VoidCallback open;

  static SanitationNotificationScope? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<SanitationNotificationScope>();
}

/// The bell icon with the unread badge (99+), when a signed-in staff session provides one.
class SanitationBellIcon extends StatelessWidget {
  const SanitationBellIcon({super.key, this.color});

  final Color? color;

  @override
  Widget build(BuildContext context) {
    final count = SanitationNotificationScope.maybeOf(context)?.notifier?.unread ?? 0;
    final icon = Icon(Icons.notifications_outlined, color: color);
    if (count <= 0) return icon;
    return Badge(
      key: const ValueKey('sanitation-notification-badge'),
      backgroundColor: const Color(0xFFDC2626),
      // The count is kept small at very large text sizes, so the badge stays on the bell.
      label: Text(sanitationBadgeText(count),
          textScaler: MediaQuery.textScalerOf(context).clamp(maxScaleFactor: 1.3)),
      child: icon,
    );
  }
}

/// The staff Notifications page: this account's own notices, then the public advisories (where they
/// have always been shown on this page).
class SanitationStaffNotificationsPage extends StatefulWidget {
  const SanitationStaffNotificationsPage({
    super.key,
    required this.center,
    this.advisories = const [],
    this.onOpen,
    this.now,
  });

  final SanitationNotificationCenter center;
  final List<AppNotification> advisories;

  /// Opens the related screen of a notice, when the app has one.
  final ValueChanged<StaffNotification>? onOpen;
  final DateTime? now;

  @override
  State<SanitationStaffNotificationsPage> createState() => _SanitationStaffNotificationsPageState();
}

class _SanitationStaffNotificationsPageState extends State<SanitationStaffNotificationsPage> {
  @override
  void initState() {
    super.initState();
    widget.center.loadList();
  }

  void _tap(StaffNotification notice) {
    widget.center.markRead(notice);
    widget.onOpen?.call(notice);
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.center,
      builder: (context, _) {
        final center = widget.center;
        final now = widget.now ?? DateTime.now();
        return Scaffold(
          backgroundColor: AppColors.canvas,
          appBar: AppBar(
            title: const Text('Notifications'),
            backgroundColor: Colors.white,
            foregroundColor: AppColors.ink,
          ),
          body: SafeArea(
            child: RefreshIndicator(
              onRefresh: center.loadList,
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(14, 6, 14, 24),
                children: [
                  // In the page, not the app bar, so it never crowds the title at large text sizes.
                  Align(
                    alignment: Alignment.centerRight,
                    child: TextButton.icon(
                      key: const ValueKey('notifications-mark-all'),
                      style: TextButton.styleFrom(minimumSize: const Size(48, 48), foregroundColor: AppColors.deepGreen),
                      onPressed: center.unread > 0 ? center.markAllRead : null,
                      icon: const Icon(Icons.done_all, size: 18),
                      label: const Text('Mark all read'),
                    ),
                  ),
                  if (center.problem.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: Text(center.problem, style: const TextStyle(color: AppColors.red)),
                    ),
                  ..._list(center, now),
                  if (widget.advisories.isNotEmpty) ...[
                    const SizedBox(height: 18),
                    const Text('Public advisories',
                        style: TextStyle(fontWeight: FontWeight.w900, fontSize: 15, color: AppColors.ink)),
                    const SizedBox(height: 8),
                    for (final advisory in widget.advisories)
                      Card(
                        elevation: 0,
                        color: Colors.white,
                        child: ListTile(
                          leading: CircleAvatar(
                            backgroundColor: advisory.colorFor(context).withValues(alpha: 0.14),
                            child: Icon(advisory.icon, color: advisory.colorFor(context)),
                          ),
                          title: Text(advisory.title, style: const TextStyle(fontWeight: FontWeight.w900)),
                          subtitle: Text(advisory.message),
                        ),
                      ),
                  ],
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  List<Widget> _list(SanitationNotificationCenter center, DateTime now) {
    if (center.listState == StaffNoticeListState.idle || center.listState == StaffNoticeListState.loading) {
      return const [Padding(padding: EdgeInsets.all(28), child: Center(child: CircularProgressIndicator()))];
    }
    if (center.listState == StaffNoticeListState.error && center.items.isEmpty) {
      return [
        _Panel(
          icon: Icons.cloud_off_outlined,
          title: 'The notifications could not be loaded.',
          action: TextButton(
            style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
            onPressed: center.loadList,
            child: const Text('Retry'),
          ),
        ),
      ];
    }
    if (center.items.isEmpty) {
      return const [_Panel(icon: Icons.notifications_off_outlined, title: 'No notifications yet')];
    }
    return [for (final notice in center.items) _NoticeTile(notice: notice, now: now, onTap: () => _tap(notice))];
  }
}

class _Panel extends StatelessWidget {
  const _Panel({required this.icon, required this.title, this.action});

  final IconData icon;
  final String title;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    return Card(
      elevation: 0,
      color: Colors.white,
      child: Padding(
        padding: const EdgeInsets.all(22),
        child: Column(children: [
          Icon(icon, size: 36, color: AppColors.muted),
          const SizedBox(height: 10),
          Text(title, textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w900)),
          if (action != null) ...[const SizedBox(height: 6), action!],
        ]),
      ),
    );
  }
}

class _NoticeTile extends StatelessWidget {
  const _NoticeTile({required this.notice, required this.now, required this.onTap});

  final StaffNotification notice;
  final DateTime now;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final kind = staffNoticeKind(notice);
    final look = staffNoticeLook(kind);
    final unread = !notice.isRead;
    return Card(
      key: ValueKey('staff-notice-${notice.id}'),
      elevation: 0,
      margin: const EdgeInsets.only(bottom: 8),
      color: unread ? const Color(0xFFF1F8F4) : Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: unread ? const Color(0xFFB9DCC8) : AppColors.border),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 12),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              CircleAvatar(
                key: ValueKey('staff-notice-icon-$kind'),
                radius: 18,
                backgroundColor: look.tint,
                child: Icon(look.icon, color: look.color, size: 20),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(notice.title,
                      style: TextStyle(fontWeight: unread ? FontWeight.w900 : FontWeight.w700, color: AppColors.ink)),
                  const SizedBox(height: 3),
                  Text(notice.message, style: const TextStyle(color: Color(0xFF4B5A52))),
                  if (notice.createdAt != null) ...[
                    const SizedBox(height: 4),
                    Text(staffNoticeAgo(notice.createdAt, now),
                        style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                  ],
                ]),
              ),
              if (unread)
                Semantics(
                  label: 'Unread',
                  child: Container(
                    key: ValueKey('staff-notice-unread-${notice.id}'),
                    width: 10,
                    height: 10,
                    margin: const EdgeInsets.only(left: 8, top: 6),
                    decoration: const BoxDecoration(color: Color(0xFF16A34A), shape: BoxShape.circle),
                  ),
                ),
            ]),
          ),
        ),
      ),
    );
  }
}

/// "Mon, 8 Dec 2026 · 9:30 AM" from the schedule's ISO date and "HH:MM" time ("" parts are left out).
String sanitationScheduleLabel(String date, String time) {
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  final parts = <String>[];
  final day = DateTime.tryParse(date);
  if (day != null) parts.add('${days[day.weekday - 1]}, ${day.day} ${months[day.month - 1]} ${day.year}');
  final match = RegExp(r'^(\d{1,2}):(\d{2})').firstMatch(time);
  if (match != null) {
    final hour = int.parse(match.group(1)!);
    parts.add('${hour % 12 == 0 ? 12 : hour % 12}:${match.group(2)} ${hour < 12 ? 'AM' : 'PM'}');
  }
  return parts.isEmpty ? 'Not scheduled yet' : parts.join(' · ');
}

/// An assigned inspection (from the "Inspection assigned" notice): the location on the map, centred,
/// with a marker, and a details sheet over the map (place, address, schedule, inspector, notes).
class SanitationAssignmentMapPage extends StatelessWidget {
  const SanitationAssignmentMapPage({super.key, required this.complaint});

  final SanitationComplaintItem complaint;

  @override
  Widget build(BuildContext context) {
    final place = complaint.establishmentName.isNotEmpty ? complaint.establishmentName : complaint.category;
    final details = _AssignmentDetails(complaint: complaint, place: place);
    return Scaffold(
      backgroundColor: AppColors.canvas,
      appBar: AppBar(
        title: const Text('Assigned inspection'),
        backgroundColor: Colors.white,
        foregroundColor: AppColors.ink,
      ),
      body: SafeArea(
        child: complaint.canMap
            ? LayoutBuilder(
                builder: (context, constraints) => Stack(
                  children: [
                    Positioned.fill(
                      child: FlutterMap(
                        options: MapOptions(
                          initialCenter: LatLng(complaint.latitude!, complaint.longitude!),
                          initialZoom: 17,
                          minZoom: 8,
                          maxZoom: 19,
                        ),
                        children: [
                          TileLayer(
                            urlTemplate: sanitationOsmTileUrl,
                            userAgentPackageName: sanitationOsmUserAgentPackageName,
                          ),
                          MarkerLayer(markers: [
                            Marker(
                              point: LatLng(complaint.latitude!, complaint.longitude!),
                              width: MapMarker.markerBox,
                              height: MapMarker.markerBox,
                              // The report's location is where the megaphone stands (its bottom centre).
                              alignment: Alignment.topCenter,
                              child: Semantics(
                                label: 'Location of $place',
                                child: const Align(
                                  alignment: Alignment.bottomCenter,
                                  child: MegaphoneMarker(key: ValueKey('assignment-map-pin'), color: Color(0xFFB45309)),
                                ),
                              ),
                            ),
                          ]),
                        ],
                      ),
                    ),
                    const Positioned(
                      right: 8,
                      top: 8,
                      child: DecoratedBox(
                        decoration: BoxDecoration(color: Color(0xCCFFFFFF)),
                        child: Padding(
                          padding: EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                          child: Text('© OpenStreetMap contributors', style: TextStyle(fontSize: 10.5)),
                        ),
                      ),
                    ),
                    Positioned(
                      left: 10,
                      right: 10,
                      bottom: 10,
                      child: ConstrainedBox(
                        constraints: BoxConstraints(maxHeight: constraints.maxHeight * 0.55),
                        child: details,
                      ),
                    ),
                  ],
                ),
              )
            : ListView(
                padding: const EdgeInsets.all(14),
                children: [
                  const Card(
                    key: ValueKey('assignment-no-map'),
                    elevation: 0,
                    color: Colors.white,
                    child: Padding(
                      padding: EdgeInsets.all(16),
                      child: Text('This report has no exact map location (only its barangay).'),
                    ),
                  ),
                  details,
                ],
              ),
      ),
    );
  }
}

class _AssignmentDetails extends StatelessWidget {
  const _AssignmentDetails({required this.complaint, required this.place});

  final SanitationComplaintItem complaint;
  final String place;

  @override
  Widget build(BuildContext context) {
    Widget row(IconData icon, String label, String value) => Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(icon, size: 18, color: AppColors.deepGreen),
            const SizedBox(width: 8),
            Expanded(
              child: Text.rich(TextSpan(children: [
                TextSpan(text: '$label\n', style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                TextSpan(text: value, style: const TextStyle(color: AppColors.ink)),
              ])),
            ),
          ]),
        );
    final address = [complaint.locationAddress.trim(), complaint.barangay.trim()].where((p) => p.isNotEmpty).join(', ');
    return Material(
      key: const ValueKey('assignment-details-sheet'),
      elevation: 6,
      color: Colors.white,
      borderRadius: BorderRadius.circular(14),
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(place, style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 16)),
          Text('${complaint.reference} · ${complaint.category}', style: const TextStyle(color: AppColors.muted)),
          row(Icons.place_outlined, 'Address', address.isEmpty ? '—' : address),
          row(Icons.event_outlined, 'Schedule', sanitationScheduleLabel(complaint.scheduledDate, complaint.scheduledTime)),
          if (complaint.assignedInspector.isNotEmpty) row(Icons.badge_outlined, 'Inspector', complaint.assignedInspector),
          if (complaint.scheduleNote.trim().isNotEmpty) row(Icons.sticky_note_2_outlined, 'Schedule notes', complaint.scheduleNote.trim()),
          if (complaint.description.trim().isNotEmpty) row(Icons.description_outlined, 'Report description', complaint.description.trim()),
        ]),
      ),
    );
  }
}
