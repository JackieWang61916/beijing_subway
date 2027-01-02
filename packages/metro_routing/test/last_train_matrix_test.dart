import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

dynamic read(String path) => jsonDecode(File('../../$path').readAsStringSync());

void main() {
  final network = CandidateMetroNetwork.fromJson(
    read('apps/mobile/assets/beijing_route_candidate.json'),
  );
  final planner = NetworkTimetable.fromJson(
    network,
    {
      ...read('apps/mobile/assets/network_timetable.json')
          as Map<String, dynamic>,
      'stationReference':
          read('apps/mobile/assets/line9_weekend_reference.json'),
      'loopReference': read('apps/mobile/assets/line10_loop_reference.json'),
      'departureReference':
          read('apps/mobile/assets/line13_airport_reference.json'),
      'transferReference':
          read('apps/mobile/assets/network_transfer_reference.json'),
      'minuteReference':
          read('apps/mobile/assets/network_minute_reference.json'),
      'platformEvidence': read('apps/mobile/assets/platform_evidence.json')
    },
  );
  final matrix =
      read('contracts/golden_tests/last_train_reachability_matrix.json')
          as Map<String, dynamic>;

  test('four date groups match the checked-in last-train matrix', () {
    expect(matrix['schema'], 'metromind.last_train_matrix.v2');
    expect(matrix['cases'], hasLength(64));
    for (final raw in (matrix['cases'] as List).cast<Map<String, dynamic>>()) {
      final from = network.stationGroups.firstWhere(
        (group) => group.name == raw['from'],
      );
      final to = network.stationGroups.firstWhere(
        (group) => group.name == raw['to'],
      );
      final options = planner.compare(
        from,
        to,
        raw['day'] as int,
        raw['minute'] as int,
      );
      expect(options.isNotEmpty, raw['reachable'],
          reason:
              '${raw['from']} -> ${raw['to']} day ${raw['day']} minute ${raw['minute']}');
      expect(options.length, raw['optionCount']);
      expect(options.isEmpty ? null : options.first.endSeconds,
          raw['firstEndSeconds']);
    }
  });
  test('each independently computed cutoff is reachable until the next minute',
      () {
    final samples = (matrix['cutoffs'] as List).cast<Map<String, dynamic>>();
    expect(samples, hasLength(160));
    for (final r in samples) {
      final from =
          network.stationGroups.singleWhere((g) => g.name == r['from']);
      final to = network.stationGroups.singleWhere((g) => g.name == r['to']);
      final day = r['day'] as int, minute = r['minute'] as int;
      expect(planner.compare(from, to, day, minute), isNotEmpty,
          reason: r.toString());
      expect(planner.compare(from, to, day, minute + 1), isEmpty,
          reason: r.toString());
    }
  });
  test('Hongmiao short services stop at Luyuandong on all four schedules', () {
    CandidateStationGroup group(String name) =>
        network.stationGroups.singleWhere((g) => g.name == name);
    for (final day in [1, 5, 6, 7]) {
      final full = planner.compare(group('红庙'), group('平谷'), day, 1320);
      expect(full.first.steps.single.lineId, 'L22');
      expect(full.first.steps.single.startSeconds, 1320 * 60);
      expect(planner.compare(group('红庙'), group('平谷'), day, 1321), isEmpty);
      expect(planner.compare(group('红庙'), group('潞源东'), day, 1380), isNotEmpty);
      expect(planner.compare(group('红庙'), group('潞源东'), day, 1381), isEmpty);
    }
  });
  test('reviewed cutoffs reflect transfer assumptions and flagged departures',
      () {
    final checks = (matrix['sensitivity'] as List).cast<Map<String, dynamic>>();
    expect(checks, hasLength(6 * 160));
    final changed = checks.where((r) => r['minute'] != r['baselineMinute']);
    expect(changed.any((r) => r['buffer'] == 120), isTrue);
    expect(changed.any((r) => r['unknown'] == 900), isTrue);
    expect(
        changed
            .where((r) => r['avoidDisputed'] == true && r['from'] == '苏庄')
            .map((r) => r['day']),
        unorderedEquals([6, 7]));
    for (final r in changed) {
      final from =
          network.stationGroups.singleWhere((g) => g.name == r['from']);
      final to = network.stationGroups.singleWhere((g) => g.name == r['to']);
      final minute = r['minute'] as int;
      List<TimetableOption> plan(int m) =>
          planner.compare(from, to, r['day'] as int, m,
              bufferSeconds: r['buffer'] as int,
              unknownWalkSeconds: r['unknown'] as int,
              avoidDisputedBoardings: r['avoidDisputed'] as bool);
      final last = plan(minute);
      expect(last, isNotEmpty, reason: r.toString());
      if (r['avoidDisputed'] as bool)
        expect(last.first.boardingWarnings, isEmpty);
      expect(plan(minute + 1), isEmpty, reason: r.toString());
    }
  });
}
