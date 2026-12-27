import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

void main() {
  final network = CandidateMetroNetwork.fromJson({
    'schema': 'metromind.beijing_route_candidate.v1',
    'lines': [
      {'id': 'A', 'name': '甲线'},
      {'id': 'B', 'name': '乙线'},
    ],
    'nodes': [
      for (final id in ['A0', 'A1', 'B1', 'B2'])
        {'id': id, 'lineId': id[0], 'name': id, 'canBoardInCandidate': true},
    ],
    'rideEdges': [
      {'from': 'A0', 'to': 'A1', 'kind': 'ride'},
      {'from': 'A1', 'to': 'A0', 'kind': 'ride'},
      {'from': 'B1', 'to': 'B2', 'kind': 'ride'},
      {'from': 'B2', 'to': 'B1', 'kind': 'ride'},
    ],
    'transferEdges': [
      {
        'from': 'A1',
        'to': 'B1',
        'kind': 'transfer',
        'transferType': 'in_station',
        'availableForTopologyQuery': true
      },
    ],
  });
  CandidateStationGroup group(String s) =>
      network.stationGroups.singleWhere((g) => g.name == s);
  NetworkTimetable build(Map<String, dynamic> rule, {int at = 1390}) =>
      NetworkTimetable.fromJson(network, {
        'schema': 'metromind.network_timetable.v11',
        'asOf': '2026-12-27',
        'routingEligible': false,
        'productionPromotionAllowed': false,
        'physicalTripIdentity': 'not_proven',
        'timeBasis': 'station_departure_minutes',
        'patterns': [
          for (final (line, dir, nodes, runs) in [
            (
              'A',
              '西行',
              ['A1', 'A0'],
              [
                [3, 0, 300, 303]
              ]
            ),
            (
              'B',
              '南行',
              ['B2', 'B1'],
              [
                [4, 0, 300, 303]
              ]
            ),
            (
              'A',
              '东行',
              ['A0', 'A1'],
              [
                [1, 0, at - 2, at]
              ]
            ),
            (
              'B',
              '北行',
              ['B1', 'B2'],
              [
                [2, 0, 1392, 1395]
              ]
            ),
          ])
            {
              'lineId': line,
              'direction': dir,
              'nodes': nodes,
              'runs': runs,
              'boardLimit': 2,
              'passing': [],
              'weekdays': [1, 5, 6, 7]
            },
        ],
        'walks': [
          {
            'fromNode': 'A1',
            'toNode': 'B1',
            'basis': 'github_candidate',
            'kind': 'in_station',
            'seconds': 120,
            'sourceRowId': 19,
            ...rule
          }
        ]
      });
  test(
      'after midnight keeps the selected service day and never waits for next morning',
      () {
    final timetable = build({}, at: 1450);
    final last = timetable.compare(group('A0'), group('A1'), 5, 1448).single;
    expect(last.querySeconds, 1448 * 60);
    expect(last.endSeconds, 1450 * 60);
    expect(timetable.compare(group('A0'), group('A1'), 5, 1449), isEmpty);
    expect(build({}).compare(group('A0'), group('A1'), 5, 1441), isEmpty);
  });
  test('a timetable cannot create a reverse walk missing from the graph', () {
    expect(
        () => build({'fromNode': 'B1', 'toNode': 'A1'}), throwsFormatException);
    expect(() => build({'kind': 'out_of_station'}), throwsFormatException);
    expect(
        () => build({
              'entryWindows': [
                {
                  'startMinute': 300,
                  'endMinute': 1340,
                  'sourceKey': 'test',
                  'basis': 'published',
                  'toDirection': '反向'
                }
              ]
            }),
        throwsFormatException);
  });
  test('a closed interchange cannot rescue a missed last train', () {
    final rule = {
      'entryWindows': [
        {
          'startMinute': 318,
          'endMinute': 1390,
          'basis': 'published',
          'sourceKey': 'test'
        }
      ]
    };
    for (final day in [1, 5, 6, 7]) {
      expect(build(rule, at: 1389).compare(group('A0'), group('B2'), day, 1387),
          isNotEmpty);
      expect(build(rule).compare(group('A0'), group('B2'), day, 1388), isEmpty);
    }
  });
  test(
      'direction-specific walking time and opening wait determine the connection',
      () {
    final rule = {
      'entryWindows': [
        {
          'startMinute': 1391,
          'endMinute': 1410,
          'sourceKey': 'test',
          'basis': 'published',
          'toDirection': '北行'
        },
        {
          'startMinute': 1388,
          'endMinute': 1389,
          'sourceKey': 'test',
          'basis': 'published',
          'toDirection': '南行'
        }
      ],
      'directionEstimates': [
        {
          'fromDirection': '东行',
          'toDirection': '北行',
          'seconds': 60,
          'sourceRowId': 7
        },
        {
          'fromDirection': '西行',
          'toDirection': '北行',
          'seconds': 180,
          'sourceRowId': 8
        }
      ]
    };
    final service = build(rule);
    final options = service.compare(group('A0'), group('B2'), 1, 1388);
    expect(options, hasLength(1));
    final walk = options.first.steps.singleWhere((s) => s.isWalk);
    expect(walk.waitSeconds, 60);
    expect(walk.durationSeconds, 60);
    expect(walk.sourceRowId, 7);
    expect(options.first.elapsedSeconds, 420);
    expect(service.compare(group('A0'), group('B2'), 1, 1388, bufferSeconds: 1),
        isEmpty);
  });
}
