import 'dart:convert';
import 'dart:io';
import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

dynamic read(String path) => jsonDecode(File('../../$path').readAsStringSync());
void main() {
  final network = CandidateMetroNetwork.fromJson(
      read('apps/mobile/assets/beijing_route_candidate.json'));
  final baseline =
      read('apps/mobile/assets/network_timetable.json') as Map<String, dynamic>;
  final planner = NetworkTimetable.fromJson(network, {
    ...baseline,
    'stationReference': read('apps/mobile/assets/line9_weekend_reference.json'),
    'loopReference': read('apps/mobile/assets/line10_loop_reference.json'),
    'departureReference':
        read('apps/mobile/assets/line13_airport_reference.json'),
    'transferReference':
        read('apps/mobile/assets/network_transfer_reference.json'),
  });
  CandidateStationGroup group(String name) =>
      network.stationGroups.firstWhere((g) => g.name == name);
  test('reviewed Line 10 cases retain the right service and short terminal',
      () {
    for (final expected
        in read('contracts/golden_tests/line10_loop.json') as List) {
      final options = planner.compare(group(expected['from']),
          group(expected['to']), expected['day'], expected['query'],
          avoidDisputedBoardings: expected['strict'] == true);
      if (expected['reachable'] == false) {
        expect(options, isEmpty);
        continue;
      }
      final ride = options.first.steps.single;
      expect(ride.direction, expected['direction']);
      expect(ride.firstEventId, expected['id']);
      expect(ride.loopContinuationId, expected['join']);
      expect(ride.limitedTo, expected['limitedTo']);
      expect(ride.startSeconds, expected['board'] * 60);
      expect(ride.endSeconds, expected['end'] * 60);
      expect(options.first.boardingWarnings.isNotEmpty,
          expected['warning'] == true);
    }
  });
  test('new walk estimates are optional, with source and direction scope', () {
    expect(planner.hasTransferReference, isTrue);
    for (final day in [1, 5]) {
      final peak = planner
          .compare(group('天安门西'), group('阜成门'), day, 465,
              useTransferEstimates: true)
          .first;
      final offPeak = planner
          .compare(group('天安门西'), group('阜成门'), day, 700,
              useTransferEstimates: true)
          .first;
      final control =
          planner.compare(group('天安门西'), group('阜成门'), day, 700).first;
      expect(peak.walkSeconds, 210);
      expect(offPeak.walkSeconds, 60);
      expect(offPeak.usesTransferEstimate, isTrue);
      expect(control.walkSeconds, 210);
      expect(control.via, '复兴门');
      expect(offPeak.via, '复兴门');
      expect(control.endSeconds, greaterThan(offPeak.endSeconds));
      expect(control.usesTransferEstimate, isFalse);
      final otherWay = planner
          .compare(group('阜成门'), group('天安门西'), day, 700,
              useTransferEstimates: true)
          .first;
      expect(otherWay.usesTransferEstimate, isFalse);
    }
    for (final day in [6, 7]) {
      final weekend = planner
          .compare(group('天安门西'), group('阜成门'), day, 465,
              useTransferEstimates: true)
          .first;
      expect(weekend.walkSeconds, 60);
    }
    final profile = read('apps/mobile/assets/network_transfer_reference.json');
    profile['entries'][0]['seconds'] = 1;
    expect(
        () => NetworkTimetable.fromJson(
            network, {...baseline, 'transferReference': profile}),
        throwsFormatException);
  });
  test('include the later, zero-transfer Fangshan through service', () {
    final results =
        planner.compare(group('阎村东'), group('国家图书馆'), 1, 465, paretoOnly: true);
    expect(results.first.endSeconds, 537 * 60);
    final direct = results.singleWhere((r) => r.transfers == 0);
    expect(direct.endSeconds, 540 * 60);
    expect(direct.steps.last.through, isTrue);
    expect(direct.walkSeconds, 0);
    expect(
        planner
            .compare(group('阎村东'), group('国家图书馆'), 1, 465)
            .any((r) => r.transfers == 0),
        isTrue);
  });
  test('a faster access route must not hide a better airport connection', () {
    final fastest = planner
        .compare(group('大兴机场'), group('3号航站楼'), 1, 947, maxRoutes: 1)
        .first;
    expect(fastest.endSeconds, 1039 * 60);
    expect(fastest.transfers, lessThanOrEqualTo(3));
    if (fastest.transfers == 3)
      expect(fastest.walkSeconds, lessThanOrEqualTo(390));
  });
  test('Line 10 shift, station warnings and links respect service days', () {
    expect(planner.hasLoopReference, true);
    for (final day in [6, 7]) {
      final trip = planner
          .compare(group('十里河'), group('分钟寺'), day, 370,
              avoidDisputedBoardings: true)
          .first;
      expect(trip.steps.single.startSeconds, 371 * 60);
      expect(trip.steps.single.firstEventId, 102445);
      expect(trip.endSeconds, 373 * 60);
      expect(trip.steps.single.posterSource, 'images/2060.jpg');
      expect(trip.boardingWarnings, isEmpty);
      expect(
          planner
              .compare(group('十里河'), group('分钟寺'), day, 372)
              .first
              .steps
              .first
              .startSeconds,
          377 * 60);
    }
    for (final day in [1, 5]) {
      for (final (a, b, m, id) in [
        ('长春桥', '宋家庄', 1135, 106283),
        ('三元桥', '巴沟', 1394, 106359),
        ('三元桥', '成寿寺', 1187, 65769)
      ]) {
        final trip = planner.compare(group(a), group(b), day, m).first;
        expect(trip.steps.first.firstEventId, id);
        expect(trip.boardingWarnings.single, contains(b));
        expect(trip.steps.first.limitedTo, b);
        final safe = planner.compare(group(a), group(b), day, m,
            avoidDisputedBoardings: true);
        expect(
            safe.every((o) =>
                o.boardingWarnings.isEmpty && o.steps.first.firstEventId != id),
            isTrue);
      }
    }
    for (final day in [1, 5, 6, 7]) {
      final last = day <= 5 ? 1425 : 1424;
      final trip = planner.compare(group('首经贸'), group('丰台站'), day, last).first;
      expect(trip.usesInferredLoop, true);
      expect(trip.steps.single.direction, '内环');
      expect(trip.steps.single.startSeconds, last * 60);
      expect(
          planner.compare(group('首经贸'), group('丰台站'), day, last + 1), isEmpty);
    }
  });
  test('changed Line 10 evidence and mismatched base fail closed', () {
    final ref = read('apps/mobile/assets/line10_loop_reference.json');
    expect(
        () => NetworkTimetable.fromJson(
            network, {...baseline, 'loopReference': ref, 'asOf': '2026-12-28'}),
        throwsFormatException);
    ref['change']['newMinute'] = 372;
    expect(
        () => NetworkTimetable.fromJson(
            network, {...baseline, 'loopReference': ref}),
        throwsFormatException);
  });
  test('Guogongzhuang marked trains continue without waiting or transferring',
      () {
    for (final (a, b, start, end, first, next) in [
      ('阎村东', '国家图书馆', 439, 507, 28882, 372485),
      ('国家图书馆', '阎村东', 1021, 1090, 369906, 27301),
      ('大葆台', '丰台科技园', 471, 477, 28882, 372485),
    ]) {
      for (final day in [1, 5]) {
        final trip = planner
            .compare(group(a), group(b), day, start, bufferSeconds: 600)
            .first;
        expect(trip.transfers, 0);
        expect(trip.walkSeconds, 0);
        expect(trip.steps.map((s) => s.firstEventId), [first, next]);
        expect(trip.steps.last.waitSeconds + trip.steps.last.bufferSeconds, 0);
        expect(trip.steps.first.endSeconds, trip.steps.last.startSeconds);
        expect(trip.endSeconds, end * 60);
      }
      for (final day in [6, 7]) {
        expect(planner.compare(group(a), group(b), day, start).first.transfers,
            greaterThan(0));
      }
    }
  });
  test(
      'unmatched through trains stay separate and do not block a later verified connection',
      () {
    final data = read('apps/mobile/assets/network_timetable.json')
        as Map<String, dynamic>;
    final held = (data['withheldThroughServices'] as List).cast<Map>();
    expect(held.map((r) => r['firstEventId']),
        unorderedEquals([369912, 369918, 369922]));
    final next = planner
        .compare(group('国家图书馆'), group('阎村东'), 1, 1044, bufferSeconds: 1800)
        .first;
    expect(next.transfers, 0);
    expect(next.steps.first.firstEventId, 369915);
    final links = data['throughServices'] as List;
    links.first['nextEventId'] = 372488;
    expect(
        () => NetworkTimetable.fromJson(network, data), throwsFormatException);
  });
  for (final c
      in read('contracts/golden_tests/network_timetable.json') as List) {
    test('${c["from"]} -> ${c["to"]}', () {
      final origin = group(c['from']), destination = group(c['to']);
      final options = planner.compare(
          origin, destination, c['day'] ?? 1, c['minute'] ?? 465);
      final first = options.first;
      if (c['throughEvents'] != null) {
        expect(first.transfers, c['transfers']);
        expect(first.steps.map((s) => s.firstEventId), c['throughEvents']);
      }
      expect(first.steps.first.from, origin.name);
      expect(first.steps.last.to, destination.name);
      expect(
          first.elapsedSeconds,
          first.steps.fold<int>(
              0,
              (sum, s) =>
                  sum + s.waitSeconds + s.bufferSeconds + s.durationSeconds));
      if (c['line'] != null) {
        expect(first.steps.single.lineId, c['line']);
        expect(first.steps.single.nodeIds.length - 1, c['stops']);
      }
      if (c['assumed'] == true) expect(first.hasAssumption, true);
      if (c['byMinute'] != null)
        expect(first.endSeconds, lessThanOrEqualTo(c['byMinute'] * 60));
      for (final option in options) {
        expect(option.endSeconds, greaterThanOrEqualTo(first.endSeconds));
        for (final step in option.steps) {
          expect(step.durationSeconds, greaterThan(0));
          expect(step.waitSeconds, greaterThanOrEqualTo(0));
        }
      }
    });
  }
  test(
      'does not turn a station into two successive transfers to bypass a blocked link',
      () {
    for (final o in planner.compare(group('大兴机场'), group('北新桥'), 1, 465)) {
      for (var i = 1; i < o.steps.length; i++) {
        expect(o.steps[i - 1].isWalk && o.steps[i].isWalk, false);
      }
    }
  });
  test('station details use only boardable departures with a next stop', () {
    final rows = planner.stationServices('CP:code:9433', 1);
    final trip = planner.compare(group('沙河'), group('九龙山'), 1, 465).first;
    expect(trip.rideStops, 27);
    expect(trip.walkSeconds, 300);
    final inbound = rows.singleWhere((s) => s.direction == '进城');
    expect(inbound.nextStop, '巩华城');
    expect(inbound.firstMinute, 321);
    expect(inbound.lastMinute, 1437);
    expect(planner.stationServices('L1-BT:code:105', 1), isEmpty);
    expect(
        planner
            .stationServices('CAE:code:9827', 5)
            .map((e) => e.nextStop)
            .toSet(),
        {'2号航站楼'});
    expect(
        () => planner.stationServices('CP:code:9433', 8), throwsArgumentError);
  });
  test('every selectable group can reach every other at 07:45', () {
    for (final day in [1, 5, 6, 7]) {
      for (final station in network.stationGroups) {
        final reached = planner.reachable(station, day, 465);
        expect(reached, hasLength(network.stationGroups.length - 1),
            reason: 'day $day from ${station.name}');
      }
    }
  }, timeout: const Timeout(Duration(minutes: 3)));
  test('weekend last-train warning is attached only at the disputed boarding',
      () {
    for (final day in [1, 5, 6, 7]) {
      final routes = planner.compare(group('阎村东'), group('紫草坞'), day, 1350);
      expect(routes.first.boardingWarnings.isNotEmpty, day >= 6);
      final strict = planner.compare(group('阎村东'), group('紫草坞'), day, 1350,
          avoidDisputedBoardings: true);
      expect(strict.isEmpty, day >= 6);
      expect(
          planner.compare(group('紫草坞'), group('阎村'), day, 1352,
              avoidDisputedBoardings: true),
          isNotEmpty);
    }
    expect(
        planner
            .compare(group('阎村东'), group('紫草坞'), 6, 1339,
                avoidDisputedBoardings: true)
            .first
            .boardingWarnings,
        isEmpty);
  });
  test(
      'the frozen profile still has its original warning if the weekend file is missing',
      () {
    final planner = NetworkTimetable.fromJson(network, baseline);
    final a = group('郭公庄'), b = group('丰台科技园');
    final flagged = planner.compare(a, b, 6, 356).first;
    expect(flagged.steps.first.firstEventId, 372296);
    expect(flagged.boardingWarnings.single, contains('郭公庄'));
    expect(planner.compare(a, b, 6, 348).first.boardingWarnings, isEmpty);
    expect(planner.compare(a, b, 5, 356).first.boardingWarnings, isEmpty);
    final conservative =
        planner.compare(a, b, 6, 356, avoidDisputedBoardings: true).first;
    expect(conservative.boardingWarnings, isEmpty);
    expect(conservative.steps.first.startSeconds, greaterThan(356 * 60));
  });
  test('day groups, margins, missed last train and invalid queries', () {
    final a = group('沙河'), b = group('九龙山');
    expect(planner.compare(a, b, 1, 1437), isEmpty);
    expect(planner.compare(a, a, 1, 465), isEmpty);
    expect(() => planner.compare(a, b, 0, 465), throwsArgumentError);
    expect(() => planner.compare(a, b, 1, -1), throwsArgumentError);
    expect(() => planner.compare(a, b, 1, 465, bufferSeconds: -1),
        throwsArgumentError);
    expect(planner.compare(a, b, 6, 465, bufferSeconds: 60).first.endSeconds,
        greaterThanOrEqualTo(planner.compare(a, b, 6, 465).first.endSeconds));
    expect(planner.compare(a, b, 6, 465).length, greaterThan(1));
  });
  test('late-night queries are unavailable in all four supported day groups',
      () {
    for (final day in [1, 5, 6, 7]) {
      expect(planner.compare(group('沙河'), group('九龙山'), day, 1380), isEmpty,
          reason: 'day $day should not invent a late-night connection');
      expect(planner.compare(group('北京南站'), group('国贸'), day, 1420), isEmpty,
          reason: 'day $day should respect last-train cutoff');
    }
  });

  test('after service a virtual interchange alone cannot count as a train', () {
    for (final day in [1, 5, 6, 7]) {
      for (final (from, to) in [('复兴门', '太平桥'), ('广安门内', '牛街')]) {
        expect(planner.compare(group(from), group(to), day, 1560), isEmpty,
            reason: '$day $from');
        expect(planner.reachable(group(from), day, 1560), isEmpty);
      }
    }
  });

  test('the next-day 00:06 departure is still on the previous L1 schedule', () {
    for (final day in [1, 5, 6, 7]) {
      final trip = planner.compare(group('梨园'), group('临河里'), day, 1446);
      expect(trip.first.steps.first.startSeconds, 1446 * 60);
      expect(planner.compare(group('梨园'), group('临河里'), day, 1447), isEmpty);
    }
  });
  test('K-shortest comparison can return more than the default UI slice', () {
    final options = planner.compare(
      group('沙河'),
      group('九龙山'),
      1,
      465,
      maxRoutes: 5,
      paretoOnly: true,
    );
    expect(options.length, greaterThanOrEqualTo(2));
    expect(
        options.map((option) => option.via).toSet(), hasLength(options.length));
    for (var i = 0; i < options.length; i++) {
      for (var j = 0; j < options.length; j++) {
        if (i == j) continue;
        final a = options[i], b = options[j];
        final aDominates = a.elapsedSeconds <= b.elapsedSeconds &&
            a.transfers <= b.transfers &&
            a.walkSeconds <= b.walkSeconds &&
            (a.elapsedSeconds < b.elapsedSeconds ||
                a.transfers < b.transfers ||
                a.walkSeconds < b.walkSeconds);
        expect(aDominates, isFalse,
            reason: 'dominated option ${a.via} remained beside ${b.via}');
      }
    }
  });
}
