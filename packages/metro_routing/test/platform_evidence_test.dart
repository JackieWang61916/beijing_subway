import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

void main() {
  Map<String, dynamic> read(String k) =>
      jsonDecode(File('../../apps/mobile/assets/$k.json').readAsStringSync())
          as Map<String, dynamic>;
  final network =
      CandidateMetroNetwork.fromJson(read('beijing_route_candidate'));
  final base = {
    ...read('network_timetable'),
    'stationReference': read('line9_weekend_reference'),
    'loopReference': read('line10_loop_reference'),
    'transferReference': read('network_transfer_reference'),
    'departureReference': read('line13_airport_reference'),
    'minuteReference': read('network_minute_reference')
  };
  final evidence = read('platform_evidence');
  final payload = {...base, 'platformEvidence': evidence};
  final t = NetworkTimetable.fromJson(network, payload);
  CandidateStationGroup at(String s) =>
      network.stationGroups.singleWhere((g) => g.name == s);
  CandidateStationGroup only15(String s) => CandidateStationGroup(
      name: s,
      stations: [at(s).stations.singleWhere((x) => x.lineId == 'L15')]);
  test(
      'all 192 weekend risks are traceable on both days without rewriting a clock',
      () {
    expect(t.hasPlatformEvidence, true);
    var count = 0, unique = 0;
    for (final q in evidence['scopes']) {
      final a = only15(q['station']);
      final b = only15(network.stationById[q['rightNode']]!.name);
      for (final e in q['events']) {
        for (final day in [6, 7]) {
          final plan =
              t.compare(a, b, day, e['candidate'], maxRoutes: 1).single;
          expect(plan.steps.single.firstEventId, e['firstEventId']);
          expect(plan.steps.first.startSeconds, e['candidate'] * 60);
          final alert = plan.boardingWarnings.single;
          expect(alert, contains('15号线'));
          expect(alert, contains(q['station']));
          final old = (e['betweenPrinted'] as List);
          if (old.isEmpty) {
            expect(alert, contains('没有对应印次'));
          } else {
            expect(alert, contains('无法确认同车'));
            unique++;
          }
          expect(
              t
                  .compare(a, b, day, e['candidate'],
                      maxRoutes: 1, avoidDisputedBoardings: true)
                  .any((r) => r.steps.first.firstEventId == e['firstEventId']),
              isFalse);
          count++;
        }
      }
    }
    expect((count, unique), (384, 224));
    final upstream = t
        .compare(only15('北沙滩'), only15('望京'), 6, 673,
            maxRoutes: 1, avoidDisputedBoardings: true)
        .single;
    expect(upstream.steps.first.firstEventId, 167841);
    expect(upstream.boardingWarnings, isEmpty);
  });
  test(
      'the first westbound disagreement stays at Wangjingxi and never becomes a fictitious 05:06 train',
      () {
    for (final d in [1, 5, 6, 7]) {
      final origin = only15('望京西'), dest = only15('关庄');
      final row = t.compare(origin, dest, d, 306, maxRoutes: 1).single;
      expect(row.steps.first.startSeconds, 307 * 60);
      expect(row.boardingWarnings.single, contains('05:06'));
      expect(row.boardingWarnings.single, contains('05:07'));
      final safe = t
          .compare(origin, dest, d, 306,
              maxRoutes: 1, avoidDisputedBoardings: true)
          .single;
      expect(safe.steps.first.startSeconds, greaterThan(307 * 60));
      expect(safe.boardingWarnings, isEmpty);
      final prior = t
          .compare(only15('望京'), dest, d, 303,
              maxRoutes: 1, avoidDisputedBoardings: true)
          .first;
      expect(prior.steps.first.firstEventId, row.steps.first.firstEventId);
      expect(prior.boardingWarnings, isEmpty);
      expect(t.stationWarnings('L15:code:1539', d).join(), contains('05:06'));
      expect(
          t.stationWarnings('L15:code:1539', d).join().contains('158'), d >= 6);
    }
  });
  test(
      'a walking trial requires an explicit request and the exact outgoing tram direction',
      () {
    for (final (s, sec, source) in [('亦创会展中心', 210, 219), ('亦庄同仁', 180, 220)]) {
      for (final from in ['荣京东街', '同济南路']) {
        for (final day in [1, 5, 6, 7]) {
          final a = at(from), b = at(s);
          final ordinary = t.compare(a, b, day, 465).first;
          expect(ordinary.walkSeconds, 300);
          expect(ordinary.hasAssumption, isTrue);
          expect(ordinary.usesDirectionalTrial, isFalse);
          final timed =
              t.compare(a, b, day, 465, useTransferEstimates: true).first;
          expect(timed.walkSeconds, 300);
          final trial = t
              .compare(a, b, day, 465,
                  unknownWalkSeconds: 900,
                  useDirectionalTrial: true,
                  bufferSeconds: 120)
              .first;
          expect(trial.usesDirectionalTrial, isTrue);
          expect(trial.hasAssumption, isTrue);
          expect(trial.walkSeconds, sec);
          final walk = trial.steps.singleWhere((e) => e.isWalk);
          expect(walk.transferType, 'out_of_station');
          expect(walk.sourceRowId, source);
          final budget = trial.transferBudget(walk)!;
          expect(budget.availableSeconds,
              trial.steps.last.startSeconds - walk.startSeconds - 120);
          expect(budget.slackSeconds, trial.steps.last.waitSeconds);
          expect(budget.availableSeconds, sec + budget.slackSeconds);
          expect(trial.transferBudget(trial.steps.last), isNull);
          expect(
              t
                  .frontier(a, b, day, 465, useDirectionalTrial: true)
                  .first
                  .walkSeconds,
              sec);
          final reverse = t
              .compare(b, a, day, 465,
                  useDirectionalTrial: true, unknownWalkSeconds: 480)
              .first;
          expect(reverse.walkSeconds, 480);
          expect(reverse.usesDirectionalTrial, isFalse);
        }
      }
    }
    for (final (x, y) in [('苏庄', '紫草坞'), ('紫草坞', '苏庄')]) {
      final r = t
          .compare(at(x), at(y), 6, 465,
              useDirectionalTrial: true, unknownWalkSeconds: 480)
          .first;
      expect(r.walkSeconds, 480);
      expect(r.steps.singleWhere((s) => s.isWalk).walkBasis, 'unknown');
    }
  });
  test(
      'shared route examples cover first and last trains, trial directions and exact budgets',
      () {
    final cases = jsonDecode(
        File('../../contracts/golden_tests/line15_and_transfers.json')
            .readAsStringSync()) as List;
    expect(cases, hasLength(34));
    for (final q in cases) {
      final options = t.compare(
          at(q['from']), at(q['to']), q['day'], q['minute'],
          maxRoutes: 1,
          bufferSeconds: q['buffer'],
          unknownWalkSeconds: q['unknown'],
          avoidDisputedBoardings: q['avoidDisputed'],
          useDirectionalTrial: q['directionalTrial']);
      expect(options.isNotEmpty, q['reachable'], reason: q.toString());
      if (options.isEmpty) continue;
      final best = options.single;
      expect(best.steps.first.firstEventId, q['firstEventId']);
      expect(best.steps.first.startSeconds, q['depart'] * 60);
      expect(best.endSeconds, q['end'] * 60);
      expect(best.boardingWarnings.isNotEmpty, q['warning']);
      expect(best.walkSeconds, q['walk']);
      expect(best.usesDirectionalTrial, q['trialSeconds'] != null);
      final walk = best.steps.where((s) => s.isWalk).firstOrNull;
      final window = walk == null ? null : best.transferBudget(walk);
      expect(window?.availableSeconds, q['budget']);
      expect(window?.slackSeconds, q['slack']);
    }
  });
  test('a missing or altered bundle never activates a directional estimate',
      () {
    final old = NetworkTimetable.fromJson(network, base);
    expect(old.hasPlatformEvidence, isFalse);
    expect(
        () => old.compare(at('荣京东街'), at('亦庄同仁'), 1, 465,
            useDirectionalTrial: true),
        throwsStateError);
    for (final k in ['minuteReference', 'transferReference']) {
      expect(() => NetworkTimetable.fromJson(network, {...payload}..remove(k)),
          throwsFormatException);
    }
    final altered = read('platform_evidence');
    altered['walkTrial']['directionEstimates'][0]['seconds'] = 0;
    expect(
        () => NetworkTimetable.fromJson(
            network, {...base, 'platformEvidence': altered}),
        throwsFormatException);
    expect(t.compare(at('荣京东街'), at('亦庄同仁'), 1, 465).first.walkSeconds, 300);
  });
}
