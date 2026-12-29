import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

void main() {
  final dir = Directory('../../apps/mobile/assets');
  Map<String, dynamic> read(String name) =>
      jsonDecode(File('${dir.path}/$name.json').readAsStringSync())
          as Map<String, dynamic>;
  final network =
      CandidateMetroNetwork.fromJson(read('beijing_route_candidate'));
  final base = read('network_timetable');
  final ref = read('line13_airport_reference');
  final payload = {
    ...base,
    'stationReference': read('line9_weekend_reference'),
    'loopReference': read('line10_loop_reference'),
    'transferReference': read('network_transfer_reference'),
    'departureReference': ref
  };
  final t = NetworkTimetable.fromJson(network, payload);
  CandidateStationGroup group(String s) =>
      network.stationGroups.singleWhere((g) => g.name == s);

  test(
      'every accepted departure is reachable at its posted minute and disputes stay local',
      () {
    var applied = 0, held = 0;
    for (final scope in ref['stations']) {
      final station = scope['station'] as String;
      final next = const {'西直门': '大钟寺', '三元桥': '东直门', '2号航站楼': '三元桥'}[station]!;
      for (final row in scope['decisions']) {
        final day = scope['weekdays'].first as int;
        final old = row['previous'] as int;
        final confirmed = row['disposition'] == 'use_departure';
        final m = confirmed ? row['posted'] as int : old;
        final trip =
            t.compare(group(station), group(next), day, m, maxRoutes: 1).single;
        final step = trip.steps.first;
        expect(step.firstEventId, row['firstEventId'], reason: '$station / $m');
        expect(step.direction, scope['direction']);
        expect(step.startSeconds, m * 60);
        if (confirmed) {
          applied++;
          expect(trip.boardingWarnings, isEmpty);
          expect(step.posterSource, scope['sourceKey']);
          final strict = t
              .compare(group(station), group(next), day, old,
                  avoidDisputedBoardings: true, maxRoutes: 1)
              .single;
          expect(strict.steps.first.startSeconds, m * 60);
        } else {
          held++;
          expect(step.posterSource, isNull);
          expect(trip.boardingWarnings.single, contains('站图'));
          expect(trip.boardingWarnings.single, contains('汇总'));
          final strict = t.compare(group(station), group(next), day, old,
              avoidDisputedBoardings: true, maxRoutes: 1);
          expect(
              strict.every(
                  (p) => p.steps.first.firstEventId != row['firstEventId']),
              isTrue);
        }
      }
    }
    expect((applied, held), (405, 6));
    expect(jsonEncode(read('network_timetable')), jsonEncode(base));
  });

  test('T3 boarding has a single passenger direction for the shared T2 segment',
      () {
    for (final day in [1, 5, 6, 7]) {
      final service = t.stationServices('CAE:code:9827', day).single;
      expect(service.nextStop, '2号航站楼');
      expect(service.direction, '进城');
      expect((service.firstMinute, service.lastMinute), (382, 1372));
      final leg = t
          .compare(group('3号航站楼'), group('2号航站楼'), day, 454)
          .first
          .steps
          .single;
      expect(leg.passengerDirection, '航站楼间');
      expect(leg.endSeconds, 464 * 60);
    }
  });
  test(
      'the released routing clock passes all golden boarding and transfer cases',
      () {
    final cases = jsonDecode(
        File('../../contracts/golden_tests/line13_airport.json')
            .readAsStringSync()) as List;
    for (final q in cases) {
      final options =
          t.compare(group(q['from']), group(q['to']), q['day'], q['minute']);
      if (q['reachable'] == false) {
        expect(options, isEmpty, reason: q.toString());
        continue;
      }
      final trip = options.first, first = trip.steps.first;
      expect(first.startSeconds, q['board'] * 60, reason: q.toString());
      expect(first.firstEventId, q['first']);
      expect(trip.endSeconds, q['end'] * 60);
      expect(first.posterSource, q['source']);
      expect(first.limitedTo, q['terminal']);
      expect(trip.boardingWarnings.isNotEmpty, q['warning'] == true);
      if (q['tightAt'] != null) expect(trip.noSlackAt, contains(q['tightAt']));
    }
  });

  test('Xizhimen eastbound days, first and last trains and depot restrictions',
      () {
    for (final day in [1, 2, 3, 4, 5, 6, 7]) {
      final later =
          t.compare(group('西直门'), group('大钟寺'), day, 341, maxRoutes: 1).single;
      expect(later.steps.single.startSeconds, (day <= 5 ? 342 : 343) * 60);
      expect(later.postedMinuteScope, contains('13号线'));
      final rows = t.stationServices('L13:code:1321', day);
      expect(rows.single.firstMinute, 334);
      expect(rows.single.lastMinute, 1434);
      final last = t.compare(group('西直门'), group('霍营'), day, 1434).first;
      expect(last.steps.single.limitedTo, '霍营');
      expect(last.boardingWarnings.single, contains('23:55'));
      expect(t.compare(group('西直门'), group('大钟寺'), day, 1435), isEmpty);
      expect(t.compare(group('西直门'), group('立水桥'), day, 1434), isEmpty);
    }
  });

  test('inbound departures never re-time the city-to-terminal candidate', () {
    final previous = NetworkTimetable.fromJson(network, base);
    for (final day in [1, 2, 3, 4, 5, 6, 7]) {
      final inbound = t
          .compare(group('2号航站楼'), group('三元桥'), day, 464, maxRoutes: 1)
          .single;
      expect(inbound.steps.single.startSeconds, 465 * 60);
      expect(inbound.endSeconds, 483 * 60);
      expect(inbound.steps.single.posterSource,
          day == 5 ? 'images/2019.jpg' : 'images/2073.jpg');
      expect(inbound.postedMinuteScope, contains('首都机场线'));
      final second =
          t.compare(group('三元桥'), group('东直门'), day, 482, maxRoutes: 1).single;
      expect(second.steps.first.posterSource,
          day == 5 ? 'images/2018.jpg' : 'images/2074.jpg');
      expect(second.steps.first.startSeconds, 483 * 60);
      for (final start in ['3号航站楼', '北新桥']) {
        final m = start == '北新桥' ? 415 : 454;
        final a = t
            .compare(group(start), group('2号航站楼'), day, m, maxRoutes: 1)
            .single;
        final b = previous
            .compare(group(start), group('2号航站楼'), day, m, maxRoutes: 1)
            .single;
        expect(a.endSeconds, b.endSeconds);
        expect(a.steps.first.startSeconds, b.steps.first.startSeconds);
      }
      expect(t.stationWarnings('CAE:code:9825', day).join(),
          contains(day == 5 ? '周五' : '周一至周四'));
    }
  });

  test(
      'minute overlays cannot be substituted between directions, dates, or packages',
      () {
    for (final key in [
      'source',
      'first',
      'day',
      'direction',
      'approval',
      'base',
      'minutes',
      'missing'
    ]) {
      final edit = read('line13_airport_reference');
      final first = edit['stations'][0];
      switch (key) {
        case 'source':
          first['imageSha256'] = 'f' * 64;
        case 'first':
          first['decisions'][0]['firstEventId']++;
        case 'day':
          first['weekdays'] = [1, 2, 3, 4, 6, 7];
        case 'direction':
          first['direction'] = '出城';
        case 'approval':
          edit['routingEligible'] = true;
        case 'base':
          edit['baseTimetableSha256'] = 'f' * 64;
        case 'minutes':
          first['decisions'][0]['posted']++;
        case 'missing':
          first['decisions'].removeLast();
      }
      expect(
          () => NetworkTimetable.fromJson(
              network, {...payload, 'departureReference': edit}),
          throwsFormatException);
    }
  });
}
