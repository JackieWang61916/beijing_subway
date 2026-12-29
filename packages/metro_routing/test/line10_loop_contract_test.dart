import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

void main() {
  const f = 'L10:f', b = 'L10:b', x = 'L10:x', s = 'L10:s';
  const ids = [f, b, x, s];
  final network = CandidateMetroNetwork.fromJson({
    'schema': 'metromind.beijing_route_candidate.v1',
    'lines': [
      {'id': 'L10', 'name': '10号线'}
    ],
    'nodes': [
      for (final (i, id) in ids.indexed)
        {
          'id': id,
          'name': const ['丰台站', '巴沟', '宋家庄', '首经贸'][i],
          'lineId': 'L10',
          'canBoardInCandidate': true
        }
    ],
    'rideEdges': [
      for (var i = 0; i < ids.length; i++)
        {'from': ids[i], 'to': ids[(i + 1) % ids.length], 'kind': 'ride'}
    ],
    'transferEdges': [],
  });
  Map<String, dynamic> data([String fault = '']) {
    Map<String, dynamic> pattern(
            String name, List<String> nodes, List<List<int>> runs) =>
        {
          'lineId': 'L10',
          'routeNames': [name],
          'direction': '内环',
          'dateGroup': '工作日',
          'weekdays': [1, 2, 3, 4, 5],
          'boardLimit': 2,
          'nodes': nodes,
          'runs': runs,
          'passing': <int>[]
        };
    final a = pattern('宋家庄出库车', [
      x,
      s,
      f,
      b
    ], [
      [1, 11, 300, 302, 306, 309],
      [2, 12, 303, 305, 309, 312]
    ]);
    final z = pattern('巴沟回库车', [
      f,
      b
    ], [
      [11, 0, 306, 309],
      [12, 0, 309, 312]
    ]);
    switch (fault) {
      case 'tail':
        a['runs'][0][5] = 310;
      case 'reuse':
        a['runs'][1] = [2, 11, 303, 305, 306, 309];
      case 'missing':
        a['runs'][0][1] = 15;
      case 'direction':
        z['direction'] = '外环';
      case 'weekday':
        z['weekdays'] = [6, 7];
      case 'order':
        z['nodes'] = [f, s];
      case 'return':
        a['routeNames'] = ['首经贸回库车'];
      case 'depot':
        a['routeNames'] = ['双井始发空车'];
      case 'neg':
        z['runs'][0][1] = -11;
      case 'gap':
        a['runs'][0] = [1, 11, 280, 283, 306, 309];
      case 'terminal':
        z['routeNames'] = ['宋家庄回库车'];
    }
    return {
      'schema': 'metromind.network_timetable.v11',
      'routingEligible': false,
      'productionPromotionAllowed': false,
      'physicalTripIdentity': 'not_proven',
      'timeBasis': 'station_departure_minutes',
      'asOf': '2026-12-29',
      'patterns': [a, z],
      'walks': []
    };
  }

  test('an inferred cut can continue up to but not beyond the named terminal',
      () {
    final t = NetworkTimetable.fromJson(network, data());
    CandidateStationGroup station(String name) =>
        network.stationGroups.singleWhere((g) => g.name == name);
    final r = t.compare(station('首经贸'), station('巴沟'), 1, 302).first;
    expect(r.steps.single.loopContinuationId, 11);
    expect(r.steps.single.limitedTo, '巴沟');
    expect(r.steps.single.nodeIds, [s, f, b]);
    expect(t.stationServices(b, 1), isEmpty);
    expect(t.compare(station('巴沟'), station('宋家庄'), 1, 302), isEmpty);
  });
  for (final cause in [
    'tail',
    'reuse',
    'missing',
    'direction',
    'weekday',
    'order',
    'return',
    'depot',
    'neg',
    'gap',
    'terminal'
  ]) {
    test('reject mismatched loop $cause', () {
      expect(() => NetworkTimetable.fromJson(network, data(cause)),
          throwsFormatException);
    });
  }
  test('do not accept an unbound supplementary timetable', () {
    for (final key in [
      'loopReference',
      'stationReference',
      'transferReference',
      'departureReference'
    ]) {
      expect(
          () => NetworkTimetable.fromJson(
              network, {...data(), key: <String, dynamic>{}}),
          throwsFormatException,
          reason: key);
    }
  });
}
