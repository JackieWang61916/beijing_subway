// Self-contained schedule shape for public CI. No operator timetable needed.
import 'dart:convert';
import 'package:crypto/crypto.dart';
import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

void main() {
  String pin(String value) => sha256.convert(utf8.encode(value)).toString();
  final nodes = [for (var i = 0; i < 13; i++) 'L9:code:${921 + 2 * i}'];
  final names = ['国家图书馆', for (var i = 1; i < 12; i++) '样例站$i', '郭公庄'];
  final network = CandidateMetroNetwork.fromJson({
    'schema': 'metromind.beijing_route_candidate.v1',
    'lines': [
      {'id': 'L9', 'name': '样例'}
    ],
    'nodes': [
      for (final (i, id) in nodes.indexed)
        {
          'id': id,
          'lineId': 'L9',
          'name': names[i],
          'canBoardInCandidate': true
        }
    ],
    'rideEdges': [
      for (var i = 1; i < nodes.length; i++) ...[
        {'from': nodes[i - 1], 'to': nodes[i], 'kind': 'ride'},
        {'from': nodes[i], 'to': nodes[i - 1], 'kind': 'ride'}
      ]
    ],
    'transferEdges': []
  });
  final patterns = <Map<String, dynamic>>[];
  final directions = <Map<String, dynamic>>[];
  for (final north in [true, false]) {
    final ordered = north ? nodes.reversed.toList() : nodes;
    final direction = north ? '北行' : '南行';
    int minute(int rank, int station) => 300 + rank * 6 + station * 3;
    final columns = <Map<String, dynamic>>[];
    for (var i = 0; i < 12; i++) {
      final series = [
        for (var r = 0; r < 151; r++) minute(r, i) + (r == 1 ? 1 : 0)
      ];
      columns.add({
        'node': ordered[i],
        'station': network.stationById[ordered[i]]!.name,
        'sourceKey': 'images/${i + (north ? 1 : 101)}.jpg',
        'imageSha256': pin('dummy $direction $i'),
        'first': series.first,
        'last': series.last,
        'minutes': series,
        'minutesSha256': pin(jsonEncode(series))
      });
    }
    patterns.add({
      'lineId': 'L9',
      'dateGroup': '双休日',
      'direction': direction,
      'nodes': ordered,
      'boardLimit': 13,
      'weekdays': [6, 7],
      'passing': [],
      'routeNames': ['全程车'],
      'runs': [
        for (var r = 0; r < 151; r++)
          [r + (north ? 1 : 1000), 0, for (var i = 0; i < 13; i++) minute(r, i)]
      ]
    });
    directions.add({
      'direction': direction,
      'namespace': north ? 3090000 : 3093000,
      'stations': columns,
      'terminal': {
        'station': network.stationById[ordered.last]!.name,
        'node': ordered.last,
        'offsetMinutes': north ? 2 : 3,
        'boarding': false,
        'basis': 'peer_derived_terminal_estimate'
      }
    });
  }
  final frozen = {
    'schema': 'metromind.network_timetable.v11',
    'asOf': '2026-12-27',
    'patterns': patterns,
    'boardingGaps': [],
    'walks': [],
    'timeBasis': 'station_departure_minutes',
    'routingEligible': false,
    'productionPromotionAllowed': false,
    'physicalTripIdentity': 'not_proven'
  };
  final ref = {
    'schema': 'metromind.line9_weekend_reference.v1',
    'lineId': 'L9',
    'dateGroup': '双休日',
    'weekdays': [6, 7],
    'checkedOn': '2026-12-27',
    'observationMonth': '2026-12',
    'serviceMonth': null,
    'operatorTripId': null,
    'timePrecision': 'minute',
    'timeBasis': 'posted_departure',
    'physicalTripIdentity': 'not_proven',
    'sourceId': 'bjsubway_line9_station_charts_20261227',
    'licenseStatus': 'publicly_viewable_reuse_permission_pending_review',
    'evidenceLevel': 'published_station_minutes',
    'productionPromotionAllowed': false,
    'routingEligible': false,
    'peerCommit': '4a2dcec6f3a7f74e781a26691f22a65d3e1ede1f',
    'peerSha256': pin('test'),
    'receiptsSha256': pin('receipts'),
    'directions': directions,
    'baseTimetableSha256': pin('${jsonEncode(frozen)}\n')
  };
  NetworkTimetable load(Map<String, dynamic> reference) =>
      NetworkTimetable.fromJson(
          network, {...frozen, 'stationReference': reference});
  test('synthetic overlay updates only the in-memory station view', () {
    final revised = load(ref);
    final original = NetworkTimetable.fromJson(network, frozen);
    final from = network.stationGroups.firstWhere((g) => g.name == names.first);
    final to = network.stationGroups.firstWhere((g) => g.name == names[1]);
    expect(revised.compare(from, to, 6, 306).first.steps.first.startSeconds,
        307 * 60);
    expect(original.compare(from, to, 6, 306).first.steps.first.startSeconds,
        306 * 60);
    expect(revised.compare(from, to, 5, 306), isEmpty);
  });
  test(
      'station reference never accepts a stray commit or unverifiable service metadata',
      () {
    for (final bad in [
      {...ref, 'peerCommit': 'wrong'},
      {...ref, 'licenseStatus': 'made_up'},
      {...ref, 'sourceId': 'other'},
      {...ref, 'evidenceLevel': 'actual_arrivals'},
      {...ref}..remove('serviceMonth'),
      {...ref}..remove('operatorTripId'),
    ]) {
      expect(() => load(bad), throwsFormatException);
    }
  });
}
