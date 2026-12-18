import 'dart:ui';

/// Screen-space collision index. Keep the actual strokes, so a long diagonal
/// doesn't reserve the whole rectangle between its endpoints.
class MapLabels {
  MapLabels(this.viewport);
  final Rect viewport;
  final _cells = <(int, int), List<bool Function(Rect)>>{};

  Iterable<(int, int)> _keys(Rect r) sync* {
    for (var x = (r.left / 48).floor(); x <= (r.right / 48).floor(); x++) {
      for (var y = (r.top / 48).floor(); y <= (r.bottom / 48).floor(); y++) {
        yield (x, y);
      }
    }
  }

  void _add(Rect bounds, bool Function(Rect) overlaps) {
    if (!bounds.overlaps(viewport)) return;
    for (final key in _keys(bounds.intersect(viewport))) {
      (_cells[key] ??= []).add(overlaps);
    }
  }

  void reserve(Rect box) => _add(box, box.overlaps);

  void track(Offset a, Offset b, double radius) {
    final bounds = Rect.fromPoints(a, b).inflate(radius);
    final d = b - a;
    _add(bounds, (slot) {
      if (!bounds.overlaps(slot)) return false;
      // Separating axis perpendicular to the track. The box axes were
      // already tested by the bounding rectangle above.
      final p = slot.center - a;
      return (d.dx * p.dy - d.dy * p.dx).abs() <=
          d.dx.abs() * (slot.height / 2 + radius) +
              d.dy.abs() * (slot.width / 2 + radius);
    });
  }

  // Important callouts may move off-axis into small free spaces between lines.
  // Sort once and reuse the same nearest-first search as the camera moves.
  static final _nearby = [
    for (var x = -96.0; x <= 96; x += 4)
      for (var y = -96.0; y <= 96; y += 4)
        if (x * x + y * y <= 96 * 96) Offset(x, y),
  ]..sort((a, b) => a.distanceSquared.compareTo(b.distanceSquared));

  Iterable<Offset> _offsets(Size size, bool important, bool axial) sync* {
    final x = size.width / 2 + 8, y = size.height / 2 + 8;
    yield Offset(x, 0);
    yield Offset(-x, 0);
    yield Offset(0, -y);
    yield Offset(0, y);
    if (!axial) {
      yield Offset(x, -y);
      yield Offset(-x, -y);
      yield Offset(x, y);
      yield Offset(-x, y);
    }
    if (important) {
      for (final o in _nearby) {
        if (o.dx.abs() >= x || o.dy.abs() >= y) yield o;
      }
    }
  }

  Rect? place(
    Offset anchor,
    Size size, {
    bool important = false,
    bool axial = false,
  }) {
    for (final offset in _offsets(size, important, axial)) {
      final slot = Rect.fromCenter(
        center: anchor + offset,
        width: size.width,
        height: size.height,
      );
      if (!viewport.contains(slot.topLeft) ||
          !viewport.contains(slot.bottomRight)) {
        continue;
      }
      if (_keys(slot)
          .any((key) => _cells[key]?.any((hit) => hit(slot)) ?? false)) {
        continue;
      }
      reserve(slot.inflate(3));
      return slot;
    }
    return null;
  }
}
