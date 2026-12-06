part of '../main.dart';

/// The shapes of a map marker: a household (house), an establishment (building) and a community
/// report (megaphone). One drawing language: the same footprint, a white outline, a soft shadow and,
/// when selected, a larger marker with a dark ring. The same drawings as the web map
/// (frontend/src/sanitation/utils/markerShapes.js).
enum MapMarkerShape { house, building, megaphone }

/// A marker in a status colour. The bottom edge of the widget is the ground point, so a map marker
/// aligned `Alignment.topCenter` stands exactly on its location. [selected] is larger and ringed.
class MapMarker extends StatelessWidget {
  const MapMarker({super.key, required this.shape, required this.color, this.selected = false, this.width});

  /// The marker of [shape], as its own widget type.
  static MapMarker of(MapMarkerShape shape, Color color, {Key? key, bool selected = false, double? width}) =>
      switch (shape) {
        MapMarkerShape.house => HouseMarker(key: key, color: color, selected: selected, width: width),
        MapMarkerShape.building => BuildingMarker(key: key, color: color, selected: selected, width: width),
        MapMarkerShape.megaphone => MegaphoneMarker(key: key, color: color, selected: selected, width: width),
      };

  final MapMarkerShape shape;
  final Color color;
  final bool selected;

  /// Overrides the default size (34 wide, 44 when selected), e.g. in a legend.
  final double? width;

  /// Room a map marker gives it: a comfortable tap target around the marker.
  static const markerBox = 48.0;

  static const _viewWidth = 40.0, _viewHeight = 33.0;

  @override
  Widget build(BuildContext context) {
    final drawnWidth = width ?? (selected ? 44.0 : 34.0);
    return SizedBox(
      width: drawnWidth,
      height: drawnWidth * _viewHeight / _viewWidth,
      child: CustomPaint(painter: _MarkerPainter(shape, color, selected)),
    );
  }
}

/// A household on a map: a small house (roof and body, white outline, small white door, soft shadow).
class HouseMarker extends MapMarker {
  const HouseMarker({super.key, required super.color, super.selected, super.width})
      : super(shape: MapMarkerShape.house);

  static const markerBox = MapMarker.markerBox;
}

/// An establishment on a map: a small building (a block with windows and a door).
class BuildingMarker extends MapMarker {
  const BuildingMarker({super.key, required super.color, super.selected, super.width})
      : super(shape: MapMarkerShape.building);
}

/// A community report on a map: a small megaphone.
class MegaphoneMarker extends MapMarker {
  const MegaphoneMarker({super.key, required super.color, super.selected, super.width})
      : super(shape: MapMarkerShape.megaphone);
}

class _MarkerPainter extends CustomPainter {
  _MarkerPainter(this.shape, this.color, this.selected);

  final MapMarkerShape shape;
  final Color color;
  final bool selected;

  static const _detail = Color(0xF2FFFFFF);

  @override
  void paint(Canvas canvas, Size size) {
    // The web's drawing space: a 40 x 33 box whose origin is (-4, -4).
    canvas.scale(size.width / MapMarker._viewWidth);
    canvas.translate(4, 4);
    final outline = switch (shape) {
      MapMarkerShape.house => Path()
        ..moveTo(16, 2)
        ..lineTo(30, 15)
        ..lineTo(26, 15)
        ..lineTo(26, 28)
        ..lineTo(6, 28)
        ..lineTo(6, 15)
        ..lineTo(2, 15)
        ..close(),
      MapMarkerShape.building => Path()
        ..moveTo(6.5, 3)
        ..lineTo(25.5, 3)
        ..quadraticBezierTo(27, 3, 27, 4.5)
        ..lineTo(27, 28)
        ..lineTo(5, 28)
        ..lineTo(5, 4.5)
        ..quadraticBezierTo(5, 3, 6.5, 3)
        ..close(),
      MapMarkerShape.megaphone => Path()
        ..moveTo(5, 11)
        ..lineTo(11, 11)
        ..lineTo(27, 3)
        ..lineTo(27, 25)
        ..lineTo(11, 17)
        ..lineTo(12.5, 28)
        ..lineTo(8.5, 28)
        ..lineTo(7.5, 17)
        ..lineTo(5, 17)
        ..close(),
    };
    canvas.drawPath(
      outline.shift(const Offset(0, 3)),
      Paint()
        ..color = const Color(0x66000000)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 3),
    );
    Paint stroke(Color strokeColor, double width) => Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = width
      ..strokeJoin = StrokeJoin.round
      ..color = strokeColor;
    if (selected) canvas.drawPath(outline, stroke(const Color(0xFF0F172A), 6));
    canvas.drawPath(outline, Paint()..color = color);
    canvas.drawPath(outline, stroke(Colors.white, 2.5));
    final white = Paint()..color = _detail;
    void block(double x, double y, double width, double height, double radius) => canvas.drawRRect(
        RRect.fromRectAndRadius(Rect.fromLTWH(x, y, width, height), Radius.circular(radius)), white);
    switch (shape) {
      case MapMarkerShape.house:
        block(13, 19, 6, 9, 1);
      case MapMarkerShape.building:
        for (final (x, y) in const [(8.5, 7.0), (18.5, 7.0), (8.5, 14.0), (18.5, 14.0)]) {
          block(x, y, 5, 4, 0.8);
        }
        block(13, 21, 6, 7, 1);
      case MapMarkerShape.megaphone:
        canvas.drawLine(
          const Offset(23.5, 7.5),
          const Offset(23.5, 20.5),
          Paint()
            ..color = _detail
            ..style = PaintingStyle.stroke
            ..strokeWidth = 2
            ..strokeCap = StrokeCap.round,
        );
    }
  }

  @override
  bool shouldRepaint(_MarkerPainter old) =>
      old.shape != shape || old.color != color || old.selected != selected;
}
