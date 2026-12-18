import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

void main() {
  final fixture =
      File('../../apps/mobile/assets/corridor_v10.json').readAsStringSync();
  final planner = CorridorPreview.fromJson(jsonDecode(fixture));
  final cases = jsonDecode(
      File('../../contracts/golden_tests/corridor_v10.json')
          .readAsStringSync()) as List;
  for (final c in cases) {
    test('preview ${c['day']} ${c['minute']} +${c['buffer']}', () {
      final options =
          planner.compare(c['day'], c['minute'], bufferSeconds: c['buffer']);
      expect(options.map((o) => o.steps.first.to), c['via']);
      expect(options.map((o) => o.endMinute), c['end']);
      for (final option in options) {
        expect(
            option.steps.fold<int>(
                0,
                (s, x) =>
                    s +
                    x.waitSeconds +
                    x.walkSeconds +
                    x.bufferSeconds +
                    (x.endMinute - x.startMinute) * 60),
            option.elapsedMinutes * 60);
      }
    });
  }
  test('keeps evidence, never rounds a transfer down', () {
    final steps = planner.compare('工作日', 465).first.steps;
    expect(steps.first.chain, 'v9-candidate-8803');
    expect(steps.first.waitSeconds, 120);
    expect(steps[1].walkSeconds, 150);
    expect(steps[1].waitSeconds, 30);
    expect(steps[1].startMinute, 505);
    expect(steps[1].sourceRowId, 212);
  });
  test('full service-day margin sensitivity matches backward timetable scan',
      () {
    // Reference counts computed independently by propagating feasible
    // destination clocks backwards over all runs of each fixed path.
    for (final day in CorridorPreview.days) {
      var flips = 0;
      for (var minute = 0; minute < 1440; minute++) {
        final original = planner.compare(day, minute);
        final buffered = planner.compare(day, minute, bufferSeconds: 60);
        if (buffered.isEmpty) continue;
        expect(buffered.first.endMinute,
            greaterThanOrEqualTo(original.first.endMinute));
        if (original.length == 2 &&
            buffered.length == 2 &&
            original.first.endMinute != original.last.endMinute &&
            buffered.first.endMinute != buffered.last.endMinute &&
            original.first.via != buffered.first.via) flips++;
      }
      expect(flips, day == '工作日' ? 460 : 551);
    }
  });
  test('invalid day, time or negative margins cannot produce a plan', () {
    expect(() => planner.compare('节假日', 465), throwsArgumentError);
    expect(() => planner.compare('工作日', -1), throwsArgumentError);
    expect(() => planner.compare('工作日', 465, bufferSeconds: -1),
        throwsArgumentError);
  });
  test('rejects promotion, missing walk or wrong transfer direction', () {
    for (final corrupt in <void Function(dynamic)>[
      (m) => m['routingEligible'] = true,
      (m) => m['paths'][0]['transfers'][0]['seconds'] = 0,
      (m) => m['paths'][0]['transfers'][0]['toNode'] = 'bad',
    ]) {
      final m = jsonDecode(fixture);
      corrupt(m);
      expect(() => CorridorPreview.fromJson(m), throwsFormatException);
    }
  });
}
