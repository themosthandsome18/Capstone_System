part of '../main.dart';

typedef NewInspectionPage = SanitationInspectionPage;
typedef VerifyPermitPage = PermitVerificationPage;
typedef TrackReportStatusPage = ReportTrackerPage;

class HouseholdChoiceField extends StatelessWidget {
  const HouseholdChoiceField({
    super.key,
    required this.label,
    required this.value,
    required this.items,
    required this.itemLabel,
    required this.onChanged,
  });

  final String label;
  final String? value;
  final List<String> items;
  final String Function(String) itemLabel;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 8),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: const TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: 6),
        Wrap(
          spacing: 8,
          runSpacing: 4,
          children: [
            for (final item in items)
              ChoiceChip(
                label: Text(itemLabel(item)),
                selected: value == item,
                onSelected: (_) => onChanged(item),
              ),
          ],
        ),
      ],
    ),
  );
}

class HouseholdMembersPanel extends StatelessWidget {
  const HouseholdMembersPanel({
    super.key,
    required this.title,
    required this.counters,
  });
  final String title;
  final List<CounterItem> counters;

  @override
  Widget build(BuildContext context) {
    final total = counters.fold<int>(0, (sum, item) => sum + item.value);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          children: [
            Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final item in counters)
                  Expanded(
                    child: Column(
                      children: [
                        Text(item.label),
                        Text(
                          '${item.value}',
                          style: const TextStyle(fontWeight: FontWeight.bold),
                        ),
                        Wrap(
                          alignment: WrapAlignment.center,
                          children: [
                            _MemberStepButton(
                              kind: 'plus',
                              who: item.label.toLowerCase(),
                              onPressed: item.value < 99
                                  ? () => item.onChanged(item.value + 1)
                                  : null,
                            ),
                            _MemberStepButton(
                              kind: 'minus',
                              who: item.label.toLowerCase(),
                              onPressed: item.value > 0
                                  ? () => item.onChanged(item.value - 1)
                                  : null,
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                Expanded(
                  child: Column(
                    children: [
                      const Text('Total'),
                      Text(
                        '$total',
                        key: ValueKey('household-total-$total'),
                        style: const TextStyle(fontWeight: FontWeight.bold),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// A Household Members "+" or "−" (owner design "B: soft tint"): a 40 px circle in
/// a 48 x 48 touch target; grey and inactive when it cannot change the count.
class _MemberStepButton extends StatelessWidget {
  const _MemberStepButton({required this.kind, required this.who, required this.onPressed});
  final String kind, who;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final plus = kind == 'plus';
    final enabled = onPressed != null;
    final fill = !enabled ? const Color(0xFFF1EFE8) : plus ? const Color(0xFFEAF3DE) : const Color(0xFFFCEBEB);
    final iconColor = !enabled ? const Color(0xFFB4B2A9) : plus ? const Color(0xFF3B6D11) : const Color(0xFFA32D2D);
    return Semantics(
      key: ValueKey('household-member-$kind-$who'),
      button: true,
      enabled: enabled,
      label: '${plus ? 'Increase' : 'Decrease'} $who',
      excludeSemantics: true,
      child: InkResponse(
        onTap: onPressed,
        radius: 24,
        child: SizedBox(
          width: 48,
          height: 48,
          child: Center(
            child: Container(
              key: ValueKey('household-member-$kind-$who-circle'),
              width: 40,
              height: 40,
              decoration: BoxDecoration(color: fill, shape: BoxShape.circle),
              child: Icon(plus ? Icons.add : Icons.remove, color: iconColor, size: 22),
            ),
          ),
        ),
      ),
    );
  }
}

/// Injectable device-location access for sanitation capture workflows.
class HouseholdLocationAdapter {
  const HouseholdLocationAdapter();

  Future<bool> isLocationServiceEnabled() => Geolocator.isLocationServiceEnabled();
  Future<LocationPermission> checkPermission() => Geolocator.checkPermission();
  Future<LocationPermission> requestPermission() => Geolocator.requestPermission();
  Future<Position> getCurrentPosition() => Geolocator.getCurrentPosition(
    locationSettings: const LocationSettings(
      accuracy: LocationAccuracy.high,
      timeLimit: Duration(seconds: 4),
    ),
  );

  /// A live foreground position stream (a new fix after about 5 m of movement). Foreground only:
  /// no background service or notification is configured, and the directions page cancels it.
  Stream<Position> positionStream() => Geolocator.getPositionStream(
    locationSettings: const LocationSettings(accuracy: LocationAccuracy.high, distanceFilter: 5),
  );
}

enum _PendingPhotoUpload { none, uploading, done, failed }

/// Household remarks entered on the web, READ-ONLY in the staff app (client decision
/// 2026-09-28: no Remarks input on the phone). Exact text and line breaks; nothing when empty.
class HouseholdRemarksView extends StatelessWidget {
  const HouseholdRemarksView({super.key, required this.remarks});
  final String remarks;

  @override
  Widget build(BuildContext context) {
    if (remarks.trim().isEmpty) return const SizedBox.shrink();
    return Container(
      key: const ValueKey('household-remarks-readonly'),
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 14),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xFFF8FAFC),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('Remarks',
              style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13)),
          const SizedBox(height: 6),
          Text(remarks, key: const ValueKey('household-remarks-text'), softWrap: true),
        ],
      ),
    );
  }
}

class HouseholdSurveyPage extends StatefulWidget {
  const HouseholdSurveyPage({
    super.key,
    required this.api,
    required this.barangays,
    this.household,
    this.locationAdapter = const HouseholdLocationAdapter(),
    this.onLogout,
    this.onSessionExpired,
    this.imagePicker,
  });

  final TourismApi api;
  final List<BarangayItem> barangays;
  final HouseholdSanitationItem? household;
  final HouseholdLocationAdapter locationAdapter;
  /// Passed to the front-photo panel; null uses the platform camera/gallery picker.
  final ImagePicker? imagePicker;
  final VoidCallback? onLogout;
  final VoidCallback? onSessionExpired;

  @override
  State<HouseholdSurveyPage> createState() => _HouseholdSurveyPageState();
}

class _HouseholdSurveyPageState extends State<HouseholdSurveyPage> {
  static const _septicTankOptions = {
    'bottomless': 'Bottomless',
    'vault_sealed': 'Vault-sealed',
  };

  static const _waterSourceOptions = [
    'Deep well',
    'Poso-shallow well',
    'Spring',
    'Barangay water system',
    'Other',
  ];

  final TextEditingController _head = TextEditingController();
  final TextEditingController _address = TextEditingController();
  final TextEditingController _houseNumber = TextEditingController();
  bool _houseNumberEdited = false;
  final TextEditingController _latitude = TextEditingController();
  final TextEditingController _longitude = TextEditingController();
  late String _barangay;
  String _toiletType = 'water_sealed';
  String? _septicTankType;
  bool _requiresSepticSelection = true;
  bool get _septicApplicable =>
      _toiletType == 'water_sealed' || _toiletType == 'pour_flush';
  String _waterLevel = 'level_3';
  String _waterSourceSelection = 'Deep well';
  String _wasteDisposal = 'collected';
  int _male = 1;
  int _female = 1;
  bool _submitting = false;
  bool _locating = false;
  bool _locationConfirmed = false;
  SanitationLocationDetails _locationDetails = const SanitationLocationDetails();
  bool _locationEdited = false;
  int _locationGeneration = 0;
  // Sitio is no longer asked (finding #5) and never sent: an edit keeps the stored Sitio;
  // a Barangay change makes the server clear it (it belongs to the old Barangay).
  bool _consentConfirmed = false;
  String? _editIncompatibility;
  late final Future<void> _sessionReady;
  SharedPreferences? _sessionPrefs;
  String? _sessionToken;
  bool _sessionInvalid = false;
  // Set only after the server confirmed a NEW household: its real id and receipt.
  int? _savedHouseholdId;
  String _savedHouseholdCode = '';
  MobileHouseholdSurveyReceipt? _savedReceipt;
  // The server accepted a NEW household but returned no usable id: the record may
  // exist, so the form must not be resubmitted and no photo can be attached.
  bool _saveUnconfirmed = false;
  // Optional front photo chosen BEFORE submission (new households only). Held in
  // memory on this page only and uploaded solely to a server-confirmed id.
  late final ImagePicker _picker = widget.imagePicker ?? ImagePicker();
  Uint8List? _pendingPhoto;
  String? _pendingPhotoError;
  bool _pickingPhoto = false;
  bool _pendingPhotoDiscarded = false;
  _PendingPhotoUpload _pendingUpload = _PendingPhotoUpload.none;
  String? _pendingUploadError;
  int _photoPanelGeneration = 0;

  Future<void> _captureHouseholdSession() async {
    _sessionPrefs = await SharedPreferences.getInstance();
    if (!mounted || _sessionInvalid) return;
    _sessionToken = _sessionPrefs!.getString(staffAuthTokenKey);
  }

  bool _checkHouseholdSession() {
    if (!_sessionInvalid &&
        _sessionToken != null &&
        _sessionToken!.isNotEmpty &&
        _sessionPrefs?.getString(staffAuthTokenKey) == _sessionToken) {
      return true;
    }
    _onStaffSessionChanged();
    if (mounted) {
      showAppMessage(context,
          'Staff session changed. Reopen and review the household form under the current account.');
    }
    return false;
  }

  @override
  void initState() {
    super.initState();
    staffSessionRevision.addListener(_onStaffSessionChanged);
    _sessionReady = _captureHouseholdSession();
    _barangay = widget.household?.barangay ?? widget.barangays.firstOrNull?.name ?? '';
    _locationDetails = widget.household?.locationDetails ?? const SanitationLocationDetails();
    if (widget.household != null) {
      _editIncompatibility = widget.household!.editIncompatibility;
      if (_editIncompatibility == null &&
          !widget.barangays.any((item) => item.name == _barangay)) {
        _editIncompatibility = 'barangay is not available in this form';
      }
      if (_editIncompatibility != null) return;
      final stored = widget.household!.surveyValues!;
      _address.text = stored['address'] as String;
      _houseNumber.text = widget.household!.houseNumber;
      _male = stored['male_count'] as int;
      _female = stored['female_count'] as int;
      _waterLevel = stored['water_level'] as String;
      _wasteDisposal = stored['waste_disposal'] as String;
      final source = stored['water_source'] as String;
      _waterSourceSelection = source;
      final toiletType = widget.household!.toiletType;
      if (const ['water_sealed', 'pour_flush', 'pit_latrine', 'none']
          .contains(toiletType)) {
        _toiletType = toiletType!;
      }
      final septicTankType = widget.household!.septicTankType;
      if (_septicApplicable &&
          (_septicTankOptions.containsKey(septicTankType) || septicTankType == 'septic_tank')) {
        _septicTankType = septicTankType;
      }
      // Allow untouched legacy applicable records to keep an absent value.
      _requiresSepticSelection = !_septicApplicable;
      _head.text = widget.household!.householdHead;
      if (widget.household!.hasCoordinates) {
        _latitude.text = widget.household!.latitude.toString();
        _longitude.text = widget.household!.longitude.toString();
        _locationConfirmed = true;
      }
    }
  }

  void _setWaterSource(String source) {
    setState(() => _waterSourceSelection = source);
  }

  void _setToiletType(String value) {
    setState(() {
      if (value != _toiletType && _septicTankType == 'septic_tank') {
        _septicTankType = null;
        _requiresSepticSelection = true;
      }
      _toiletType = value;
      if (!_septicApplicable) {
        _septicTankType = null;
        _requiresSepticSelection = true;
      }
    });
  }

  void _onStaffSessionChanged() {
    // Any session change drops an unsaved selection immediately.
    if (!mounted) return;
    setState(() {
      _sessionInvalid = true;
      _sessionToken = null;
      _locationGeneration++;
      _head.clear();
      _address.clear();
      _houseNumber.clear();
      _latitude.clear();
      _longitude.clear();
      _locationDetails = const SanitationLocationDetails();
      _locationConfirmed = false;
      _locationEdited = false;
      _consentConfirmed = false;
      _male = 0;
      _female = 0;
      _septicTankType = null;
      _waterSourceSelection = '';
      _savedHouseholdId = null;
      _savedHouseholdCode = '';
      _savedReceipt = null;
      _saveUnconfirmed = false;
      _pendingUploadError = null;
      _pendingPhoto = null;
      _pendingPhotoError = null;
      if (_pendingUpload != _PendingPhotoUpload.done) _pendingUpload = _PendingPhotoUpload.none;
    });
  }

  @override
  void dispose() {
    staffSessionRevision.removeListener(_onStaffSessionChanged);
    _pendingPhoto = null;
    _head.dispose();
    _address.dispose();
    _houseNumber.dispose();
    _latitude.dispose();
    _longitude.dispose();
    super.dispose();
  }

  Widget _photoPanel(int id) => Padding(
    // Keep the photo controls visually separate from the first form field.
    padding: const EdgeInsets.only(bottom: 20),
    child: HouseholdFrontPhotoPanel(
      key: ValueKey('household-photo-$id'),
      api: widget.api,
      householdId: id,
      imagePicker: widget.imagePicker,
    ),
  );

  void _finishSaved() {
    _pendingPhoto = null; // never keep an unsaved image after leaving
    Navigator.of(context).pop(_savedReceipt);
  }

  static bool _isJpegOrPng(Uint8List bytes) =>
      (bytes.length >= 8 &&
          listEquals(bytes.sublist(0, 8), const [137, 80, 78, 71, 13, 10, 26, 10])) ||
      (bytes.length >= 3 && bytes[0] == 255 && bytes[1] == 216 && bytes[2] == 255);

  Future<void> _pickPendingPhoto(ImageSource source) async {
    if (_pickingPhoto || _submitting) return;
    final revision = staffSessionRevision.value;
    setState(() {
      _pickingPhoto = true;
      _pendingPhotoError = null;
    });
    try {
      final photo = await _picker.pickImage(
        source: source,
        imageQuality: 80,
        maxWidth: 1920,
        maxHeight: 1920,
        requestFullMetadata: false,
      );
      if (!mounted || revision != staffSessionRevision.value || photo == null) return;
      final bytes = await photo.readAsBytes();
      if (!mounted || revision != staffSessionRevision.value) return;
      if (bytes.isEmpty || bytes.length > 5 * 1024 * 1024 || !_isJpegOrPng(bytes)) {
        setState(() => _pendingPhotoError = 'Choose a JPEG or PNG up to 5 MiB.');
        return;
      }
      setState(() => _pendingPhoto = bytes);
    } on PlatformException {
      if (mounted) {
        setState(() => _pendingPhotoError =
            'Camera/gallery access is unavailable or denied. Check app permissions and retry.');
      }
    } catch (_) {
      if (mounted) {
        setState(() => _pendingPhotoError = 'The photo could not be read. Choose another JPEG or PNG.');
      }
    } finally {
      if (mounted) setState(() => _pickingPhoto = false);
    }
  }

  /// Uploads the pre-selected photo to a household id the server just confirmed.
  /// Never resubmits the household; a failure keeps the selection for a retry.
  Future<void> _uploadPendingPhoto(int householdId) async {
    final bytes = _pendingPhoto;
    final token = _sessionToken;
    if (bytes == null || householdId <= 0 || token == null || token.isEmpty) return;
    if (!_checkHouseholdSession()) {
      setState(() {
        _pendingPhoto = null;
        _pendingUpload = _PendingPhotoUpload.none;
      });
      return;
    }
    setState(() {
      _pendingUpload = _PendingPhotoUpload.uploading;
      _pendingUploadError = null;
    });
    try {
      await widget.api.uploadHouseholdFrontPhoto(householdId, bytes, expectedSessionToken: token);
      if (!mounted) return;
      setState(() {
        _pendingUpload = _PendingPhotoUpload.done;
        _pendingPhoto = null;
        _photoPanelGeneration++; // the panel reloads and shows the saved photo
      });
    } catch (error) {
      if (!mounted) return;
      if (_sessionPrefs?.getString(staffAuthTokenKey) != token) {
        setState(() {
          _pendingPhoto = null;
          _pendingUpload = _PendingPhotoUpload.none;
        });
        return;
      }
      if (error is ApiException && error.statusCode == 401) {
        staffSessionRevision.value++; // clears the selection and protected panels
        setState(() => _pendingUploadError = 'Sign in again; the selected photo was not uploaded.');
        return;
      }
      setState(() {
        _pendingUpload = _PendingPhotoUpload.failed;
        _pendingUploadError = error is ApiException && error.statusCode == 503
            ? 'Private photos are unavailable. Please retry later.'
            : error is ApiException
                ? error.message
                : 'Could not confirm the photo upload. Retry to check again.';
      });
    }
  }

  Widget _buildPendingUploadStatus() => switch (_pendingUpload) {
    _PendingPhotoUpload.none => _pendingUploadError == null
        ? const SizedBox.shrink()
        : Text(_pendingUploadError!, style: const TextStyle(color: Color(0xFFB91C1C))),
    _PendingPhotoUpload.uploading => const Padding(
        key: ValueKey('pending-photo-uploading'),
        padding: EdgeInsets.only(bottom: 12),
        child: Row(children: [
          SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
          SizedBox(width: 10),
          Expanded(child: Text('Uploading the selected front photo…')),
        ]),
      ),
    _PendingPhotoUpload.done => const Padding(
        key: ValueKey('pending-photo-uploaded'),
        padding: EdgeInsets.only(bottom: 12),
        child: Text('Household and front photo saved.',
            style: TextStyle(fontWeight: FontWeight.w700, color: AppColors.green)),
      ),
    _PendingPhotoUpload.failed => Padding(
        key: const ValueKey('pending-photo-failed'),
        padding: const EdgeInsets.only(bottom: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'The household is saved, but the selected front photo was not uploaded. '
              '${_pendingUploadError ?? ''}',
              style: const TextStyle(color: Color(0xFFB91C1C)),
            ),
            Wrap(spacing: 8, children: [
              TextButton(
                key: const ValueKey('pending-photo-retry'),
                onPressed: _pendingPhoto == null ? null : () => _uploadPendingPhoto(_savedHouseholdId!),
                child: const Text('Retry Photo Upload'),
              ),
              TextButton(
                key: const ValueKey('pending-photo-discard'),
                onPressed: () => setState(() {
                  _pendingPhoto = null;
                  _pendingUpload = _PendingPhotoUpload.none;
                  _pendingUploadError = null;
                }),
                child: const Text('Discard Selected Photo'),
              ),
            ]),
          ],
        ),
      ),
  };

  Widget _buildPendingPhotoSection() {
    final photo = _pendingPhoto;
    final busy = _pickingPhoto || _submitting;
    return Container(
      key: const ValueKey('pending-photo-section'),
      margin: const EdgeInsets.only(bottom: 14),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0xffe2e8f0)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('Household Front Photo (Optional)',
              style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          const Text(
            'Stays on this device and uploads only after the household is saved.',
            style: TextStyle(color: AppColors.muted, fontSize: 12),
          ),
          if (photo != null) ...[
            const SizedBox(height: 8),
            Image.memory(
              photo,
              key: ValueKey(photo),
              height: 180,
              fit: BoxFit.contain,
              semanticLabel: 'Selected household photo (not uploaded yet)',
              errorBuilder: (_, _, _) => const Text('Photo cannot be previewed. Choose a valid JPEG or PNG.'),
            ),
          ],
          if (_pickingPhoto) const Text('Opening camera/gallery…'),
          if (_pendingPhotoError != null)
            Text(_pendingPhotoError!, style: const TextStyle(color: Color(0xFFB91C1C))),
          Wrap(
            spacing: 8,
            children: [
              TextButton(
                key: const ValueKey('pending-photo-camera'),
                onPressed: busy ? null : () => _pickPendingPhoto(ImageSource.camera),
                child: Text(photo == null ? 'Take Photo' : 'Retake Photo'),
              ),
              TextButton(
                key: const ValueKey('pending-photo-gallery'),
                onPressed: busy ? null : () => _pickPendingPhoto(ImageSource.gallery),
                child: Text(photo == null ? 'Choose from Gallery' : 'Change Photo'),
              ),
              if (photo != null)
                TextButton(
                  key: const ValueKey('pending-photo-remove'),
                  onPressed: busy ? null : () => setState(() {
                    _pendingPhoto = null;
                    _pendingPhotoError = null;
                  }),
                  child: const Text('Remove Photo'),
                ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildSavedHousehold(int id) => PopScope(
    canPop: false,
    onPopInvokedWithResult: (didPop, _) {
      if (!didPop) _finishSaved();
    },
    child: FormPageScaffold(
      title: 'Household Survey',
      subtitle: 'Household saved',
      leading: IconButton(
        icon: const Icon(Icons.arrow_back),
        tooltip: '',
        onPressed: _finishSaved,
      ),
      children: [
        DataSourceBanner(
          key: const ValueKey('household-saved-banner'),
          icon: Icons.check_circle_outline,
          title: 'Household saved',
          text: 'Household Code $_savedHouseholdCode. Add an optional front photo now, '
              'or finish. The household stays saved either way.',
        ),
        const SizedBox(height: 12),
        _buildPendingUploadStatus(),
        KeyedSubtree(
          key: ValueKey('household-photo-panel-$_photoPanelGeneration'),
          child: _photoPanel(id),
        ),
        FilledButton(
          key: const ValueKey('household-photo-done'),
          onPressed: _pendingUpload == _PendingPhotoUpload.uploading ? null : _finishSaved,
          style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
          child: const Text('Done'),
        ),
      ],
    ),
  );

  Widget _buildUnconfirmedSave() => PopScope(
    canPop: false,
    onPopInvokedWithResult: (didPop, _) {
      if (!didPop) _finishSaved();
    },
    child: FormPageScaffold(
      title: 'Household Survey',
      subtitle: 'Save not fully confirmed',
      leading: IconButton(
        icon: const Icon(Icons.arrow_back),
        tooltip: '',
        onPressed: _finishSaved,
      ),
      children: [
        const DataSourceBanner(
          key: ValueKey('household-save-unconfirmed'),
          icon: Icons.warning_amber_outlined,
          title: 'Saved, but the household ID was not confirmed',
          text: 'The server accepted this survey but did not return the household '
              'record ID. The household may already be saved, so do not submit it '
              'again. A front photo can be added once the record is confirmed.',
          warning: true,
        ),
        const SizedBox(height: 12),
        Text(
          _savedHouseholdCode.isEmpty
              ? 'No household code was returned.'
              : 'Household Code: $_savedHouseholdCode',
          key: const ValueKey('household-unconfirmed-code'),
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        Text('Household head: ${formatProperName(_head.text)}'),
        Text('Barangay: $_barangay'),
        if (_address.text.trim().isNotEmpty) Text('Address: ${_address.text.trim()}'),
        if (_pendingPhotoDiscarded)
          const Padding(
            key: ValueKey('unconfirmed-photo-not-uploaded'),
            padding: EdgeInsets.only(top: 8),
            child: Text(
              'The selected front photo was NOT uploaded, because the household ID '
              'could not be confirmed. Add it from the household profile once the '
              'household is found.',
              style: TextStyle(fontWeight: FontWeight.w700, color: Color(0xFFB45309)),
            ),
          ),
        const SizedBox(height: 12),
        const Text(
          'To find it: close this form. The Households list refreshes, and you can '
          'open the household there by its head or code to review it or add its '
          'front photo. If it is missing, ask the sanitation office before entering it again.',
        ),
        const SizedBox(height: 16),
        FilledButton(
          key: const ValueKey('household-unconfirmed-close'),
          onPressed: _finishSaved,
          style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
          child: const Text('I understand, close and refresh Households'),
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    if (_sessionInvalid) {
      return Scaffold(appBar: AppBar(title: const Text('Session expired')),
        body: const Center(child: Text('Sign in and reopen the household form to continue.')));
    }
    if (_saveUnconfirmed) {
      return _buildUnconfirmedSave();
    }
    if (_savedHouseholdId case final int id) {
      return _buildSavedHousehold(id);
    }
    if (_editIncompatibility != null) {
      return FormPageScaffold(
        title: 'Household Survey',
        subtitle: 'Existing household',
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => Navigator.of(context).pop(),
        ),
        children: [
          DataSourceBanner(
            icon: Icons.warning_amber_outlined,
            title: 'Cannot safely edit this household',
            text:
                '$_editIncompatibility. No changes have been sent. Ask the sanitation office to review this record.',
            warning: true,
          ),
          if (widget.household?.surveyValues?['id'] case final int id when id > 0)
            _photoPanel(id),
          if (widget.household != null) HouseholdRemarksView(remarks: widget.household!.remarks),
          if (widget.household?.surveyValues?['id'] case final int id when id > 0)
            FilledButton.icon(onPressed: _openLocationRepair,
              icon: const Icon(Icons.location_on_outlined), label: const Text('Repair Location')),
        ],
      );
    }
    return FormPageScaffold(
      title: 'Household Survey',
      subtitle: 'Submit household sanitation profile',
      leading: IconButton(
        icon: const Icon(Icons.arrow_back),
        tooltip: '',
        onPressed: () => Navigator.of(context).pop(),
      ),
      children: [
        if (widget.household?.surveyValues?['id'] case final int id when id > 0)
          _photoPanel(id),
        if (widget.household != null) HouseholdRemarksView(remarks: widget.household!.remarks),
        AppTextField(
          controller: _head,
          label: 'Household head',
          textCapitalization: TextCapitalization.words,
        ),
        AppTextField(
          controller: _houseNumber,
          label: 'House Number',
          onChanged: (_) => _houseNumberEdited = true,
        ),
        DropdownTile<String>(
          label: 'Barangay',
          value: _barangay,
          items: widget.barangays.map((item) => item.name).toList(),
          itemLabel: (item) => item,
          onChanged: (item) => setState(() => _barangay = item),
        ),
        // A Sitio saved earlier stays on the record and is shown read-only.
        if (widget.household?.sitio.isNotEmpty ?? false)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Text('Sitio: ${widget.household!.sitio}',
                key: const ValueKey('household-saved-sitio')),
          ),
        AppTextField(
          controller: _address,
          label: widget.household == null ? 'Address' : 'Existing combined address',
          textCapitalization: TextCapitalization.words,
        ),
        HouseholdMembersPanel(
          title: 'Household Members',
          counters: [
            CounterItem('Male', _male, (value) {
              setState(() => _male = clampInt(value, 0, 99));
            }),
            CounterItem('Female', _female, (value) {
              setState(() => _female = clampInt(value, 0, 99));
            }),
          ],
        ),
        HouseholdChoiceField(
          label: 'Toilet facility',
          value: _toiletType,
          items: const ['water_sealed', 'pour_flush', 'pit_latrine', 'none'],
          itemLabel: householdToiletLabel,
          onChanged: _setToiletType,
        ),
        if (_septicApplicable) ...[
          if (_septicTankType == 'septic_tank')
            const Text('Legacy value: Septic tank - no longer available. '
                'Kept unless you replace it or change the toilet configuration.'),
          HouseholdChoiceField(
            label: 'Septic tank type',
            value: _septicTankType,
            items: _septicTankOptions.keys.toList(),
            itemLabel: (item) => _septicTankOptions[item]!,
            onChanged: (item) => setState(() => _septicTankType = item),
          ),
        ],
        if (!_waterSourceOptions.contains(_waterSourceSelection))
          Text('Legacy water source: "$_waterSourceSelection" - no longer available. '
              'Kept unless you select a replacement.'),
        HouseholdChoiceField(
          label: 'Water source',
          value: _waterSourceSelection,
          items: _waterSourceOptions,
          itemLabel: (item) => item,
          onChanged: _setWaterSource,
        ),
        HouseholdChoiceField(
          label: 'Water access level',
          value: _waterLevel,
          items: const ['level_1', 'level_2', 'level_3'],
          itemLabel: householdWaterLabel,
          onChanged: (item) => setState(() => _waterLevel = item),
        ),
        HouseholdChoiceField(
          label: 'Waste disposal',
          value: _wasteDisposal,
          items: const ['collected', 'composted', 'burned', 'dumped'],
          itemLabel: householdWasteLabel,
          onChanged: (item) => setState(() => _wasteDisposal = item),
        ),
        LocationCapturePanel(
          latitude: _latitude.text,
          longitude: _longitude.text,
          locating: _locating,
          onCapture: _captureLocation,
          title: 'Household Location',
          emptyText: 'No household location captured yet',
        ),
        Text(_locationDetails.description),
        Row(
          children: [
            Expanded(
              child: AppTextField(
                controller: _latitude,
                label: 'Latitude',
                keyboardType: TextInputType.number,
                onChanged: (_) => _manualLocationChanged(),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: AppTextField(
                controller: _longitude,
                label: 'Longitude',
                keyboardType: TextInputType.number,
                onChanged: (_) => _manualLocationChanged(),
              ),
            ),
          ],
        ),
        LocationConfirmationPanel(
          latitude: _latitude.text,
          longitude: _longitude.text,
          confirmed: _locationConfirmed,
          useGlobalCoordinates: true,
          onChanged: _setLocation,
          onConfirm: () => setState(() => _locationConfirmed = true),
        ),
        if (widget.household == null) _buildPendingPhotoSection(),
        ConsentCheckPanel(
          checked: _consentConfirmed,
          onChanged: (value) => setState(() => _consentConfirmed = value),
        ),
        SubmitButton(
          label: 'Submit Household Survey',
          loading: _submitting,
          onPressed: _submit,
        ),
      ],
    );
  }

  Future<void> _submit() async {
    if (_submitting || _locating) return;
    await _sessionReady;
    if (!mounted || _submitting || _locating || !_checkHouseholdSession()) return;
    if (_editIncompatibility != null) return;
    if (_head.text.trim().isEmpty) {
      showAppMessage(context, 'Household head is required.');
      return;
    }
    if (_barangay.trim().isEmpty) {
      showAppMessage(context, 'Barangay is required.');
      return;
    }
    if (_houseNumber.text.length > 120) {
      showAppMessage(context, 'House Number must be 120 characters or fewer.');
      return;
    }
    if (_male + _female <= 0) {
      showAppMessage(context, 'Household member count is required.');
      return;
    }
    if (_septicApplicable &&
        _requiresSepticSelection &&
        _septicTankType == null) {
      showAppMessage(context, 'Septic tank type is required.');
      return;
    }
    if (sanitationCoordinatePair(_latitude.text, _longitude.text) == null) {
      showAppMessage(context, 'Capture or tap the household map location.');
      return;
    }
    if (!_locationConfirmed) {
      showAppMessage(
        context,
        'Confirm the household GIS pin before submitting.',
      );
      return;
    }
    if (!_consentConfirmed) {
      showAppMessage(context, 'Privacy consent is required before submitting.');
      return;
    }

    setState(() => _submitting = true);

    try {
      final stored = widget.household?.surveyValues;
      final finalWaterSource = _waterSourceSelection;

      final response = await widget.api.submitHouseholdSurvey(
        expectedSessionToken: _sessionToken!,
        originalHousehold: widget.household,
        householdCode: widget.household?.householdCode,
        householdHead: stored != null && _head.text == stored['household_head']
            ? _head.text
            : formatProperName(_head.text),
        barangay: _barangay,
        address: stored != null && _address.text == stored['address']
            ? _address.text
            : _address.text.trim(),
        houseNumber: stored == null || stored.containsKey('house_number') || _houseNumberEdited
            ? _houseNumber.text : null,
        locationCapture: _locationEdited ? _locationDetails.capture : null,
        maleCount: _male,
        femaleCount: _female,
        toiletType: _toiletType,
        septicTankType: _septicApplicable ? _septicTankType : null,
        waterLevel: _waterLevel,
        waterSource: finalWaterSource,
        wasteDisposal: _wasteDisposal,
        latitude: _latitude.text.trim(),
        longitude: _longitude.text.trim(),
      );

      if (!mounted || !_checkHouseholdSession()) return;
      final savedId = response['id'];
      final idConfirmed = savedId is int && savedId > 0;
      if (widget.household == null && !idConfirmed) {
        // Never fabricate an id or treat this as complete; keep the entered data on
        // screen until staff acknowledge, and never resubmit automatically.
        setState(() {
          _saveUnconfirmed = true;
          // No confirmed id: the selected photo is never uploaded and is dropped.
          _pendingPhotoDiscarded = _pendingPhoto != null;
          _pendingPhoto = null;
          _savedHouseholdCode = response['household_code'] is String
              ? (response['household_code'] as String).trim()
              : '';
          _savedReceipt = MobileHouseholdSurveyReceipt.fromResponse(
            response,
            head: formatProperName(_head.text),
            barangay: _barangay,
            waterSource: finalWaterSource,
            toiletType: _toiletType,
          );
        });
        return;
      }
      if (mounted) {
        await showSubmissionDialog(
          context,
          title: 'Survey submitted',
          referenceLabel: 'Household Code',
          referenceValue: '${response['household_code'] ?? 'Saved'}',
          message: 'Saved to Sanitation Web System.',
          details: [
            'Barangay: $_barangay',
            'Total members: ${_male + _female}',
            'Status: ${householdStatusLabel('${response['status'] ?? ''}')}',
            if (widget.household == null && _pendingPhoto != null)
              'Front photo: uploads next, to this saved household',
          ],
        );
        if (!mounted || !_checkHouseholdSession()) return;
        final receipt = MobileHouseholdSurveyReceipt.fromResponse(
          response,
          head: formatProperName(_head.text),
          barangay: _barangay,
          waterSource: finalWaterSource,
          toiletType: _toiletType,
        );
        // A NEW household offers the optional front photo against the id the
        // server just assigned; edits finish as before.
        if (widget.household == null && savedId is int && savedId > 0) {
          if (mounted) {
            setState(() {
              _savedReceipt = receipt;
              _savedHouseholdId = savedId;
              _savedHouseholdCode = '${response['household_code'] ?? ''}';
            });
            // Only now, with the server-confirmed id, may the selected photo upload.
            if (_pendingPhoto != null) unawaited(_uploadPendingPhoto(savedId));
          }
          return;
        }
        if (mounted) Navigator.of(context).pop(receipt);
      }
    } catch (error) {
      if (!mounted) return;
      if (error is ApiException && error.isUnauthorized) {
        if (!await expireRejectedStaffSession(error) || !mounted ||
            !error.targetsCurrentStaffSession) return;
        Navigator.of(context).pop();
        if (widget.onSessionExpired != null) {
          widget.onSessionExpired!();
        } else {
          showAppMessage(context, 'Your session expired, please sign in again.');
          widget.onLogout?.call();
        }
        return;
      }
      if (!_checkHouseholdSession()) return;

      if (error is ApiException && error.isForbidden) {
        showAppMessage(
          context,
          "You don't have permission to submit inspections.",
        );
        return;
      }

      showAppMessage(context, conciseError(error));
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _captureLocation() async {
    if (_locating || _submitting) return;
    await _sessionReady;
    if (!mounted || _locating || _submitting || !_checkHouseholdSession()) return;
    final generation = ++_locationGeneration;
    setState(() { _locating = true; _locationConfirmed = false; });
    try {
      final position = await captureSanitationPosition(widget.locationAdapter);
      final details = SanitationLocationDetails.fromPosition(position);
      if (!mounted || !_checkHouseholdSession() || generation != _locationGeneration) return;
      setState(() {
        _latitude.text = position.latitude.toString();
        _longitude.text = position.longitude.toString();
        _locationDetails = details;
        _locationEdited = true;
      });
      showAppMessage(context, 'GPS location acquired. Review and Confirm Pin.');
    } on TimeoutException {
      if (mounted && generation == _locationGeneration && !_sessionInvalid) {
        _locationFailure('GPS timed out. Move to an open area and tap Use GPS again.');
      }
    } catch (error) {
      if (mounted && generation == _locationGeneration && !_sessionInvalid) {
        _locationFailure(error is SanitationLocationException ? error.message
            : 'Could not get your GPS location. Check location services and try again.');
      }
    } finally {
      if (mounted) setState(() => _locating = false);
    }
  }

  void _manualLocationChanged() => setState(() {
    _locationGeneration++;
    _locationConfirmed = false;
    _locationEdited = true;
    _locationDetails = const SanitationLocationDetails(source: 'manual');
  });

  Future<void> _openLocationRepair() async {
    await _sessionReady;
    if (!mounted || !_checkHouseholdSession()) return;
    final id = widget.household?.surveyValues?['id'];
    if (id is! int || id <= 0) return;
    final saved = await Navigator.of(context).push<bool>(MaterialPageRoute(
      builder: (_) => SavedSanitationLocationPage(api: widget.api, recordId: id,
        household: true, barangays: widget.barangays, locationAdapter: widget.locationAdapter)));
    if (mounted && _checkHouseholdSession() && saved == true) {
      Navigator.of(context).pop(MobileHouseholdSurveyReceipt.fromRecord(widget.household!));
    }
  }

  void _locationFailure(String message) {
    if (!mounted) return;
    // Keep any deliberate/stored coordinates, but never confirm a failed capture.
    setState(() => _locationConfirmed = false);
    showAppMessage(context, message);
  }

  void _setLocation(LatLng point) {
    setState(() {
      _latitude.text = point.latitude.toStringAsFixed(6);
      _longitude.text = point.longitude.toStringAsFixed(6);
      _locationConfirmed = false;
      _locationGeneration++;
      _locationEdited = true;
      _locationDetails = const SanitationLocationDetails(source: 'manual');
    });
  }
}

/// Bottom sheet with a search box over the barangay names.
class _BarangaySearchSheet extends StatefulWidget {
  const _BarangaySearchSheet({required this.names});

  final List<String> names;

  @override
  State<_BarangaySearchSheet> createState() => _BarangaySearchSheetState();
}

class _BarangaySearchSheetState extends State<_BarangaySearchSheet> {
  String _query = '';

  @override
  Widget build(BuildContext context) {
    final needle = _query.trim().toLowerCase();
    final matches = widget.names
        .where((name) => needle.isEmpty || name.toLowerCase().contains(needle))
        .toList();

    return SafeArea(
      child: Padding(
        padding: EdgeInsets.only(
          bottom: MediaQuery.of(context).viewInsets.bottom,
        ),
        child: SizedBox(
          height: MediaQuery.of(context).size.height * 0.75,
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
                child: TextField(
                  key: const ValueKey('barangay-search'),
                  autofocus: true,
                  decoration: InputDecoration(
                    prefixIcon: const Icon(Icons.search),
                    hintText: 'Search barangay',
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(12),
                    ),
                  ),
                  onChanged: (value) => setState(() => _query = value),
                ),
              ),
              Expanded(
                child: matches.isEmpty
                    ? const Center(child: Text('No matching barangay.'))
                    : ListView.builder(
                        itemCount: matches.length,
                        itemBuilder: (context, index) => ListTile(
                          key: const ValueKey('barangay-choice'),
                          title: Text(matches[index]),
                          onTap: () => Navigator.of(context).pop(matches[index]),
                        ),
                      ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class SanitationReportPage extends StatefulWidget {
  const SanitationReportPage({
    super.key,
    required this.api,
    required this.barangays,
    this.initialDraft,
    this.saveDraftOnFailure = false,
    this.imagePicker,
    this.refreshBarangays,
  });

  final TourismApi api;
  final List<BarangayItem> barangays;
  final SanitationReportDraft? initialDraft;

  /// Staff can see and retry drafts in their app; public reporters cannot,
  /// so only the staff path keeps a failed report as a draft.
  final bool saveDraftOnFailure;

  /// Injectable for tests; defaults to the device picker.
  final ImagePicker? imagePicker;

  /// Loads the live barangay list when [barangays] may be the offline
  /// fallback (the form was opened before the server answered).
  final Future<List<BarangayItem>> Function()? refreshBarangays;

  @override
  State<SanitationReportPage> createState() => _SanitationReportPageState();
}

class SanitationCategoryMeta {
  const SanitationCategoryMeta({
    required this.name,
    required this.group,
    required this.priority,
    required this.hint,
  });

  final String name;
  final String group;
  final String priority;
  final String hint;
}

const sanitationReportCategoryDefinitions = [
  SanitationCategoryMeta(
    name: 'Contaminated Water Source',
    group: 'Urgent (24–48h SLA)',
    priority: 'high',
    hint: 'Critical water safety & disease outbreak risk',
  ),
  SanitationCategoryMeta(
    name: 'Hazardous / Medical Waste',
    group: 'Urgent (24–48h SLA)',
    priority: 'high',
    hint: 'Toxic chemical, biological, or hospital waste',
  ),
  SanitationCategoryMeta(
    name: 'Severe Sewage Overflow',
    group: 'Urgent (24–48h SLA)',
    priority: 'high',
    hint: 'Open sewer leak / immediate community biohazard',
  ),
  SanitationCategoryMeta(
    name: 'Food Establishment Hygiene',
    group: 'Standard (3–5 Days)',
    priority: 'medium',
    hint: 'Food sanitation / food handling violations',
  ),
  SanitationCategoryMeta(
    name: 'Public Market Sanitation',
    group: 'Standard (3–5 Days)',
    priority: 'medium',
    hint: 'Market stall waste, meat section, odor',
  ),
  SanitationCategoryMeta(
    name: 'Public Restroom Maintenance',
    group: 'Standard (3–5 Days)',
    priority: 'medium',
    hint: 'Public toilet unhygienic / broken plumbing',
  ),
  SanitationCategoryMeta(
    name: 'Pest & Rodents Infestation',
    group: 'Standard (3–5 Days)',
    priority: 'medium',
    hint: 'Rats, cockroaches, severe vector breeding',
  ),
  SanitationCategoryMeta(
    name: 'Stagnant Water / Mosquito Breeding',
    group: 'Standard (3–5 Days)',
    priority: 'medium',
    hint: 'Dengue hazard / blocked drainage canal',
  ),
  SanitationCategoryMeta(
    name: 'Livestock / Poultry Odor',
    group: 'Standard (3–5 Days)',
    priority: 'medium',
    hint: 'Piggery, poultry, animal waste nuisance',
  ),
  SanitationCategoryMeta(
    name: 'Open Burning of Waste',
    group: 'Standard (3–5 Days)',
    priority: 'medium',
    hint: 'Illegal burning of plastic & toxic trash',
  ),
  SanitationCategoryMeta(
    name: 'Improper Garbage Disposal',
    group: 'Standard (3–5 Days)',
    priority: 'medium',
    hint: 'Dumpsite on public road or empty lot',
  ),
  SanitationCategoryMeta(
    name: 'Other Sanitation Concern',
    group: 'Low (5–7 Days)',
    priority: 'low',
    hint: 'General community sanitation concern',
  ),
];

const sanitationReportCategories = [
  'Contaminated Water Source',
  'Hazardous / Medical Waste',
  'Severe Sewage Overflow',
  'Food Establishment Hygiene',
  'Public Market Sanitation',
  'Public Restroom Maintenance',
  'Pest & Rodents Infestation',
  'Stagnant Water / Mosquito Breeding',
  'Livestock / Poultry Odor',
  'Open Burning of Waste',
  'Improper Garbage Disposal',
  'Other Sanitation Concern',
];

const sanitationReportPriorities = ['low', 'medium', 'high'];

/// A random (version 4) UUID for one fill of the community report form.
String newClientSubmissionId() {
  final random = math.Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

/// What a reporter is told when sending fails. Server answers for bad input
/// (400) and limits (429) already carry a message; anything else gets a
/// fixed one, never raw exception text.
String communityReportFailureMessage(Object error) {
  if (error is ApiException) {
    if (error.statusCode >= 500) {
      return 'Server problem. Please try again later.';
    }
    final message = error.message.trim();
    if (message.isNotEmpty) return message;
  }
  return 'Not sent. Check your connection and try again.';
}

/// Digits only, with a Philippine +63 prefix folded to a leading 0.
String normalizePhMobileNumber(String value) {
  var digits = value.replaceAll(RegExp(r'\D'), '');
  if (digits.startsWith('63') && digits.length == 12) {
    digits = '0${digits.substring(2)}';
  }
  return digits;
}

/// A Philippine mobile number, 09XXXXXXXXX, the same rule the server applies.
bool isValidPhMobileNumber(String value) {
  return RegExp(r'^09\d{9}$').hasMatch(normalizePhMobileNumber(value));
}

SanitationCategoryMeta? sanitationCategoryMetaFor(String category) {
  for (final meta in sanitationReportCategoryDefinitions) {
    if (meta.name == category) return meta;
  }
  return null;
}

/// Read-only urgency shown to reporters. It is derived from the category and
/// cannot be chosen.
String communityReportUrgencyBadge(String category) {
  final priority = sanitationCategoryMetaFor(category)?.priority ?? 'medium';
  final (level, window) = switch (priority) {
    'high' => ('Urgent', '24–48 hours'),
    'low' => ('Low', '5–7 days'),
    _ => ('Standard', '3–5 days'),
  };
  return '$level · set automatically by category ($window)';
}

void showSanitationScopeGuideDialog(BuildContext context) {
  showDialog<void>(
    context: context,
    builder: (context) {
      return Dialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
        insetPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 24),
        backgroundColor: Colors.white,
        surfaceTintColor: Colors.white,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480, maxHeight: 620),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              // Header
              Padding(
                padding: const EdgeInsets.fromLTRB(18, 16, 12, 12),
                child: Row(
                  children: [
                    Container(
                      padding: const EdgeInsets.all(8),
                      decoration: BoxDecoration(
                        color: const Color(0xFFDCFCE7),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: const Icon(
                        Icons.info_outline,
                        color: Color(0xFF15803D),
                        size: 22,
                      ),
                    ),
                    const SizedBox(width: 12),
                    const Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Reporting guide',
                            style: TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w800,
                              color: Color(0xFF0F172A),
                            ),
                          ),
                          Text(
                            "What's covered by the Sanitary Section?",
                            style: TextStyle(
                              fontSize: 11,
                              color: Color(0xFF64748B),
                            ),
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      icon: const Icon(Icons.close, size: 20),
                      color: const Color(0xFF64748B),
                      onPressed: () => Navigator.of(context).pop(),
                    ),
                  ],
                ),
              ),
              const Divider(height: 1, color: Color(0xFFE2E8F0)),
              // Body
              Flexible(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    children: [
                      // Covered
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          color: const Color(0xFFF0FDF4),
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(color: const Color(0xFF86EFAC)),
                        ),
                        child: const Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Icon(Icons.check_circle, color: Color(0xFF16A34A), size: 18),
                                SizedBox(width: 6),
                                Expanded(
                                  child: Text(
                                    'Covered (you can report these):',
                                    style: TextStyle(
                                      fontWeight: FontWeight.w800,
                                      fontSize: 12,
                                      color: Color(0xFF15803D),
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            SizedBox(height: 10),
                            _GuideItem(
                              icon: '🍲',
                              title: 'Food and drinks: ',
                              desc: 'Unsanitary food handling, spoiled or contaminated food, no permit.',
                            ),
                            _GuideItem(
                              icon: '🚯',
                              title: 'Garbage and waste: ',
                              desc: 'Dumping in public places, illegal dumpsites.',
                            ),
                            _GuideItem(
                              icon: '🦟',
                              title: 'Drainage and mosquitoes: ',
                              desc: 'Clogged drainage, stagnant water (dengue hazard), foul smell.',
                            ),
                            _GuideItem(
                              icon: '🚽',
                              title: 'Septic tanks and sewerage: ',
                              desc: 'Septic tank overflowing or leaking onto the road.',
                            ),
                            _GuideItem(
                              icon: '🐖',
                              title: 'Livestock odor: ',
                              desc: 'Strong smell from a piggery or poultry farm near homes.',
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 12),
                      // Not covered
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          color: const Color(0xFFFFF7ED),
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(color: const Color(0xFFFED7AA)),
                        ),
                        child: const Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Icon(Icons.cancel, color: Color(0xFFEA580C), size: 18),
                                SizedBox(width: 6),
                                Expanded(
                                  child: Text(
                                    'NOT covered (refer to the right office):',
                                    style: TextStyle(
                                      fontWeight: FontWeight.w800,
                                      fontSize: 12,
                                      color: Color(0xFFEA580C),
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            SizedBox(height: 10),
                            _GuideItem(
                              icon: '👮',
                              title: 'Crime, fights or noise: ',
                              desc: 'Report to PNP Mauban or the Barangay Lupon.',
                            ),
                            _GuideItem(
                              icon: '🏗️',
                              title: 'Boundaries or damaged buildings: ',
                              desc: 'Report to the Municipal Engineering Office.',
                            ),
                            _GuideItem(
                              icon: '⚡',
                              title: 'Power outages: ',
                              desc: 'Report to Quezelco / your electric provider.',
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const Divider(height: 1, color: Color(0xFFE2E8F0)),
              // Footer Button
              Padding(
                padding: const EdgeInsets.all(14),
                child: FilledButton(
                  onPressed: () => Navigator.of(context).pop(),
                  style: FilledButton.styleFrom(
                    backgroundColor: const Color(0xFF15803D),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(10),
                    ),
                    padding: const EdgeInsets.symmetric(vertical: 12),
                  ),
                  child: const Text(
                    'Got it',
                    style: TextStyle(
                      fontWeight: FontWeight.w700,
                      fontSize: 14,
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      );
    },
  );
}

class _GuideItem extends StatelessWidget {
  const _GuideItem({
    required this.icon,
    required this.title,
    required this.desc,
  });

  final String icon;
  final String title;
  final String desc;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(icon, style: const TextStyle(fontSize: 13)),
          const SizedBox(width: 6),
          Expanded(
            child: RichText(
              text: TextSpan(
                style: const TextStyle(fontSize: 11, color: Color(0xFF334155)),
                children: [
                  TextSpan(
                    text: title,
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                  TextSpan(text: desc),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// "What are you reporting?": the categories as a 2-column grid of chips inside a
/// bounded box (about 4 rows) with a scrollbar and a bottom fade while more is
/// below. Scrolling past either end of the box moves the page, so the page is
/// never trapped. Long labels wrap; the box grows with large text.
class _CommunityCategoryBox extends StatefulWidget {
  const _CommunityCategoryBox({required this.categories, required this.selected, required this.onSelected});
  final List<String> categories;
  final String? selected;
  final ValueChanged<String> onSelected;

  @override
  State<_CommunityCategoryBox> createState() => _CommunityCategoryBoxState();
}

class _CommunityCategoryBoxState extends State<_CommunityCategoryBox> {
  static const _fill = Color(0xFFEAF3DE);
  static const _ink = Color(0xFF3B6D11);
  final ScrollController _scroll = ScrollController();
  bool _moreBelow = true;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_updateFade);
    WidgetsBinding.instance.addPostFrameCallback((_) => _updateFade());
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  void _updateFade() {
    if (!mounted || !_scroll.hasClients) return;
    final more = _scroll.position.extentAfter > 0.5;
    if (more != _moreBelow) setState(() => _moreBelow = more);
  }

  /// Hands a drag that runs past the box's end to the page.
  bool _passOverscroll(OverscrollNotification notification) {
    if (notification.dragDetails == null) return false;
    final page = Scrollable.maybeOf(context)?.position;
    if (page == null) return false;
    page.jumpTo((page.pixels + notification.overscroll).clamp(page.minScrollExtent, page.maxScrollExtent));
    return true;
  }

  /// [width] is the grid cell's width. The chip lays its label out on one
  /// line unless the label has a width of its own, so it gets one and wraps.
  Widget _chip(String category, double width) {
    final selected = widget.selected == category;
    return ChoiceChip(
      label: SizedBox(
        width: (width - 24).clamp(24.0, double.infinity),
        child: Row(
          children: [
            if (selected) ...[
              const Icon(Icons.check, size: 18, color: _ink),
              const SizedBox(width: 6),
            ],
            // The chip makes its label one line by default (DefaultTextStyle); wrap instead.
            Expanded(child: Text(category, softWrap: true, maxLines: 99, overflow: TextOverflow.visible)),
          ],
        ),
      ),
      selected: selected,
      showCheckmark: false,
      padding: EdgeInsets.zero,
      labelPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      selectedColor: _fill,
      backgroundColor: Colors.white,
      side: BorderSide(color: selected ? _ink : AppColors.border, width: selected ? 1.5 : 1),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
      labelStyle: TextStyle(
        color: selected ? _ink : AppColors.ink,
        fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
        fontSize: 13,
      ),
      onSelected: (_) => widget.onSelected(category),
    );
  }

  @override
  Widget build(BuildContext context) {
    final scale = MediaQuery.textScalerOf(context).scale(1).clamp(1.0, 2.0);
    // About 4 rows of 48 px chips with 8 px gaps, plus the box padding. With large
    // text the box grows by part of the text growth, so it still scrolls.
    final height = (4 * 48 + 3 * 8 + 16) * (1 + (scale - 1) * 0.6);
    List<Widget> rows(double width) {
      // Two columns; one when large text would otherwise break single words.
      if (width / scale < 220) {
        return [
          for (final category in widget.categories) ...[
            if (category != widget.categories.first) const SizedBox(height: 8),
            _chip(category, width),
          ],
        ];
      }
      final cell = (width - 8) / 2;
      final out = <Widget>[];
      for (var index = 0; index < widget.categories.length; index += 2) {
        final second = index + 1 < widget.categories.length ? widget.categories[index + 1] : null;
        if (out.isNotEmpty) out.add(const SizedBox(height: 8));
        // Top-aligned: a chip with a wrapped label is taller than its neighbour.
        // (IntrinsicHeight cannot measure a chip with a multi-line label.)
        out.add(Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: _chip(widget.categories[index], cell)),
            const SizedBox(width: 8),
            Expanded(child: second == null ? const SizedBox.shrink() : _chip(second, cell)),
          ],
        ));
      }
      return out;
    }
    return Container(
      key: const ValueKey('community-report-category-box'),
      height: height,
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: Stack(
        children: [
          NotificationListener<OverscrollNotification>(
            onNotification: _passOverscroll,
            child: Scrollbar(
              controller: _scroll,
              thumbVisibility: true,
              child: SingleChildScrollView(
                controller: _scroll,
                physics: const ClampingScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(8, 8, 14, 8),
                child: LayoutBuilder(
                  builder: (context, constraints) => Column(children: rows(constraints.maxWidth)),
                ),
              ),
            ),
          ),
          if (_moreBelow)
            Positioned(
              key: const ValueKey('community-report-category-fade'),
              left: 0,
              right: 0,
              bottom: 0,
              height: 32,
              child: const IgnorePointer(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [Color(0x00FFFFFF), Color(0xF2FFFFFF)],
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _SanitationReportPageState extends State<SanitationReportPage> {
  static const _maxPhotos = 5;
  static const _dailyLimit = 5;

  final TextEditingController _name = TextEditingController();
  final TextEditingController _contact = TextEditingController();
  final TextEditingController _address = TextEditingController();
  final TextEditingController _description = TextEditingController();
  // Kept internally for the map pin; never shown as raw text fields.
  final TextEditingController _latitude = TextEditingController();
  final TextEditingController _longitude = TextEditingController();
  late final ImagePicker _imagePicker = widget.imagePicker ?? ImagePicker();
  // First-error focus/scroll follows the form's order (Your details first).
  final ScrollController _pageScroll = ScrollController();
  final FocusNode _nameFocus = FocusNode();
  final FocusNode _contactFocus = FocusNode();
  final FocusNode _addressFocus = FocusNode();
  final FocusNode _descriptionFocus = FocusNode();
  final GlobalKey _nameKey = GlobalKey();
  final GlobalKey _contactKey = GlobalKey();
  final GlobalKey _categoryKey = GlobalKey();
  final GlobalKey _barangayKey = GlobalKey();
  final GlobalKey _addressKey = GlobalKey();
  final GlobalKey _descriptionKey = GlobalKey();
  final GlobalKey _consentKey = GlobalKey();
  List<XFile> _photos = [];
  String? _category;
  String? _barangay;
  bool _submitting = false;
  bool _locating = false;
  bool _showMap = false;
  bool _consentConfirmed = false;
  int _dailyCount = 0;

  late List<BarangayItem> _barangays = widget.barangays;

  /// One id for this fill of the form, reused on every retry, so a resend
  /// after a lost reply returns the saved report instead of a duplicate.
  /// A new form (a new page) gets a new id.
  final String _submissionId = newClientSubmissionId();

  /// Reporters cannot choose urgency; it always follows the category.
  String get _priority =>
      sanitationCategoryMetaFor(_category ?? '')?.priority ?? 'medium';

  @override
  void initState() {
    super.initState();
    _loadDailyCount();
    final draft = widget.initialDraft;
    if (draft != null) {
      _name.text = draft.name;
      _contact.text = draft.contactNumber;
      _address.text = draft.address;
      _category = draft.category.trim().isEmpty ? null : draft.category;
      _description.text = draft.description;
      _latitude.text = draft.latitude;
      _longitude.text = draft.longitude;
      _showMap = latLngFromText(draft.latitude, draft.longitude) != null;
      if (widget.barangays.any((item) => item.name == draft.barangay)) {
        _barangay = draft.barangay;
      }
    }
    _loadLiveBarangays();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        showSanitationScopeGuideDialog(context);
      }
    });
  }

  Future<void> _loadLiveBarangays() async {
    final refresh = widget.refreshBarangays;
    if (refresh == null) return;
    try {
      final live = await refresh();
      if (!mounted || live.isEmpty) return;
      setState(() {
        _barangays = live;
        if (!live.any((item) => item.name == _barangay)) _barangay = null;
      });
    } catch (_) {
      // Keep the list the form opened with.
    }
  }

  Future<void> _pickBarangay() async {
    final picked = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      builder: (context) => _BarangaySearchSheet(
        names: _barangays.map((item) => item.name).toList(),
      ),
    );
    if (picked != null && mounted) setState(() => _barangay = picked);
  }

  Future<void> _loadDailyCount() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final todayKey = 'mauban_report_${DateTime.now().toIso8601String().substring(0, 10)}';
      if (mounted) {
        setState(() {
          _dailyCount = prefs.getInt(todayKey) ?? 0;
        });
      }
    } catch (_) {}
  }

  Future<void> _incrementDailyCount() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final todayKey = 'mauban_report_${DateTime.now().toIso8601String().substring(0, 10)}';
      final current = prefs.getInt(todayKey) ?? 0;
      await prefs.setInt(todayKey, current + 1);
      if (mounted) {
        setState(() {
          _dailyCount = current + 1;
        });
      }
    } catch (_) {}
  }

  @override
  void dispose() {
    _name.dispose();
    _contact.dispose();
    _address.dispose();
    _description.dispose();
    _latitude.dispose();
    _longitude.dispose();
    _pageScroll.dispose();
    _nameFocus.dispose();
    _contactFocus.dispose();
    _addressFocus.dispose();
    _descriptionFocus.dispose();
    super.dispose();
  }

  Widget _sectionLabel(String text) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Text(
        text,
        style: const TextStyle(fontWeight: FontWeight.w800, color: AppColors.ink),
      ),
    );
  }

  InputDecoration _fieldDecoration(String label, {String? hint}) {
    return InputDecoration(
      labelText: label,
      hintText: hint,
      filled: true,
      fillColor: Colors.white,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: AppColors.border),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final categories = [
      if (_category != null && !sanitationReportCategories.contains(_category))
        _category!,
      ...sanitationReportCategories,
    ];
    final remaining = (_dailyLimit - _dailyCount).clamp(0, _dailyLimit);
    final pin = latLngFromText(_latitude.text, _longitude.text);

    return FormPageScaffold(
      title: 'Community Report',
      subtitle: '',
      controller: _pageScroll,
      children: [
        // a) Header with the scope guide link.
        Text(
          'Report an unsanitary condition',
          style: Theme.of(context).textTheme.titleLarge?.copyWith(
                fontWeight: FontWeight.w900,
                color: AppColors.ink,
              ),
        ),
        // Wraps (instead of overflowing) with large text.
        Wrap(
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            const Text(
              'Make sure the Sanitary Section covers it.',
              style: TextStyle(color: AppColors.muted, fontSize: 12.5),
            ),
            TextButton(
              onPressed: () => showSanitationScopeGuideDialog(context),
              style: TextButton.styleFrom(foregroundColor: AppColors.deepGreen),
              child: const Text("What's covered?"),
            ),
          ],
        ),
        const SizedBox(height: 12),

        // b) Identity first (required; the client does not act on anonymous reports).
        _sectionLabel('Your details'),
        LayoutBuilder(builder: (context, constraints) {
          final nameField = KeyedSubtree(
            key: _nameKey,
            child: TextField(
              controller: _name,
              focusNode: _nameFocus,
              textCapitalization: TextCapitalization.words,
              decoration: _fieldDecoration('Name *'),
            ),
          );
          final contactField = KeyedSubtree(
            key: _contactKey,
            child: TextField(
              controller: _contact,
              focusNode: _contactFocus,
              keyboardType: TextInputType.phone,
              decoration: _fieldDecoration('Contact no. *', hint: '09XXXXXXXXX'),
            ),
          );
          // Side by side unless the longer label would be cut at this text size.
          final label = TextPainter(
            text: TextSpan(text: 'Contact no. *', style: Theme.of(context).textTheme.bodyLarge),
            textScaler: MediaQuery.textScalerOf(context),
            textDirection: TextDirection.ltr,
            maxLines: 1,
          )..layout();
          final fits = (constraints.maxWidth - 10) / 2 >= label.width + 40;
          label.dispose();
          if (!fits) {
            return Column(children: [nameField, const SizedBox(height: 10), contactField]);
          }
          return Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(child: nameField),
              const SizedBox(width: 10),
              Expanded(child: contactField),
            ],
          );
        }),
        const SizedBox(height: 14),

        // c) Category: a bounded, scrollable box of chips (single select).
        _sectionLabel('What are you reporting? *'),
        KeyedSubtree(
          key: _categoryKey,
          child: _CommunityCategoryBox(
            categories: categories,
            selected: _category,
            onSelected: (category) => setState(() => _category = category),
          ),
        ),
        if (_category != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              'Selected: $_category',
              key: const ValueKey('community-report-selected'),
              style: const TextStyle(fontWeight: FontWeight.w700, color: Color(0xFF3B6D11)),
            ),
          ),
        const SizedBox(height: 10),

        // c) Read-only urgency, derived from the category.
        if (_category != null)
          Container(
            margin: const EdgeInsets.only(bottom: 12),
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            decoration: BoxDecoration(
              color: _priority == 'high'
                  ? const Color(0xFFFEF2F2)
                  : AppColors.canvas,
              borderRadius: BorderRadius.circular(10),
              border: Border.all(
                color: _priority == 'high'
                    ? const Color(0xFFFCA5A5)
                    : AppColors.border,
              ),
            ),
            child: Row(
              children: [
                Icon(
                  Icons.lock_outline,
                  size: 18,
                  color: _priority == 'high' ? AppColors.red : AppColors.muted,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    communityReportUrgencyBadge(_category!),
                    style: TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w700,
                      color: _priority == 'high' ? AppColors.red : AppColors.ink,
                    ),
                  ),
                ),
              ],
            ),
          )
        else
          const SizedBox(height: 12),

        // d) Barangay: 40 names, so a searchable sheet instead of a dropdown.
        Padding(
          key: _barangayKey,
          padding: const EdgeInsets.only(bottom: 12),
          child: InkWell(
            key: const ValueKey('barangay-field'),
            onTap: _pickBarangay,
            borderRadius: BorderRadius.circular(12),
            child: InputDecorator(
              decoration: _fieldDecoration('Barangay *').copyWith(
                suffixIcon: const Icon(Icons.arrow_drop_down),
              ),
              // Empty: only the label, inside the field. A hint here would be
              // drawn on top of it; once chosen, the label floats above.
              isEmpty: _barangay == null,
              child: Text(_barangay ?? ''),
            ),
          ),
        ),

        // e) Location: typed address, optional GPS pin on a small map.
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: TextField(
                key: _addressKey,
                controller: _address,
                focusNode: _addressFocus,
                textCapitalization: TextCapitalization.sentences,
                decoration: _fieldDecoration(
                  'Location / Address *',
                  hint: 'Street, landmark or purok',
                ),
              ),
            ),
            const SizedBox(width: 8),
            SizedBox(
              height: 56,
              child: OutlinedButton.icon(
                onPressed: _locating ? null : _captureLocation,
                icon: _locating
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.my_location),
                label: const Text('GPS'),
              ),
            ),
          ],
        ),
        if (!_showMap)
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              onPressed: () => setState(() => _showMap = true),
              icon: const Icon(Icons.map_outlined, size: 18),
              label: const Text('Adjust on map'),
            ),
          )
        else ...[
          const SizedBox(height: 10),
          SanitationOsmMapFrame(
            mapHeight: 200,
            borderRadius: 12,
            map: FlutterMap(
                key: ValueKey('${pin?.latitude},${pin?.longitude}'),
                options: MapOptions(
                  initialCenter: pin ?? const LatLng(14.185, 121.731),
                  initialZoom: pin == null ? 13 : 16,
                  minZoom: 8,
                  maxZoom: 18,
                  onTap: (_, tapped) => _setLocation(tapped),
                ),
                children: [
                  TileLayer(
                    urlTemplate: sanitationOsmTileUrl,
                    userAgentPackageName: sanitationOsmUserAgentPackageName,
                  ),
                  if (pin != null)
                    MarkerLayer(
                      markers: [
                        Marker(point: pin, width: 42, height: 42, child: const MapPin()),
                      ],
                    ),
                ],
              ),
          ),
          const Padding(
            padding: EdgeInsets.only(top: 4),
            child: Text(
              'Tap the map to move the pin.',
              style: TextStyle(color: AppColors.muted, fontSize: 11.5),
            ),
          ),
        ],
        const SizedBox(height: 12),

        // f) Description.
        TextField(
          key: _descriptionKey,
          controller: _description,
          focusNode: _descriptionFocus,
          maxLines: 5,
          maxLength: 1000,
          textCapitalization: TextCapitalization.sentences,
          decoration: _fieldDecoration('Describe what you saw *'),
        ),
        const SizedBox(height: 8),

        // g) Photos.
        _sectionLabel('Photos (up to $_maxPhotos)'),
        Row(
          children: [
            Expanded(
              child: _photoTile(
                icon: Icons.photo_camera_outlined,
                label: 'Take photo',
                onTap: () => _pickPhoto(ImageSource.camera),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: _photoTile(
                icon: Icons.photo_library_outlined,
                label: 'Upload',
                onTap: () => _pickPhoto(ImageSource.gallery),
              ),
            ),
          ],
        ),
        if (_photos.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (var index = 0; index < _photos.length; index++)
                  _photoThumbnail(index),
              ],
            ),
          ),
        const SizedBox(height: 16),

        // h) Privacy consent.
        KeyedSubtree(
          key: _consentKey,
          child: CheckboxListTile(
          key: const ValueKey('community-report-consent'),
          value: _consentConfirmed,
          onChanged: (value) => setState(() => _consentConfirmed = value ?? false),
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          title: const Text(
            'Privacy consent *',
            style: TextStyle(fontWeight: FontWeight.w800),
          ),
          subtitle: const Text(
            'I allow the Sanitary Section to use my name, contact number, '
            'photos and location to verify and follow up this report.',
          ),
        ),
        ),
        const SizedBox(height: 8),

        // j) Submit, remaining submissions, draft.
        SizedBox(
          height: 52,
          child: SubmitButton(
            key: const ValueKey('community-report-submit'),
            label: 'Submit report',
            loadingLabel: 'Sending...',
            loading: _submitting,
            onPressed: _submit,
          ),
        ),
        if (_submitting)
          const Padding(
            padding: EdgeInsets.only(top: 8),
            child: Text(
              'The first submit can take up to a minute while the server wakes up.',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 12, color: AppColors.muted),
            ),
          ),
        const SizedBox(height: 6),
        Text(
          remaining > 0
              ? '$remaining ${remaining == 1 ? 'report' : 'reports'} left today'
              : 'You have reached $_dailyLimit reports today.',
          textAlign: TextAlign.center,
          style: TextStyle(
            fontSize: 12,
            color: remaining > 0 ? AppColors.muted : AppColors.red,
          ),
        ),
        // Drafts are only visible (and retried) in the staff app.
        if (widget.saveDraftOnFailure)
          Center(
            child: TextButton.icon(
              onPressed: _submitting ? null : _saveDraft,
              icon: const Icon(Icons.save_outlined, size: 18),
              label: const Text('Save as draft'),
            ),
          ),
      ],
    );
  }

  Widget _photoTile({
    required IconData icon,
    required String label,
    required VoidCallback onTap,
  }) {
    final full = _photos.length >= _maxPhotos;
    return Material(
      color: Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: const BorderSide(color: AppColors.border),
      ),
      child: InkWell(
        onTap: full ? null : onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 16),
          child: Column(
            children: [
              Icon(icon, color: full ? AppColors.muted : AppColors.deepGreen),
              const SizedBox(height: 6),
              Text(
                label,
                style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12.5),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _photoThumbnail(int index) {
    final photo = _photos[index];
    return Stack(
      clipBehavior: Clip.none,
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(10),
          child: SizedBox(
            width: 72,
            height: 72,
            child: FutureBuilder<Uint8List>(
              future: photo.readAsBytes(),
              builder: (context, snapshot) => snapshot.hasData
                  ? Image.memory(snapshot.data!, fit: BoxFit.cover)
                  : Container(color: AppColors.canvas),
            ),
          ),
        ),
        Positioned(
          top: -8,
          right: -8,
          child: IconButton(
            tooltip: 'Remove',
            visualDensity: VisualDensity.compact,
            style: IconButton.styleFrom(backgroundColor: Colors.white),
            icon: const Icon(Icons.close, size: 16),
            onPressed: () => setState(() => _photos.removeAt(index)),
          ),
        ),
      ],
    );
  }

  /// First problem that blocks submission, in the form's order (same rules as
  /// the server), with the field to bring into view.
  (String, GlobalKey, FocusNode?)? _firstProblem() {
    if (_name.text.trim().isEmpty) return ('Enter your name.', _nameKey, _nameFocus);
    if (!isValidPhMobileNumber(_contact.text)) {
      return ('Enter a valid mobile number (e.g. 09171234567).', _contactKey, _contactFocus);
    }
    if (_category == null) return ('Choose what you are reporting.', _categoryKey, null);
    if (_barangay == null) return ('Choose a barangay.', _barangayKey, null);
    if (_address.text.trim().isEmpty) return ('Enter the location or address.', _addressKey, _addressFocus);
    if (_description.text.trim().isEmpty) return ('Describe what you saw.', _descriptionKey, _descriptionFocus);
    if (!_consentConfirmed) {
      return ('Privacy consent is required before submitting.', _consentKey, null);
    }
    return null;
  }

  /// Scrolls the page to [key] (building it first if the list has not yet)
  /// and focuses [focus] when the field takes text.
  Future<void> _revealProblem(GlobalKey key, FocusNode? focus) async {
    // A list item far from the screen is not built: step the page towards
    // the top (every check comes before the consent box) until it is.
    for (var step = 0; step < 20 && key.currentContext == null && _pageScroll.hasClients; step++) {
      final position = _pageScroll.position;
      if (position.pixels <= position.minScrollExtent) break;
      _pageScroll.jumpTo((position.pixels - position.viewportDimension * 0.8)
          .clamp(position.minScrollExtent, position.maxScrollExtent));
      await WidgetsBinding.instance.endOfFrame;
    }
    final target = key.currentContext;
    if (target == null || !mounted || !target.mounted) return;
    await Scrollable.ensureVisible(target, alignment: 0.1, duration: const Duration(milliseconds: 250));
    if (focus != null && mounted) focus.requestFocus();
  }

  Future<void> _submit() async {
    if (_submitting) return;
    if (_dailyCount >= _dailyLimit) {
      showAppMessage(
        context,
        'You have reached $_dailyLimit reports today. This limit helps prevent spam.',
      );
      return;
    }

    final problem = _firstProblem();
    if (problem != null) {
      showAppMessage(context, problem.$1);
      await _revealProblem(problem.$2, problem.$3);
      return;
    }

    final category = _category!;
    final barangay = _barangay!;
    setState(() => _submitting = true);

    try {
      final response = await widget.api.submitSanitationReport(
        name: formatProperName(_name.text),
        contactNumber: normalizePhMobileNumber(_contact.text),
        category: category,
        priority: _priority,
        barangay: barangay,
        locationAddress: _address.text.trim(),
        description: _description.text.trim(),
        photos: _photos,
        latitude: _latitude.text.trim(),
        longitude: _longitude.text.trim(),
        clientSubmissionId: _submissionId,
      );

      if (mounted) {
        await _incrementDailyCount();
        if (!mounted) return;
        final receipt = MobileSanitationReceipt.fromResponse(
          response,
          category: category,
          barangay: barangay,
        );
        await showSubmissionDialog(
          context,
          title: 'Report submitted',
          referenceLabel: 'Complaint ID',
          referenceValue: receipt.reference,
          message: 'The Sanitary Section has received it.',
          details: [
            'Category: ${receipt.category}',
            'Urgency: ${receipt.priorityLabel}',
            'Barangay: ${receipt.barangay}',
          ],
        );
        if (widget.initialDraft != null) {
          await SanitationDraftStore.removeReport(widget.initialDraft!.id);
        }
        if (mounted) Navigator.of(context).pop(receipt);
      }
    } catch (error) {
      // The form keeps everything it has (including photos) so the reporter
      // can send it again; only the staff app, which lists drafts, keeps one.
      if (widget.saveDraftOnFailure) {
        await SanitationDraftStore.upsertReport(_buildDraft());
      }
      if (mounted) {
        showAppMessage(context, communityReportFailureMessage(error));
      }
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _pickPhoto(ImageSource source) async {
    try {
      if (source == ImageSource.gallery) {
        final picked = await _imagePicker.pickMultiImage(
          imageQuality: 80,
          maxWidth: 1920,
          maxHeight: 1920,
        );
        if (picked.isNotEmpty) {
          setState(() {
            _photos.addAll(picked);
            if (_photos.length > _maxPhotos) {
              _photos = _photos.sublist(0, _maxPhotos);
              showAppMessage(context, 'Up to $_maxPhotos photos only.');
            }
          });
        }
      } else {
        final picked = await _imagePicker.pickImage(
          source: source,
          imageQuality: 80,
          maxWidth: 1920,
          maxHeight: 1920,
        );
        if (picked != null) {
          setState(() {
            _photos.add(picked);
            if (_photos.length > _maxPhotos) {
              _photos = _photos.sublist(0, _maxPhotos);
              showAppMessage(context, 'Up to $_maxPhotos photos only.');
            }
          });
        }
      }
    } catch (error) {
      if (mounted) showAppMessage(context, 'Photo capture failed: $error');
    }
  }

  Future<void> _captureLocation() async {
    setState(() => _locating = true);

    try {
      final enabled = await Geolocator.isLocationServiceEnabled();
      if (!enabled) {
        throw Exception('Please turn on location services first.');
      }

      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }

      if (permission == LocationPermission.denied ||
          permission == LocationPermission.deniedForever) {
        throw Exception('Location permission is required.');
      }

      final position = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.high,
        ),
      );

      setState(() {
        _latitude.text = position.latitude.toStringAsFixed(6);
        _longitude.text = position.longitude.toStringAsFixed(6);
        _showMap = true;
      });
    } catch (error) {
      if (mounted) showAppMessage(context, error.toString());
    } finally {
      if (mounted) setState(() => _locating = false);
    }
  }

  void _setLocation(LatLng point) {
    setState(() {
      _latitude.text = point.latitude.toStringAsFixed(6);
      _longitude.text = point.longitude.toStringAsFixed(6);
    });
  }

  Future<void> _saveDraft() async {
    await SanitationDraftStore.upsertReport(_buildDraft());
    if (mounted) {
      showAppMessage(context, 'Draft saved for pending sync.');
      Navigator.of(context).pop();
    }
  }

  SanitationReportDraft _buildDraft() {
    return SanitationReportDraft(
      id:
          widget.initialDraft?.id ??
          DateTime.now().millisecondsSinceEpoch.toString(),
      name: _name.text.trim(),
      contactNumber: _contact.text.trim(),
      category: _category ?? '',
      priority: _priority,
      barangay: _barangay ?? '',
      description: _description.text.trim(),
      address: _address.text.trim(),
      latitude: _latitude.text.trim(),
      longitude: _longitude.text.trim(),
      isAnonymous: false,
      createdAt:
          widget.initialDraft?.createdAt ?? DateTime.now().toIso8601String(),
    );
  }
}

class SanitationStaffIdentity {
  const SanitationStaffIdentity({
    this.displayName = '',
    this.username = '',
    this.roleLabel = '',
    this.id,
  });

  /// The account id (`/auth/me/`), used to tell which reports are assigned to this account.
  final int? id;
  final String displayName;
  final String username;
  final String roleLabel;

  String get name => displayName.trim().isNotEmpty
      ? displayName.trim()
      : username.trim().isNotEmpty
      ? username.trim()
      : 'Sanitary Inspector';

  factory SanitationStaffIdentity.fromJson(Map<String, dynamic> data) {
    final user = Map<String, dynamic>.from(data['user'] as Map? ?? {});
    final profile = Map<String, dynamic>.from(user['profile'] as Map? ?? {});
    return SanitationStaffIdentity(
      displayName: '${user['display_name'] ?? ''}'.trim(),
      username: '${user['username'] ?? ''}'.trim(),
      roleLabel: '${profile['role_label'] ?? profile['role'] ?? ''}'.trim(),
      id: user['id'] is int ? user['id'] as int : null,
    );
  }
}

/// Keeps bottom-navigation labels on one line (e.g. "Households" at 320 px with
/// enlarged text) by capping the text scale for the bar only, and only when a label
/// would otherwise wrap. The user's text size is untouched everywhere else, and
/// labels never shrink below [minScale] of the base size.
class SanitationNavLabelFit extends StatelessWidget {
  const SanitationNavLabelFit({
    super.key,
    required this.labels,
    required this.child,
    this.minScale = 0.8,
  });

  final List<String> labels;
  final Widget child;
  final double minScale;

  @override
  Widget build(BuildContext context) {
    final media = MediaQuery.of(context);
    final style = (Theme.of(context).textTheme.labelMedium ??
            const TextStyle(fontSize: 12))
        .copyWith(fontWeight: FontWeight.w700);
    final base = style.fontSize ?? 12;
    var widest = 0.0;
    for (final label in labels) {
      final painter = TextPainter(
        text: TextSpan(text: label, style: style),
        textDirection: TextDirection.ltr,
        maxLines: 1,
      )..layout();
      if (painter.width > widest) widest = painter.width;
      painter.dispose();
    }
    if (labels.isEmpty || widest <= 0) return child;
    final available = media.size.width / labels.length - 6;
    final fits = available / widest;
    final requested = media.textScaler.scale(base) / base;
    if (requested <= fits) return child;
    final capped = fits < minScale ? minScale : fits;
    return MediaQuery(
      data: media.copyWith(textScaler: TextScaler.linear(capped)),
      child: child,
    );
  }
}

class SanitationMobileShell extends StatefulWidget {
  const SanitationMobileShell({
    super.key,
    required this.api,
    required this.bootstrap,
    required this.onRefresh,
    this.onLogout,
    this.onSessionExpired,
  });

  final TourismApi api;
  final SanitationBootstrap bootstrap;
  final Future<SanitationBootstrap> Function() onRefresh;
  final VoidCallback? onLogout;
  final VoidCallback? onSessionExpired;

  @override
  State<SanitationMobileShell> createState() => _SanitationMobileShellState();
}

class _SanitationMobileShellState extends State<SanitationMobileShell> {
  final GlobalKey<ScaffoldState> _scaffoldKey = GlobalKey<ScaffoldState>();
  final List<MobileSanitationReceipt> _reports = [];
  final List<MobileSanitationInspectionReceipt> _inspections = [];
  final List<MobileHouseholdSurveyReceipt> _householdSurveys = [];
  List<SanitationReportDraft> _drafts = [];
  late SanitationBootstrap _bootstrap;
  SanitationStaffIdentity _identity = const SanitationStaffIdentity();
  SanitationDashboardState _dashboard = const SanitationDashboardState.loading();
  int _dashboardLoad = 0;
  bool _sessionExpired = false;
  int _index = 0;
  bool _refreshing = false;
  String _establishmentFilterStatus = 'All Status';
  String _establishmentFilterPermit = 'All Permits';
  // Kept here so the Households filters survive refresh, tab changes and returning from a
  // household; this shell (and so the filters) is gone on sign-out.
  HouseholdListFilters _householdFilters = const HouseholdListFilters();
  // N3: this session's notifications (badge polling, list). Created here, so it exists only while
  // signed in, starts on login and stops on sign-out (this shell is disposed).
  late final SanitationNotificationCenter _notices =
      SanitationNotificationCenter(widget.api, onUnauthorized: _expireSession);

  @override
  void initState() {
    super.initState();
    setWebBranding(WebBrandingModule.sanitation);
    _bootstrap = widget.bootstrap;
    _loadDrafts();
    _loadStaffIdentity();
    _loadStaffRecords();
    _notices.start();
  }

  @override
  void dispose() {
    _notices.dispose();
    super.dispose();
  }

  /// The inspector picker's accounts, to tell which reports are assigned to this account. Null until
  /// read, and null again if it cannot be: then nothing is claimed as assigned.
  List<SanitationInspectorOption>? _inspectors;
  bool _inspectorsFailed = false, _inspectorsLoading = false;

  /// Only asked when a report names an inspector, so a phone with no such report makes no extra request.
  void _maybeLoadInspectors() {
    if (_inspectors != null || _inspectorsFailed || _inspectorsLoading || _sessionExpired || _identity.id == null) return;
    if (!_bootstrap.complaints.any((item) => item.isActive && item.assignedInspector.trim().isNotEmpty)) return;
    _inspectorsLoading = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(_loadInspectors());
    });
  }

  Future<void> _loadInspectors() async {
    try {
      final rows = await widget.api.fetchSanitationInspectors();
      _inspectorsLoading = false;
      if (!mounted || _sessionExpired) return;
      setState(() {
        _inspectorsFailed = false;
        _inspectors = [
          for (final row in rows)
            if (row['id'] is int && row['name'] is String) SanitationInspectorOption(row['id'] as int, row['name'] as String),
        ];
      });
    } catch (_) {
      _inspectorsLoading = false;
      if (!mounted || _sessionExpired) return;
      setState(() {
        _inspectors = null;
        _inspectorsFailed = true;
      });
    }
  }

  List<SanitationComplaintItem> get _assignedToMe => reportsAssignedTo(
      accountId: _identity.id, inspectors: _inspectors, reports: _bootstrap.complaints);

  Future<void> _loadStaffIdentity() async {
    try {
      final data = await widget.api.fetchSanitationStaffIdentity();
      if (!mounted || _sessionExpired) return;
      setState(() => _identity = SanitationStaffIdentity.fromJson(data));
    } catch (error) {
      if (!mounted || _sessionExpired) return;
      if (error is ApiException && error.statusCode == 409) return;
      if (error is ApiException && error.isUnauthorized) {
        await _expireSession(error);
      } else {
        showAppMessage(context, 'Could not load staff identity.');
      }
    }
  }

  Future<void> _expireSession(ApiException error) async {
    if (_sessionExpired) return;
    if (!await expireRejectedStaffSession(error) || !mounted || _sessionExpired ||
        !error.targetsCurrentStaffSession) return;
    _sessionExpired = true;
    if (!mounted) return;
    setState(() => _identity = const SanitationStaffIdentity());
    if (widget.onSessionExpired != null) {
      widget.onSessionExpired!();
    } else {
      showAppMessage(context, 'Your session expired, please sign in again.');
    }
  }

  /// Staff records are served behind login, so they are loaded with the staff
  /// token and layered over the public bootstrap (business types, barangays).
  /// Returns false when they could not be loaded.
  Future<bool> _loadStaffRecords() async {
    final load = ++_dashboardLoad;
    setState(() => _dashboard = const SanitationDashboardState.loading());
    try {
      final staff = await widget.api.fetchSanitationStaffRecords();
      if (!mounted || _sessionExpired) return false;
      if (load != _dashboardLoad) return false;
      setState(() => _bootstrap = mergeSanitationStaffRecords(_bootstrap, staff));
      await for (final state in widget.api.loadSanitationDashboard(staffRecords: staff)) {
        if (!mounted || _sessionExpired || load != _dashboardLoad) return false;
        setState(() => _dashboard = state);
        final error = state.error;
        if (error is ApiException && error.isUnauthorized) {
          await _expireSession(error);
          return false;
        }
      }
      return true;
    } catch (error) {
      if (!mounted || _sessionExpired || load != _dashboardLoad) return false;
      if (error is ApiException && error.statusCode == 409) return false;
      setState(() => _dashboard = SanitationDashboardState.unavailable(error));
      if (error is ApiException && error.isUnauthorized) {
        await _expireSession(error);
      } else if (error is ApiException && error.isForbidden) {
        showAppMessage(context, 'This account cannot load sanitation records.');
      } else {
        showAppMessage(context, 'Could not load sanitation records: ${conciseError(error)}');
      }
      return false;
    }
  }

  void _filterEstablishments({String? status, String? permit}) {
    setState(() {
      _establishmentFilterStatus = status ?? 'All Status';
      _establishmentFilterPermit = permit ?? 'All Permits';
      _index = 1;
    });
  }

  Widget _buildSanitationDrawer(BuildContext context) {
    return Drawer(
      child: SafeArea(
        child: ListView(
          padding: EdgeInsets.zero,
          children: [
            Container(
              padding: const EdgeInsets.fromLTRB(20, 24, 20, 20),
              decoration: const BoxDecoration(
                color: AppColors.deepGreen,
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  CircleAvatar(
                    radius: 28,
                    backgroundColor: Colors.white.withValues(alpha: 0.2),
                    child: const Icon(
                      Icons.health_and_safety_outlined,
                      size: 32,
                      color: Colors.white,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Text(
                    _identity.name,
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 18,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    'Mauban RHU / Sanitation Unit',
                    style: TextStyle(
                      color: Colors.white.withValues(alpha: 0.8),
                      fontSize: 13,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 8),
            ListTile(
              leading: const Icon(Icons.person_outline, color: AppColors.deepGreen),
              title: const Text('Profile'),
              onTap: () {
                Navigator.of(context).pop();
                setState(() => _index = 4);
              },
            ),
            ListTile(
              leading: const Icon(Icons.fact_check_outlined, color: AppColors.deepGreen),
              title: const Text('New Establishment Inspection', style: TextStyle(fontWeight: FontWeight.w600)),
              onTap: () {
                Navigator.of(context).pop();
                _openInspection(null);
              },
            ),
            ListTile(
              leading: const Icon(Icons.badge_outlined, color: AppColors.deepGreen),
              title: const Text('Sanitary Permits', style: TextStyle(fontWeight: FontWeight.w600)),
              onTap: () {
                Navigator.of(context).pop();
                _openPermits();
              },
            ),
            ListTile(
              leading: const Icon(Icons.flag_outlined, color: AppColors.deepGreen),
              title: const Text('Complaints', style: TextStyle(fontWeight: FontWeight.w600)),
              onTap: () {
                Navigator.of(context).pop();
                _openComplaints();
              },
            ),
            ListTile(
              leading: const Icon(Icons.assignment_outlined, color: AppColors.deepGreen),
              title: const Text('Household Survey', style: TextStyle(fontWeight: FontWeight.w600)),
              onTap: () {
                Navigator.of(context).pop();
                _openHouseholdSurvey();
              },
            ),
            ListTile(
              leading: const Icon(Icons.notifications_outlined, color: AppColors.deepGreen),
              title: const Text('Notifications', style: TextStyle(fontWeight: FontWeight.w600)),
              onTap: () {
                Navigator.of(context).pop();
                _openNotifications();
              },
            ),
            ListTile(
              leading: const Icon(Icons.receipt_long_outlined, color: AppColors.deepGreen),
              title: const Text('Submitted Inspections & Surveys', style: TextStyle(fontWeight: FontWeight.w600)),
              onTap: () {
                Navigator.of(context).pop();
                setState(() => _index = 4);
              },
            ),
            const Divider(),
            if (widget.onLogout != null)
              ListTile(
                leading: const Icon(Icons.logout_outlined, color: AppColors.red),
                title: const Text('Sign out', style: TextStyle(color: AppColors.red, fontWeight: FontWeight.w600)),
                onTap: () {
                  Navigator.of(context).pop();
                  widget.onLogout!();
                },
              ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    setWebBranding(WebBrandingModule.sanitation);
    _maybeLoadInspectors();
    final pages = [
      SanitationDashboardPage(
        identity: _identity,
        bootstrap: _bootstrap,
        dashboard: _dashboard,
        api: widget.api,
        assignedToMe: _assignedToMe,
        assignedUnavailable: _inspectorsFailed,
        onOpenInspection: _openInspection,
        onOpenComplaints: _openComplaints,
        onOpenNotifications: _openNotifications,
        onOpenEstablishments: () => _filterEstablishments(),
        onOpenProfile: () => setState(() => _index = 4),
        onOpenDueInspections: _openDueInspections,
        onOpenPendingComplaints: () => _openComplaints(pendingOnly: true),
        onOpenHouseholdsThisMonth: _openHouseholdsThisMonth,
        onOpenViolations: () => _filterEstablishments(status: 'violation'),
        onOpenPermitFollowUp: () => _filterEstablishments(permit: 'renewal_due'),
        onOpenMenu: () => _scaffoldKey.currentState?.openDrawer(),
        onRefresh: _refreshBootstrap,
        refreshing: _refreshing,
      ),
      SanitationEstablishmentsPage(
        establishments: _bootstrap.establishments,
        onOpenInspection: _openInspection,
        onOpenFrontPhoto: _openEstablishmentPhoto,
        onOpenLocation: _openEstablishmentLocation,
        onOpenEstablishment: _openEstablishmentProfile,
        onOpenMenu: () => _scaffoldKey.currentState?.openDrawer(),
        onRefresh: _refreshBootstrap,
        refreshing: _refreshing,
        initialComplianceStatus: _establishmentFilterStatus,
        initialPermitStatus: _establishmentFilterPermit,
      ),
      SanitationMapPage(
        api: widget.api,
        establishments: _bootstrap.establishments,
        householdRecords: _bootstrap.householdRecords,
        onOpenMenu: () => _scaffoldKey.currentState?.openDrawer(),
        onRefresh: _refreshBootstrap,
        refreshing: _refreshing,
        onOpenHousehold: _openHouseholdProfile,
        onOpenEstablishment: _openEstablishmentProfile,
        onSessionError: _expireSession,
      ),
      SanitationHouseholdsPage(
        householdRecords: _bootstrap.householdRecords,
        filters: _householdFilters,
        onFiltersChanged: (filters) => setState(() => _householdFilters = filters),
        onOpenHouseholdSurvey: _openHouseholdSurvey,
        onOpenHousehold: _openHouseholdProfile,
        onOpenMenu: () => _scaffoldKey.currentState?.openDrawer(),
        onRefresh: _refreshBootstrap,
        refreshing: _refreshing,
      ),
      SanitationActionsPage(
        identity: _identity,
        bootstrap: _bootstrap,
        inspections: _inspections,
        householdSurveys: _householdSurveys,
        onOpenInspection: _openInspection,
        onOpenPermits: _openPermits,
        onOpenHouseholdSurvey: _openHouseholdSurvey,
        onOpenNotifications: _openNotifications,
        onOpenMenu: () => _scaffoldKey.currentState?.openDrawer(),
        onLogout: widget.onLogout,
        onRefresh: _refreshBootstrap,
        refreshing: _refreshing,
      ),
    ];

    return SanitationNotificationScope(
      center: _notices,
      open: _openNotifications,
      child: Scaffold(
      key: _scaffoldKey,
      drawer: _buildSanitationDrawer(context),
      body: SafeArea(
        top: true,
        bottom: false,
        child: RefreshIndicator(
          onRefresh: _refreshBootstrap,
          child: pages[_index],
        ),
      ),
      bottomNavigationBar: SanitationNavLabelFit(
        labels: const ['Home', 'Records', 'Map', 'Households', 'Profile'],
        child: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (value) => setState(() => _index = value),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.home_outlined), label: 'Home'),
          NavigationDestination(
            icon: Icon(Icons.apartment_outlined),
            label: 'Records',
          ),
          NavigationDestination(icon: Icon(Icons.map_outlined), label: 'Map'),
          NavigationDestination(
            icon: Icon(Icons.home_work_outlined),
            label: 'Households',
          ),
          NavigationDestination(
            icon: Icon(Icons.person_outline),
            label: 'Profile',
          ),
        ],
      ),
      ),
      ),
    );
  }

  Future<void> _openDashboardList(
    String title,
    Widget Function(Future<void> Function() refresh) buildList,
  ) async {
    await Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) =>
      StatefulBuilder(builder: (routeContext, update) {
        Future<void> refresh() async {
          final pending = _refreshBootstrap();
          update(() {});
          await pending;
          if (routeContext.mounted) update(() {});
        }
        return Scaffold(
          appBar: AppBar(title: Text(title)),
          body: _dashboard.data == null
            ? Center(child: Text(_dashboard.status == SanitationDashboardStatus.loading
                ? 'Loading records...' : 'Records unavailable. Return to Home and refresh to retry.'))
            : buildList(refresh),
        );
      }),
    ));
  }

  Future<void> _openDueInspections() => _openDashboardList(
    'Due for inspection',
    (refresh) {
      final ids = _dashboard.data!.dueInspections.map((item) => item.establishmentId).toSet();
      return SanitationEstablishmentsPage(
        establishments: _bootstrap.establishments.where((item) => ids.contains(item.id)).toList(),
        onOpenInspection: _openInspection,
        onOpenFrontPhoto: _openEstablishmentPhoto,
        onOpenLocation: _openEstablishmentLocation,
        onRefresh: refresh,
        refreshing: _refreshing,
      );
    },
  );

  Future<void> _openHouseholdsThisMonth() => _openDashboardList(
    'Households this month',
    (refresh) {
      final now = DateTime.now();
      final latest = <String, HouseholdSanitationItem>{};
      for (final item in _bootstrap.householdRecords) {
        final date = sanitationDashboardDate(item.surveyDate);
        if (date == null) continue;
        final key = '${item.surveyValues?['id'] ?? item.householdCode}';
        final previous = latest[key];
        if (previous == null || date.isAfter(sanitationDashboardDate(previous.surveyDate)!)) {
          latest[key] = item;
        }
      }
      return SanitationHouseholdsPage(
        householdRecords: latest.values.where((item) {
          final date = sanitationDashboardDate(item.surveyDate)!;
          return date.year == now.year && date.month == now.month;
        }).toList(),
        onOpenHouseholdSurvey: () => _openHouseholdSurvey(),
        onOpenHousehold: (item) => _openHouseholdProfile(item, onEdited: refresh),
        onRefresh: refresh,
        refreshing: _refreshing,
      );
    },
  );

  Future<void> _openComplaints({bool pendingOnly = false}) async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute(
        builder: (context) => StatefulBuilder(
          builder: (routeContext, refreshRoute) {
            // Keep the existing screen current after refreshes and draft actions.
            Future<void> runAndRefresh(Future<void> Function() action) async {
              final pending = action();
              if (routeContext.mounted) refreshRoute(() {});
              try {
                await pending;
              } finally {
                if (routeContext.mounted) refreshRoute(() {});
              }
            }

            return Scaffold(
              appBar: AppBar(title: Text(pendingOnly ? 'Pending complaints' : 'Complaints')),
              body: RefreshIndicator(
                onRefresh: () => runAndRefresh(_refreshBootstrap),
                child: pendingOnly && _dashboard.data == null
                  ? ListView(children: [Padding(
                      padding: const EdgeInsets.all(24),
                      child: Text(_dashboard.status == SanitationDashboardStatus.loading
                        ? 'Loading pending complaints...' : 'Pending complaints unavailable. Refresh to retry.'),
                    )])
                  : SanitationReportsPage(
                  complaintsOnly: pendingOnly,
                  reports: _reports,
                  drafts: _drafts,
                  complaints: pendingOnly ? (_dashboard.data?.newComplaints ?? []) : latestActiveReports(_bootstrap.complaints),
                  householdRecords: _bootstrap.householdRecords,
                  api: widget.api,
                  assignedToMe: _assignedToMe,
                  onOpenReport: () => runAndRefresh(_openReport),
                  onEditDraft: (draft) => runAndRefresh(() => _editReportDraft(draft)),
                  onRetryDraft: (draft) => runAndRefresh(() => _retryReportDraft(draft)),
                  onDeleteDraft: (draft) => runAndRefresh(() => _deleteReportDraft(draft)),
                  onOpenHouseholdSurvey: () => runAndRefresh(_openHouseholdSurvey),
                  onRefresh: () => runAndRefresh(_refreshBootstrap),
                  refreshing: _refreshing,
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  Future<void> _openReport() async {
    final receipt = await Navigator.of(context).push<MobileSanitationReceipt>(
      MaterialPageRoute(
        builder: (context) => SanitationReportPage(
          api: widget.api,
          barangays: widget.bootstrap.barangays,
          saveDraftOnFailure: true,
          refreshBarangays: widget.bootstrap.isOffline
              ? () async => (await widget.onRefresh()).barangays
              : null,
        ),
      ),
    );

    if (receipt != null) {
      setState(() => _reports.insert(0, receipt));
      await _refreshBootstrap(silent: true);
    }

    await _loadDrafts();
  }

  Future<void> _editReportDraft(SanitationReportDraft draft) async {
    final receipt = await Navigator.of(context).push<MobileSanitationReceipt>(
      MaterialPageRoute(
        builder: (context) => SanitationReportPage(
          api: widget.api,
          barangays: widget.bootstrap.barangays,
          initialDraft: draft,
          saveDraftOnFailure: true,
          refreshBarangays: widget.bootstrap.isOffline
              ? () async => (await widget.onRefresh()).barangays
              : null,
        ),
      ),
    );

    if (receipt != null) {
      setState(() => _reports.insert(0, receipt));
      await _refreshBootstrap(silent: true);
    }

    await _loadDrafts();
  }

  Future<void> _retryReportDraft(SanitationReportDraft draft) async {
    if (draft.name.trim().isEmpty ||
        !isValidPhMobileNumber(draft.contactNumber) ||
        draft.description.trim().isEmpty) {
      showAppMessage(context, 'Edit the draft before retrying.');
      return;
    }

    if (draft.address.trim().isEmpty) {
      showAppMessage(context, 'Edit the draft and add its location first.');
      return;
    }

    try {
      final response = await widget.api.submitSanitationReportDraft(draft);
      final receipt = MobileSanitationReceipt.fromJson(response);
      await SanitationDraftStore.removeReport(draft.id);
      if (!mounted) return;
      setState(() => _reports.insert(0, receipt));
      await _loadDrafts();
      await _refreshBootstrap(silent: true);
      if (mounted) showAppMessage(context, 'Draft synced successfully.');
    } catch (error) {
      if (mounted) showAppMessage(context, error.toString());
    }
  }

  Future<void> _deleteReportDraft(SanitationReportDraft draft) async {
    await SanitationDraftStore.removeReport(draft.id);
    await _loadDrafts();
    if (mounted) showAppMessage(context, 'Draft deleted.');
  }

  Future<void> _openEstablishmentLocation(SanitationEstablishment establishment) async {
    if (establishment.id <= 0) return;
    final saved = await Navigator.of(context).push<bool>(MaterialPageRoute(
      builder: (_) => SavedSanitationLocationPage(api: widget.api,
        recordId: establishment.id, household: false, barangays: _bootstrap.barangays)));
    if (mounted && saved == true) await _refreshBootstrap(silent: true);
  }

  /// The read-only profile; its actions are the Records card's own. The Back button returns to the
  /// tab and filters the user came from.
  Future<void> _openEstablishmentProfile(SanitationEstablishment establishment) async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute(
        builder: (_) => EstablishmentProfilePage(
          api: widget.api,
          establishment: establishment,
          latest: (current) =>
              _bootstrap.establishments.where((item) => item.id == current.id).firstOrNull ?? current,
          onInspect: (current) => _openInspection(current),
          onFrontPhoto: _openEstablishmentPhoto,
          onLocation: _openEstablishmentLocation,
          onSessionExpired: widget.onSessionExpired,
          onLogout: widget.onLogout,
        ),
      ),
    );
  }

  Future<void> _openEstablishmentPhoto(SanitationEstablishment establishment) async {
    if (establishment.id <= 0) return;
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (context) => EstablishmentFrontPhotoPage(
          api: widget.api,
          establishment: establishment,
        ),
      ),
    );
  }

  Future<void> _openInspection([SanitationEstablishment? establishment]) async {
    final receipt = await Navigator.of(context)
        .push<MobileSanitationInspectionReceipt>(
          MaterialPageRoute(
            builder: (context) => NewInspectionPage(
              api: widget.api,
              bootstrap: _bootstrap,
              initialEstablishment: establishment,
              onLogout: widget.onLogout,
              onSessionExpired: widget.onSessionExpired,
            ),
          ),
        );

    if (receipt != null) {
      setState(() => _inspections.insert(0, receipt));
      await _refreshBootstrap(silent: true);
    }
  }

  Future<void> _openHouseholdProfile(HouseholdSanitationItem household,
      {Future<void> Function()? onEdited}) async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute(
        builder: (_) => HouseholdProfilePage(
          api: widget.api,
          household: household,
          onLogout: widget.onLogout,
          onSessionExpired: widget.onSessionExpired,
          onEdit: (current) async {
            final refreshed = await _openHouseholdSurvey(current);
            if (!mounted) return;
            // The list is refreshed on return from the form, saved or not (a photo or the
            // location may have changed); the profile re-reads its own record.
            if (onEdited != null) {
              unawaited(onEdited());
            } else if (!refreshed) {
              unawaited(_refreshBootstrap(silent: true));
            }
          },
        ),
      ),
    );
  }

  /// Completes true when something was saved and the records were reloaded.
  Future<bool> _openHouseholdSurvey([HouseholdSanitationItem? household]) async {
    final receipt = await Navigator.of(context).push<MobileHouseholdSurveyReceipt>(
      MaterialPageRoute(
        builder: (context) => HouseholdSurveyPage(
          api: widget.api,
          barangays: _bootstrap.barangays,
          household: household,
          onLogout: widget.onLogout,
          onSessionExpired: widget.onSessionExpired,
        ),
      ),
    );

    if (receipt == null) return false;
    setState(() => _householdSurveys.insert(0, receipt));
    await _refreshBootstrap(silent: true);
    return true;
  }

  Future<void> _openPermits() async {
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (context) =>
            SanitationPermitsPage(establishments: _bootstrap.establishments),
      ),
    );
  }

  Future<void> _openNotifications() async {
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (context) => SanitationStaffNotificationsPage(
          center: _notices,
          // Public advisories stay on this page; the computed complaint/permit rows are replaced by
          // the real notifications (the bootstrap still sends them for older apps).
          advisories: _bootstrap.notifications.where((item) => item.id.startsWith('advisory-')).toList(),
          onOpen: _openNotice,
        ),
      ),
    );
  }

  /// The screen of a notice, when the app has one: an assigned inspection (its location on the map),
  /// complaints, households, the establishment records.
  void _openNotice(StaffNotification notice) {
    if (notice.title == 'Inspection assigned' && notice.relatedModel == 'SanitaryComplaint') {
      _openAssignment(notice);
      return;
    }
    final kind = staffNoticeKind(notice);
    final model = notice.relatedModel;
    final toRecords = kind == 'establishment' || kind == 'violation' ||
        model == 'SanitaryEnforcementStage' || model == 'SanitaryInspection';
    if (kind != 'report' && kind != 'household' && !toRecords) return; // mark read only
    Navigator.of(context).pop();
    if (kind == 'report') {
      _openComplaints();
    } else if (kind == 'household') {
      setState(() => _index = 3);
    } else {
      _filterEstablishments();
    }
  }

  SanitationComplaintItem? _assignedComplaint(StaffNotification notice) {
    final id = int.tryParse(notice.relatedObjectId);
    if (id == null) return null;
    for (final complaint in _bootstrap.complaints) {
      if (complaint.id == id) return complaint;
    }
    return null;
  }

  Future<void> _openAssignment(StaffNotification notice) async {
    var complaint = _assignedComplaint(notice);
    if (complaint == null) {
      await _loadStaffRecords(); // a report assigned after the last refresh
      if (!mounted) return;
      complaint = _assignedComplaint(notice);
    }
    if (complaint == null) {
      showAppMessage(context, 'This report is no longer in the open reports list.');
      return;
    }
    await Navigator.of(context).push(
      MaterialPageRoute(builder: (context) => SanitationAssignmentMapPage(complaint: complaint!)),
    );
  }

  Future<void> _refreshBootstrap({bool silent = false}) async {
    if (_refreshing || _sessionExpired) return;
    ++_dashboardLoad; // Discard an older load while the refresh fetches bootstrap.
    _inspectorsFailed = false; // A refresh also retries the inspector list.
    setState(() {
      _refreshing = true;
      _dashboard = const SanitationDashboardState.loading();
    });
    try {
      final updated = await widget.onRefresh();
      if (!mounted || _sessionExpired) return;
      setState(() => _bootstrap = updated);
      if (updated.isOffline) {
        ++_dashboardLoad;
        setState(() => _dashboard = SanitationDashboardState.unavailable(
          StateError('Sanitation service unavailable'),
        ));
        if (!silent) showAppMessage(context, 'Cannot reach Sanitary Web System.');
      } else {
        final staffLoaded = await _loadStaffRecords();
        if (mounted && !silent && staffLoaded) {
          showAppMessage(context, 'Sanitation records refreshed.');
        }
      }
    } catch (error) {
      if (!mounted || _sessionExpired) return;
      ++_dashboardLoad;
      setState(() => _dashboard = SanitationDashboardState.unavailable(error));
      if (error is ApiException && error.isUnauthorized) await _expireSession(error);
    } finally {
      if (mounted) setState(() => _refreshing = false);
    }
  }

  Future<void> _loadDrafts() async {
    final drafts = await SanitationDraftStore.loadReports();
    if (mounted) setState(() => _drafts = drafts);
  }
}

// Home-only styling; shared colors and other sanitation screens are unchanged.
const _sanitationHomeBackground = Color(0xFFF3F7F4);
const _sanitationHomePrimary = Color(0xFF1E6B45);
const _sanitationHomeDark = Color(0xFF154F33);
const _sanitationHomeBorder = Color(0xFFD5E2D9);

class SanitationDashboardPage extends StatelessWidget {
  const SanitationDashboardPage({
    super.key,
    required this.identity,
    required this.bootstrap,
    required this.dashboard,
    this.api,
    this.assignedToMe = const [],
    this.assignedUnavailable = false,
    required this.onOpenInspection,
    required this.onOpenComplaints,
    required this.onOpenNotifications,
    required this.onOpenEstablishments,
    this.onOpenDueInspections,
    this.onOpenPendingComplaints,
    this.onOpenHouseholdsThisMonth,
    this.onOpenProfile,
    this.onOpenViolations,
    this.onOpenPermitFollowUp,
    this.onOpenMenu,
    required this.onRefresh,
    required this.refreshing,
  });

  final SanitationStaffIdentity identity;
  final SanitationBootstrap bootstrap;
  final SanitationDashboardState dashboard;

  /// Opens a report's profile (photo lookup); the active and assigned reports come from [bootstrap].
  final TourismApi? api;
  final List<SanitationComplaintItem> assignedToMe;
  final bool assignedUnavailable;
  final ValueChanged<SanitationEstablishment?> onOpenInspection;
  final VoidCallback onOpenComplaints;
  final VoidCallback onOpenNotifications;
  final VoidCallback onOpenEstablishments;
  final VoidCallback? onOpenDueInspections;
  final VoidCallback? onOpenPendingComplaints;
  final VoidCallback? onOpenHouseholdsThisMonth;
  final VoidCallback? onOpenProfile;
  final VoidCallback? onOpenViolations;
  final VoidCallback? onOpenPermitFollowUp;
  final VoidCallback? onOpenMenu;
  final Future<void> Function() onRefresh;
  final bool refreshing;

  Widget _card(Widget child, {Key? key}) => Material(
    key: key,
    color: Colors.white,
    shape: RoundedRectangleBorder(
      side: const BorderSide(color: _sanitationHomeBorder),
      borderRadius: BorderRadius.circular(18),
    ),
    clipBehavior: Clip.antiAlias,
    child: Padding(padding: const EdgeInsets.all(16), child: child),
  );

  Widget _stat(BuildContext context, String label, int? value, IconData icon, {VoidCallback? onTap}) {
    final text = switch (dashboard.status) {
      SanitationDashboardStatus.loading => 'Loading',
      SanitationDashboardStatus.unavailable => 'Unavailable',
      SanitationDashboardStatus.loaded => '$value',
    };
    return Material(
      key: ValueKey('dashboard-stat-$label'),
      color: Colors.white,
      shape: RoundedRectangleBorder(
        side: const BorderSide(color: _sanitationHomeBorder),
        borderRadius: BorderRadius.circular(18),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(icon, color: _sanitationHomePrimary),
          const SizedBox(height: 10),
          // Fixed slots keep every metric aligned, including loading/error states.
          SizedBox(
            height: 34,
            width: double.infinity,
            child: FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.topLeft,
              child: Text(text, maxLines: 1, style: TextStyle(
                color: _sanitationHomeDark, height: 1.2,
                fontSize: value == null ? 16 : 26, fontWeight: FontWeight.w800)),
            ),
          ),
          const SizedBox(height: 4),
          SizedBox(
            height: 40 * math.max(1, MediaQuery.textScalerOf(context).scale(14) / 14),
            width: double.infinity,
            child: Text(label, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(
              color: _sanitationHomeDark, fontSize: 14, height: 1.4)),
          ),
        ]),
        ),
      ),
    );
  }

  Widget _heading(String text) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 18),
    child: Text(text, style: const TextStyle(fontSize: 19,
      fontWeight: FontWeight.w800, color: _sanitationHomeDark)),
  );

  /// The staff bootstrap sends `reported_date` (a date, no time of day); `created_at` only comes from
  /// the web list. Use the time when there is one, else the date, else say so.
  String _time(SanitationComplaintItem item) {
    final time = item.createdAt;
    if (time != null) {
      final local = time.toLocal();
      return '${shortDate(local)} ${local.hour.toString().padLeft(2, '0')}:${local.minute.toString().padLeft(2, '0')}';
    }
    final date = DateTime.tryParse(item.reportedDate);
    return date == null ? 'Submission time unavailable' : shortDate(date);
  }

  Widget _reportCard(BuildContext context, SanitationComplaintItem item) => Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: KeyedSubtree(
      key: ValueKey('home-report-${item.id ?? item.reference}'),
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: () => Navigator.of(context).push<void>(MaterialPageRoute(
            builder: (_) => SanitationReportProfilePage(report: item, api: api, onResolved: (_) => unawaited(onRefresh())))),
        child: _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
            decoration: BoxDecoration(color: item.priorityTag == 'URGENT'
              ? const Color(0xFFFCE8E6) : _sanitationHomeBackground,
              borderRadius: BorderRadius.circular(16)),
            child: Text(item.priorityTag, style: TextStyle(fontWeight: FontWeight.w700,
              color: item.priorityTag == 'URGENT' ? const Color(0xFF9F2922) : _sanitationHomeDark)),
          ),
          const SizedBox(height: 8),
          Text(item.category, style: const TextStyle(fontWeight: FontWeight.w700)),
          Text(item.barangay),
          Text(_time(item)),
        ])),
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final data = dashboard.data;
    final loading = dashboard.status == SanitationDashboardStatus.loading;
    return ColoredBox(
      color: _sanitationHomeBackground,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
        children: [
          Row(children: [
            IconButton(tooltip: 'Menu', onPressed: onOpenMenu,
              icon: const Icon(Icons.menu, color: _sanitationHomePrimary)),
            Expanded(child: Text('Good day, ${identity.name}',
              style: const TextStyle(fontSize: 21, fontWeight: FontWeight.w800,
                color: _sanitationHomeDark))),
            IconButton(tooltip: 'Profile', onPressed: onOpenProfile,
              icon: const Icon(Icons.person_outline, color: _sanitationHomePrimary)),
          ]),
          Row(mainAxisAlignment: MainAxisAlignment.end, children: [
            IconButton(tooltip: 'Refresh', onPressed: refreshing ? null : onRefresh,
              icon: const Icon(Icons.refresh, color: _sanitationHomePrimary)),
            IconButton(tooltip: 'Notifications', onPressed: onOpenNotifications,
              icon: const SanitationBellIcon(color: _sanitationHomePrimary)),
          ]),
          const SizedBox(height: 16),
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: _stat(context, 'Establishments', data?.establishmentsCount,
              Icons.apartment_outlined, onTap: onOpenEstablishments)),
            const SizedBox(width: 12),
            Expanded(child: _stat(context, 'Due for inspection', data?.dueForInspectionCount,
              Icons.fact_check_outlined, onTap: data == null ? null : onOpenDueInspections)),
          ]),
          const SizedBox(height: 12),
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: _stat(context, 'New complaints', data?.newComplaintsCount,
              Icons.flag_outlined, onTap: data == null ? null : onOpenPendingComplaints)),
            const SizedBox(width: 12),
            Expanded(child: _stat(context, 'Households this month', data?.householdsThisMonthCount,
              Icons.home_work_outlined, onTap: data == null ? null : onOpenHouseholdsThisMonth)),
          ]),
          _heading('Status Shortcuts'),
          _card(Column(children: [
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.fact_check_outlined),
              title: const Text('Due Inspections'),
              subtitle: const Text('Due for inspection'),
              trailing: const Icon(Icons.chevron_right),
              onTap: data == null ? null : onOpenDueInspections,
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.warning_amber_outlined),
              title: const Text('Non-Compliant'),
              subtitle: const Text('Establishments with violation status'),
              trailing: const Icon(Icons.chevron_right),
              onTap: data == null ? null : onOpenViolations,
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.event_repeat_outlined),
              title: const Text('Permit Follow-up'),
              subtitle: const Text('Renewal due permits'),
              trailing: const Icon(Icons.chevron_right),
              onTap: data == null ? null : onOpenPermitFollowUp,
            ),
          ])),
          Row(children: [
            Expanded(child: _heading('Active community reports')),
            TextButton(onPressed: onOpenComplaints,
              style: TextButton.styleFrom(foregroundColor: _sanitationHomePrimary),
              child: const Text('See all')),
          ]),
          // Not resolved or rejected, newest first, the five latest. This title is client wording,
          // not a resident-origin filter.
          KeyedSubtree(
            key: const ValueKey('home-active-reports'),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (data == null)
                _card(Text(loading ? 'Loading complaints...' : 'Complaints unavailable. Refresh to retry.'))
              else if (latestActiveReports(bootstrap.complaints).isEmpty)
                _card(const Text('No active community reports.'))
              else
                ...latestActiveReports(bootstrap.complaints, limit: 5).map((item) => _reportCard(context, item)),
            ]),
          ),
          _heading('Assigned to me'),
          KeyedSubtree(
            key: const ValueKey('home-assigned-reports'),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (assignedUnavailable)
                _card(const Text('Assigned reports could not be checked. Refresh to retry.'))
              else if (data == null)
                _card(Text(loading ? 'Loading assigned reports...' : 'Assigned reports unavailable. Refresh to retry.'))
              else if (assignedToMe.isEmpty)
                _card(const Text('No reports assigned to you.'))
              else
                ...assignedToMe.map((item) => _reportCard(context, item)),
            ]),
          ),
          _heading('Due for inspection'),
          if (data == null)
            _card(Text(loading ? 'Loading due inspections...' : 'Due inspections unavailable. Refresh to retry.'))
          else if (data.dueInspections.isEmpty)
            _card(const Text('No inspections due in this window.'))
          else
            ...data.dueInspections.map((item) {
              final establishment = bootstrap.establishments
                  .where((record) => record.id == item.establishmentId).firstOrNull;
              return Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(item.establishmentName, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
                  Text(item.businessTypeName),
                  Text('Due: ${shortDate(item.nextDueDate!)}'),
                  const SizedBox(height: 10),
                  FilledButton(
                    style: FilledButton.styleFrom(backgroundColor: _sanitationHomePrimary,
                      foregroundColor: Colors.white),
                    onPressed: establishment == null ? null : () => onOpenInspection(establishment),
                    child: const Text('Inspect'),
                  ),
                  if (establishment == null) const Text('Establishment unavailable. Refresh to retry.'),
                ])),
              );
            }),
        ],
      ),
    );
  }
}

class SanitationEstablishmentsPage extends StatefulWidget {
  const SanitationEstablishmentsPage({
    super.key,
    required this.establishments,
    required this.onOpenInspection,
    this.onOpenFrontPhoto,
    this.onOpenLocation,
    this.onOpenEstablishment,
    this.onOpenMenu,
    required this.onRefresh,
    required this.refreshing,
    this.initialComplianceStatus = 'All Status',
    this.initialPermitStatus = 'All Permits',
  });

  final List<SanitationEstablishment> establishments;
  final ValueChanged<SanitationEstablishment> onOpenInspection;
  final ValueChanged<SanitationEstablishment>? onOpenFrontPhoto;
  final ValueChanged<SanitationEstablishment>? onOpenLocation;
  /// Opens an establishment's read-only profile.
  final ValueChanged<SanitationEstablishment>? onOpenEstablishment;
  final VoidCallback? onOpenMenu;
  final Future<void> Function() onRefresh;
  final bool refreshing;
  final String initialComplianceStatus;
  final String initialPermitStatus;

  @override
  State<SanitationEstablishmentsPage> createState() =>
      _SanitationEstablishmentsPageState();
}

class _SanitationEstablishmentsPageState
    extends State<SanitationEstablishmentsPage> {
  String _search = '';
  String _type = 'All Types';
  String _barangay = 'All Barangays';
  late String _status;
  late String _permit;

  @override
  void initState() {
    super.initState();
    _status = widget.initialComplianceStatus;
    _permit = widget.initialPermitStatus;
  }

  @override
  void didUpdateWidget(SanitationEstablishmentsPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.initialComplianceStatus != widget.initialComplianceStatus) {
      _status = widget.initialComplianceStatus;
    }
    if (oldWidget.initialPermitStatus != widget.initialPermitStatus) {
      _permit = widget.initialPermitStatus;
    }
  }

  @override
  Widget build(BuildContext context) {
    final types = [
      'All Types',
      ...widget.establishments.map((item) => item.businessTypeName).toSet(),
    ];
    final barangays = [
      'All Barangays',
      ...widget.establishments.map((item) => item.barangay).toSet(),
    ];
    final query = _search.toLowerCase().trim();
    final filtered = widget.establishments.where((item) {
      final matchesSearch = query.isEmpty ||
          item.businessName.toLowerCase().contains(query) ||
          item.barangay.toLowerCase().contains(query) ||
          item.businessTypeName.toLowerCase().contains(query) ||
          item.permitNumber.toLowerCase().contains(query) ||
          item.ownerName.toLowerCase().contains(query);
      final matchesType =
          _type == 'All Types' || item.businessTypeName == _type;
      final matchesBarangay =
          _barangay == 'All Barangays' || item.barangay == _barangay;
      final matchesStatus =
          _status == 'All Status' || item.complianceStatus == _status;
      final matchesPermit =
          _permit == 'All Permits' || item.permitStatus == _permit;
      return matchesSearch &&
          matchesType &&
          matchesBarangay &&
          matchesStatus &&
          matchesPermit;
    }).toList();

    final hasActiveFilter = _status != 'All Status' ||
        _permit != 'All Permits' ||
        _type != 'All Types' ||
        _barangay != 'All Barangays' ||
        _search.isNotEmpty;

    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 12, 18, 24),
      children: [
        SanitationTopBar(
          title: 'Establishments',
          onMenuTap: widget.onOpenMenu,
          showMenu: widget.onOpenMenu != null,
          onRefresh: widget.onRefresh,
          refreshing: widget.refreshing,
        ),
        SearchBox(
          hint: 'Search by name, permit no., or owner...',
          onChanged: (value) => setState(() => _search = value),
        ),
        const SizedBox(height: 12),
        DropdownTile<String>(
          label: 'Type filter',
          value: _type,
          items: types,
          itemLabel: (item) => item,
          onChanged: (item) => setState(() => _type = item),
        ),
        DropdownTile<String>(
          label: 'Barangay filter',
          value: _barangay,
          items: barangays,
          itemLabel: (item) => item,
          onChanged: (item) => setState(() => _barangay = item),
        ),
        DropdownTile<String>(
          label: 'Compliance status',
          value: _status,
          items: const [
            'All Status',
            'good_standing',
            'upcoming',
            'for_completion',
            'violation',
            'no_permit',
          ],
          itemLabel: (item) =>
              item == 'All Status' ? item : sanitationStatusLabel(item),
          onChanged: (item) => setState(() => _status = item),
        ),
        DropdownTile<String>(
          label: 'Permit status',
          value: _permit,
          items: const [
            'All Permits',
            'active',
            'renewal_due',
            'conditional',
            'suspended',
            'no_permit',
          ],
          itemLabel: (item) =>
              item == 'All Permits' ? item : permitStatusLabel(item),
          onChanged: (item) => setState(() => _permit = item),
        ),
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 12,
          children: [
            Text(
              '${filtered.length} establishment(s) found',
              style: const TextStyle(
                color: AppColors.muted,
                fontWeight: FontWeight.w600,
              ),
            ),
            if (hasActiveFilter)
              TextButton.icon(
                onPressed: () {
                  setState(() {
                    _search = '';
                    _type = 'All Types';
                    _barangay = 'All Barangays';
                    _status = 'All Status';
                    _permit = 'All Permits';
                  });
                },
                icon: const Icon(Icons.clear_all, size: 16),
                label: const Text('Reset', style: TextStyle(fontSize: 12)),
              ),
          ],
        ),
        const SizedBox(height: 10),
        if (filtered.isEmpty)
          const EmptyState(
            icon: Icons.apartment_outlined,
            title: 'No establishments found',
          )
        else
          ...filtered
              .take(80)
              .map(
                (item) => SanitationEstablishmentCard(
                  establishment: item,
                  onInspection: () => widget.onOpenInspection(item),
                  onOpen: widget.onOpenEstablishment != null && item.id > 0
                      ? () => widget.onOpenEstablishment!(item) : null,
                  onLocation: widget.onOpenLocation != null && item.id > 0
                      ? () => widget.onOpenLocation!(item) : null,
                  // Photos attach only to saved records with a server id.
                  onFrontPhoto: widget.onOpenFrontPhoto != null && item.id > 0
                      ? () => widget.onOpenFrontPhoto!(item)
                      : null,
                ),
              ),
      ],
    );
  }
}

// Map-only presentation: never derive compliance from permit state or inspection dates.
const sanitationEstablishmentMapStatuses = <String, ({String label, Color color})>{
  'good_standing': (label: 'Good Standing', color: AppColors.green),
  'upcoming': (label: 'Upcoming', color: AppColors.amber),
  'for_completion': (label: 'For Completion', color: Color(0xFFEF6C00)),
  'violation': (label: 'Non-Compliant', color: Color(0xFFF44336)),
  'no_permit': (label: 'No Permit', color: Color(0xFF7B1FA2)),
  'not_yet_inspected': (label: 'Not Yet Inspected', color: AppColors.muted),
};

({String label, Color color}) sanitationEstablishmentMapStatus(String status) =>
    sanitationEstablishmentMapStatuses[status] ??
    (label: status.trim().isEmpty ? 'Status unavailable' : status, color: AppColors.muted);

bool _sanitationMapCoordinates(double latitude, double longitude) =>
    latitude.isFinite && longitude.isFinite &&
    latitude.abs() > 0.001 && latitude.abs() <= 90 &&
    longitude.abs() > 0.001 && longitude.abs() <= 180;

class SanitationMapPage extends StatefulWidget {
  const SanitationMapPage({
    super.key,
    required this.establishments,
    required this.householdRecords,
    this.onOpenMenu,
    required this.onRefresh,
    required this.refreshing,
    this.onOpenHousehold,
    this.onOpenEstablishment,
    this.onSessionError,
    this.api,
  });

  final TourismApi? api;
  final List<SanitationEstablishment> establishments;
  final List<HouseholdSanitationItem> householdRecords;
  final VoidCallback? onOpenMenu;
  final Future<void> Function() onRefresh;
  final bool refreshing;
  /// Opens a household's read-only profile; completes when the user is back on the map.
  final Future<void> Function(HouseholdSanitationItem)? onOpenHousehold;

  /// Opens an establishment's read-only profile; completes when the user is back on the map.
  final Future<void> Function(SanitationEstablishment)? onOpenEstablishment;

  /// A rejected sign-in met by the map's household card.
  final ValueChanged<ApiException>? onSessionError;

  @override
  State<SanitationMapPage> createState() => _SanitationMapPageState();
}

class BarangayPolygon {
  final String name;
  final List<List<LatLng>> polygons;

  BarangayPolygon({required this.name, required this.polygons});
}

enum _SanitationMapMode { establishments, households, reports }

class _SanitationMapPageState extends State<SanitationMapPage> {
  _SanitationMapMode _mode = _SanitationMapMode.establishments;
  bool get _showHouseholds => _mode == _SanitationMapMode.households;
  bool get _showReports => _mode == _SanitationMapMode.reports;
  final _reportsKey = GlobalKey<_SanitationReportsMapState>();
  
  List<BarangayPolygon> _barangayPolygons = [];
  bool _isLoadingGeoJson = true;
  String? _selectedBarangay;
  // The household whose card is open, and a counter that re-reads it after its profile.
  String? _selectedHousehold;
  // The establishment whose card is open (the Establishments tab).
  int? _selectedEstablishment;
  int _cardGeneration = 0;

  // Create a hitNotifier for flutter_map 8.0 Polygon layer
  final _hitNotifier = ValueNotifier<LayerHitResult<Object>?>(null);

  static String _householdKey(HouseholdSanitationItem item) =>
      '${item.surveyValues?['id'] ?? item.householdCode}';

  void _closeHouseholdCard() {
    if (mounted && (_selectedHousehold != null || _selectedEstablishment != null)) {
      setState(() {
        _selectedHousehold = null;
        _selectedEstablishment = null;
      });
    }
  }

  /// The barangay whose outline contains [point], by name (the one the polygon layer carries), or null.
  String? _barangayAt(LatLng point) {
    for (final barangay in _barangayPolygons) {
      for (final ring in barangay.polygons) {
        var inside = false;
        for (var i = 0, j = ring.length - 1; i < ring.length; j = i++) {
          final a = ring[i], b = ring[j];
          if ((a.latitude > point.latitude) != (b.latitude > point.latitude) &&
              point.longitude <
                  (b.longitude - a.longitude) * (point.latitude - a.latitude) / (b.latitude - a.latitude) + a.longitude) {
            inside = !inside;
          }
        }
        if (inside) return barangay.name;
      }
    }
    return null;
  }

  Future<void> _openEstablishment(SanitationEstablishment item) async {
    final open = widget.onOpenEstablishment;
    if (open == null) return;
    await open(item);
    if (mounted) setState(() => _cardGeneration++);
  }

  /// A changed barangay filter also closes the card.
  void _selectBarangay(String? name) {
    if (name == _selectedBarangay) return;
    setState(() {
      _selectedBarangay = name;
      _selectedHousehold = null;
      _selectedEstablishment = null;
    });
  }

  Future<void> _openHousehold(HouseholdSanitationItem item) async {
    final open = widget.onOpenHousehold;
    if (open == null) return;
    await open(item);
    if (mounted) setState(() => _cardGeneration++);
  }

  String _normalizeBgyName(String? name) {
    if (name == null) return '';
    String n = name.toLowerCase().trim();
    n = n.replaceAll(RegExp(r'\s+1$'), ' i');
    n = n.replaceAll(RegExp(r'\s+2$'), ' ii');
    n = n.replaceAll(RegExp(r'\s+3$'), ' iii');
    n = n.replaceAll(RegExp(r'\s+4$'), ' iv');
    n = n.replaceAll(RegExp(r'\s+5$'), ' v');
    return n;
  }

  @override
  void initState() {
    super.initState();
    _loadGeoJson();
    staffSessionRevision.addListener(_closeHouseholdCard);

    // The barangay is chosen on a TAP (the map's onTap), never on touch-down: the polygon layer's hit notifier
    // is also written by a drag that starts on empty map (a "miss"), and that used to clear the barangay and
    // rebuild the page under the finger, so the page took the drag.
  }

  Future<void> _loadGeoJson() async {
    try {
      final jsonString = await rootBundle.loadString('assets/mauban_barangays.json');
      if (!mounted) return;
      final data = jsonDecode(jsonString);
      final features = data['features'] as List;
      
      List<BarangayPolygon> parsed = [];
      for (var feature in features) {
        final Map<String, dynamic>? props = feature['properties'];
        final Map<String, dynamic>? geom = feature['geometry'];
        if (props == null || geom == null) continue;
        
        final name = props['NAME_3']?.toString() ?? '';
        final type = geom['type'];
        final coords = geom['coordinates'] as List;
        
        List<List<LatLng>> polyList = [];
        
        if (type == 'Polygon') {
          for (var ring in coords) {
            List<LatLng> points = [];
            for (var pt in ring) {
              points.add(LatLng(pt[1].toDouble(), pt[0].toDouble())); // lat, lng
            }
            polyList.add(points);
          }
        } else if (type == 'MultiPolygon') {
          for (var polygon in coords) {
            for (var ring in polygon) {
              List<LatLng> points = [];
              for (var pt in ring) {
                points.add(LatLng(pt[1].toDouble(), pt[0].toDouble()));
              }
              polyList.add(points);
            }
          }
        }
        
        parsed.add(BarangayPolygon(name: name, polygons: polyList));
      }
      
      setState(() {
        _barangayPolygons = parsed;
        _isLoadingGeoJson = false;
      });
    } catch (e) {
      if (!mounted) return;
      debugPrint("Error loading GeoJSON: $e");
      setState(() => _isLoadingGeoJson = false);
    }
  }

  Map<String, Map<String, dynamic>> _calculateAggregates() {
    final Map<String, Map<String, dynamic>> agg = {};
    
    for (var item in widget.householdRecords) {
      final bgy = _normalizeBgyName(item.barangay);
      if (!agg.containsKey(bgy)) {
        agg[bgy] = { 'total': 0, 'high': 0, 'medium': 0, 'low': 0 };
      }
      agg[bgy]!['total'] = (agg[bgy]!['total'] as int) + 1;
      
      if (item.status == 'violation') {
        agg[bgy]!['high'] = (agg[bgy]!['high'] as int) + 1;
      } else if (item.status == 'for_completion') {
        agg[bgy]!['medium'] = (agg[bgy]!['medium'] as int) + 1;
      } else {
        agg[bgy]!['low'] = (agg[bgy]!['low'] as int) + 1;
      }
    }
    return agg;
  }

  // Gradient color method removed since we are using stripes

  @override
  void dispose() {
    staffSessionRevision.removeListener(_closeHouseholdCard);
    _hitNotifier.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    bool matchesBarangay(String name) => _selectedBarangay == null ||
        _normalizeBgyName(name) == _normalizeBgyName(_selectedBarangay);
    final establishmentPins = widget.establishments
        .where((item) => _sanitationMapCoordinates(item.latitude, item.longitude) && matchesBarangay(item.barangay))
        .toList();
    final householdPins = widget.householdRecords
        .where((item) => _sanitationMapCoordinates(item.latitude, item.longitude) && matchesBarangay(item.barangay))
        .toList();
    final pinCount = _showHouseholds
        ? householdPins.length
        : establishmentPins.length;
    final selectedHousehold = _showHouseholds
        ? householdPins.where((item) => _householdKey(item) == _selectedHousehold).firstOrNull
        : null;
    final selectedEstablishment = !_showHouseholds
        ? establishmentPins.where((item) => item.id == _selectedEstablishment).firstOrNull
        : null;

    final aggregates = _calculateAggregates();
    
    // Prepare polygons
    List<Polygon> mapPolygons = [];
    List<List<LatLng>> selectedBgyPolygons = [];
    double selRedPct = 0.0;
    double selYellowPct = 0.0;
    double selGreenPct = 0.0;

    if (_showHouseholds && !_isLoadingGeoJson) {
      for (var bgy in _barangayPolygons) {
        final bgyName = _normalizeBgyName(bgy.name);
        final agg = aggregates[bgyName] ?? {'total': 0, 'high': 0, 'medium': 0, 'low': 0};
        final total = agg['total'] as int;
        
        final isSelected = _selectedBarangay != null && _normalizeBgyName(_selectedBarangay) == bgyName;
        
        if (total > 0 && isSelected) {
           selRedPct = (agg['high'] as int) / total;
           selYellowPct = (agg['medium'] as int) / total;
           selGreenPct = (agg['low'] as int) / total;
           selectedBgyPolygons.addAll(bgy.polygons);
        }

        for (var points in bgy.polygons) {
          mapPolygons.add(
            Polygon(
              points: points,
              color: Colors.transparent,
              borderColor: isSelected ? const Color(0xFF0F172A) : const Color(0xFF64748B),
              borderStrokeWidth: isSelected ? 3.0 : 1.0,
              label: bgy.name, // Used for hit testing identification
              hitValue: bgy.name,
            ),
          );
        }
      }
    }

    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 12, 18, 24),
      children: [
        SanitationTopBar(
          title: 'GIS Map',
          onMenuTap: widget.onOpenMenu,
          onRefresh: _showReports ? () => _reportsKey.currentState?.reload() ?? Future<void>.value() : widget.onRefresh,
          refreshing: widget.refreshing,
        ),
        LayoutBuilder(
          builder: (context, constraints) {
            final stackOptions = constraints.maxWidth < 280 ||
                MediaQuery.textScalerOf(context).scale(12) > 15;
            final selector = SegmentedButton<_SanitationMapMode>(
              direction: stackOptions ? Axis.vertical : Axis.horizontal,
              expandedInsets: EdgeInsets.zero,
              showSelectedIcon: false,
              style: ButtonStyle(
                // A stadium outline turns into an oval when the options stack.
                shape: stackOptions
                    ? WidgetStatePropertyAll(
                        RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                      )
                    : null,
                padding: const WidgetStatePropertyAll(
                  EdgeInsets.symmetric(horizontal: 4, vertical: 8),
                ),
                minimumSize: const WidgetStatePropertyAll(Size(0, 48)),
                textStyle: const WidgetStatePropertyAll(
                  TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                ),
              ),
              segments: const [
                ButtonSegment(
                  value: _SanitationMapMode.establishments,
                  label: Text('Establishments', textAlign: TextAlign.center),
                ),
                ButtonSegment(
                  value: _SanitationMapMode.households,
                  label: Text('Households', textAlign: TextAlign.center),
                ),
                ButtonSegment(
                  value: _SanitationMapMode.reports,
                  label: Text('Community Reports', textAlign: TextAlign.center),
                ),
              ],
              selected: {_mode},
              onSelectionChanged: (value) => setState(() {
                _mode = value.single;
                _selectedBarangay = null;
                _selectedHousehold = null;
                _selectedEstablishment = null;
              }),
            );
            if (!stackOptions) return selector;
            final labelSize = MediaQuery.textScalerOf(context).scale(12);
            return SizedBox(height: 3 * (labelSize * 2.5 + 16), child: selector);
          },
        ),
        if (_showReports)
          SanitationReportsMap(key: _reportsKey, api: widget.api ?? const TourismApi())
        else ...[
        if (_selectedBarangay != null) Align(
          alignment: Alignment.centerLeft,
          child: InputChip(
            label: Text('Barangay: $_selectedBarangay'),
            onSelected: (_) => _selectBarangay(null),
            onDeleted: () => _selectBarangay(null),
            deleteButtonTooltipMessage: 'Clear barangay filter',
          ),
        ),
        const SizedBox(height: 12),
        DataSourceBanner(
          icon: Icons.map_outlined,
          title: '$pinCount mapped records',
          text: _showHouseholds
              ? 'Household survey coordinates are displayed separately from establishments.'
              : 'Establishment compliance statuses use valid stored coordinates only.',
          warning: pinCount == 0,
        ),
        const SizedBox(height: 12),
        SanitationOsmMapFrame(
          // Keyed: the barangay chip above comes and goes, and the map must keep its state (camera, gestures).
          key: const ValueKey('gis-map-frame'),
          mapHeight: 360,
          borderRadius: 18,
          map: Stack(children: [
          Positioned.fill(child: FlutterMap(
              options: MapOptions(
                initialCenter: const LatLng(14.185, 121.731),
                initialZoom: 12,
                minZoom: 8,
                maxZoom: 18,
                // A tap chooses the barangay it lands in, or none (empty map); it also closes a card.
                onTap: (_, point) {
                  if (_showHouseholds) _selectBarangay(_barangayAt(point));
                  _closeHouseholdCard();
                },
              ),
              children: [
                TileLayer(
                  urlTemplate: sanitationOsmTileUrl,
                  userAgentPackageName: sanitationOsmUserAgentPackageName,
                ),
                if (_showHouseholds && selectedBgyPolygons.isNotEmpty)
                  StripedPolygonLayer(
                    polygons: selectedBgyPolygons,
                    redPct: selRedPct,
                    yellowPct: selYellowPct,
                    greenPct: selGreenPct,
                  ),
                if (_showHouseholds && mapPolygons.isNotEmpty)
                  PolygonLayer(
                    polygons: mapPolygons,
                    hitNotifier: _hitNotifier,
                  ),
                MarkerLayer(
                  markers: _showHouseholds
                      // A house stands on its location (its bottom centre); the chosen one is drawn last, on top.
                      ? [
                          ...householdPins.where((item) => _householdKey(item) != _selectedHousehold),
                          ...householdPins.where((item) => _householdKey(item) == _selectedHousehold),
                        ]
                          .map(
                            (item) => Marker(
                              point: LatLng(
                                item.latitude,
                                item.longitude,
                              ),
                              width: HouseMarker.markerBox,
                              height: HouseMarker.markerBox,
                              alignment: Alignment.topCenter,
                              child: Tooltip(
                                message: '${item.householdHead} · ${householdStatusLabel(item.status)} · ${item.barangay}',
                                child: Semantics(
                                  button: true,
                                  label: '${item.householdHead} — ${householdStatusLabel(item.status)}',
                                  child: GestureDetector(
                                    key: ValueKey('household-map-pin-${item.householdCode}'),
                                    behavior: HitTestBehavior.opaque,
                                    onTap: () => setState(() => _selectedHousehold = _householdKey(item)),
                                    child: Align(
                                      alignment: Alignment.bottomCenter,
                                      child: HouseMarker(
                                        color: householdMapStatusColor(item.status),
                                        selected: _householdKey(item) == _selectedHousehold,
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          )
                          .toList()
                      // A building stands on its location; the chosen one is drawn last, on top.
                      : [
                          ...establishmentPins.where((item) => item.id != _selectedEstablishment),
                          ...establishmentPins.where((item) => item.id == _selectedEstablishment),
                        ]
                          .map(
                            (item) => Marker(
                              point: LatLng(
                                item.latitude,
                                item.longitude,
                              ),
                              width: MapMarker.markerBox,
                              height: MapMarker.markerBox,
                              // A building stands on its location (its bottom centre).
                              alignment: Alignment.topCenter,
                              child: Tooltip(
                                message: '${item.businessName} · ${sanitationEstablishmentMapStatus(item.complianceStatus).label} · ${item.barangay}',
                                // The accessible name is the Semantics label below, not the tooltip text as well.
                                excludeFromSemantics: true,
                                child: Semantics(
                                  // Its own node, and a button: a tap opens the establishment's card.
                                  container: true,
                                  button: true,
                                  label: '${item.businessName} — ${sanitationEstablishmentMapStatus(item.complianceStatus).label}',
                                  child: GestureDetector(
                                    key: ValueKey('establishment-map-tap-${item.id}'),
                                    behavior: HitTestBehavior.opaque,
                                    onTap: () => setState(() => _selectedEstablishment = item.id),
                                    child: Align(
                                      alignment: Alignment.bottomCenter,
                                      child: BuildingMarker(
                                        key: ValueKey('establishment-map-pin-${item.id}'),
                                        color: sanitationEstablishmentMapStatus(item.complianceStatus).color,
                                        selected: item.id == _selectedEstablishment,
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          )
                          .toList(),
                ),
              ],
            )),
          if (selectedEstablishment != null)
            Positioned(
              left: 8,
              right: 8,
              bottom: 8,
              child: EstablishmentMapCard(
                key: ValueKey('establishment-card-sheet-${selectedEstablishment.id}-$_cardGeneration'),
                api: widget.api ?? const TourismApi(),
                establishment: selectedEstablishment,
                onOpen: () => _openEstablishment(selectedEstablishment),
                onClose: _closeHouseholdCard,
                onSessionError: widget.onSessionError,
              ),
            ),
          if (selectedHousehold != null)
            Positioned(
              left: 8,
              right: 8,
              bottom: 8,
              child: HouseholdMapCard(
                key: ValueKey('household-card-sheet-${_householdKey(selectedHousehold)}-$_cardGeneration'),
                api: widget.api ?? const TourismApi(),
                household: selectedHousehold,
                onOpen: () => _openHousehold(selectedHousehold),
                onClose: _closeHouseholdCard,
                onSessionError: widget.onSessionError,
              ),
            ),
          ]),
        ),
        Container(
          margin: const EdgeInsets.only(top: 8),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: const Color(0xffe2e8f0)),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                _showHouseholds
                    ? 'Household GIS Status Legend'
                    : 'Establishment GIS Status Legend',
                style: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.bold,
                  color: AppColors.muted,
                ),
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 16,
                runSpacing: 6,
                children: [
                  if (_showHouseholds) ...[
                    for (final status in ['good_standing', 'for_completion', 'violation', 'unknown'])
                      _buildLegendItem(householdMapStatusColor(status), householdStatusLabel(status), shape: MapMarkerShape.house),
                  ] else ...[
                    for (final entry in sanitationEstablishmentMapStatuses.entries)
                      _buildLegendItem(entry.value.color, entry.value.label, key: ValueKey('establishment-map-legend-${entry.key}'), shape: MapMarkerShape.building),
                    if (establishmentPins.any((item) => !sanitationEstablishmentMapStatuses.containsKey(item.complianceStatus)))
                      _buildLegendItem(AppColors.muted, 'Other / Unknown', shape: MapMarkerShape.building),
                  ],
                ],
              ),
            ],
          ),
        ),
        SectionHeader(
          title: _showHouseholds
              ? 'Mapped Households'
              : 'Mapped Establishments',
        ),
        if (_showHouseholds)
          ...householdPins
              .take(20)
              .map(
                (item) => GestureDetector(
                  onTap: () => _openHousehold(item),
                  child: SimpleInfoCard(
                    icon: Icons.home_work_outlined,
                    title: item.householdHead,
                    subtitle: '${item.householdCode} - ${item.barangay}\n${item.locationDetails.description}',
                    trailing: householdStatusLabel(item.status),
                    statusColor: householdStatusColor(item.status),
                    statusBackground: householdStatusBackground(item.status), statusBorder: householdStatusBorder(item.status),
                  ),
                ),
              )
        else
          ...establishmentPins
              .take(20)
              .map(
                (item) => Semantics(
                  // One button-like node for the whole card, named as the pin is.
                  container: true,
                  button: true,
                  excludeSemantics: true,
                  label: '${item.businessName} — ${sanitationEstablishmentMapStatus(item.complianceStatus).label}',
                  onTap: widget.onOpenEstablishment == null ? null : () => _openEstablishment(item),
                  child: GestureDetector(
                    key: ValueKey('mapped-establishment-${item.id}'),
                    behavior: HitTestBehavior.opaque,
                    onTap: widget.onOpenEstablishment == null ? null : () => _openEstablishment(item),
                    child: SimpleInfoCard(
                      icon: Icons.apartment_outlined,
                      title: item.businessName,
                      subtitle: '${item.businessTypeName} - ${item.barangay}\n${item.locationDetails.description}',
                      trailing: sanitationEstablishmentMapStatus(item.complianceStatus).label,
                      statusColor: sanitationEstablishmentMapStatus(item.complianceStatus).color,
                    ),
                  ),
                ),
              ),
        ],
      ],
    );
  }

  Widget _buildLegendItem(Color color, String label, {Key? key, MapMarkerShape? shape}) {
    return Row(
      key: key,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (shape != null)
          MapMarker.of(shape, color, width: 18)
        else
          Container(
            width: 10,
            height: 10,
            decoration: BoxDecoration(
              color: color,
              shape: BoxShape.circle,
            ),
          ),
        const SizedBox(width: 6),
        Flexible(child: Text(
          label,
          style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
        )),
      ],
    );
  }
}

/// The search and filters of the Households list (client-side on the loaded list). Kept by the
/// staff shell, so they survive pull-to-refresh, tab changes and returning from a household, and
/// are gone on sign-out (the shell is). Empty [barangay] / [status] mean "all".
class HouseholdListFilters {
  const HouseholdListFilters({this.query = '', this.barangay = '', this.status = ''});

  final String query;
  final String barangay;
  final String status;

  bool get isActive => query.trim().isNotEmpty || barangay.isNotEmpty || status.isNotEmpty;

  HouseholdListFilters copyWith({String? query, String? barangay, String? status}) => HouseholdListFilters(
        query: query ?? this.query,
        barangay: barangay ?? this.barangay,
        status: status ?? this.status,
      );

  /// Search: head name, house number or household code; trimmed, any case.
  bool matchesSearch(HouseholdSanitationItem item) {
    final needle = query.trim().toLowerCase();
    if (needle.isEmpty) return true;
    return [item.householdHead, item.houseNumber, item.householdCode]
        .any((text) => text.toLowerCase().contains(needle));
  }

  bool matchesBarangay(HouseholdSanitationItem item) => barangay.isEmpty || item.barangay == barangay;
}

const _householdStatusChips = ['good_standing', 'for_completion', 'violation'];

class SanitationHouseholdsPage extends StatefulWidget {
  const SanitationHouseholdsPage({
    super.key,
    required this.householdRecords,
    required this.onOpenHouseholdSurvey,
    this.onOpenHousehold,
    this.onOpenMenu,
    required this.onRefresh,
    required this.refreshing,
    this.filters,
    this.onFiltersChanged,
  });

  final List<HouseholdSanitationItem> householdRecords;
  final VoidCallback onOpenHouseholdSurvey;
  /// Opens an existing household's read-only profile; null makes the cards do nothing.
  final ValueChanged<HouseholdSanitationItem>? onOpenHousehold;
  final VoidCallback? onOpenMenu;
  final Future<void> Function() onRefresh;
  final bool refreshing;

  /// The filters kept by the caller (the staff shell); without them the page keeps its own.
  final HouseholdListFilters? filters;
  final ValueChanged<HouseholdListFilters>? onFiltersChanged;

  @override
  State<SanitationHouseholdsPage> createState() => _SanitationHouseholdsPageState();
}

class _SanitationHouseholdsPageState extends State<SanitationHouseholdsPage> {
  late HouseholdListFilters _filters = widget.filters ?? const HouseholdListFilters();
  late final TextEditingController _search = TextEditingController(text: _filters.query);

  @override
  void didUpdateWidget(SanitationHouseholdsPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    final kept = widget.filters;
    if (kept != null && kept != _filters) _filters = kept;
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  void _set(HouseholdListFilters next) {
    setState(() => _filters = next);
    widget.onFiltersChanged?.call(next);
  }

  void _clear() {
    _search.clear();
    _set(const HouseholdListFilters());
  }

  @override
  Widget build(BuildContext context) {
    final records = widget.householdRecords;
    final barangays = {
      for (final item in records)
        if (item.barangay.trim().isNotEmpty) item.barangay,
    }.toList()
      ..sort((a, b) => a.toLowerCase().compareTo(b.toLowerCase()));
    // A barangay that is no longer in the list is not offered (and filters nothing out).
    final filters = barangays.contains(_filters.barangay) ? _filters : _filters.copyWith(barangay: '');
    final searched = records.where((item) => filters.matchesSearch(item) && filters.matchesBarangay(item)).toList();
    final counts = {
      for (final status in _householdStatusChips) status: searched.where((item) => item.status == status).length,
    };
    final shown = filters.status.isEmpty ? searched : searched.where((item) => item.status == filters.status).toList();
    final place = filters.barangay.isEmpty ? 'All barangays' : filters.barangay;
    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 12, 18, 24),
      children: [
        SanitationTopBar(
          title: 'Households',
          onMenuTap: widget.onOpenMenu,
          showMenu: widget.onOpenMenu != null,
          onRefresh: widget.onRefresh,
          refreshing: widget.refreshing,
        ),
        FilledButton.icon(
          onPressed: widget.onOpenHouseholdSurvey,
          icon: const Icon(Icons.assignment_outlined),
          label: const Text('New Household Survey'),
        ),
        const SizedBox(height: 12),
        if (records.isEmpty)
          const EmptyState(
            icon: Icons.home_work_outlined,
            title: 'No household records loaded',
          )
        else ...[
          TextField(
            key: const ValueKey('household-search'),
            controller: _search,
            onChanged: (value) => _set(_filters.copyWith(query: value)),
            textInputAction: TextInputAction.search,
            decoration: InputDecoration(
              hintText: 'Search name, house no. or ID',
              prefixIcon: const Icon(Icons.search),
              suffixIcon: _search.text.isEmpty
                  ? null
                  : IconButton(
                      tooltip: 'Clear search',
                      icon: const Icon(Icons.close),
                      onPressed: () {
                        _search.clear();
                        _set(_filters.copyWith(query: ''));
                      },
                    ),
              filled: true,
              fillColor: Colors.white,
              constraints: const BoxConstraints(minHeight: 48),
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
            ),
          ),
          const SizedBox(height: 10),
          DropdownButtonFormField<String>(
            key: const ValueKey('household-barangay'),
            initialValue: filters.barangay,
            isExpanded: true,
            decoration: InputDecoration(
              labelText: 'Barangay',
              filled: true,
              fillColor: Colors.white,
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
            ),
            items: [
              const DropdownMenuItem(value: '', child: Text('All barangays')),
              for (final name in barangays)
                DropdownMenuItem(value: name, child: Text(name, overflow: TextOverflow.ellipsis)),
            ],
            onChanged: (value) => _set(_filters.copyWith(barangay: value ?? '')),
          ),
          const SizedBox(height: 10),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(children: [
              _HouseholdStatusChip(
                key: const ValueKey('household-status-chip-all'),
                label: 'All (${searched.length})',
                selected: filters.status.isEmpty,
                onSelected: () => _set(_filters.copyWith(status: '')),
              ),
              for (final status in _householdStatusChips)
                _HouseholdStatusChip(
                  key: ValueKey('household-status-chip-$status'),
                  label: '${householdStatusLabel(status)} (${counts[status]})',
                  selected: filters.status == status,
                  color: householdStatusColor(status),
                  background: householdStatusBackground(status),
                  onSelected: () => _set(_filters.copyWith(status: status)),
                ),
            ]),
          ),
          const SizedBox(height: 6),
          Row(children: [
            Expanded(
              child: Text(
                '${shown.length} ${shown.length == 1 ? 'household' : 'households'} · $place',
                key: const ValueKey('household-result-line'),
                style: const TextStyle(color: AppColors.muted, fontWeight: FontWeight.w700),
              ),
            ),
            if (filters.isActive)
              TextButton(
                style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
                onPressed: _clear,
                child: const Text('Clear filters'),
              ),
          ]),
          const SizedBox(height: 6),
          if (shown.isEmpty)
            Card(
              elevation: 0,
              color: Colors.white,
              child: Padding(
                padding: const EdgeInsets.all(20),
                child: Column(children: [
                  const Icon(Icons.filter_alt_off_outlined, size: 36, color: AppColors.muted),
                  const SizedBox(height: 10),
                  const Text(
                    'No households match these filters',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontWeight: FontWeight.w900),
                  ),
                  const SizedBox(height: 6),
                  TextButton(
                    style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
                    onPressed: _clear,
                    child: const Text('Clear filters'),
                  ),
                ]),
              ),
            )
          else
            ...shown.map(
              (item) => GestureDetector(
                key: ValueKey('household-card-${item.householdCode}'),
                behavior: HitTestBehavior.opaque,
                onTap: widget.onOpenHousehold == null ? null : () => widget.onOpenHousehold!(item),
                child: SimpleInfoCard(
                  icon: Icons.home_work_outlined,
                  title: item.householdHead,
                  subtitle: [
                    item.barangay,
                    'House No. ${item.houseNumber.trim().isEmpty ? '—' : item.houseNumber.trim()}',
                    if (item.surveyDate.trim().isNotEmpty) 'Survey: ${item.surveyDate}',
                  ].join(' - '),
                  trailing: householdStatusLabel(item.status),
                  statusColor: householdStatusColor(item.status),
                  statusBackground: householdStatusBackground(item.status), statusBorder: householdStatusBorder(item.status),
                ),
              ),
            ),
        ],
      ],
    );
  }
}

class _HouseholdStatusChip extends StatelessWidget {
  const _HouseholdStatusChip({
    super.key,
    required this.label,
    required this.selected,
    required this.onSelected,
    this.color = AppColors.deepGreen,
    this.background = const Color(0xFFE7F3EC),
  });

  final String label;
  final bool selected;
  final VoidCallback onSelected;
  final Color color;
  final Color background;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(right: 8),
      child: ChoiceChip(
        label: Text(label),
        selected: selected,
        showCheckmark: false,
        onSelected: (_) => onSelected(),
        materialTapTargetSize: MaterialTapTargetSize.padded,
        selectedColor: background,
        backgroundColor: Colors.white,
        side: BorderSide(color: selected ? color : AppColors.border),
        labelStyle: TextStyle(color: selected ? color : AppColors.ink, fontWeight: FontWeight.w700),
      ),
    );
  }
}

class SanitationReportsPage extends StatelessWidget {
  const SanitationReportsPage({
    super.key,
    this.complaintsOnly = false,
    required this.reports,
    required this.drafts,
    required this.complaints,
    required this.householdRecords,
    this.api,
    this.assignedToMe = const [],
    required this.onOpenReport,
    required this.onEditDraft,
    required this.onRetryDraft,
    required this.onDeleteDraft,
    required this.onOpenHouseholdSurvey,
    this.onOpenMenu,
    required this.onRefresh,
    required this.refreshing,
  });

  final bool complaintsOnly;
  final List<MobileSanitationReceipt> reports;
  final List<SanitationReportDraft> drafts;
  final List<SanitationComplaintItem> complaints;
  final List<HouseholdSanitationItem> householdRecords;

  /// Looks up the photos of a report opened in its profile; null: the profile shows what the row has.
  final TourismApi? api;

  /// Active reports assigned to the signed-in account (empty: the section says so).
  final List<SanitationComplaintItem> assignedToMe;
  final VoidCallback onOpenReport;
  final ValueChanged<SanitationReportDraft> onEditDraft;
  final ValueChanged<SanitationReportDraft> onRetryDraft;
  final ValueChanged<SanitationReportDraft> onDeleteDraft;
  final VoidCallback onOpenHouseholdSurvey;
  final VoidCallback? onOpenMenu;
  final Future<void> Function() onRefresh;
  final bool refreshing;

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 12, 18, 24),
      children: [
        SanitationTopBar(
          title: complaintsOnly ? 'Pending complaints' : 'Community Reports',
          onMenuTap: onOpenMenu,
          showMenu: onOpenMenu != null,
          onRefresh: onRefresh,
          refreshing: refreshing,
        ),
        if (!complaintsOnly) ...[
        DataSourceBanner(
          icon: Icons.home_work_outlined,
          title: 'Household + community sanitation',
          text:
              '${householdRecords.length} household record(s) and ${complaints.length} active community report(s) loaded from the Sanitary Web System.',
          warning: householdRecords.isEmpty && complaints.isEmpty,
        ),
        const SizedBox(height: 12),
        OutlinedButton.icon(
          onPressed: onOpenHouseholdSurvey,
          icon: const Icon(Icons.assignment_outlined),
          label: const Text('Household Survey'),
        ),
        const SizedBox(height: 10),
        FilledButton.icon(
          onPressed: onOpenReport,
          icon: const Icon(Icons.flag_outlined),
          label: const Text('New Community Report'),
        ),
        if (drafts.isNotEmpty) ...[
          SectionHeader(title: 'Pending Sync Drafts'),
          ...drafts.map(
            (item) => SanitationDraftCard(
              draft: item,
              onEdit: () => onEditDraft(item),
              onRetry: () => onRetryDraft(item),
              onDelete: () => onDeleteDraft(item),
            ),
          ),
        ],
        SectionHeader(title: 'Reports you submitted from this phone'),
        const Padding(
          padding: EdgeInsets.only(bottom: 8),
          child: Text('Reports from the web or the public form appear under Active community reports.',
              style: TextStyle(color: AppColors.muted, fontSize: 12)),
        ),
        if (reports.isEmpty)
          const EmptyState(
            icon: Icons.flag_outlined,
            title: 'No community reports submitted yet',
          )
        else
          ...reports.map((item) => SanitationReceiptCard(receipt: item)),
        ],
        if (!complaintsOnly && assignedToMe.isNotEmpty) ...[
          SectionHeader(title: 'Assigned to me'),
          ...assignedToMe.map((item) => SanitationAlertCard(
            title: item.category,
            subtitle: '${complaintLocationLine(item)} - ${item.description}',
            status: item.priority,
            onTap: () => Navigator.of(context).push<void>(MaterialPageRoute(
                builder: (_) => SanitationReportProfilePage(report: item, api: api, onResolved: (_) => unawaited(onRefresh())))),
          )),
        ],
        SectionHeader(title: complaintsOnly ? 'Pending complaints' : 'Active community reports'),
        if (complaintsOnly) Text('Showing ${complaints.length} loaded pending complaint(s). The server may limit this list.'),
        if (complaints.isEmpty)
          const EmptyState(
            icon: Icons.notifications_none_outlined,
            title: 'No complaint alerts loaded',
          )
        else
          ...(complaintsOnly ? complaints : complaints.take(20))
              .map(
                (item) => SanitationAlertCard(
                  title: item.category,
                  subtitle: '${complaintLocationLine(item)} - ${item.description}',
                  status: item.priority,
                  onTap: () => Navigator.of(context).push<void>(MaterialPageRoute(
                      builder: (_) => SanitationReportProfilePage(report: item, api: api, onResolved: (_) => unawaited(onRefresh())))),
                ),
              ),
      ],
    );
  }
}

class SanitationDraftCard extends StatelessWidget {
  const SanitationDraftCard({
    super.key,
    required this.draft,
    required this.onEdit,
    required this.onRetry,
    required this.onDelete,
  });

  final SanitationReportDraft draft;
  final VoidCallback onEdit;
  final VoidCallback onRetry;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    return Card(
      elevation: 0,
      color: Colors.white,
      margin: const EdgeInsets.only(bottom: 10),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const CircleAvatar(
                  backgroundColor: Color(0xfffff3bd),
                  child: Icon(
                    Icons.sync_problem_outlined,
                    color: Color(0xff9a6700),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        draft.category,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontWeight: FontWeight.w900),
                      ),
                      Text(
                        '${draft.barangay} - ${sanitationPriorityLabel(draft.priority)} - Pending sync',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(color: AppColors.muted),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (draft.description.trim().isNotEmpty) ...[
              const SizedBox(height: 8),
              Text(
                draft.description,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
              ),
            ],
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.tonalIcon(
                  onPressed: onRetry,
                  icon: const Icon(Icons.cloud_upload_outlined),
                  label: const Text('Retry Sync'),
                ),
                OutlinedButton.icon(
                  onPressed: onEdit,
                  icon: const Icon(Icons.edit_outlined),
                  label: const Text('Edit'),
                ),
                IconButton.filledTonal(
                  onPressed: onDelete,
                  icon: const Icon(Icons.delete_outline),
                  tooltip: 'Delete draft',
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class ReportTrackerPage extends StatefulWidget {
  const ReportTrackerPage({super.key, required this.api});

  final TourismApi api;

  @override
  State<ReportTrackerPage> createState() => _ReportTrackerPageState();
}

class _ReportTrackerPageState extends State<ReportTrackerPage> {
  final TextEditingController _contact = TextEditingController();
  final TextEditingController _reference = TextEditingController();
  List<MobileSanitationReceipt> _reports = [];
  bool _loading = false;
  bool _searched = false;

  @override
  void dispose() {
    _contact.dispose();
    _reference.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FormPageScaffold(
      title: 'Track Status',
      subtitle: 'Search community sanitation reports',
      leading: IconButton(
        icon: const Icon(Icons.arrow_back),
        tooltip: '',
        onPressed: () => Navigator.of(context).pop(),
      ),
      children: [
        DataSourceBanner(
          icon: Icons.manage_search_outlined,
          title: 'Report Status Tracking',
          text:
              'Enter the contact number used during submission and the complaint ID from the receipt.',
        ),
        const SizedBox(height: 12),
        AppTextField(
          controller: _contact,
          label: 'Contact number',
          keyboardType: TextInputType.phone,
        ),
        AppTextField(controller: _reference, label: 'Complaint ID'),
        SubmitButton(
          label: 'Track Reports',
          loading: _loading,
          loadingLabel: 'Checking...',
          onPressed: _loadReports,
        ),
        SectionHeader(title: 'Results'),
        if (!_searched)
          const EmptyState(
            icon: Icons.manage_search_outlined,
            title: 'Enter contact number and complaint ID',
          )
        else if (_reports.isEmpty)
          const EmptyState(
            icon: Icons.search_off_outlined,
            title: 'No matching reports found',
          )
        else
          ..._reports.map((item) => SanitationReceiptCard(receipt: item)),
      ],
    );
  }

  Future<void> _loadReports() async {
    if (_contact.text.trim().isEmpty || _reference.text.trim().isEmpty) {
      showAppMessage(
        context,
        'Enter both the contact number and the complaint ID from your receipt.',
      );
      return;
    }

    setState(() => _loading = true);

    try {
      final reports = await widget.api.fetchSanitationReportHistory(
        contact: _contact.text,
        reference: _reference.text,
      );
      if (mounted) {
        setState(() {
          _reports = reports;
          _searched = true;
        });
      }
    } catch (error) {
      if (mounted) showAppMessage(context, error.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }
}

class PermitVerificationPage extends StatefulWidget {
  const PermitVerificationPage({super.key, required this.api});

  final TourismApi api;

  @override
  State<PermitVerificationPage> createState() => _PermitVerificationPageState();
}

class _PermitVerificationPageState extends State<PermitVerificationPage> {
  final TextEditingController _code = TextEditingController();
  PermitVerificationResult? _result;
  bool _loading = false;

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FormPageScaffold(
      title: 'Verify Permit',
      subtitle: 'QR/manual sanitary permit authentication',
      leading: IconButton(
        icon: const Icon(Icons.arrow_back),
        tooltip: '',
        onPressed: () => Navigator.of(context).pop(),
      ),
      children: [
        DataSourceBanner(
          icon: Icons.qr_code_scanner_outlined,
          title: 'QR-Based Permit Authentication',
          text:
              'Paste scanned QR text or enter the sanitary permit number to verify the establishment record.',
        ),
        const SizedBox(height: 12),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: AppTextField(controller: _code, label: 'QR text or permit number'),
            ),
            const SizedBox(width: 8),
            Container(
              height: 56, // Matches typical AppTextField height
              margin: const EdgeInsets.only(bottom: 16),
              child: FilledButton.tonalIcon(
                onPressed: () async {
                  final result = await Navigator.of(context).push<String>(
                    MaterialPageRoute(builder: (context) => const QrScannerScreen()),
                  );
                  if (result != null && result.isNotEmpty) {
                    _code.text = result;
                    _verify();
                  }
                },
                icon: const Icon(Icons.qr_code_scanner),
                label: const Text('Scan'),
                style: FilledButton.styleFrom(
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                ),
              ),
            ),
          ],
        ),
        SubmitButton(
          label: 'Verify Permit',
          loading: _loading,
          loadingLabel: 'Verifying...',
          onPressed: _verify,
        ),
        if (_result != null) ...[
          SectionHeader(title: 'Verification Result'),
          PermitVerificationCard(result: _result!),
        ],
      ],
    );
  }

  Future<void> _verify() async {
    if (_code.text.trim().isEmpty) {
      showAppMessage(context, 'Enter or scan a sanitary permit code.');
      return;
    }

    setState(() => _loading = true);

    try {
      final result = await widget.api.verifySanitaryPermit(_code.text);
      if (mounted) setState(() => _result = result);
    } catch (error) {
      if (mounted) {
        setState(() => _result = null);
        showAppMessage(context, error.toString());
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }
}

class PermitVerificationCard extends StatelessWidget {
  const PermitVerificationCard({super.key, required this.result});

  final PermitVerificationResult result;

  @override
  Widget build(BuildContext context) {
    final establishment = result.establishment;

    return Card(
      elevation: 0,
      color: Colors.white,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const CircleAvatar(
                  backgroundColor: Color(0xffdcfce7),
                  child: Icon(Icons.verified_outlined, color: AppColors.green),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        establishment.businessName,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontWeight: FontWeight.w900),
                      ),
                      Text(
                        establishment.businessTypeName,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(color: AppColors.muted),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            PermitDetailRow(
              icon: Icons.confirmation_number_outlined,
              label: 'Permit Number',
              value: establishment.permitNumber.isEmpty
                  ? result.code
                  : establishment.permitNumber,
            ),
            PermitDetailRow(
              icon: Icons.verified_user_outlined,
              label: 'Permit Status',
              value: result.permitStatusLabel,
            ),
            PermitDetailRow(
              icon: Icons.place_outlined,
              label: 'Barangay',
              value: establishment.barangay.isEmpty
                  ? 'Not recorded'
                  : establishment.barangay,
            ),
            PermitDetailRow(
              icon: Icons.event_available_outlined,
              label: 'Date Issued',
              value: result.issuedDate.isEmpty
                  ? 'Not recorded'
                  : result.issuedDate,
            ),
            PermitDetailRow(
              icon: Icons.event_outlined,
              label: 'Expiry Date',
              value: result.expiryDate.isEmpty
                  ? 'Not recorded'
                  : result.expiryDate,
            ),
          ],
        ),
      ),
    );
  }
}

class PermitDetailRow extends StatelessWidget {
  const PermitDetailRow({
    super.key,
    required this.icon,
    required this.label,
    required this.value,
  });

  final IconData icon;
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: Row(
        children: [
          Icon(icon, color: AppColors.green),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  label,
                  style: const TextStyle(color: AppColors.muted, fontSize: 12),
                ),
                Text(
                  value,
                  style: const TextStyle(fontWeight: FontWeight.w900),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class SanitationActionsPage extends StatelessWidget {
  const SanitationActionsPage({
    super.key,
    this.identity = const SanitationStaffIdentity(),
    required this.bootstrap,
    required this.inspections,
    this.householdSurveys = const [],
    required this.onOpenInspection,
    required this.onOpenPermits,
    required this.onOpenHouseholdSurvey,
    required this.onOpenNotifications,
    this.onOpenMenu,
    this.onLogout,
    required this.onRefresh,
    required this.refreshing,
  });

  final SanitationStaffIdentity identity;
  final SanitationBootstrap bootstrap;
  final List<MobileSanitationInspectionReceipt> inspections;
  final List<MobileHouseholdSurveyReceipt> householdSurveys;
  final ValueChanged<SanitationEstablishment?> onOpenInspection;
  final VoidCallback onOpenPermits;
  final VoidCallback onOpenHouseholdSurvey;
  final VoidCallback onOpenNotifications;
  final VoidCallback? onOpenMenu;
  final VoidCallback? onLogout;
  final Future<void> Function() onRefresh;
  final bool refreshing;

  @override
  Widget build(BuildContext context) {
    final totalCount = inspections.length + householdSurveys.length;

    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 12, 18, 24),
      children: [
        SanitationTopBar(
          title: 'Profile',
          onMenuTap: onOpenMenu,
          onRefresh: onRefresh,
          refreshing: refreshing,
        ),
        Card(
          elevation: 0,
          child: ListTile(
            leading: const Icon(Icons.person_outline, color: AppColors.green),
            title: Text(
              identity.name,
              style: const TextStyle(fontWeight: FontWeight.w900),
            ),
            subtitle: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (identity.username.isNotEmpty)
                  Text('Username: ${identity.username}'),
                if (identity.roleLabel.isNotEmpty) Text(identity.roleLabel),
              ],
            ),
          ),
        ),
        ProfileLink(
          icon: Icons.fact_check_outlined,
          label: 'New Establishment Inspection',
          onTap: () => onOpenInspection(null),
        ),
        ProfileLink(
          icon: Icons.badge_outlined,
          label: 'Sanitary Permits',
          onTap: onOpenPermits,
        ),
        ProfileLink(
          icon: Icons.assignment_outlined,
          label: 'Household Survey',
          onTap: onOpenHouseholdSurvey,
        ),
        ProfileLink(
          icon: Icons.notifications_outlined,
          label: 'Notifications',
          onTap: onOpenNotifications,
        ),
        if (onLogout != null)
          ProfileLink(
            icon: Icons.logout_outlined,
            label: 'Sign out',
            onTap: onLogout!,
          ),
        const SizedBox(height: 8),
        SectionHeader(title: 'Submitted Inspections & Surveys'),
        if (totalCount == 0)
          const EmptyState(
            icon: Icons.fact_check_outlined,
            title: 'No mobile inspections or household surveys submitted yet',
          )
        else ...[
          ...inspections.map(
            (item) => ReceiptCard(
              icon: Icons.apartment_outlined,
              title: item.establishmentName,
              reference: item.reference,
              lines: [
                'Record: Establishment Inspection',
                'Inspector: ${item.inspectorName}',
                'Date: ${item.inspectionDate}',
                'Status: ${sanitationStatusLabel(item.status)}',
              ],
            ),
          ),
          ...householdSurveys.map(
            (item) => ReceiptCard(
              icon: Icons.family_restroom_outlined,
              title: 'Household: ${item.householdHead}',
              reference: item.householdCode,
              lines: [
                'Record: Household Survey',
                'Barangay: ${item.barangay}',
                'Date: ${item.inspectionDate}',
                'Status: ${householdStatusLabel(item.status)}',
                'Water Access: ${item.waterSource}',
                'Toilet: ${item.toiletType.replaceAll('_', ' ')}',
              ],
            ),
          ),
        ],
      ],
    );
  }
}

class SanitationTopBar extends StatelessWidget {
  const SanitationTopBar({
    super.key,
    required this.title,
    this.onRefresh,
    this.refreshing = false,
    this.onNotifications,
    this.onMenuTap,
    this.showMenu = true,
  });

  final bool showMenu;
  final String title;
  final Future<void> Function()? onRefresh;
  final bool refreshing;
  final VoidCallback? onNotifications;
  final VoidCallback? onMenuTap;

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      top: true,
      bottom: false,
      child: Padding(
        padding: const EdgeInsets.only(bottom: 14),
        child: Row(
          children: [
            if (showMenu) IconButton(
              icon: const Icon(Icons.menu, color: AppColors.deepGreen),
              onPressed: onMenuTap ?? () => Scaffold.of(context).openDrawer(),
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
              tooltip: 'Menu',
            ),
            if (showMenu) const SizedBox(width: 8),
            Expanded(
              child: Text(
                title,
                style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 18),
              ),
            ),
            if (onRefresh != null)
              IconButton.filledTonal(
                onPressed: refreshing ? null : () => onRefresh?.call(),
                icon: refreshing
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.refresh),
              ),
            if (onRefresh != null) const SizedBox(width: 8),
            IconButton.filledTonal(
              tooltip: 'Notifications',
              onPressed: onNotifications ?? SanitationNotificationScope.maybeOf(context)?.open,
              icon: const SanitationBellIcon(),
            ),
          ],
        ),
      ),
    );
  }
}

/// Private front photo of one saved establishment (its server id only).
class EstablishmentFrontPhotoPage extends StatelessWidget {
  const EstablishmentFrontPhotoPage({
    super.key,
    required this.api,
    required this.establishment,
    this.imagePicker,
  });

  final TourismApi api;
  final SanitationEstablishment establishment;
  final ImagePicker? imagePicker;

  @override
  Widget build(BuildContext context) => FormPageScaffold(
    title: 'Establishment Front Photo',
    subtitle: establishment.businessName,
    leading: IconButton(
      icon: const Icon(Icons.arrow_back),
      tooltip: '',
      onPressed: () => Navigator.of(context).pop(),
    ),
    children: [
      Text(
        [establishment.businessTypeName, establishment.barangay]
            .where((part) => part.trim().isNotEmpty)
            .join(' - '),
        style: const TextStyle(color: AppColors.muted),
      ),
      const SizedBox(height: 12),
      FrontPhotoPanel(
        key: ValueKey('establishment-photo-${establishment.id}'),
        api: api,
        target: FrontPhotoTarget.establishment(establishment.id),
        imagePicker: imagePicker,
      ),
    ],
  );
}

class SanitationEstablishmentCard extends StatelessWidget {
  const SanitationEstablishmentCard({
    super.key,
    required this.establishment,
    required this.onInspection,
    this.onFrontPhoto,
    this.onLocation,
    this.onOpen,
  });

  final SanitationEstablishment establishment;
  final VoidCallback onInspection;
  /// Opens the establishment's profile (a tap on the card, outside its buttons); null: the card is not tappable.
  final VoidCallback? onOpen;
  /// Opens the establishment's private front photo; null hides the action.
  final VoidCallback? onFrontPhoto;
  final VoidCallback? onLocation;

  @override
  Widget build(BuildContext context) {
    final presentation = sanitationEstablishmentMapStatus(establishment.complianceStatus);
    final statusColor = presentation.color;
    final statusLabel = presentation.label;
    final isViolation = establishment.complianceStatus == 'violation';
    final isForCompletion = establishment.complianceStatus == 'for_completion';

    return Card(
      elevation: 0,
      color: Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(
          color: (isViolation || isForCompletion)
              ? statusColor.withValues(alpha: 0.35)
              : const Color(0xffe2e8f0),
          width: (isViolation || isForCompletion) ? 1.5 : 1,
        ),
      ),
      margin: const EdgeInsets.only(bottom: 10),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        key: ValueKey('establishment-card-open-${establishment.id}'),
        onTap: onOpen,
        child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            LayoutBuilder(
              builder: (context, constraints) {
                // Narrow cards or large text: actions move under the name so the
                // business name keeps a readable width.
                final scale = MediaQuery.textScalerOf(context).scale(14) / 14;
                final compact = constraints.maxWidth / scale < 280;
                final inspect = FilledButton.tonal(
                  onPressed: onInspection,
                  style: FilledButton.styleFrom(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 14,
                      vertical: 8,
                    ),
                    minimumSize: const Size(60, 36),
                  ),
                  child: const Text('Inspect'),
                );
                final location = onLocation == null || establishment.id <= 0 ? null
                    : OutlinedButton.icon(onPressed: onLocation,
                        key: ValueKey('establishment-location-${establishment.id}'),
                        icon: const Icon(Icons.location_on_outlined, size: 18), label: const Text('Location'));
                final frontPhoto = onFrontPhoto == null
                    ? null
                    : OutlinedButton.icon(
                        key: ValueKey('establishment-front-photo-${establishment.id}'),
                        onPressed: onFrontPhoto,
                        icon: const Icon(Icons.photo_camera_outlined, size: 18),
                        label: const Text('Front Photo'),
                        style: OutlinedButton.styleFrom(
                          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                          minimumSize: const Size(60, 36),
                        ),
                      );
                final header = Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    CircleAvatar(
                      backgroundColor: statusColor.withValues(alpha: 0.14),
                      child: Icon(
                        Icons.apartment_outlined,
                        color: statusColor,
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            establishment.businessName,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontWeight: FontWeight.w900,
                              fontSize: 15,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            '${establishment.businessTypeName} • ${establishment.barangay}',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 13,
                              color: AppColors.muted,
                            ),
                          ),
                          if (establishment.ownerName.isNotEmpty) ...[
                            const SizedBox(height: 2),
                            Text(
                              'Owner: ${establishment.ownerName}',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontSize: 12,
                                color: AppColors.muted,
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                );
                if (compact) {
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      header,
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        runSpacing: 6,
                        children: [inspect, ?location, ?frontPhoto],
                      ),
                    ],
                  );
                }
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(child: header),
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        inspect,
                        ?location,
                        if (frontPhoto != null) ...[
                          const SizedBox(height: 6),
                          frontPhoto,
                        ],
                      ],
                    ),
                  ],
                );
              },
            ),
            const SizedBox(height: 8),
            const Divider(height: 1),
            const SizedBox(height: 8),
            Row(
              children: [
                Icon(
                  Icons.badge_outlined,
                  size: 14,
                  color: establishment.permitNumber.isNotEmpty
                      ? AppColors.deepGreen
                      : AppColors.red,
                ),
                const SizedBox(width: 4),
                Expanded(
                  child: Text(
                    establishment.permitNumber.isNotEmpty
                        ? 'Permit: ${establishment.permitNumber}'
                        : 'No Permit Issued',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: establishment.permitNumber.isNotEmpty
                          ? const Color(0xff334155)
                          : AppColors.red,
                    ),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 3,
                  ),
                  decoration: BoxDecoration(
                    color: statusColor.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(
                      color: statusColor.withValues(alpha: 0.4),
                    ),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Container(
                        width: 6,
                        height: 6,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: statusColor,
                        ),
                      ),
                      const SizedBox(width: 5),
                      Text(
                        statusLabel,
                        style: TextStyle(
                          color: statusColor,
                          fontSize: 11,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (isViolation || isForCompletion) ...[
              const SizedBox(height: 6),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.symmetric(
                  horizontal: 8,
                  vertical: 4,
                ),
                decoration: BoxDecoration(
                  color: statusColor.withValues(alpha: 0.08),
                  borderRadius: BorderRadius.circular(6),
                ),
                child: Text(
                  isViolation
                      ? '⚠️ Critical requirements uncomplied / violation recorded'
                      : '⏳ Incomplete requirements pending compliance',
                  style: TextStyle(
                    fontSize: 11,
                    color: statusColor,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
      ),
    );
  }
}

class SanitationAlertCard extends StatelessWidget {
  const SanitationAlertCard({
    super.key,
    required this.title,
    required this.subtitle,
    required this.status,
    this.onTap,
  });

  final String title;
  final String subtitle;
  final String status;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final color = sanitationStatusColor(status);
    return Card(
      elevation: 0,
      color: color.withValues(alpha: 0.08),
      margin: const EdgeInsets.only(bottom: 10),
      child: ListTile(
        onTap: onTap,
        leading: Icon(Icons.warning_amber_outlined, color: color),
        title: Text(
          title,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontWeight: FontWeight.w900),
        ),
        subtitle: Text(subtitle, maxLines: 2, overflow: TextOverflow.ellipsis),
        trailing: StatusPill(text: sanitationStatusLabel(status)),
      ),
    );
  }
}

class SimpleInfoCard extends StatelessWidget {
  const SimpleInfoCard({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.trailing,
    this.statusColor,
    this.statusBackground,
    this.statusBorder,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final String trailing;
  final Color? statusColor;
  /// Exact chip background; without it a light tint of [statusColor].
  final Color? statusBackground;
  /// Optional 1 px chip border (the web status pill has one).
  final Color? statusBorder;

  @override
  Widget build(BuildContext context) {
    return Card(
      elevation: 0,
      color: Colors.white,
      margin: const EdgeInsets.only(bottom: 10),
      child: ListTile(
        leading: Icon(icon, color: statusColor ?? AppColors.green),
        title: Text(title, style: const TextStyle(fontWeight: FontWeight.w900)),
        subtitle: statusColor == null ? Text(subtitle) : Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(subtitle),
            const SizedBox(height: 4),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                color: statusBackground ?? statusColor!.withValues(alpha: 0.12),
                border: statusBorder == null ? null : Border.all(color: statusBorder!),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Text(trailing, style: TextStyle(color: statusColor, fontWeight: FontWeight.w700)),
            ),
          ],
        ),
        trailing: statusColor == null ? StatusPill(text: trailing) : null,
      ),
    );
  }
}

class SanitationPermitsPage extends StatelessWidget {
  const SanitationPermitsPage({super.key, required this.establishments});

  final List<SanitationEstablishment> establishments;

  @override
  Widget build(BuildContext context) {
    return FormPageScaffold(
      title: 'Sanitary Permits',
      subtitle: 'Permit monitoring for establishments',
      children: [
        if (establishments.isEmpty)
          const EmptyState(
            icon: Icons.badge_outlined,
            title: 'No permit records loaded',
          )
        else
          ...establishments
              .take(80)
              .map(
                (item) => Card(
                  elevation: 0,
                  color: Colors.white,
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Icon(
                              Icons.badge_outlined,
                              color: AppColors.green,
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    item.businessName,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w900,
                                    ),
                                  ),
                                  Text(
                                    [
                                      item.permitNumber.isEmpty
                                          ? 'No permit number'
                                          : item.permitNumber,
                                      item.permitExpiryDate.isEmpty
                                          ? 'No expiry date'
                                          : 'Expires: ${item.permitExpiryDate}',
                                    ].join('\n'),
                                    style: const TextStyle(
                                      color: AppColors.muted,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            StatusPill(text: item.permitStatusLabel),
                          ],
                        ),
                        const SizedBox(height: 10),
                        SizedBox(
                          width: double.infinity,
                          child: OutlinedButton.icon(
                            onPressed: () => showSubmissionDialog(
                              context,
                              title: 'Permit follow-up noted',
                              referenceLabel: 'Permit',
                              referenceValue: item.permitNumber.isEmpty
                                  ? item.businessName
                                  : item.permitNumber,
                              message:
                                  'Prepared as a mobile follow-up note for permit monitoring.',
                              details: [
                                'Establishment: ${item.businessName}',
                                'Status: ${item.permitStatusLabel}',
                              ],
                            ),
                            icon: const Icon(Icons.event_repeat_outlined),
                            label: const Text('Follow up permit'),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
      ],
    );
  }
}

/// One shared rule, matching the backend and the web app.
const inspectionFrequencyMonths = {
  'monthly': 1,
  'quarterly': 3,
  'annual': 12,
};

/// The next inspection due date for [frequency], or null if it is unknown.
///
/// An unrecognised frequency suggests nothing rather than a silent monthly
/// date, so a misconfigured business type is visible instead of quietly wrong.
DateTime? suggestedInspectionDueDate(DateTime inspected, String frequency) {
  final months = inspectionFrequencyMonths[frequency];
  if (months == null) return null;

  // Keep the day of the month, clamping when the target month is shorter.
  final total = inspected.month - 1 + months;
  final year = inspected.year + total ~/ 12;
  final month = total % 12 + 1;
  final lastDay = DateTime(year, month + 1, 0).day;
  return DateTime(year, month, math.min(inspected.day, lastDay));
}

/// The statuses an inspector can record for an inspection.
const sanitationInspectionStatuses = [
  'good_standing',
  'upcoming',
  'for_completion',
  'violation',
];

/// Builds the checklist a new inspection starts from.
///
/// The requirements configured for [businessTypeId] are kept in their
/// configured order, de-duplicated by name (case-insensitive), and start
/// unchecked.
List<InspectionChecklistDraft> buildInspectionChecks(
  List<SanitationBusinessType> businessTypes,
  int businessTypeId,
) {
  final businessType = businessTypes.firstWhereOrNull(
    (item) => item.id == businessTypeId,
  );
  final rawRequirements = businessType?.requirements ?? const [];

  // Deduplicate requirements by requirement name (case-insensitive)
  final seen = <String>{};
  final uniqueRequirements = <String>[];
  for (final item in rawRequirements) {
    final name = item.requirementName.trim();
    if (name.isNotEmpty && seen.add(name.toLowerCase())) {
      uniqueRequirements.add(name);
    }
  }

  // For a new inspection, items default to false (unchecked / 0% complete)
  return uniqueRequirements
      .map((name) => InspectionChecklistDraft(name, false))
      .toList();
}

class _InspectionNoteEditor extends StatefulWidget {
  const _InspectionNoteEditor({
    super.key, required this.label, required this.value, required this.onChanged,
    required this.readOnly, required this.enabled, this.semanticLabel,
    this.shownKey, this.hideWhenEmpty = false, this.startExpanded = false,
  });
  /// The note field is open when the editor first appears.
  final bool startExpanded;
  final String label, value;
  final String? semanticLabel;
  final ValueChanged<String> onChanged;
  final bool readOnly, enabled;
  /// Finalized inspections: the note is shown as text, not behind a toggle.
  final String? shownKey;
  /// With [shownKey]: an empty note shows nothing (requirement rows).
  final bool hideWhenEmpty;

  @override
  State<_InspectionNoteEditor> createState() => _InspectionNoteEditorState();
}

class _InspectionNoteEditorState extends State<_InspectionNoteEditor> {
  late final TextEditingController _controller;
  late bool _expanded = widget.startExpanded;

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(text: widget.value);
  }

  @override
  void didUpdateWidget(covariant _InspectionNoteEditor oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (_controller.text != widget.value) _controller.text = widget.value;
  }

  @override
  void dispose() { _controller.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) {
    final hasNote = widget.value.isNotEmpty;
    if (widget.shownKey != null) {
      if (!hasNote && widget.hideWhenEmpty) return const SizedBox.shrink();
      return Padding(padding: const EdgeInsets.only(bottom: 8), child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(widget.label, style: const TextStyle(fontWeight: FontWeight.w600)),
          const SizedBox(height: 4),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.fromLTRB(10, 6, 10, 6),
            decoration: BoxDecoration(
              color: hasNote ? const Color(0xFFF4FBF7) : null,
              border: Border(left: BorderSide(color: hasNote ? AppColors.deepGreen : AppColors.border, width: 3)),
            ),
            child: Text(hasNote ? widget.value : 'No note recorded.', key: ValueKey(widget.shownKey!),
              semanticsLabel: '${widget.semanticLabel ?? widget.label}: ${hasNote ? widget.value : 'No note recorded.'}',
              style: TextStyle(color: hasNote ? null : AppColors.muted)),
          ),
        ],
      ));
    }
    final action = _expanded ? 'Hide note' : widget.readOnly ? 'View note' : hasNote ? 'Edit note' : 'Add note';
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(child: Padding(padding: const EdgeInsets.symmetric(vertical: 12),
            child: Text(widget.label, style: const TextStyle(fontWeight: FontWeight.w600)))),
          Flexible(child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            if (hasNote) const Text('Has note', style: TextStyle(color: AppColors.deepGreen, fontWeight: FontWeight.w600)),
            TextButton(onPressed: widget.enabled ? () => setState(() => _expanded = !_expanded) : null,
              child: Semantics(label: '$action for ${widget.semanticLabel ?? widget.label}',
                excludeSemantics: true, expanded: _expanded, child: Text(action))),
          ])),
        ]),
        if (_expanded) Semantics(container: true, explicitChildNodes: true,
          child: TextFormField(controller: _controller,
            decoration: InputDecoration(label: Text('Note',
              semanticsLabel: 'Note for ${widget.semanticLabel ?? widget.label}'), alignLabelWithHint: true),
            minLines: 2, maxLines: null, readOnly: widget.readOnly,
            onChanged: widget.onChanged)),
      ],
    ));
  }
}

class SanitationInspectionPage extends StatefulWidget {
  const SanitationInspectionPage({
    super.key,
    required this.api,
    required this.bootstrap,
    this.initialEstablishment,
    this.onLogout,
    this.onSessionExpired,
  });

  final TourismApi api;
  final SanitationBootstrap bootstrap;
  final SanitationEstablishment? initialEstablishment;
  final VoidCallback? onLogout;
  final VoidCallback? onSessionExpired;

  @override
  State<SanitationInspectionPage> createState() =>
      _SanitationInspectionPageState();
}

class _SanitationInspectionPageState extends State<SanitationInspectionPage> {
  final _inspector=TextEditingController(), _findings=TextEditingController(), _remarks=TextEditingController();
  late SanitationEstablishment _establishment;
  late DateTime _inspectionDate, _nextDueDate;
  List<InspectionChecklistDraft> _checks=[];
  SanitationRequirementState? _state;
  SanitationInspectionRecord? _draft;
  List<SanitationInspectionRecord> _history=[];
  bool _submitting=false, _requirementsLoading=false, _dirty=false, _allowPop=false, _blocked=false, _dueDateEdited=false;
  int _requirementsRequest=0, _formRevision=0;
  String? _formError, _historyError;
  bool get _readOnly => _draft != null && !_draft!.isDraft;
  bool get _requirementsReady => !_requirementsLoading && (_state != null || _draft != null);
  bool get _legacy => _draft != null && (!_draft!.baseKnown || _draft!.expectedRequirementCatalogue == null);
  bool get _zero => _draft?.expectedRequirementCatalogue != null
      ? (_draft!.expectedRequirementCatalogue!['requirements'] as List).isEmpty : _state?.zeroRequirements ?? true;
  void _clearRequirements() {
    ++_requirementsRequest;_requirementsLoading=false;_state=null;_draft=null;_checks=[];_history=[];
    _blocked=false;_formError=null;_dirty=false;_dueDateEdited=false;_formRevision++;
  }
  Future<void> _loadRequirements() async {
    if (!mounted || !_identityReady || !_checkIdentitySession() || _establishment.id<=0) return;
    final request=++_requirementsRequest,id=_establishment.id;
    setState((){_requirementsLoading=true;_state=null;_checks=[];_formError=null;});
    try {
      final state=await widget.api.fetchSanitationRequirementState(id,expectedSessionToken:_identityToken!);
      if (!mounted || request!=_requirementsRequest || id!=_establishment.id || !_checkIdentitySession()) return;
      setState((){_state=state;_requirementsLoading=false;_checks=state.requirements.map((r)=>InspectionChecklistDraft(r.name,r.isComplied,notes:r.note)).toList();_dirty=false;_formRevision++;});
      await _loadHistory(request,id);
    } catch(error) {
      if (!mounted || request!=_requirementsRequest) return;
      if(error is ApiException && error.isUnauthorized){await _expireIdentitySession(error);return;}
      if(!_checkIdentitySession())return;
      setState((){_requirementsLoading=false;_formError='Requirements unavailable. Check connection or account permissions, then retry.';});
    }
  }
  Future<void> _loadHistory(int request,int id) async {
    try {
      final rows=await widget.api.fetchSanitationInspections(id,expectedSessionToken:_identityToken!);
      if(!mounted || request!=_requirementsRequest || id!=_establishment.id || !_checkIdentitySession())return;
      final finals=rows.where((r)=>!r.isDraft).toList()..sort(compareFinalizedSanitationInspections);
      final drafts=rows.where((r)=>r.isDraft).toList()..sort((a,b)=>b.id.compareTo(a.id));
      setState((){_history=[...drafts,...finals];_historyError=null;});
    }catch(error){
      if(!mounted || request!=_requirementsRequest)return;
      if(error is ApiException && error.isUnauthorized){await _expireIdentitySession(error);return;}
      if(_checkIdentitySession())setState(()=>_historyError='Saved inspections could not be loaded. Do not repeat an uncertain save.');
    }
  }
  void _adopt(SanitationInspectionRecord row){
    _draft=row;_checks=row.checklistItems.toList();_findings.text=row.findings;_remarks.text=row.remarks;
    _inspectionDate=DateTime.parse(row.inspectionDate);_nextDueDate=DateTime.tryParse(row.nextDueDate)??_suggestedDueDate(_inspectionDate,_establishment);
    _dirty=false;_dueDateEdited=false;_formRevision++;_blocked=false;_formError=null;
  }
  Future<bool> _confirmDiscard() async {
    if(_submitting)return false;
    if(!_dirty && !_blocked)return true;
    return await showDialog<bool>(context:context,builder:(ctx)=>AlertDialog(
      title:const Text('Leave entered inspection?'),content:const Text('Copy unsaved notes before leaving. Entered checklist answers and notes will be discarded from this form; saved historical evidence remains unchanged.'),
      actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Keep editing')),
      TextButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Discard unsaved input'))]))??false;
  }
  Future<void> _leave() async {
    if(!await _confirmDiscard() || !mounted)return;
    setState(()=>_allowPop=true);Navigator.of(context).pop();
  }
  Future<void> _newInspection() async {
    if(!await _confirmDiscard() || !mounted || !_checkIdentitySession())return;
    setState((){_clearRequirements();_findings.clear();_remarks.clear();_inspectionDate=DateTime.now();_nextDueDate=_suggestedDueDate(_inspectionDate,_establishment);});
    await _loadRequirements();
  }
  Future<void> _resume(SanitationInspectionRecord record) async {
    if(!await _confirmDiscard() || !mounted || !_checkIdentitySession())return;
    try{
      final row=await widget.api.fetchSanitationInspection(record.id,expectedSessionToken:_identityToken!);
      if(!mounted || !_checkIdentitySession() || row.establishmentId!=_establishment.id)return;
      setState(()=>_adopt(row));
    }catch(error){
      if(!mounted)return;
      if(error is ApiException && error.isUnauthorized){await _expireIdentitySession(error);return;}
      if(_checkIdentitySession())setState(()=>_formError='Saved inspection could not be reopened. Existing evidence has not changed.');
    }
  }
  SharedPreferences? _identityPrefs;
  String? _identityToken;
  String? _identityError;
  bool _identityLoading = true;
  bool _identityInvalid = false;
  int _identityRequest = 0;
  Timer? _sessionWatch;

  bool get _identityReady =>
      !_identityLoading &&
      !_identityInvalid &&
      _identityError == null &&
      _inspector.text.isNotEmpty;

  bool _checkIdentitySession() {
    if (_identityInvalid) return false;
    if (_identityToken != null &&
        _identityToken!.isNotEmpty &&
        _identityPrefs?.getString(staffAuthTokenKey) == _identityToken) {
      return true;
    }
    if (mounted) {
      setState(() {
        _identityInvalid = true;
        _identityLoading = false;
        _inspector.clear();
        _findings.clear();
        _remarks.clear();
        _clearRequirements();
        _identityError = 'Staff session changed. Reopen the inspection form.';
      });
    }
    return false;
  }

  Future<void> _expireIdentitySession([ApiException? error]) async {
    if (!mounted ||
        _identityInvalid ||
        (error == null && _identityPrefs?.getString(staffAuthTokenKey) != _identityToken)) {
      return;
    }
    final rejection = error ?? const ApiException(statusCode: 401,
      message: 'Your session expired, please sign in again.');
    if (!await expireRejectedStaffSession(rejection) || !mounted ||
        !rejection.targetsCurrentStaffSession) return;
    setState(() {
      _identityInvalid = true;
      _identityLoading = false;
      _inspector.clear();
      _identityError = 'Your session expired, please sign in again.';
      _clearRequirements();
    });
    final prefs = _identityPrefs!;
    if (!mounted || prefs.getString(staffAuthTokenKey) != null) return;
    Navigator.of(context).pop();
    if (widget.onSessionExpired != null) {
      widget.onSessionExpired!();
    } else {
      showAppMessage(context, 'Your session expired, please sign in again.');
      widget.onLogout?.call();
    }
  }

  Future<void> _loadInspectorIdentity() async {
    final request = ++_identityRequest;
    setState(() {
      _identityLoading = true;
      _identityError = null;
      _inspector.clear();
    });
    try {
      final prefs = await SharedPreferences.getInstance();
      if (!mounted || request != _identityRequest) return;
      _identityPrefs = prefs;
      _identityToken ??= prefs.getString(staffAuthTokenKey);
      if (_identityToken == null || _identityToken!.isEmpty) {
        await _expireIdentitySession();
        return;
      }
      if (!_checkIdentitySession()) return;
      _sessionWatch ??= Timer.periodic(const Duration(seconds: 1), (_) {
        if (mounted) _checkIdentitySession();
      });
      final data = await widget.api.fetchSanitationStaffIdentity(
        expectedSessionToken: _identityToken!,
      );
      if (!mounted || request != _identityRequest || !_checkIdentitySession()) {
        return;
      }
      final user = Map<String, dynamic>.from(data['user'] as Map? ?? {});
      final display = '${user['display_name'] ?? ''}'.trim();
      final full = [user['first_name'], user['last_name']]
          .map((part) => '${part ?? ''}'.trim())
          .where((part) => part.isNotEmpty)
          .join(' ');
      final name = display.isNotEmpty
          ? display
          : full.isNotEmpty
          ? full
          : '${user['username'] ?? ''}'.trim();
      setState(() {
        _identityLoading = false;
        _inspector.text = name;
        if (name.isEmpty) {
          _identityError = 'No inspector identity was returned.';
        }
      });
      if (_identityReady) await _loadRequirements();
    } catch (error) {
      if (!mounted || request != _identityRequest) {
        return;
      }
      if (error is ApiException && error.isUnauthorized) {
        await _expireIdentitySession(error);
        return;
      }
      if (!_checkIdentitySession()) return;
      setState(() {
        _identityLoading = false;
        _identityError = 'Could not load inspector identity.';
      });
    }
  }


  @override
  void initState(){
    super.initState();_establishment=widget.initialEstablishment??widget.bootstrap.establishments.firstOrNull??SanitationEstablishment.placeholder();
    _inspectionDate=DateTime.now();_nextDueDate=_suggestedDueDate(_inspectionDate,_establishment);_loadInspectorIdentity();
  }
  @override
  void dispose(){_sessionWatch?.cancel();++_identityRequest;++_requirementsRequest;_inspector.dispose();_findings.dispose();_remarks.dispose();super.dispose();}
  Key _noteKey(String identity) => ValueKey('inspection-note-${_establishment.id}-${_draft?.id ?? 'new'}-$_formRevision-$identity');
  String _checkNoteIdentity(int index) {
    final savedId = _checks[index].id;
    if (savedId != null) return 'saved-$savedId';
    final requirements = _state?.requirements;
    return requirements != null && index < requirements.length
        ? 'catalogue-${requirements[index].id}' : 'legacy-$index';
  }
  ({int completed, int total, String status})? get _proposedResult {
    final state = _state;
    if (!_identityReady || !_requirementsReady || _blocked || _legacy ||
        _readOnly || state == null || state.establishmentId != _establishment.id) {
      return null;
    }
    final latest = _history.where((row) => !row.isDraft).firstOrNull;
    if (latest != null && latest.id != state.baseInspectionId) {
      return null;
    }
    final captured = _draft?.expectedRequirementCatalogue;
    if (_draft != null) {
      if (_draft!.baseInspectionId != state.baseInspectionId) {
        return null;
      }
      final rows = captured!['requirements'] as List;
      final current = {for (final row in state.requirements) row.id: row.name};
      if (rows.length != current.length ||
          rows.any((row) => current[row[0]] != row[1])) {
        return null;
      }
    }
    final names = captured == null
        ? state.requirements.map((row) => row.name).toList()
        : (captured['requirements'] as List).map((row) => row[1] as String).toList();
    if (names.isEmpty || names.length != _checks.length ||
        names.any((name) => name.trim().isEmpty)) {
      return null;
    }
    // Match Django's strip(), case-sensitive, one-occurrence-at-a-time rule.
    // Missing or surplus evidence cannot produce a trusted preview.
    final waiting = <String, List<InspectionChecklistDraft>>{};
    for (final row in _checks) {
      (waiting[row.requirementName.trim()] ??= []).add(row);
    }
    var completed = 0;
    for (final name in names) {
      final rows = waiting[name.trim()];
      if (rows == null || rows.isEmpty) {
        return null;
      }
      if (rows.removeAt(0).isComplied) completed++;
    }
    return (completed: completed, total: names.length,
      status: completed == names.length ? 'good_standing'
          : completed == 0 ? 'violation' : 'for_completion');
  }

  Widget _inspectionStatusPreview() {
    final result = _proposedResult;
    return Semantics(liveRegion: true, child: Padding(
      key: const ValueKey('inspection-status-preview'),
      padding: const EdgeInsets.symmetric(vertical: 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (result == null)
          const Text('Proposed result unavailable. Review the requirements and draft state before finalizing.')
        else ...[
          Text('Proposed result: ${sanitationStatusLabel(result.status)}',
            style: TextStyle(fontWeight: FontWeight.bold, color: sanitationStatusColor(result.status))),
          Text('Completed: ${result.completed} of ${result.total} applicable requirements (${(100 * result.completed / result.total).round()}%).'),
          const Text('Preview only. The server validates requirements and confirms the final result.'),
        ],
      ]),
    ));
  }
  @override
  Widget build(BuildContext context)=>PopScope(
    canPop:_allowPop || (!_dirty && !_blocked && !_submitting),onPopInvokedWithResult:(didPop,result){if(!didPop)_leave();},
    child:FormPageScaffold(title:_draft==null?'New Inspection':'${_readOnly?'Finalized inspection':'Draft'} #${_draft!.id}',subtitle:'Establishment inspection only',
    leading:IconButton(icon:const Icon(Icons.arrow_back),tooltip:'Back',onPressed:_leave),children:[
      DropdownTile<SanitationEstablishment>(key:ValueKey('establishment-$_formRevision-${_establishment.id}'),label:'Select Establishment',value:_establishment,items:widget.bootstrap.establishments,itemLabel:(r)=>r.businessName,
        onChanged:(r)async{if(!await _confirmDiscard()){if(mounted)setState(()=>_formRevision++);return;}if(!mounted||!_checkIdentitySession())return;setState((){_establishment=r;_clearRequirements();_findings.clear();_remarks.clear();_nextDueDate=_suggestedDueDate(_inspectionDate,r);});_loadRequirements();}),
      TextField(controller:_inspector,readOnly:true,decoration:InputDecoration(labelText:_draft==null?'Inspector name':'Current operator')),
      if(_draft!=null)Text('Recorded inspector: ${_draft!.inspectorName.isEmpty?'Not recorded':_draft!.inspectorName}'),
      if(_identityLoading)const Text('Loading inspector identity...'),
      if(_identityError!=null)Text(_identityError!),
      if(_identityError!=null && !_identityInvalid)TextButton(onPressed:_loadInspectorIdentity,child:const Text('Retry identity')),
      if(_historyError!=null)Text(_historyError!),
      ExpansionTile(title:const Text('Saved inspections'),children:[
        if(_history.isEmpty)const ListTile(title:Text('No saved inspections loaded.')),
        for(final row in _history)ListTile(title:Text('${row.isDraft?'Draft':'Finalized'} #${row.id} — ${row.inspectionDate}'),
          subtitle:Text('${row.isDraft?'Work in progress':sanitationStatusLabel(row.status)}${row.hasNotes?' · Has notes':''}'),
          trailing:TextButton(onPressed:_submitting?null:()=>_resume(row),child:Text(row.isDraft?'Resume Draft #${row.id}':'View #${row.id}'))),
      ]),
      TextButton(onPressed:_submitting?null:_newInspection,child:const Text('Start new inspection')),
      PickerTile(icon:Icons.calendar_month_outlined,label:'Inspection date',value:shortDate(_inspectionDate),onTap:_readOnly||_submitting?(){}:_pickInspectionDate),
      PickerTile(icon:Icons.event_repeat_outlined,label:'Next due date',value:_dueDateValue.isEmpty?'Not recorded':shortDate(_nextDueDate),onTap:_readOnly||_submitting?(){}:_pickNextDueDate),
      Card(child:Padding(padding:const EdgeInsets.all(16),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
        const Text('Requirements Verification',style:TextStyle(fontWeight:FontWeight.bold)),
        const Text('Compliance is calculated by the server when finalized. Inspections do not change sanitary permits.'),
        if (!_readOnly) _inspectionStatusPreview(),
        if(_establishment.id<=0)const Text('No establishment records loaded.'),
        if(_requirementsLoading || _identityLoading)const Text('Loading requirements...'),
        if(_requirementsReady && _zero)...[const Text('No requirements are configured for this classification/permit size.'),
          const Text('This inspection cannot be finalized until requirements are configured. You may save a draft.')],
        if(_legacy)const Text('Legacy draft provenance is unknown or incomplete. Preserve its evidence, copy notes, and start a new inspection; it cannot be finalized here.'),
        if(_readOnly)Text('Finalized — ${sanitationStatusLabel(_draft!.status)}. Historical evidence is read-only.'),
        for(var i=0;i<_checks.length;i++)...[
          CheckboxListTile(key:_draft==null ? ValueKey('requirement-${_state!.requirements[i].id}') : ValueKey('saved-row-${_checks[i].id}'),title:Text(_checks[i].requirementName),
            value:_checks[i].isComplied,controlAffinity:ListTileControlAffinity.leading,
            onChanged:_readOnly||_submitting||_identityInvalid?null:(value){if(!_checkIdentitySession())return;setState((){_checks[i]=_checks[i].copyWith(isComplied:value);_dirty=true;});}),
          _InspectionNoteEditor(key:_noteKey(_checkNoteIdentity(i)),label:_readOnly?'Note':'Item notes',
            shownKey:_readOnly?'inspection-note-text-${_checkNoteIdentity(i)}':null,hideWhenEmpty:true,
            semanticLabel:'${_checks[i].requirementName} (item ${i+1})',value:_checks[i].notes,
            // A note carried into a new inspection is shown at once; saved drafts stay collapsed.
            startExpanded:_draft==null && _checks[i].notes.isNotEmpty,
            enabled:!_submitting&&!_identityInvalid,readOnly:_readOnly||_submitting||_identityInvalid,
            onChanged:(value){setState((){_checks[i]=_checks[i].copyWith(notes:value);_dirty=true;});}),
        ],
        if(!_requirementsReady && !_identityLoading && !_requirementsLoading && !_identityInvalid)
          TextButton(onPressed:_identityReady?_loadRequirements:null,child:const Text('Retry requirements')),
      ]))),
      Card(child:Padding(padding:const EdgeInsets.all(16),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
        const Text('Inspection Observations',style:TextStyle(fontWeight:FontWeight.bold)),
        _InspectionNoteEditor(key:_noteKey('findings'),label:'General Findings',value:_findings.text,
          shownKey:_readOnly?'inspection-note-text-findings':null,
          enabled:!_submitting&&!_identityInvalid,readOnly:_readOnly||_submitting||_identityInvalid,
          onChanged:(value)=>setState((){_findings.text=value;_dirty=true;})),
        _InspectionNoteEditor(key:_noteKey('remarks'),label:'Follow-up Instructions',value:_remarks.text,
          shownKey:_readOnly?'inspection-note-text-remarks':null,
          enabled:!_submitting&&!_identityInvalid,readOnly:_readOnly||_submitting||_identityInvalid,
          onChanged:(value)=>setState((){_remarks.text=value;_dirty=true;})),
      ]))),
      if(_draft!=null && _draft!.photoDocumentation.isNotEmpty)InspectionPhotoSection(stored:_draft!.photoDocumentation),
      if(_formError!=null)...[SelectableText(_formError!,key:const ValueKey('inspection-feedback')),
        TextButton(onPressed:()async{await Clipboard.setData(ClipboardData(text:[_findings.text,_remarks.text,..._checks.map((r)=>'${r.requirementName}: ${r.notes}')].join('\n')));},child:const Text('Copy unsaved notes'))],
      if(!_readOnly)...[
        OutlinedButton(onPressed:_submitting||!_identityReady||!_requirementsReady||_blocked?null:()=>_save(false),child:const Text('Save Draft')),
        FilledButton.icon(onPressed:_submitting||!_identityReady||!_requirementsReady||_blocked?null:()=>_save(true),
          icon:_submitting?const SizedBox(width:18,height:18,child:CircularProgressIndicator(strokeWidth:2)):const Icon(Icons.send_outlined),label:Text(_submitting?'Saving...':'Submit Inspection')),
      ],
    ]));
  DateTime _suggestedDueDate(DateTime date,SanitationEstablishment establishment)=>suggestedInspectionDueDate(date,establishment.inspectionFrequency)??date;
  Future<void> _pickInspectionDate()async{
    final now=DateTime.now();final picked=await showDatePicker(context:context,initialDate:_inspectionDate.isAfter(now)?now:_inspectionDate,firstDate:DateTime(2000),lastDate:now);
    if(picked!=null)setState((){_inspectionDate=picked;_nextDueDate=_suggestedDueDate(picked,_establishment);_dirty=true;});
  }
  Future<void> _pickNextDueDate()async{
    final picked=await showDatePicker(context:context,initialDate:_nextDueDate,firstDate:DateTime(2000),lastDate:DateTime.now().add(const Duration(days:730)));
    if(picked!=null)setState((){_nextDueDate=picked;_dueDateEdited=true;_dirty=true;});
  }
  String get _dueDateValue => _draft!=null && !_dueDateEdited && _draft!.nextDueDate.isEmpty ? '' : isoDate(_nextDueDate);
  Future<void> _save(bool finalize)async{
    if(_submitting||!_identityReady||!_checkIdentitySession()||!_requirementsReady||_blocked||_readOnly)return;
    if(finalize&&(_zero||_legacy)){setState(()=>_formError=_zero?'This inspection cannot be finalized until requirements are configured. Save a draft instead.':'Legacy provenance cannot be reconstructed. Copy notes and start a new inspection; historical evidence is retained.');return;}
    setState((){_submitting=true;_formError=null;});
    try{
      var saved=_draft;
      if(saved==null){
        saved=await widget.api.createSanitationInspectionDraft(establishmentId:_establishment.id,baseInspectionId:_state!.baseInspectionId,
          inspectionDate:isoDate(_inspectionDate),nextDueDate:_dueDateValue,findings:_findings.text,remarks:_remarks.text,checklistItems:_checks,expectedSessionToken:_identityToken!);
        if(!mounted||!_checkIdentitySession())return;
        final presented=_state!.requirements.map((r)=>[r.id,r.name]).toList();
        final captured=(saved.expectedRequirementCatalogue?['requirements'] as List?)?.map((r)=>[(r as List)[0],r[1]]).toList();
        setState(()=>_adopt(saved!));
        if(jsonEncode(presented)!=jsonEncode(captured)){setState((){_blocked=true;_formError='The catalogue changed before this draft was saved. Saved evidence is retained. Copy unsaved notes before leaving and review current requirements in a new inspection; this draft will not be silently rebased.';});return;}
      }else{
        saved=await widget.api.saveSanitationInspectionDraft(saved,inspectionDate:isoDate(_inspectionDate),nextDueDate:_dueDateValue,findings:_findings.text,remarks:_remarks.text,checklistItems:_checks,expectedSessionToken:_identityToken!,finalize:finalize);
        if(!mounted||!_checkIdentitySession())return;
        setState(()=>_adopt(saved!));
        if(finalize){await _showFinalized(saved);return;}
      }
      if(finalize){
        saved=await widget.api.saveSanitationInspectionDraft(saved,expectedSessionToken:_identityToken!,finalize:true);
        if(!mounted||!_checkIdentitySession())return;
        setState(()=>_adopt(saved!));await _showFinalized(saved);
      }else{
        await _loadHistory(_requirementsRequest,_establishment.id);
        if(mounted&&_checkIdentitySession())showAppMessage(context,'Draft saved. Original base and evidence retained.');
      }
    }catch(error){
      if(!mounted)return;
      if(error is ApiException&&error.isUnauthorized){await _expireIdentitySession(error);return;}
      if(!_checkIdentitySession())return;
      setState((){
        if(error is ApiException&&error.statusCode==409&&['inspection_state_changed','requirements_changed'].contains(error.code)){
          _blocked=true;_formError='${error.code=='inspection_state_changed'?'Another inspection was finalized.':'The requirement catalogue changed.'} Your entered answers and notes remain in this form. Copy unsaved notes before leaving, then review current state in a new inspection. Saved historical evidence is retained. No automatic retry or rebasing will occur.';
        }else if(error is ApiException&&error.statusCode>=400&&error.statusCode<500){_formError=error.message;}
        else{_blocked=true;_formError='The server sent a response the app could not read. The save may already have reached the server. Copy unsaved notes before leaving and reopen saved inspections to check; do not blindly repeat the request.';}
      });
    }finally{if(mounted)setState(()=>_submitting=false);}
  }
  Future<void> _showFinalized(SanitationInspectionRecord record)async{
    final receipt=MobileSanitationInspectionReceipt(reference:'${record.id}',establishmentName:_establishment.businessName,inspectorName:record.inspectorName,status:record.status,inspectionDate:record.inspectionDate);
    await showSubmissionDialog(context,title:'Inspection submitted',referenceLabel:'Inspection ID',referenceValue:receipt.reference,message:'Saved to Sanitation Web System.',
      details:['Establishment: ${receipt.establishmentName}','Inspector: ${receipt.inspectorName}','Status: ${sanitationStatusLabel(receipt.status)}','Sanitary permits remain independent.']);
    if(mounted&&_checkIdentitySession()){_allowPop=true;Navigator.of(context).pop(receipt);}
  }
}

class SanitationStandaloneApp extends StatelessWidget {
  const SanitationStandaloneApp({super.key});

  @override
  Widget build(BuildContext context) {
    setWebBranding(WebBrandingModule.sanitation);
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: 'Mauban Sanitation & Health Portal',
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: AppColors.deepGreen,
          brightness: Brightness.light,
        ),
        scaffoldBackgroundColor: AppColors.canvas,
        fontFamily: 'Arial',
        useMaterial3: true,
      ),
      home: const SanitationStandaloneBootstrap(),
    );
  }
}

class SanitationStandaloneBootstrap extends StatefulWidget {
  const SanitationStandaloneBootstrap({super.key});

  @override
  State<SanitationStandaloneBootstrap> createState() =>
      _SanitationStandaloneBootstrapState();
}

class _SanitationStandaloneBootstrapState
    extends State<SanitationStandaloneBootstrap> {
  final TourismApi _api = const TourismApi();
  late Future<SanitationBootstrap> _bootstrapFuture;

  @override
  void initState() {
    super.initState();
    setWebBranding(WebBrandingModule.sanitation);
    _bootstrapFuture = _api.fetchSanitationBootstrap();
  }

  @override
  Widget build(BuildContext context) {
    setWebBranding(WebBrandingModule.sanitation);
    return FutureBuilder<SanitationBootstrap>(
      future: _bootstrapFuture,
      initialData: SanitationBootstrap.fallback(
        message: 'Loading live sanitation records...',
      ),
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting &&
            !snapshot.hasData) {
          return const SanitationLoadingScreen();
        }

        final data = snapshot.data ?? SanitationBootstrap.fallback();
        return SanitationAccessGateway(
          api: _api,
          bootstrap: data,
          onRefresh: _api.fetchSanitationBootstrap,
        );
      },
    );
  }
}

enum SanitationGatewayScreen {
  chooser,
  staffLogin,
}

/// Shown when an establishment account signs in through Staff Sign In.
const establishmentAccountRetiredMessage =
    "Establishment accounts are no longer used. Use the Establishment Portal "
    "with the code on your Owner's Slip.";

class SanitationAccessGateway extends StatefulWidget {
  const SanitationAccessGateway({
    super.key,
    required this.api,
    required this.bootstrap,
    required this.onRefresh,
  });

  final TourismApi api;
  final SanitationBootstrap bootstrap;
  final Future<SanitationBootstrap> Function() onRefresh;

  @override
  State<SanitationAccessGateway> createState() =>
      _SanitationAccessGatewayState();
}

class _SanitationAccessGatewayState extends State<SanitationAccessGateway> {
  final TextEditingController _email = TextEditingController();
  final TextEditingController _password = TextEditingController();

  SanitationGatewayScreen _currentScreen = SanitationGatewayScreen.chooser;
  bool _signedIn = false;
  bool _signingIn = false;
  bool _checkingSavedAuth = true;
  bool _showStaffPassword = false;

  @override
  void initState() {
    super.initState();
    setWebBranding(WebBrandingModule.sanitation);
    _checkStoredAuth();
  }

  Future<void> _checkStoredAuth() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      // Establishment accounts are no longer used (owners use the Establishment
      // Portal and the code on their Owner's Slip), so what is left of an
      // establishment session is cleared and the public landing page shows.
      await prefs.remove(establishmentDataKey);
      final token = prefs.getString(staffAuthTokenKey);
      final role = prefs.getString(staffAuthRoleKey) ?? '';
      if (role == 'establishment') {
        await setStaffSessionToken(prefs, null);
        await prefs.remove(staffAuthRoleKey);
        await prefs.remove(staffAuthUsernameKey);
      } else if (token != null && token.isNotEmpty) {
        if (!mounted) return;
        setState(() {
          _signedIn = true;
          _checkingSavedAuth = false;
        });
        return;
      }
    } catch (_) {}
    if (!mounted) return;
    setState(() => _checkingSavedAuth = false);
  }

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    setWebBranding(WebBrandingModule.sanitation);
    if (_signedIn) {
      return SanitationMobileShell(
        api: widget.api,
        bootstrap: widget.bootstrap,
        onRefresh: widget.onRefresh,
        onLogout: _signOut,
        onSessionExpired: _handleSessionExpired,
      );
    }

    if (_checkingSavedAuth) {
      return const SanitationLoadingScreen();
    }

    switch (_currentScreen) {
      case SanitationGatewayScreen.chooser:
        return _buildChooserScreen();
      case SanitationGatewayScreen.staffLogin:
        return _buildStaffLoginScreen();
    }
  }

  Widget _buildChooserScreen() {
    final isWeb = kIsWeb;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: EdgeInsets.all(isWeb ? 24 : 18),
            child: ConstrainedBox(
              constraints: BoxConstraints(maxWidth: isWeb ? 680 : 430),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Image.asset(
                        'assets/sanitary_logo.jpg',
                        width: 44,
                        height: 44,
                      ),
                      const SizedBox(width: 10),
                      const Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Mauban Sanitary',
                              style: TextStyle(
                                fontWeight: FontWeight.w900,
                                fontSize: 15,
                                color: AppColors.ink,
                              ),
                            ),
                            Text(
                              'Municipal Health Office',
                              style: TextStyle(
                                fontSize: 12,
                                color: AppColors.muted,
                              ),
                            ),
                          ],
                        ),
                      ),
                      // Field inspections run on the mobile app only.
                      if (!isWeb)
                        OutlinedButton(
                          onPressed: () {
                            setState(() {
                              _showStaffPassword = false;
                              _currentScreen = SanitationGatewayScreen.staffLogin;
                            });
                          },
                          style: OutlinedButton.styleFrom(
                            minimumSize: const Size(0, 44),
                            padding: const EdgeInsets.symmetric(horizontal: 16),
                            shape: const StadiumBorder(),
                            side: const BorderSide(color: AppColors.deepGreen),
                            foregroundColor: AppColors.deepGreen,
                            textStyle: const TextStyle(
                              fontWeight: FontWeight.w700,
                              fontSize: 13,
                            ),
                          ),
                          child: const Text('Staff Sign In'),
                        ),
                    ],
                  ),
                  const SizedBox(height: 28),
                  Text(
                    'What do you need today?',
                    style: Theme.of(context).textTheme.titleLarge?.copyWith(
                          fontWeight: FontWeight.w900,
                          color: AppColors.ink,
                        ),
                  ),
                  const SizedBox(height: 4),
                  const Text(
                    'Choose a service to continue.',
                    style: TextStyle(color: AppColors.muted, fontSize: 13),
                  ),
                  const SizedBox(height: 20),
                  _buildChooserCard(
                    icon: Icons.campaign_rounded,
                    label: 'FOR RESIDENTS',
                    title: 'Community Report',
                    description:
                        'Report dirty places, septic tank leaks or garbage.',
                    onTap: _openCommunityReport,
                  ),
                  const SizedBox(height: 12),
                  _buildChooserCard(
                    icon: Icons.storefront_outlined,
                    label: 'FOR BUSINESS OWNERS',
                    title: 'Establishment Portal',
                    description: 'Check your sanitary permit status.',
                    onTap: _openOwnerPortal,
                  ),
                  if (isWeb) ...[
                    const SizedBox(height: 16),
                    Center(
                      child: TextButton.icon(
                        onPressed: _openPublicPermitVerification,
                        icon: const Icon(Icons.qr_code_scanner_outlined, size: 18),
                        label: const Text('Verify a posted permit'),
                        style: TextButton.styleFrom(
                          foregroundColor: AppColors.deepGreen,
                          minimumSize: const Size(0, 44),
                        ),
                      ),
                    ),
                    Center(
                      child: TextButton.icon(
                        onPressed: _openPublicReportTracker,
                        icon: const Icon(Icons.manage_search_outlined, size: 18),
                        label: const Text('Track a report'),
                        style: TextButton.styleFrom(
                          foregroundColor: AppColors.deepGreen,
                          minimumSize: const Size(0, 44),
                        ),
                      ),
                    ),
                  ],
                  const SizedBox(height: 24),
                  const Text(
                    'Official Mauban LGU e-Service · Sanitary Section',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: AppColors.muted, fontSize: 11.5),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _openOwnerPortal() async {
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (context) => SanitationOwnerPortalPage(api: widget.api),
      ),
    );
  }

  Future<void> _openPublicReportTracker() async {
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (context) => ReportTrackerPage(api: widget.api),
      ),
    );
  }

  Future<void> _openPublicPermitVerification() async {
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (context) => PermitVerificationPage(api: widget.api),
      ),
    );
  }

  Widget _buildChooserCard({
    required IconData icon,
    required String label,
    required String title,
    required String description,
    required VoidCallback onTap,
  }) {
    return Material(
      color: Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: AppColors.border, width: 1.2),
      ),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(14),
        splashColor: AppColors.green.withValues(alpha: 0.12),
        highlightColor: AppColors.green.withValues(alpha: 0.06),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              Container(
                width: 48,
                height: 48,
                decoration: BoxDecoration(
                  color: AppColors.green.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Icon(icon, color: AppColors.deepGreen, size: 26),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      label,
                      style: const TextStyle(
                        fontSize: 10.5,
                        fontWeight: FontWeight.w800,
                        color: AppColors.green,
                        letterSpacing: 0.4,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      title,
                      style: const TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w900,
                        color: AppColors.ink,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      description,
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.muted,
                        height: 1.35,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              const Icon(
                Icons.chevron_right_rounded,
                color: AppColors.muted,
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildStaffLoginScreen() {
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop) {
          setState(() => _currentScreen = SanitationGatewayScreen.chooser);
        }
      },
      child: Scaffold(
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(18),
              child: ConstrainedBox(
                constraints: BoxConstraints(maxWidth: kIsWeb ? 540 : 430),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 10,
                        vertical: 8,
                      ),
                      decoration: const BoxDecoration(
                        color: AppColors.green,
                        borderRadius: BorderRadius.vertical(
                          top: Radius.circular(18),
                        ),
                      ),
                      child: Row(
                        children: [
                          IconButton(
                            icon: const Icon(Icons.arrow_back, color: Colors.white),
                            onPressed: () {
                              setState(() => _currentScreen = SanitationGatewayScreen.chooser);
                            },
                            tooltip: '',
                          ),
                          const SizedBox(width: 4),
                          const Expanded(
                            child: Text(
                              'Sanitary Inspector Gateway',
                              style: TextStyle(
                                color: Colors.white,
                                fontWeight: FontWeight.w900,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    Card(
                      margin: EdgeInsets.zero,
                      elevation: 0,
                      color: Colors.white,
                      shape: const RoundedRectangleBorder(
                        borderRadius: BorderRadius.vertical(
                          bottom: Radius.circular(18),
                        ),
                      ),
                      child: Padding(
                        padding: const EdgeInsets.all(18),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Center(
                              child: Image.asset(
                                'assets/sanitary_logo.jpg',
                                width: 70,
                                height: 70,
                              ),
                            ),
                            const SizedBox(height: 10),
                            Text(
                              'Inspector / Staff Login',
                              textAlign: TextAlign.center,
                              style: Theme.of(context).textTheme.titleMedium?.copyWith(
                                    fontWeight: FontWeight.w900,
                                  ),
                            ),
                            const Text(
                              'Sign in with your authorized Sanitation Inspector or Admin account',
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                color: AppColors.muted,
                                fontSize: 12,
                              ),
                            ),
                            if (kIsWeb) ...[
                              const SizedBox(height: 12),
                              Container(
                                padding: const EdgeInsets.all(12),
                                decoration: BoxDecoration(
                                  color: const Color(0xFFF0FDF4),
                                  borderRadius: BorderRadius.circular(10),
                                  border: Border.all(color: const Color(0xFFBBF7D0)),
                                ),
                                child: const Row(
                                  children: [
                                    Icon(Icons.info_outline, size: 18, color: Color(0xFF16A34A)),
                                    SizedBox(width: 8),
                                    Expanded(
                                      child: Text(
                                        'Official field inspections are performed on the mobile app. Web sign-in is available for staff records review.',
                                        style: TextStyle(fontSize: 11.5, color: Color(0xFF166534)),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ],
                            const SizedBox(height: 18),
                            _GatewaySection(
                              icon: Icons.admin_panel_settings_outlined,
                              title: 'Inspector / Staff Credentials',
                              children: [
                                TextField(
                                  controller: _email,
                                  keyboardType: TextInputType.emailAddress,
                                  decoration: const InputDecoration(
                                    labelText: 'Username or Email',
                                    hintText: 'Enter your username',
                                  ),
                                ),
                                const SizedBox(height: 10),
                                TextField(
                                  controller: _password,
                                  obscureText: !_showStaffPassword,
                                  decoration: InputDecoration(
                                    labelText: 'Password',
                                    suffixIcon: IconButton(
                                      tooltip: _showStaffPassword
                                          ? 'Hide password'
                                          : 'Show password',
                                      icon: Icon(_showStaffPassword
                                          ? Icons.visibility_off_outlined
                                          : Icons.visibility_outlined),
                                      onPressed: () => setState(() =>
                                          _showStaffPassword = !_showStaffPassword),
                                    ),
                                  ),
                                ),
                                const SizedBox(height: 12),
                                FilledButton(
                                  onPressed: _signingIn ? null : _signIn,
                                  child: Text(
                                    _signingIn
                                        ? 'Signing in...'
                                        : 'Sign in as Inspector / Admin',
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 14),
                            Center(
                              child: TextButton.icon(
                                onPressed: () {
                                  setState(() => _currentScreen = SanitationGatewayScreen.chooser);
                                },
                                icon: const Icon(Icons.arrow_back, size: 16),
                                label: const Text('Back to Options'),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _signIn() async {
    final username = _email.text.trim();
    final password = _password.text;
    if (username.isEmpty || password.isEmpty) {
      showAppMessage(context, 'Enter username and password.');
      return;
    }

    setState(() => _signingIn = true);
    try {
      final res = await widget.api.login(username: username, password: password);
      final token = res['token'] as String?;
      final userObj = res['user'] as Map<String, dynamic>? ?? {};
      final profileObj = userObj['profile'] as Map<String, dynamic>? ?? {};
      final role = profileObj['role'] as String? ?? '';
      final userDisplay = userObj['display_name'] ?? username;

      if (token == null || token.isEmpty) {
        throw Exception('No authentication token returned by server.');
      }

      // Establishment accounts are no longer used: nothing is stored and
      // nothing opens (the account itself is left alone on the server).
      if (role == 'establishment') {
        if (!mounted) return;
        setState(() {
          _signingIn = false;
          _password.clear();
        });
        showAppMessage(context, establishmentAccountRetiredMessage);
        return;
      }

      final prefs = await SharedPreferences.getInstance();
      await setStaffSessionToken(prefs, token);
      await prefs.setString(staffAuthRoleKey, role);
      await prefs.setString(staffAuthUsernameKey, username);

      if (!mounted) return;
      setState(() {
        _signingIn = false;
        _signedIn = true;
      });
      showAppMessage(context, 'Signed in as $userDisplay ($role).');
    } catch (e) {
      if (!mounted) return;
      setState(() => _signingIn = false);
      showAppMessage(context, conciseError(e));
    }
  }

  Future<void> _signOut() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await setStaffSessionToken(prefs, null);
      await prefs.remove(staffAuthRoleKey);
      await prefs.remove(staffAuthUsernameKey);
      await prefs.remove(establishmentDataKey);
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      _signedIn = false;
      _password.clear();
      _currentScreen = SanitationGatewayScreen.chooser;
    });
    showAppMessage(context, 'Signed out of staff mode.');
  }

  Future<void> _handleSessionExpired() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      // The failed request already cleared its own session. A later login wins.
      if (prefs.getString(staffAuthTokenKey) != null) return;
      final revision = staffSessionRevision.value;
      await prefs.remove(establishmentDataKey);
      if (prefs.getString(staffAuthTokenKey) != null ||
          revision != staffSessionRevision.value) return;
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      _signedIn = false;
      _password.clear();
      _currentScreen = SanitationGatewayScreen.chooser;
    });
    showAppMessage(context, 'Your session expired, please sign in again.');
  }

  Future<void> _openCommunityReport() async {
    final receipt = await Navigator.of(context).push<MobileSanitationReceipt>(
      MaterialPageRoute(
        builder: (context) => SanitationReportPage(
          api: widget.api,
          barangays: widget.bootstrap.barangays,
          // Opened before the (possibly cold) server answered: the list is
          // the offline fallback, so fetch the live one.
          refreshBarangays: widget.bootstrap.isOffline
              ? () async => (await widget.onRefresh()).barangays
              : null,
        ),
      ),
    );

    if (receipt != null && mounted) {
      showAppMessage(context, 'Community report ${receipt.reference} sent.');
    }
  }
}

class _GatewaySection extends StatelessWidget {
  const _GatewaySection({
    required this.icon,
    required this.title,
    required this.children,
  });

  final IconData icon;
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        border: Border.all(color: AppColors.border),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              CircleAvatar(
                backgroundColor: AppColors.green.withValues(alpha: 0.12),
                child: Icon(icon, color: AppColors.green),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  title,
                  style: const TextStyle(fontWeight: FontWeight.w900),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          ...children,
        ],
      ),
    );
  }
}

class SanitationLoadingScreen extends StatelessWidget {
  const SanitationLoadingScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: SafeArea(
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              CircularProgressIndicator(),
              SizedBox(height: 16),
              Text(
                'Loading sanitation records...',
                style: TextStyle(fontWeight: FontWeight.w900),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// Establishment Portal (owners): permit status by the private tracking code
// printed on the Owner's Slip. No login, and nothing is kept on the phone:
// no code, no result, no draft.
// ---------------------------------------------------------------------------

/// What an owner is told when a check fails; never raw exception text.
String ownerPortalFailureMessage(Object error) {
  if (error is ApiException) {
    if (error.statusCode == 503) {
      return "This service isn't available yet. Please try again later.";
    }
    if (error.statusCode == 404 || error.statusCode == 429) {
      final message = error.message.trim();
      if (message.isNotEmpty) return message;
    }
  }
  return communityReportFailureMessage(error);
}

class SanitationOwnerPortalPage extends StatelessWidget {
  const SanitationOwnerPortalPage({super.key, required this.api});

  final TourismApi api;

  @override
  Widget build(BuildContext context) => OwnerPortalView(
        lookup: api.fetchOwnerPermitStatus,
        formatError: ownerPortalFailureMessage,
        scanCode: () => Navigator.of(context).push<String>(
          MaterialPageRoute(builder: (context) => const QrScannerScreen()),
        ),
      );
}
