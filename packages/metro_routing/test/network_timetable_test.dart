import 'dart:convert';
import 'dart:io';
import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

dynamic read(String path) => jsonDecode(File('../../$path').readAsStringSync());
void main() {
  final network = CandidateMetroNetwork.fromJson(
      read('apps/mobile/assets/beijing_route_candidate.json'));
  final planner = NetworkTimetable.fromJson(
      network, read('apps/mobile/assets/network_timetable.json'));
  CandidateStationGroup group(String name) =>
      network.stationGroups.firstWhere((g) => g.name == name);
  for (final c
      in read('contracts/golden_tests/network_timetable.json') as List) {
    test('${c["from"]} -> ${c["to"]}', () {
      final origin = group(c['from']), destination = group(c['to']);
      final options = planner.compare(origin, destination, 1, 465);
      final first = options.first;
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
