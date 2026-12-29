import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

/// Four lines of travel between a common origin and a common merge station.
/// The downstream train can be caught even via a later, shorter walk.
NetworkTimetable fixture(
    {List<int> effort = const [210, 100, 50, 10], int departure = 118}) {
  final n = effort.length;
  final ids = <String, String>{
    'a': 'A',
    'z': 'Z',
    'd': 'D',
    for (var i = 0; i < n; i++) 'a$i': 'X$i',
    for (var i = 0; i < n; i++) 'b$i': 'X$i'
  };
  final transfers = [
    for (var i = 0; i < n; i++)
      {
        'from': 'a$i',
        'to': 'b$i',
        'kind': 'transfer',
        'availableForTopologyQuery': true,
        'transferType': 'in_station'
      }
  ];
  final network = CandidateMetroNetwork.fromJson({
    'schema': 'metromind.beijing_route_candidate.v1',
    'lines': [
      for (final x in ['a', 'b']) {'id': x, 'name': x}
    ],
    'nodes': [
      for (final e in ids.entries)
        {
          'id': e.key,
          'name': e.value,
          'lineId': e.key.startsWith('a') ? 'a' : 'b',
          'canBoardInCandidate': true
        }
    ],
    'transferEdges': transfers,
    'rideEdges': [
      for (var i = 0; i < n; i++) ...[
        {'from': 'a', 'to': 'a$i', 'kind': 'ride'},
        {'from': 'b$i', 'to': 'z', 'kind': 'ride'},
      ],
      {'from': 'z', 'to': 'd', 'kind': 'ride'},
    ],
  });
  Map<String, dynamic> route(
          int eid, String line, String from, String to, int start, int end) =>
      {
        'lineId': line,
        'direction': '正向',
        'dateGroup': '工作日',
        'weekdays': [1],
        'boardLimit': 2,
        'nodes': [from, to],
        'routeNames': ['样例'],
        'passing': <int>[],
        'runs': [
          [eid, 0, start, end]
        ]
      };
  return NetworkTimetable.fromJson(network, {
    'schema': 'metromind.network_timetable.v11',
    'routingEligible': false,
    'productionPromotionAllowed': false,
    'physicalTripIdentity': 'not_proven',
    'timeBasis': 'station_departure_minutes',
    'asOf': '2026-12-29',
    'walks': [
      for (var i = 0; i < n; i++)
        {
          'fromNode': 'a$i',
          'toNode': 'b$i',
          'kind': 'in_station',
          'basis': 'dev_sample',
          'seconds': effort[i]
        }
    ],
    'patterns': [
      for (var i = 0; i < n; i++) ...[
        route(2 * i + 1, 'a', 'a', 'a$i', 100, 103),
        route(2 * i + 2, 'b', 'b$i', 'z', 108, 112 + i),
      ],
      route(99, 'b', 'z', 'd', departure, 125),
    ]
  });
}

CandidateStationGroup stop(NetworkTimetable t, String name) =>
    t.network.stationGroups.singleWhere((g) => g.name == name);

void main() {
  test('a later label with shorter walking catches the same downstream service',
      () {
    final t = fixture();
    for (final cap in [1, 2, 3, 5]) {
      final options = t.compare(stop(t, 'A'), stop(t, 'D'), 1, 100,
          maxRoutes: cap, paretoOnly: true);
      expect(options, hasLength(1));
      expect(options.single.walkSeconds, 10);
      expect(options.single.endSeconds, 125 * 60);
      expect(options.single.transfers, 2);
      expect(options.single.via, 'X3 · Z');
    }
  });
  test('cut limits are applied after the non-dominated frontier is formed', () {
    final t = fixture();
    final all = t.compare(stop(t, 'A'), stop(t, 'Z'), 1, 100,
        maxRoutes: 8, paretoOnly: true);
    expect(all.map((r) => r.walkSeconds), [210, 100, 50, 10]);
    expect(all.map((r) => r.endSeconds ~/ 60), [112, 113, 114, 115]);
  });
  test('an arrival at the transfer minute is too late to reboard on that line',
      () {
    final t = fixture(departure: 115);
    final least =
        t.compare(stop(t, 'A'), stop(t, 'D'), 1, 100, maxRoutes: 1).single;
    expect(least.walkSeconds, 50);
    expect(least.via, 'X2 · Z');
    expect(least.steps.last.waitSeconds, 60);
    expect(least.steps.last.reboard, isTrue);
    expect(
        least.steps.fold(
            0,
            (total, s) =>
                total + s.waitSeconds + s.bufferSeconds + s.durationSeconds),
        least.elapsedSeconds);
  });
  test(
      'a second deviation bans both earlier transfer choices, not just the last',
      () {
    final t = fixture(effort: [40, 40, 40, 40]);
    final options = t.compare(stop(t, 'A'), stop(t, 'Z'), 1, 100, maxRoutes: 4);
    expect(options.map((o) => o.via), ['X0', 'X1', 'X2', 'X3']);
    expect(options.map((o) => o.elapsedSeconds ~/ 60), [12, 13, 14, 15]);
    final best =
        t.compare(stop(t, 'A'), stop(t, 'Z'), 1, 100, paretoOnly: true);
    expect(best.map((o) => o.via), ['X0']);
  });
}
