part of '../main.dart';

/// A household on a map: a small house (roof and body, white outline, small white door, soft
/// shadow) in the household's status colour. The same drawing as the web map's marker
/// (frontend/src/sanitation/utils/houseMarker.js). The bottom edge of the widget is the ground
/// point, so a marker aligned `Alignment.topCenter` stands exactly on its location. [selected]
/// is larger and has a dark ring.
class HouseMarker extends StatelessWidget {
  const HouseMarker({super.key, required this.color, this.selected = false, this.width});

  final Color color;
  final bool selected;

  /// Overrides the default size (34 wide, 44 when selected), e.g. in a legend.
  final double? width;

  /// Room a map marker gives it: a comfortable tap target around the house.
  static const markerBox = 48.0;

  static const _viewWidth = 40.0, _viewHeight = 33.0;

  @override
  Widget build(BuildContext context) {
    final drawnWidth = width ?? (selected ? 44.0 : 34.0);
    return SizedBox(
      width: drawnWidth,
      height: drawnWidth * _viewHeight / _viewWidth,
      child: CustomPaint(painter: _HousePainter(color, selected)),
    );
  }
}

class _HousePainter extends CustomPainter {
  _HousePainter(this.color, this.selected);

  final Color color;
  final bool selected;

  @override
  void paint(Canvas canvas, Size size) {
    // The web's drawing space: a 40 x 33 box whose origin is (-4, -4).
    canvas.scale(size.width / HouseMarker._viewWidth);
    canvas.translate(4, 4);
    final house = Path()
      ..moveTo(16, 2)
      ..lineTo(30, 15)
      ..lineTo(26, 15)
      ..lineTo(26, 28)
      ..lineTo(6, 28)
      ..lineTo(6, 15)
      ..lineTo(2, 15)
      ..close();
    canvas.drawPath(
      house.shift(const Offset(0, 3)),
      Paint()
        ..color = const Color(0x66000000)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 3),
    );
    Paint stroke(Color strokeColor, double width) => Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = width
      ..strokeJoin = StrokeJoin.round
      ..color = strokeColor;
    if (selected) canvas.drawPath(house, stroke(const Color(0xFF0F172A), 6));
    canvas.drawPath(house, Paint()..color = color);
    canvas.drawPath(house, stroke(Colors.white, 2.5));
    canvas.drawRRect(
      RRect.fromRectAndRadius(const Rect.fromLTWH(13, 19, 6, 9), const Radius.circular(1)),
      Paint()..color = const Color(0xF2FFFFFF),
    );
  }

  @override
  bool shouldRepaint(_HousePainter old) => old.color != color || old.selected != selected;
}
