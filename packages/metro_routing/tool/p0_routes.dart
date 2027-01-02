// Offline verification entry point. Works with the exact files shipped to Flutter.
import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';

void main(List<String> args) {
  if (args.length != 3) {
    throw ArgumentError(
        'Expected: <asset directory> <requests.json> <result.json>');
  }
  dynamic read(String file) => jsonDecode(File(file).readAsStringSync());
  final network = CandidateMetroNetwork.fromJson(
      read('${args[0]}/beijing_route_candidate.json'));
  final payload =
      read('${args[0]}/network_timetable.json') as Map<String, dynamic>;
  final refFile = File('${args[0]}/line9_weekend_reference.json');
  if (refFile.existsSync()) payload['stationReference'] = read(refFile.path);
  final loopFile = File('${args[0]}/line10_loop_reference.json');
  if (loopFile.existsSync()) payload['loopReference'] = read(loopFile.path);
  final walks = File('${args[0]}/network_transfer_reference.json');
  if (walks.existsSync()) payload['transferReference'] = read(walks.path);
  final departures = File('${args[0]}/line13_airport_reference.json');
  if (departures.existsSync())
    payload['departureReference'] = read(departures.path);
  final minutes = File('${args[0]}/network_minute_reference.json');
  if (minutes.existsSync()) payload['minuteReference'] = read(minutes.path);
  final platform = File('${args[0]}/platform_evidence.json');
  if (platform.existsSync()) payload['platformEvidence'] = read(platform.path);
  final timetable = NetworkTimetable.fromJson(network, payload);
  final groups = network.stationGroups;
  final indices = {for (final (i, g) in groups.indexed) g: i};
  final query = read(args[1]);
  final options = <Map<String, dynamic>>[];
  // An optional platform restriction lets the audit replay an original
  // service even when a parallel line is as fast or faster.
  CandidateStationGroup endpoint(String name, String? line) {
    final group = groups.singleWhere((g) => g.name == name);
    if (line == null) return group;
    final member =
        group.stations.singleWhere((s) => s.lineId == line && s.canBoard);
    return CandidateStationGroup(name: name, stations: [member]);
  }

  for (final row in query['cases']) {
    final a = endpoint(row['from'], row['platformLine']);
    final b = endpoint(row['to'], row['platformLine']);
    final plans = row['frontier'] == true
        ? timetable.frontier(a, b, row['day'], row['minute'],
            bufferSeconds: row['buffer'] ?? 0,
            avoidDisputedBoardings: row['avoidDisputed'] ?? false,
            useTransferEstimates: row['estimates'] ?? false,
            useDirectionalTrial: row['directionalTrial'] ?? false,
            unknownWalkSeconds: row['unknown'] ?? 300)
        : timetable.compare(a, b, row['day'], row['minute'],
            maxRoutes: row['limit'] ?? 3,
            useTransferEstimates: row['estimates'] ?? false,
            useDirectionalTrial: row['directionalTrial'] ?? false,
            bufferSeconds: row['buffer'] ?? 0,
            avoidDisputedBoardings: row['avoidDisputed'] ?? false,
            unknownWalkSeconds: row['unknown'] ?? 300);
    options.add({
      ...row as Map<String, dynamic>,
      'reachable': plans.isNotEmpty,
      'optionCount': plans.length,
      'firstEndSeconds': plans.firstOrNull?.endSeconds,
      'options': [
        for (final plan in plans)
          {
            'elapsed': plan.elapsedSeconds,
            'walk': plan.walkSeconds,
            'transfers': plan.transfers,
            'via': plan.via,
            'assumption': plan.hasAssumption,
            'boardingWarnings': plan.boardingWarnings,
            'steps': [
              for (final s in plan.steps)
                {
                  'line': s.lineId,
                  'direction': s.direction,
                  'from': s.from,
                  'to': s.to,
                  'nodes': s.nodeIds,
                  'start': s.startSeconds,
                  'end': s.endSeconds,
                  'wait': s.waitSeconds,
                  'buffer': s.bufferSeconds,
                  'walkBasis': s.walkBasis,
                  'sourceRow': s.sourceRowId,
                  if (row['showBudget'] == true && s.isWalk) ...{
                    'availableSeconds':
                        plan.transferBudget(s)?.availableSeconds,
                    'slackSeconds': plan.transferBudget(s)?.slackSeconds,
                  },
                  'firstEvent': s.firstEventId,
                  'loopEvent': s.loopContinuationId,
                  if (s.limitedTo != null) 'limitedTo': s.limitedTo,
                  'through': s.through,
                  if (s.posterSource != null) 'posterSource': s.posterSource,
                }
            ]
          }
      ]
    });
  }
  final rows = <Map<String, dynamic>>[];
  for (final day in [1, 5, 6, 7]) {
    for (final minute in query['sweep'] as List) {
      rows.add({
        'day': day,
        'minute': minute,
        'rows': [
          for (final group in groups)
            timetable
                .reachable(group, day, minute as int)
                .map((g) => indices[g]!)
                .toList()
              ..sort()
        ]
      });
    }
  }
  final certificates = <Map<String, dynamic>>[];
  for (final test in query['certify'] as List? ?? const []) {
    final matrix = test['rows'] as List;
    final day = test['day'] as int;
    if (matrix.length != groups.length ||
        jsonEncode(test['names']) !=
            jsonEncode(groups.map((g) => g.name).toList())) {
      throw const FormatException('站点顺序不同，无法验证末班矩阵');
    }
    var checks = 0, searches = 0;
    for (final (i, raw) in matrix.indexed) {
      final row = (raw as List).cast<int?>();
      if (row.length != groups.length || row[i] != null)
        throw const FormatException('末班行无效');
      final probes = <int, List<(int, bool)>>{};
      for (final (j, cutoff) in row.indexed) {
        if (i == j) continue;
        if (cutoff == null || cutoff < 0 || cutoff >= 2879) {
          throw StateError('缺少末班边界 ${groups[i].name} → ${groups[j].name}');
        }
        (probes[cutoff] ??= []).add((j, true));
        (probes[cutoff + 1] ??= []).add((j, false));
      }
      for (final entry in probes.entries) {
        final result = timetable.reachable(groups[i], day, entry.key,
            useTransferEstimates: test['estimates'] ?? false,
            useDirectionalTrial: test['directionalTrial'] ?? false,
            bufferSeconds: test['buffer'] as int,
            unknownWalkSeconds: test['unknown'] as int,
            avoidDisputedBoardings: test['avoidDisputed'] as bool);
        searches++;
        for (final (j, expected) in entry.value) {
          if (result.contains(groups[j]) != expected) {
            throw StateError(
                '${groups[i].name} → ${groups[j].name}, 日组 $day, 分钟 ${entry.key}, 预期 $expected');
          }
          checks++;
        }
      }
    }
    certificates
        .add({'day': day, 'checks': checks, 'forwardSearches': searches});
  }
  File(args[2]).writeAsStringSync(jsonEncode({
    'certificates': certificates,
    'groups': [
      for (final g in groups) {'name': g.name, 'ids': g.stationIds}
    ],
    'cases': options,
    'sweep': rows
  }));
}
