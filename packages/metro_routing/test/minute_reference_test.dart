import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

void main() {
  final baseDir = Directory('../../apps/mobile/assets');
  Map<String, dynamic> read(String file) =>
      jsonDecode(File('${baseDir.path}/$file.json').readAsStringSync())
          as Map<String, dynamic>;
  final network =
      CandidateMetroNetwork.fromJson(read('beijing_route_candidate'));
  final original = read('network_timetable');
  final previous = {
    ...original,
    'stationReference': read('line9_weekend_reference'),
    'loopReference': read('line10_loop_reference'),
    'transferReference': read('network_transfer_reference'),
    'departureReference': read('line13_airport_reference'),
  };
  final minutes = read('network_minute_reference');
  final payload = {...previous, 'minuteReference': minutes};
  final live = NetworkTimetable.fromJson(network, payload);
  CandidateStationGroup at(String s) =>
      network.stationGroups.singleWhere((g) => g.name == s);

  test(
      'all station minutes including the linked pair are usable, never as physical arrivals',
      () {
    expect(live.hasMinuteReference, isTrue);
    var used = 0, held = 0;
    for (final station in minutes['stations']) {
      for (final d in station['decisions']) {
        final changed = d['disposition'] == 'use_departure';
        final clock = (changed ? d['posted'] : d['previous']) as int;
        final group = at(station['station'] as String);
        final dest = at(network.stationById[d['nextNode']]!.name);
        final int eid = d['firstEventId'];
        for (final day in (station['weekdays'] as List).cast<int>()) {
          final trip =
              live.compare(group, dest, day, clock, maxRoutes: 1).single;
          final step = trip.steps.first;
          expect(step.firstEventId, eid, reason: '$day · $eid');
          expect(step.startSeconds, clock * 60);
          expect(step.direction, station['direction']);
          expect(step.posterSource, changed ? station['sourceKey'] : null);
          expect(trip.boardingWarnings.isEmpty, changed);
          final cautious = live.compare(group, dest, day, clock,
              maxRoutes: 1, avoidDisputedBoardings: true);
          expect(
              cautious.any((x) => x.steps.first.firstEventId == eid), changed);
          final next = live.compare(group, dest, day, clock + 1, maxRoutes: 1);
          expect(next.any((x) => x.steps.first.firstEventId == eid), isFalse);
          if (changed) {
            expect(trip.posterPeriod, '核验站图');
            expect(
                trip.postedMinuteScope,
                contains(network.lines
                    .singleWhere((s) => s.id == station['lineId'])
                    .name));
          }
        }
        changed ? used++ : held++;
      }
    }
    expect((used, held), (28, 6));
    expect(jsonEncode(original), jsonEncode(read('network_timetable')));
  });

  test('Fangshan through rides across Guogongzhuang do not add a transfer', () {
    for (final row in minutes['connections']) {
      final from = at(network.stationById[row['node']]!.name);
      for (final day in [1, 5]) {
        final result = live.compare(from, at('阎村东'), day, row['posted']).first;
        expect(result.transfers, 0);
        expect(result.steps.length, 2);
        expect(result.steps.first.firstEventId, row['firstEventId']);
        expect(result.steps.last.firstEventId, row['nextEventId']);
        expect(result.steps.last.through, isTrue);
        expect(result.steps.first.endSeconds, result.steps.last.startSeconds);
        expect(result.walkSeconds, 0);
      }
    }
  });

  test('full and short last departures are different passenger services', () {
    for (final day in [1, 5, 6, 7]) {
      final start = at('昌平西山口');
      final full = at('蓟门桥');
      final short = at('朱辛庄');
      expect(
          live.compare(start, full, day, 1371).first.steps.single.startSeconds,
          1371 * 60);
      final later = live.compare(start, full, day, 1372);
      expect(later.any((r) => r.steps.length == 1), isFalse);
      final last = live.compare(start, short, day, 1416).first.steps.single;
      expect(last.limitedTo, '朱辛庄');
      expect(last.startSeconds, 1416 * 60);
      expect(live.compare(start, short, day, 1417), isEmpty);
      expect(
          live.stationBoundaries('CP:code:9419', day).single.differs, isFalse);
    }
  });

  test(
      'crossing a copied Line 2 clock keeps its evidence and uses no extra boarding',
      () {
    final route = live.compare(at('前门'), at('崇文门'), 6, 1303).first;
    expect(route.steps.single.endSeconds, 1305 * 60);
    expect(route.steps.single.posterSource, 'images/545.jpg');
    final morning = live.compare(at('北京站'), at('崇文门'), 6, 313).first;
    expect(morning.steps.single.firstEventId, 212878);
    expect(morning.steps.single.endSeconds, 319 * 60);
    expect(
        live
            .stationBoundaries('L2:code:201', 1)
            .singleWhere((r) => r.direction == '内环')
            .differs,
        isFalse);
  });

  test('an evening short working stops at Gongyixiqiao', () {
    for (final day in [1, 5]) {
      final leg =
          live.compare(at('角门西'), at('公益西桥'), day, 1264).first.steps.single;
      expect(leg.firstEventId, 243119);
      expect(leg.limitedTo, '公益西桥');
      expect(leg.endSeconds, 1266 * 60);
      final after =
          live.compare(at('公益西桥'), at('新宫'), day, 1266).first.steps.first;
      expect(after.firstEventId, isNot(243119));
      expect(after.startSeconds, 1269 * 60);
      final through = live.compare(at('安河桥北'), at('新宫'), day, 1213);
      expect(
          through.any((trip) =>
              trip.steps.any((s) => s.firstEventId == 243119 && s.to == '新宫')),
          isFalse);
    }
  });
  test(
      'caution for a particular boarding leaves the opposite direction available',
      () {
    final ordinary =
        live.compare(at('黄村西大街'), at('黄村火车站'), 1, 405, maxRoutes: 1);
    final first =
        live.compare(at('黄村西大街'), at('清源路'), 1, 405, maxRoutes: 1).single;
    expect(first.steps.first.firstEventId, 266896);
    expect(first.boardingWarnings.single, contains('站图'));
    final strict = live
        .compare(at('黄村西大街'), at('清源路'), 1, 405,
            maxRoutes: 1, avoidDisputedBoardings: true)
        .single;
    expect(strict.steps.first.firstEventId, isNot(266896));
    expect(ordinary.first.boardingWarnings, isEmpty);
    expect(live.stationWarnings('YZ-T1:code:7929', 5).join(), contains('逐站图'));
  });
  test('shipped route and transfer modes match shared golden cases', () {
    final cases = jsonDecode(
        File('../../contracts/golden_tests/network_minute_review.json')
            .readAsStringSync()) as List;
    for (final q in cases) {
      final plans = live.compare(
          at(q['from']), at(q['to']), q['day'], q['minute'],
          maxRoutes: 1,
          avoidDisputedBoardings: q['avoidDisputed'],
          unknownWalkSeconds: q['unknown']);
      expect(plans.isNotEmpty, q['reachable'], reason: q.toString());
      if (plans.isEmpty) continue;
      final trip = plans.single;
      expect(trip.steps.first.startSeconds, q['board'] * 60);
      expect(trip.endSeconds, q['end'] * 60);
      expect(trip.transfers, q['transfers']);
      expect(trip.walkSeconds, q['walk']);
      expect(trip.steps.first.limitedTo, q['limitedTo']);
      expect(trip.boardingWarnings.isNotEmpty, q['warning']);
      expect([
        for (final s in trip.steps)
          if (!s.isWalk) s.firstEventId
      ], q['events']);
    }
  });
  test(
      'reject a mixed, forged, or partial supplement and retain old package support',
      () {
    expect(NetworkTimetable.fromJson(network, previous).hasMinuteReference,
        isFalse);
    for (final property in [
      'departureReference',
      'loopReference',
      'stationReference',
      'transferReference'
    ]) {
      expect(
          () => NetworkTimetable.fromJson(
              network, {...payload}..remove(property)),
          throwsFormatException);
    }
    final other = read('network_minute_reference');
    other['stations'][0]['decisions'][0]['posted']++;
    expect(
        () => NetworkTimetable.fromJson(
            network, {...payload, 'minuteReference': other}),
        throwsFormatException);
  });
}
