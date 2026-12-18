import 'dart:convert';
import 'dart:io';

import 'package:metro_domain/metro_domain.dart';
import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

Map<String, dynamic> loadNetwork() => jsonDecode(
      File('../../data/beijing/network.json').readAsStringSync(),
    ) as Map<String, dynamic>;

Map<String, dynamic> tinyNetwork({
  bool bidirectional = false,
  bool accessible = true,
  bool continuousBilling = true,
}) =>
    {
      'meta': {'cityId': 'test-city', 'version': 'test'},
      'fareRules': {
        'baseTiers': [
          {'maxMeters': 6000, 'priceYuan': 3},
          {'maxMeters': 12000, 'priceYuan': 4},
        ],
        'extraStepMeters': 20000,
        'extraStepPriceYuan': 1,
      },
      'lines': [
        {
          'id': 'A',
          'name': 'A线',
          'avgWaitSec': 100,
          'fareType': 'standard',
          'independentPriceYuan': 0,
        },
        {
          'id': 'B',
          'name': 'B线',
          'avgWaitSec': 200,
          'fareType': 'independent',
          'independentPriceYuan': 25,
        },
      ],
      'stations': [
        {'id': 'a', 'name': '甲'},
        {'id': 'b', 'name': '乙'},
        {'id': 'c', 'name': '丙'},
      ],
      'segments': [
        {
          'id': 'ab',
          'lineId': 'A',
          'fromStation': 'a',
          'toStation': 'b',
          'durationSec': 60,
          'distanceMeters': 3000,
          'bidirectional': bidirectional,
          'accessible': accessible,
        },
        {
          'id': 'bc',
          'lineId': 'B',
          'fromStation': 'b',
          'toStation': 'c',
          'durationSec': 90,
          'distanceMeters': 3000,
          'bidirectional': false,
        },
      ],
      'transfers': [
        {
          'stationId': 'b',
          'fromLine': 'A',
          'toLine': 'B',
          'transferType': 'virtual',
          'walkSec': 30,
          'continuousBilling': continuousBilling,
          'accessible': true,
          'tip': '出站换乘',
        },
      ],
    };

Map<String, dynamic> optimizationNetwork() => {
      'meta': {'cityId': 'test-city', 'version': 'test'},
      'fareRules': {
        'baseTiers': [
          {'maxMeters': 6000, 'priceYuan': 3},
        ],
        'extraStepMeters': 20000,
        'extraStepPriceYuan': 1,
      },
      'lines': [
        {
          'id': 'L1',
          'name': '慢速直达线',
          'avgWaitSec': 0,
          'fareType': 'standard',
          'independentPriceYuan': 0,
        },
        {
          'id': 'L2',
          'name': '快速接驳线',
          'avgWaitSec': 0,
          'fareType': 'standard',
          'independentPriceYuan': 0,
        },
        {
          'id': 'L3',
          'name': '快速终到线',
          'avgWaitSec': 0,
          'fareType': 'standard',
          'independentPriceYuan': 0,
        },
      ],
      'stations': [
        {'id': 's', 'name': '起点'},
        {'id': 'x', 'name': '换乘点'},
        {'id': 't', 'name': '终点'},
      ],
      'segments': [
        {
          'id': 'direct',
          'lineId': 'L1',
          'fromStation': 's',
          'toStation': 't',
          'durationSec': 3000,
          'distanceMeters': 5000,
          'bidirectional': false,
          'accessible': true,
        },
        {
          'id': 'fast-a',
          'lineId': 'L2',
          'fromStation': 's',
          'toStation': 'x',
          'durationSec': 60,
          'distanceMeters': 1000,
          'bidirectional': false,
          'accessible': true,
        },
        {
          'id': 'fast-b',
          'lineId': 'L3',
          'fromStation': 'x',
          'toStation': 't',
          'durationSec': 60,
          'distanceMeters': 1000,
          'bidirectional': false,
          'accessible': true,
        },
      ],
      'transfers': [
        {
          'stationId': 'x',
          'fromLine': 'L2',
          'toLine': 'L3',
          'transferType': 'in_station',
          'walkSec': 0,
          'continuousBilling': true,
          'accessible': true,
        },
      ],
    };

void main() {
  late MetroRoutingEngine engine;

  setUpAll(() {
    engine = MetroRoutingEngine.fromNetworkJson(loadNetwork());
  });

  test('runs the shared golden route contracts', () {
    final cases = jsonDecode(
      File('../../contracts/golden_tests/golden_routes.json')
          .readAsStringSync(),
    ) as List<dynamic>;
    expect(cases.length, greaterThanOrEqualTo(30));

    for (final raw in cases) {
      final c = raw as Map<String, dynamic>;
      final expected = c['expected'] as Map<String, dynamic>;
      final result = engine.planRoute(
        startStationId: c['from'] as String,
        endStationId: c['to'] as String,
        optimization: c['mode'] == 'fewestTransfers'
            ? RouteOptimization.fewestTransfers
            : RouteOptimization.fastest,
      );
      expect(result.status, RouteStatus.ok, reason: c['name'] as String);
      expect(result.transferCount, expected['transferCount'],
          reason: c['name'] as String);
      expect(result.totalFareYuan, expected['fareYuan'],
          reason: c['name'] as String);
      expect(result.linesUsed, expected['linesUsed'],
          reason: c['name'] as String);
    }
  });

  test('through-running does not count as a transfer or add transfer wait', () {
    final result = engine.planRoute(
      startStationId: 'guomao',
      endStationId: 'chuanmeidaxue',
    );
    expect(result.status, RouteStatus.ok);
    expect(result.transferCount, 0);
    expect(result.waitDurationSec, 120);
    expect(result.linesUsed, ['L1', 'BT']);
    expect(
      result.steps.any((step) => step.type == RouteStepType.throughRunning),
      isTrue,
    );
  });

  test('returns same_station for identical known endpoints', () {
    final result =
        engine.planRoute(startStationId: 'guomao', endStationId: 'guomao');
    expect(result.status, RouteStatus.sameStation);
  });

  test('returns station_unavailable for an unknown station', () {
    final result =
        engine.planRoute(startStationId: 'missing', endStationId: 'guomao');
    expect(result.status, RouteStatus.stationUnavailable);
  });

  test('returns invalid_request for an empty station ID', () {
    final result = engine.planRoute(startStationId: '', endStationId: 'guomao');
    expect(result.status, RouteStatus.invalidRequest);
  });

  test('implements the domain planner contract and checks city ID', () async {
    final result = await engine.plan(const RouteRequest(
      cityId: 'beijing',
      startStationId: 'guomao',
      endStationId: 'chuanmeidaxue',
    ));
    expect(result.status, RouteStatus.ok);

    final wrongCity = await engine.plan(const RouteRequest(
      cityId: 'shanghai',
      startStationId: 'guomao',
      endStationId: 'chuanmeidaxue',
    ));
    expect(wrongCity.status, RouteStatus.invalidRequest);
  });

  test('route duration breakdown sums to total duration', () {
    final result = engine.planRoute(
      startStationId: 'fuxingmen',
      endStationId: 'dazhongsi',
    );
    expect(
      result.totalDurationSec,
      result.rideDurationSec! +
          result.waitDurationSec! +
          result.walkDurationSec!,
    );
  });

  test('accessibility filtering rejects inaccessible transfer edges', () {
    final network = loadNetwork();
    for (final segment in network['segments'] as List<dynamic>) {
      (segment as Map<String, dynamic>)['accessible'] = true;
    }
    final accessibleSegmentsEngine =
        MetroRoutingEngine.fromNetworkJson(network);
    final result = accessibleSegmentsEngine.planRoute(
      startStationId: 'fuxingmen',
      endStationId: 'dazhongsi',
      accessibleOnly: true,
    );
    expect(result.status, RouteStatus.unreachable);
  });

  test('fastest and fewest-transfers use distinct lexicographic objectives',
      () {
    final local = MetroRoutingEngine.fromNetworkJson(optimizationNetwork());
    final fastest = local.planRoute(
      startStationId: 's',
      endStationId: 't',
      optimization: RouteOptimization.fastest,
    );
    final fewest = local.planRoute(
      startStationId: 's',
      endStationId: 't',
      optimization: RouteOptimization.fewestTransfers,
    );
    expect(fastest.status, RouteStatus.ok);
    expect(fastest.transferCount, 1);
    expect(fastest.totalDurationSec, 120);
    expect(fewest.status, RouteStatus.ok);
    expect(fewest.transferCount, 0);
    expect(fewest.totalDurationSec, 3000);
  });

  test('one-way segments are not traversable in reverse', () {
    final directed = MetroRoutingEngine.fromNetworkJson(tinyNetwork());
    expect(
      directed.planRoute(startStationId: 'a', endStationId: 'b').status,
      RouteStatus.ok,
    );
    expect(
      directed.planRoute(startStationId: 'b', endStationId: 'a').status,
      RouteStatus.unreachable,
    );
  });

  test('virtual transfer counts as one transfer and includes walk and wait',
      () {
    final local = MetroRoutingEngine.fromNetworkJson(tinyNetwork());
    final result = local.planRoute(startStationId: 'a', endStationId: 'c');
    expect(result.status, RouteStatus.ok);
    expect(result.transferCount, 1);
    expect(result.rideDurationSec, 150);
    expect(result.walkDurationSec, 30);
    expect(result.waitDurationSec, 300);
    expect(result.totalDurationSec, 480);
  });

  test('non-continuous billing settles standard fare before independent line',
      () {
    final local = MetroRoutingEngine.fromNetworkJson(
      tinyNetwork(continuousBilling: false),
    );
    final result = local.planRoute(startStationId: 'a', endStationId: 'c');
    expect(result.status, RouteStatus.ok);
    expect(result.totalFareYuan, 28);
  });

  test('continuous billing does not split standard mileage at transfer', () {
    final network = tinyNetwork(continuousBilling: true);
    (network['lines'] as List<dynamic>)[1] = {
      'id': 'B',
      'name': 'B线',
      'avgWaitSec': 200,
      'fareType': 'standard',
      'independentPriceYuan': 0,
    };
    for (final segment in network['segments'] as List<dynamic>) {
      (segment as Map<String, dynamic>)['distanceMeters'] = 4000;
    }
    final local = MetroRoutingEngine.fromNetworkJson(network);
    final result = local.planRoute(startStationId: 'a', endStationId: 'c');
    expect(result.totalFareYuan, 4);
  });

  test('inaccessible ride edges are filtered', () {
    final local = MetroRoutingEngine.fromNetworkJson(
      tinyNetwork(accessible: false),
    );
    final result = local.planRoute(
      startStationId: 'a',
      endStationId: 'b',
      accessibleOnly: true,
    );
    expect(result.status, RouteStatus.unreachable);
  });
}
