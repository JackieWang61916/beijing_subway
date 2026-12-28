import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

void main() {
  final assets = Directory('../../apps/mobile/assets');
  final input = File('${assets.path}/line9_weekend_reference.json');
  if (!input.existsSync()) {
    test('local Line 9 archive', () {},
        skip: 'Full schedules are not redistributed');
    return;
  }
  dynamic read(String name) =>
      jsonDecode(File('${assets.path}/$name.json').readAsStringSync());
  final network =
      CandidateMetroNetwork.fromJson(read('beijing_route_candidate'));
  final frozen = read('network_timetable') as Map<String, dynamic>;
  final reference = read('line9_weekend_reference') as Map<String, dynamic>;
  final planner = NetworkTimetable.fromJson(
      network, {...frozen, 'stationReference': reference});
  final legacy = NetworkTimetable.fromJson(network, frozen);
  CandidateStationGroup group(String name) =>
      network.stationGroups.singleWhere((g) => g.name == name);
  test(
      'all 7248 departure-day observations can be boarded at the posted minute',
      () {
    var checked = 0;
    for (final day in [6, 7]) {
      for (final direction in reference['directions']) {
        final stations = direction['stations'] as List;
        for (final (i, origin) in stations.indexed) {
          final destination = i + 1 == stations.length
              ? direction['terminal']
              : stations[i + 1];
          final a = group(origin['station']), b = group(destination['station']);
          for (final (rank, m)
              in (origin['minutes'] as List).cast<int>().indexed) {
            final trip = planner
                .compare(a, b, day, m,
                    maxRoutes: 1, avoidDisputedBoardings: true)
                .single;
            final leg = trip.steps.single;
            expect(leg.posterSource, origin['sourceKey']);
            expect(leg.startSeconds, m * 60);
            expect(
                leg.endSeconds,
                (destination['minutes']?[rank] ??
                        (m + destination['offsetMinutes'])) *
                    60);
            checked++;
          }
        }
      }
    }
    expect(checked, 7248);
  }, timeout: const Timeout(Duration(minutes: 3)));
  test(
      'weekday control, missed final connections and zero slack remain explicit',
      () {
    for (final day in [6, 7]) {
      for (final (a, b, cutoff) in [
        ('六里桥东', '潞源', 1324),
        ('龙泽', '阎村东', 1332),
        ('国家图书馆', '阎村东', 1370)
      ]) {
        final first = planner.compare(group(a), group(b), day, cutoff).first;
        expect(first.usesPostedMinutes, isTrue);
        expect(planner.compare(group(a), group(b), day, cutoff + 1), isEmpty);
        expect(
            planner.compare(group(a), group(b), day, cutoff,
                bufferSeconds: 120),
            isEmpty);
      }
      final connection =
          planner.compare(group('龙泽'), group('阎村东'), day, 1332).first;
      expect(connection.noSlackAt, ['国家图书馆', '郭公庄']);
      expect(
          planner
              .compare(group('郭公庄'), group('丰台科技园'), day, 354)
              .first
              .noSlackAt,
          isEmpty);
    }
  });
  for (final row in jsonDecode(
      File('../../contracts/golden_tests/line9_weekend.json')
          .readAsStringSync())) {
    test('weekend ${row["from"]} to ${row["to"]} query ${row["query"]}', () {
      for (final day in [6, 7]) {
        final a = group(row['from']), b = group(row['to']);
        for (final strict in [true, false]) {
          final trip = planner
              .compare(a, b, day, row['query'], avoidDisputedBoardings: strict)
              .first;
          final step = trip.steps.single;
          expect(step.lineId, 'L9');
          expect(step.direction, row['direction']);
          expect(step.startSeconds, row['departure'] * 60);
          expect(step.endSeconds, row['end'] * 60);
          expect(trip.boardingWarnings, isEmpty);
          expect(step.firstEventId, greaterThan(3090000));
        }
      }
    });
  }

  test('all non-weekend and through patterns remain separate', () {
    for (final day in [1, 2, 3, 4, 5]) {
      for (final (a, b, m) in [
        ('阎村东', '国家图书馆', 439),
        ('郭公庄', '丰台科技园', 356),
        ('国家图书馆', '阎村东', 1021)
      ]) {
        final old = legacy.compare(group(a), group(b), day, m).first;
        final fresh = planner.compare(group(a), group(b), day, m).first;
        expect(fresh.steps.map((s) => s.firstEventId),
            old.steps.map((s) => s.firstEventId));
        expect(fresh.endSeconds, old.endSeconds);
      }
    }
    final a = group('郭公庄'), b = group('丰台科技园');
    expect(legacy.compare(a, b, 6, 356).first.boardingWarnings, isNotEmpty);
    expect(planner.compare(a, b, 6, 356).first.boardingWarnings, isEmpty);
    expect(frozen, read('network_timetable'));
    expect(
        planner
            .compare(group('阎村东'), group('紫草坞'), 6, 1350)
            .first
            .boardingWarnings,
        isNotEmpty);
  });
  test('reject incomplete, stale, unverified and mistimed supplements', () {
    for (final field in [
      'date',
      'day',
      'node',
      'order',
      'hash',
      'clock',
      'terminal',
      'claim',
      'source'
    ]) {
      final copy = read('line9_weekend_reference');
      final dr = copy['directions'][0];
      final station = dr['stations'][0];
      switch (field) {
        case 'date':
          copy['serviceMonth'] = '2026-12';
          break;
        case 'day':
          copy['weekdays'] = [5];
          break;
        case 'node':
          station['node'] = 'L1-BT:code:103';
          break;
        case 'order':
          dr['stations'].removeLast();
          break;
        case 'hash':
          copy['baseTimetableSha256'] = '0' * 64;
          break;
        case 'clock':
          station['minutes'][1]++;
          break;
        case 'terminal':
          dr['terminal']['offsetMinutes'] = 0;
          break;
        case 'claim':
          copy['routingEligible'] = true;
          break;
        case 'source':
          station['imageSha256'] = 'oops';
          break;
      }
      expect(
          () => NetworkTimetable.fromJson(
              network, {...frozen, 'stationReference': copy}),
          throwsFormatException,
          reason: field);
    }
  });
}
