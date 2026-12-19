import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

Map<String, dynamic> _node(String id, String name, {bool canBoard = true}) => {
      'id': id,
      'lineId': id.split(':').first,
      'name': name,
      'canBoardInCandidate': canBoard,
    };

Map<String, dynamic> _ride(String from, String to) => {
      'from': from,
      'to': to,
      'kind': 'ride',
    };

Map<String, dynamic> _transfer(String from, String to,
        {bool available = true}) =>
    {
      'from': from,
      'to': to,
      'kind': 'transfer',
      'transferType': 'out_of_station',
      'availableForTopologyQuery': available,
    };

Map<String, dynamic> _observedTime(String from, String to, int? seconds,
        {List<String> via = const []}) =>
    {
      'from': from,
      'to': to,
      'viaTrackNodeIds': via,
      'plannerDeltaSec': seconds,
    };

Map<String, dynamic> _network() => {
      'schema': 'metromind.beijing_route_candidate.v1',
      'asOf': '2026-12-08',
      'lines': [
        {'id': 'A', 'name': '甲线'},
        {'id': 'B', 'name': '乙线'},
      ],
      'nodes': [
        _node('A:start', '起点'),
        _node('A:pass', '通过点', canBoard: false),
        _node('A:middle', '换乘点'),
        _node('A:end', '终点'),
        _node('B:middle', '换乘点'),
        _node('B:end', '终点'),
      ],
      'rideEdges': [
        _ride('A:start', 'A:pass'),
        _ride('A:pass', 'A:middle'),
        _ride('A:middle', 'A:end'),
        _ride('B:middle', 'B:end'),
      ],
      'transferEdges': [
        _transfer('A:middle', 'B:middle'),
        _transfer('B:middle', 'A:middle', available: false),
      ],
      'throughServices': [
        {'from': 'B:middle', 'to': 'A:middle'},
      ],
      'operatorPlannedEdges': [
        _observedTime('A:start', 'A:middle', 120, via: ['A:pass']),
        _observedTime('A:middle', 'A:end', 90),
        _observedTime('B:middle', 'B:end', null),
      ],
    };

List<Map<String, dynamic>> _rows(Map<String, dynamic> data, String key) =>
    data[key] as List<Map<String, dynamic>>;

void main() {
  test('uses directed topology and keeps distinct line-station instances', () {
    final network = CandidateMetroNetwork.fromJson(_network());
    final route = network.findRoute('A:start', 'B:end')!;

    expect(network.asOf, '2026-12-08');
    expect(network.lines.map((line) => (line.id, line.name)),
        [('A', '甲线'), ('B', '乙线')]);
    expect(
        network.stations
            .where((station) => station.name == '换乘点')
            .map((station) => station.lineId),
        ['A', 'B']);
    expect(route.rideStops, 2);
    expect(route.transferCount, 1);
    expect(route.steps.map((step) => (step.fromId, step.toId, step.kind)), [
      ('A:start', 'A:pass', 'ride'),
      ('A:pass', 'A:middle', 'ride'),
      ('A:middle', 'B:middle', 'transfer'),
      ('B:middle', 'B:end', 'ride'),
    ]);
    expect(route.steps[2].transferType, 'out_of_station');
    expect(network.findRoute('B:middle', 'A:end'), isNull);
    expect(network.findRoute('A:middle', 'A:start'), isNull);
  });

  test('groups only explicitly connected physical interchange instances', () {
    final network = CandidateMetroNetwork.fromJson(_network());

    final interchange =
        network.stationGroups.singleWhere((group) => group.name == '换乘点');
    expect(interchange.lineIds, ['A', 'B']);
    expect(interchange.stationIds, ['A:middle', 'B:middle']);

    // Identical labels without a transfer edge remain separate physical groups.
    expect(
      network.stationGroups.where((group) => group.name == '终点'),
      hasLength(2),
    );

    final start = network.stationGroups.singleWhere(
      (group) => group.name == '起点',
    );
    final route = network.findRouteBetweenGroups(start, interchange)!;
    expect(route.transferCount, 0);
    expect(route.steps.last.toId, 'A:middle');
  });

  test('supports multiple exact line-station endpoint candidates', () {
    final network = CandidateMetroNetwork.fromJson(_network());
    final route = network.findRouteBetweenStationIds(
      ['A:start', 'missing'],
      ['B:end', 'A:end'],
    )!;

    expect(route.steps.last.toId, 'A:end');
    expect(route.transferCount, 0);
  });

  test('rides through closed nodes without treating them as passenger stops',
      () {
    final network = CandidateMetroNetwork.fromJson(_network());
    final route = network.findRoute('A:start', 'A:end')!;

    expect(route.rideStops, 2);
    expect(network.stationById[route.steps.first.toId]!.canBoard, isFalse);
    expect(network.stationById[route.steps.first.toId]!.name, '通过点');
    expect(network.findRoute('A:pass', 'A:end'), isNull);
    expect(network.findRoute('A:start', 'A:pass'), isNull);
    expect(network.findRoute('missing', 'missing'), isNull);
    final sameStation = network.findRoute('A:start', 'A:start')!;
    expect(sameStation.steps, isEmpty);
    expect(sameStation.operatorPlannedRideSec, 0);
  });

  test('matches planned observations against whole directed riding paths', () {
    final data = _network();
    _rows(data, 'operatorPlannedEdges').insertAll(0, [
      _observedTime('A:start', 'A:pass', 1),
      _observedTime('A:middle', 'B:end', 300, via: ['B:middle']),
    ]);
    final network = CandidateMetroNetwork.fromJson(data);

    final known = network.findRoute('A:start', 'A:end')!;
    expect(known.operatorPlannedRideSec, 210);
    expect(known.unobservedRideEdges, 0);
    final unknown = network.findRoute('A:start', 'B:end')!;
    expect(unknown.operatorPlannedRideSec, isNull);
    expect(unknown.unobservedRideEdges, 1);

    data.remove('operatorPlannedEdges');
    final earlierCandidate = CandidateMetroNetwork.fromJson(data);
    expect(
        earlierCandidate.findRoute('A:start', 'A:end')!.unobservedRideEdges, 3);
  });

  test('prioritizes transfer count, then ride stops, then edge count', () {
    final data = _network();
    _rows(data, 'nodes').addAll([
      _node('A:detour', '绕行站'),
      _node('A:earlyPass', '绕行通过点甲', canBoard: false),
      _node('A:latePass', '绕行通过点乙', canBoard: false),
    ]);
    _rows(data, 'rideEdges').insertAll(0, [
      _ride('A:start', 'A:detour'),
      _ride('A:detour', 'A:middle'),
      _ride('A:start', 'A:earlyPass'),
      _ride('A:earlyPass', 'A:latePass'),
      _ride('A:latePass', 'A:middle'),
    ]);
    _rows(data, 'transferEdges').addAll([
      _transfer('A:start', 'B:middle'),
      _transfer('B:end', 'A:end'),
    ]);
    _rows(data, 'operatorPlannedEdges').addAll([
      _observedTime('A:start', 'A:detour', 1),
      _observedTime('A:detour', 'A:middle', 1),
      _observedTime('A:start', 'A:middle', 1,
          via: ['A:earlyPass', 'A:latePass']),
      _observedTime('B:middle', 'B:end', 1),
    ]);
    final route =
        CandidateMetroNetwork.fromJson(data).findRoute('A:start', 'A:end')!;

    expect(route.transferCount, 0);
    expect(route.rideStops, 2);
    expect(
        route.steps.map((step) => step.toId), ['A:pass', 'A:middle', 'A:end']);
    expect(route.operatorPlannedRideSec, 210);
  });

  test('breaks identical path costs by station ID independently of edge order',
      () {
    final data = _network();
    _rows(data, 'nodes').add(_node('A:earlier', '平行通过点', canBoard: false));
    _rows(data, 'rideEdges').addAll([
      _ride('A:start', 'A:earlier'),
      _ride('A:earlier', 'A:middle'),
    ]);
    final route =
        CandidateMetroNetwork.fromJson(data).findRoute('A:start', 'A:middle')!;

    expect(route.steps.map((step) => step.toId), ['A:earlier', 'A:middle']);
  });

  test('Yen K routes returns loopless directed alternatives', () {
    final data = _network();
    _rows(data, 'nodes').addAll([
      _node('A:detourOne', '绕行一'),
      _node('A:detourTwo', '绕行二'),
    ]);
    _rows(data, 'rideEdges').addAll([
      _ride('A:start', 'A:detourOne'),
      _ride('A:detourOne', 'A:middle'),
      _ride('A:start', 'A:detourTwo'),
      _ride('A:detourTwo', 'A:middle'),
    ]);
    final routes = CandidateMetroNetwork.fromJson(data)
        .findKRoutesBetweenStationIds(['A:start'], ['A:middle'], k: 3);

    expect(routes, hasLength(3));
    expect(
        routes.map((route) => route.steps.map((s) => s.toId).join('>')).toSet(),
        hasLength(3));
    for (final route in routes) {
      expect(route.steps.map((step) => step.toId), isNot(contains('A:start')));
    }
  });

  test('rejects assets from a different data schema', () {
    expect(() => CandidateMetroNetwork.fromJson({'schema': 'other'}),
        throwsFormatException);
  });

  final candidateFile =
      File('../../data/normalized/beijing_route_candidate.json');
  final goldenCases = (jsonDecode(
    File('../../contracts/golden_tests/beijing_route_candidates.json')
        .readAsStringSync(),
  ) as List)
      .cast<Map<String, dynamic>>();
  group('local Beijing candidate', () {
    late CandidateMetroNetwork network;
    setUpAll(() {
      network = CandidateMetroNetwork.fromJson(
          jsonDecode(candidateFile.readAsStringSync()) as Map<String, dynamic>);
    });

    for (final golden in goldenCases) {
      test(golden['name'] as String, () {
        String nodeId(Map<String, dynamic> key) => network.stations
            .singleWhere((station) =>
                station.lineId == key['line'] && station.name == key['station'])
            .id;

        final route = network.findRoute(
          nodeId(golden['from'] as Map<String, dynamic>),
          nodeId(golden['to'] as Map<String, dynamic>),
        )!;
        expect(route.transferCount, golden['transfers']);
        expect(route.rideStops, golden['rideStops']);
        if (golden.containsKey('operatorPlannedRideSec')) {
          expect(
              route.operatorPlannedRideSec, golden['operatorPlannedRideSec']);
        }
        if (golden.containsKey('passThrough')) {
          final passThrough = route.steps
              .map((step) => network.stationById[step.toId]!)
              .where((station) => !station.canBoard)
              .map((station) => station.name);
          expect(passThrough, contains(golden['passThrough']));
        }
      });
    }
  },
      skip: candidateFile.existsSync()
          ? false
          : 'Local candidate is unavailable');
}
