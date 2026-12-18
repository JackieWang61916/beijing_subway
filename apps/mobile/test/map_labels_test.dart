import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:metromind_mobile/map_labels.dart';

void main() {
  test('terminal uses a nearby free slot off the eight default axes', () {
    final layout = MapLabels(const Rect.fromLTWH(0, 0, 160, 160));
    for (final r in const [
      Rect.fromLTRB(0, 0, 160, 100),
      Rect.fromLTRB(0, 100, 90, 160),
      Rect.fromLTRB(140, 100, 160, 160),
      Rect.fromLTRB(0, 124, 160, 160),
    ]) {
      layout.reserve(r);
    }
    const anchor = Offset(125, 80);
    const size = Size(42, 18);
    expect(layout.place(anchor, size), isNull);
    expect(layout.place(anchor, size, important: true), isNotNull);
  });
  test('labels avoid rails, stations, controls and earlier labels', () {
    final layout = MapLabels(const Rect.fromLTWH(0, 0, 240, 240));
    layout.track(const Offset(0, 120), const Offset(240, 120), 4);
    layout.track(const Offset(120, 0), const Offset(120, 240), 4);
    layout.reserve(const Rect.fromLTWH(130, 60, 90, 55));
    layout.reserve(const Rect.fromLTWH(50, 130, 70, 50));
    const center = Offset(120, 120);
    final a = layout.place(center, const Size(50, 18))!;
    final b = layout.place(center, const Size(50, 18))!;
    expect(a.overlaps(b), false);
    for (final r in [a, b]) {
      expect(r.bottom <= 116 || r.top >= 124, true);
      expect(r.right <= 116 || r.left >= 124, true);
      expect(r.overlaps(const Rect.fromLTWH(130, 60, 90, 55)), false);
      expect(r.overlaps(const Rect.fromLTWH(50, 130, 70, 50)), false);
    }
  });
  test('diagonal track blocks only its stroke, dense map drops labels', () {
    final layout = MapLabels(const Rect.fromLTWH(0, 0, 100, 100));
    layout.track(Offset.zero, const Offset(100, 100), 3);
    final slot = layout.place(const Offset(50, 50), const Size(24, 14))!;
    expect(slot.right < slot.top || slot.bottom < slot.left, true);
    expect(layout.place(const Offset(50, 50), const Size(150, 20)), isNull);
  });
}
