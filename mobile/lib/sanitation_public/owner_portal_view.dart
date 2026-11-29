import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../constants/colors.dart';
import 'owner_models.dart';
import 'owner_formatting.dart';

const _portalCanvas = Color(0xFFF3F7F4);
const _portalGreen = Color(0xFF1E6B45);
const _portalDarkGreen = Color(0xFF154F33);
const _portalRed = Color(0xFF8A1C12);
const _portalNoticeYellow = Color(0xFFFFF4D6);

class OwnerStatusColors {
  const OwnerStatusColors(this.foreground, this.background);

  final Color foreground;
  final Color background;
}

/// Chip colours by the status the server sends; expired and suspended are red.
OwnerStatusColors ownerStatusColors(String status) {
  switch (status) {
    case 'active':
      return const OwnerStatusColors(_portalGreen, Color(0xFFE3F1E8));
    case 'renewal_due':
    case 'conditional':
      return const OwnerStatusColors(Color(0xFF8A5A00), Color(0xFFFFF1CC));
    case 'expired':
    case 'suspended':
      return const OwnerStatusColors(_portalRed, Color(0xFFFBE4E1));
    default:
      return const OwnerStatusColors(Color(0xFF4B5563), Color(0xFFEDEFF2));
  }
}

class OwnerPortalView extends StatefulWidget {
  const OwnerPortalView({
    super.key,
    required this.lookup,
    required this.formatError,
    this.scanCode,
  });

  final Future<OwnerPermitStatus> Function(String code) lookup;
  final String Function(Object error) formatError;

  /// Opens a QR scanner and returns its raw text (null when cancelled). Only
  /// the main Sanitation app passes one; without it there is no Scan button.
  final Future<String?> Function()? scanCode;

  @override
  State<OwnerPortalView> createState() => _OwnerPortalViewState();
}

class _OwnerPortalViewState extends State<OwnerPortalView> {
  final TextEditingController _code = TextEditingController();
  bool _loading = false;
  String? _error;
  OwnerPermitStatus? _status;

  static const notATrackingCode =
      'This QR is not a tracking code. Scan the QR on your printout or type the code.';

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  /// The scanned text is used only here: never logged or stored.
  Future<void> _scan() async {
    final scanCode = widget.scanCode;
    if (scanCode == null || _loading) return;
    final raw = await scanCode();
    if (!mounted || raw == null) return;
    final code = parseOwnerTrackingCodeQr(raw);
    if (code == null) {
      setState(() {
        _status = null;
        _error = notATrackingCode;
      });
      return;
    }
    _code.text = code;
    await _check();
  }

  Future<void> _check() async {
    if (_loading) return;
    final code = normalizeOwnerTrackingCode(_code.text);
    FocusScope.of(context).unfocus();
    if (code.isEmpty) {
      setState(() {
        _status = null;
        _error = 'Enter the tracking code.';
      });
      return;
    }

    setState(() {
      _loading = true;
      _error = null;
      _status = null;
    });
    try {
      final status = await widget.lookup(code);
      if (!mounted) return;
      setState(() => _status = status);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = widget.formatError(error));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _portalCanvas,
      body: SafeArea(
        child: SingleChildScrollView(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _buildHeader(),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        _buildCodeCard(),
                        if (_error != null) ...[
                          const SizedBox(height: 14),
                          _buildError(_error!),
                        ],
                        if (_status != null) ...[
                          const SizedBox(height: 14),
                          _buildResultCard(_status!),
                        ],
                        const SizedBox(height: 24),
                        const Text(
                          'Official Mauban LGU e-Service',
                          textAlign: TextAlign.center,
                          style: TextStyle(color: AppColors.muted, fontSize: 11.5),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildHeader() {
    return Container(
      padding: const EdgeInsets.fromLTRB(8, 8, 20, 24),
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [_portalGreen, _portalDarkGreen],
        ),
        borderRadius: BorderRadius.vertical(bottom: Radius.circular(22)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const BackButton(color: Colors.white),
          Padding(
            padding: const EdgeInsets.only(left: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: Colors.white.withValues(alpha: 0.16),
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: const Text(
                    'MUNICIPAL HEALTH OFFICE',
                    style: TextStyle(
                      color: Colors.white,
                      fontSize: 11,
                      fontWeight: FontWeight.w800,
                      letterSpacing: 0.8,
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                const Text(
                  'Check your sanitary permit status',
                  style: TextStyle(
                    color: Colors.white,
                    fontSize: 22,
                    height: 1.2,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'No account needed. Enter the tracking code given by the Sanitary Office.',
                  style: TextStyle(
                    color: Colors.white.withValues(alpha: 0.88),
                    fontSize: 13.5,
                    height: 1.35,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _card({required Widget child}) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: AppColors.border),
      ),
      child: child,
    );
  }

  Widget _buildCodeCard() {
    return _card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Text(
            'TRACKING CODE',
            style: TextStyle(
              fontSize: 11.5,
              fontWeight: FontWeight.w800,
              letterSpacing: 0.8,
              color: _portalDarkGreen,
            ),
          ),
          const SizedBox(height: 8),
          _buildCodeField(),
          if (widget.scanCode != null) ...[
            const SizedBox(height: 10),
            Semantics(
              button: true,
              label: 'Scan the QR code on your printout',
              excludeSemantics: true,
              child: OutlinedButton.icon(
                key: const ValueKey('owner-code-scan'),
                onPressed: _loading ? null : _scan,
                icon: const Icon(Icons.qr_code_scanner),
                label: const Text(
                  'Scan QR',
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15),
                ),
                style: OutlinedButton.styleFrom(
                  foregroundColor: _portalGreen,
                  minimumSize: const Size.fromHeight(48),
                  side: const BorderSide(color: _portalGreen, width: 1.4),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                ),
              ),
            ),
          ],
          const SizedBox(height: 12),
          SizedBox(
            height: 50,
            child: FilledButton(
              key: const ValueKey('owner-code-submit'),
              onPressed: _loading ? null : _check,
              style: FilledButton.styleFrom(
                backgroundColor: _portalGreen,
                disabledBackgroundColor: _portalGreen.withValues(alpha: 0.55),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
              ),
              child: _loading
                  ? const SizedBox(
                      width: 22,
                      height: 22,
                      child: CircularProgressIndicator(strokeWidth: 2.4, color: Colors.white),
                    )
                  : const Text(
                      'Check status',
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15),
                    ),
            ),
          ),
          if (_loading)
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: Text(
                'The first check can take up to a minute while the server wakes up.',
                textAlign: TextAlign.center,
                style: TextStyle(fontSize: 12, color: AppColors.muted),
              ),
            ),
          const SizedBox(height: 12),
          const Text(
            'This is not the permit number posted in your shop. No code? Visit the Sanitary Office.',
            style: TextStyle(fontSize: 12.5, color: AppColors.muted, height: 1.35),
          ),
        ],
      ),
    );
  }

  static const _codeStyle = TextStyle(
    fontSize: 18,
    fontWeight: FontWeight.w700,
    letterSpacing: 1.5,
    fontFamily: 'monospace',
  );

  /// 52 px at normal text size. With larger text the field grows instead of
  /// clipping, and the code's own text scale stops where a whole code still fits
  /// on one line (never below normal size).
  Widget _buildCodeField() {
    final userScale = MediaQuery.textScalerOf(context).scale(1);
    return LayoutBuilder(builder: (context, constraints) {
      var scale = userScale;
      if (userScale > 1) {
        final widest = TextPainter(
          text: const TextSpan(text: 'MBN-WWWW-WWWW', style: _codeStyle),
          textDirection: TextDirection.ltr,
          maxLines: 1,
        )..layout();
        // 14 px padding on each side plus room for the cursor and caret margin.
        final fit = (constraints.maxWidth - 28 - 16) / widest.width;
        widest.dispose();
        scale = userScale.clamp(1.0, fit < 1 ? 1.0 : fit);
      }
      return MediaQuery(
        data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)),
        child: ConstrainedBox(
          constraints: userScale > 1
              ? const BoxConstraints(minHeight: 52)
              : const BoxConstraints.tightFor(height: 52),
          child: TextField(
            key: const ValueKey('owner-code-input'),
            controller: _code,
            enabled: !_loading,
            textCapitalization: TextCapitalization.characters,
            autocorrect: false,
            enableSuggestions: false,
            textInputAction: TextInputAction.search,
            onSubmitted: (_) => _check(),
            inputFormatters: [
              FilteringTextInputFormatter.allow(RegExp(r'[A-Za-z0-9-]')),
              TextInputFormatter.withFunction(
                (oldValue, newValue) => newValue.copyWith(text: newValue.text.toUpperCase()),
              ),
              LengthLimitingTextInputFormatter(20),
            ],
            style: _codeStyle,
            decoration: InputDecoration(
              hintText: 'MBN-XXXX-XXXX',
              hintStyle: const TextStyle(color: Color(0xFF9CA3AF), letterSpacing: 1.5),
              contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
              filled: true,
              fillColor: const Color(0xFFF9FBFA),
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide: const BorderSide(color: AppColors.border),
              ),
              focusedBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide: const BorderSide(color: _portalGreen, width: 1.6),
              ),
            ),
          ),
        ),
      );
    });
  }

  Widget _buildError(String message) {
    return Container(
      key: const ValueKey('owner-portal-error'),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: const Color(0xFFFBE4E1),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0xFFF1B8B0)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(Icons.error_outline, color: _portalRed, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              message,
              style: const TextStyle(color: _portalRed, fontSize: 13, height: 1.35),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildResultCard(OwnerPermitStatus status) {
    final chip = ownerStatusColors(status.permitStatus);
    final subtitle = [status.businessType, status.barangay]
        .where((part) => part.isNotEmpty)
        .join(' · ');

    return _card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      status.businessName,
                      style: const TextStyle(
                        fontSize: 17,
                        fontWeight: FontWeight.w800,
                        color: AppColors.ink,
                      ),
                    ),
                    if (subtitle.isNotEmpty) ...[
                      const SizedBox(height: 3),
                      Text(
                        subtitle,
                        style: const TextStyle(fontSize: 12.5, color: AppColors.muted),
                      ),
                    ],
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Container(
                key: const ValueKey('owner-status-chip'),
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: chip.background,
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  status.permitStatusLabel,
                  style: TextStyle(
                    color: chip.foreground,
                    fontSize: 12,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Row(
            children: [
              Expanded(
                child: _tile('Permit no.', status.permitNumber ?? 'No permit number yet'),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: _tile(
                  'Expires',
                  ownerExpiryText(status.permitExpiryDate, status.daysLeft),
                ),
              ),
            ],
          ),
          if (status.renewalNotice != null) ...[
            const SizedBox(height: 12),
            _notice(status.renewalNotice!),
          ],
          for (final notice in [status.expiredNotice, status.suspendedNotice])
            if (notice != null) ...[
              const SizedBox(height: 12),
              _notice(notice, urgent: true),
            ],
          if (status.hasInspectionResult) ...[
            const SizedBox(height: 16),
            _inspectionResultCard(status.inspectionResult),
          ],
          const SizedBox(height: 16),
          const Text(
            'Requirements',
            style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: AppColors.ink),
          ),
          const SizedBox(height: 6),
          for (final (index, item) in status.requirements.indexed) _requirementRow(index, item),
          if (status.requirements.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                '${status.requirements.where((item) => item.submitted == true).length} of '
                '${status.requirements.length} complied',
                key: const ValueKey('owner-requirements-count'),
                style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: AppColors.ink),
              ),
            ),
          if (status.requirementsNote != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                status.requirementsNote!,
                style: const TextStyle(fontSize: 12.5, color: AppColors.muted),
              ),
            ),
        ],
      ),
    );
  }

  Widget _tile(String label, String value) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: _portalCanvas,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
          const SizedBox(height: 4),
          Text(
            value,
            style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w800, color: AppColors.ink),
          ),
        ],
      ),
    );
  }

  /// The server's notice, as sent: yellow with a bell for a coming renewal,
  /// red for an expired or suspended permit.
  Widget _notice(String text, {bool urgent = false}) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: urgent ? const Color(0xFFFBE4E1) : _portalNoticeYellow,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            urgent ? Icons.error_outline : Icons.notifications_active_outlined,
            size: 19,
            color: urgent ? _portalRed : const Color(0xFF8A5A00),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              text,
              style: TextStyle(
                fontSize: 12.5,
                height: 1.35,
                color: urgent ? _portalRed : const Color(0xFF5C3D00),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// The current finalized inspection's result (null: none yet). A tile of its
  /// own, so it cannot be mistaken for the permit chip at the top.
  Widget _inspectionResultCard(OwnerInspectionResult? result) {
    final colors = ownerInspectionResultColors(result?.code);
    final date = ownerDateText(result?.inspectionDate);
    return Container(
      key: const ValueKey('owner-inspection-result'),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: colors.background,
        borderRadius: BorderRadius.circular(12),
        border: Border(left: BorderSide(color: colors.foreground, width: 4)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('Inspection result', style: TextStyle(fontSize: 11.5, color: AppColors.muted)),
          const SizedBox(height: 4),
          Text(
            result?.label ?? 'Not yet inspected',
            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: colors.foreground),
          ),
          if (date != null) ...[
            const SizedBox(height: 2),
            Text(
              'Last inspection: $date',
              style: const TextStyle(fontSize: 12.5, color: AppColors.ink),
            ),
          ],
        ],
      ),
    );
  }

  Widget _requirementRow(int index, OwnerRequirementItem item) {
    final submitted = item.submitted;
    final (label, labelColor, labelWeight) = switch (submitted) {
      true => ('Complied', _portalGreen, FontWeight.w800),
      false => ('Not complied', _portalRed, FontWeight.w800),
      null => ('Not yet inspected', AppColors.muted, FontWeight.w600),
    };
    final boxKey = ValueKey('owner-requirement-box-$index');
    final Widget box = switch (submitted) {
      true => Container(
          key: boxKey,
          width: 20,
          height: 20,
          decoration: BoxDecoration(color: _portalGreen, borderRadius: BorderRadius.circular(4)),
          child: const Icon(Icons.check, size: 16, color: Colors.white),
        ),
      false => Container(
          key: boxKey,
          width: 20,
          height: 20,
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(4),
            border: Border.all(color: _portalRed, width: 2),
          ),
        ),
      null => SizedBox(
          key: boxKey,
          width: 20,
          height: 20,
          child: const CustomPaint(painter: _DashedBoxPainter(Color(0xFF9CA3AF))),
        ),
    };
    // With large text the label moves under the name instead of breaking mid-word.
    final stacked = MediaQuery.textScalerOf(context).scale(1) > 1.3;
    final name = Text(
      item.name,
      style: TextStyle(fontSize: 13.5, color: submitted == null ? AppColors.muted : AppColors.ink),
    );
    final statusText = Text(
      label,
      textAlign: stacked ? TextAlign.left : TextAlign.right,
      style: TextStyle(color: labelColor, fontWeight: labelWeight, fontSize: 12.5),
    );
    final row = Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(padding: const EdgeInsets.only(top: 1), child: box),
              const SizedBox(width: 10),
              Expanded(
                child: stacked
                    ? Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [name, const SizedBox(height: 2), statusText],
                      )
                    : name,
              ),
              if (!stacked) ...[
                const SizedBox(width: 8),
                // Sized to its text, so it never squeezes the name.
                ConstrainedBox(constraints: const BoxConstraints(maxWidth: 112), child: statusText),
              ],
            ],
          );
    // The inspector's note for this requirement, under its row, exact text.
    final note = item.hasNote
        ? Container(
            key: ValueKey('owner-requirement-note-$index'),
            width: double.infinity,
            margin: const EdgeInsets.only(left: 30, top: 6),
            padding: const EdgeInsets.fromLTRB(10, 6, 10, 6),
            decoration: const BoxDecoration(
              color: Color(0xFFF4FBF7),
              border: Border(left: BorderSide(color: _portalGreen, width: 3)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Note',
                    style: TextStyle(fontSize: 11, fontWeight: FontWeight.w800, color: _portalGreen)),
                const SizedBox(height: 2),
                Text(item.note!, style: const TextStyle(fontSize: 12.5, color: AppColors.ink)),
              ],
            ),
          )
        : null;
    return MergeSemantics(
      child: Semantics(
        label: item.hasNote ? '${item.name}: $label. Note: ${item.note}' : '${item.name}: $label',
        excludeSemantics: true,
        child: Container(
          padding: const EdgeInsets.symmetric(vertical: 9),
          decoration: const BoxDecoration(
            border: Border(bottom: BorderSide(color: AppColors.border)),
          ),
          child: note == null
              ? row
              : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [row, note]),
        ),
      ),
    );
  }
}

/// Colours of the inspection result tile by the server's code; anything else
/// (no inspection yet, or a legacy result) is neutral grey.
OwnerStatusColors ownerInspectionResultColors(String? code) {
  switch (code) {
    case 'good_standing':
      return const OwnerStatusColors(_portalGreen, Color(0xFFE3F1E8));
    case 'for_completion':
      return const OwnerStatusColors(Color(0xFF8A5A00), Color(0xFFFFF1CC));
    case 'violation':
      return const OwnerStatusColors(_portalRed, Color(0xFFFBE4E1));
    default:
      return const OwnerStatusColors(Color(0xFF4B5563), Color(0xFFEDEFF2));
  }
}

/// An empty box with a dashed grey outline: not yet inspected.
class _DashedBoxPainter extends CustomPainter {
  const _DashedBoxPainter(this.color);

  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.6;
    final outline = Path()
      ..addRRect(RRect.fromRectAndRadius(
        (Offset.zero & size).deflate(0.8),
        const Radius.circular(4),
      ));
    for (final metric in outline.computeMetrics()) {
      for (var start = 0.0; start < metric.length; start += 6) {
        canvas.drawPath(metric.extractPath(start, start + 3.5), paint);
      }
    }
  }

  @override
  bool shouldRepaint(_DashedBoxPainter oldDelegate) => oldDelegate.color != color;
}
