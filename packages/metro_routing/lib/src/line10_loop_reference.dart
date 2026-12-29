import 'dart:convert';

import 'package:crypto/crypto.dart';

import 'candidate_metro_network.dart';
import 'line9_weekend_reference.dart';

/// The two supplements independently pin the same V11 bytes. No schedule
/// accepted by this entry point is eligible for production routing.
Map<String, dynamic> stationClockView(
    Map<String, dynamic> source, CandidateMetroNetwork network) {
  if (!source.containsKey('loopReference')) {
    return source.containsKey('stationReference')
        ? line9WeekendView(source, network)
        : source;
  }
  final base = Map<String, dynamic>.of(source);
  final ref = base.remove('loopReference');
  String hash(Object? value) =>
      sha256.convert(utf8.encode('${jsonEncode(value)}\n')).toString();
  if (ref is! Map<String, dynamic> ||
      ref['schema'] != 'metromind.line10_loop_reference.v1' ||
      ref['lineId'] != 'L10' ||
      ref['asOf'] != '2026-12-29' ||
      ref['sourceId'] != 'bjsubway_line10_station_charts_20261229' ||
      ref['observationMonth'] != '2026-12' ||
      !ref.containsKey('operatorTripId') ||
      ref['operatorTripId'] != null ||
      ref['clockBasis'] != 'posted_departure' ||
      ref['timePrecision'] != 'minute' ||
      !ref.containsKey('serviceMonth') ||
      ref['serviceMonth'] != null ||
      ref['physicalTripIdentity'] != 'not_proven' ||
      ref['arrivalSemantics'] != 'not_proven' ||
      ref['routingEligible'] != false ||
      ref['productionPromotionAllowed'] != false ||
      ref['loopContinuity'] != 'inferred' ||
      ref['licenseStatus'] != 'local_research_pending_review' ||
      ref['peerCommit'] != '17a3c350518d4acc848331bf575179cbe836f035' ||
      ref['peerSha256'] !=
          'c3d359a2d45e930b4b4b58e6ca173ad1847a88e4c162fde5ed2d287e31da8a28' ||
      ref['receiptsSha256'] is! String ||
      !RegExp(r'^[0-9a-f]{64}$').hasMatch(ref['receiptsSha256']) ||
      // Pin the reviewed evidence, including every source key, event and
      // passenger warning. An external bundle cannot supply arbitrary edits.
      hash({
            for (final k in ['change', 'terminalConflicts', 'boundaryIssues'])
              k: ref[k]
          }) !=
          'd59add347809942c46264dfcf28a24b4e1a7cc1b84a97748deff882be153cd07') {
    throw const FormatException('10号线站图补充表与已核验证据不符');
  }
  // The weekend reader has already hashed the complete, unmodified base.
  final hasWeekend = base.containsKey('stationReference');
  final active = hasWeekend ? line9WeekendView(base, network) : base;
  final pin =
      hasWeekend ? base['stationReference']['baseTimetableSha256'] : hash(base);
  if (pin != ref['baseTimetableSha256'] ||
      pin !=
          '78943fddade9899706b7dbd41c260a5e59f4ca4f3748abc2258be85fc5edbbb2') {
    throw const FormatException('10号线站图与 V11 底表不符');
  }
  final change = ref['change'];
  final eid = change['firstEventId'] as int;
  final node = change['node'] as String;
  int originals = 0;
  Map<String, dynamic> apply(Map<String, dynamic> pattern) {
    if (pattern['lineId'] != 'L10') return pattern;
    final limit = pattern['boardLimit'] as int;
    final nodes = pattern['nodes'] as List;
    final runs = <List>[];
    for (final row in (pattern['runs'] as List).cast<List>()) {
      if (row[0] != eid && row[1] != eid) {
        runs.add(row);
        continue;
      }
      final original = row[0] == eid;
      final at = nodes.indexOf(node, original ? 0 : limit);
      if (at <= 0 ||
          (original && at >= limit) ||
          at + 1 >= nodes.length ||
          pattern['direction'] != change['direction'] ||
          pattern['dateGroup'] != change['dateGroup'] ||
          (pattern['passing'] as List).contains(at) ||
          row[at + 2] != change['oldMinute'] ||
          row[at + 1] != change['adjacentMinutes'][0] ||
          row[at + 3] != change['adjacentMinutes'][1]) {
        throw const FormatException('十里河相邻站分钟或日期组不符');
      }
      if (original) originals++;
      runs.add(List<int>.from(row)..[at + 2] = change['newMinute'] as int);
    }
    return {...pattern, 'runs': runs};
  }

  final patterns = (active['patterns'] as List)
      .cast<Map<String, dynamic>>()
      .map(apply)
      .toList();
  final gaps = (active['boardingGaps'] as List).cast<Map>();
  final retired = gaps.where((g) => g['lineId'] == 'L10').toList();
  if (originals != 1 ||
      retired.length != 1 ||
      retired.single['node'] != node ||
      retired.single['sourceKey'] != change['sourceKey'] ||
      jsonEncode(retired.single['firstEventIds']) != '[$eid]') {
    throw const FormatException('十里河事件与待复核记录不符');
  }
  return {
    ...active,
    'patterns': patterns,
    'boardingGaps': [
      for (final g in gaps)
        if (g['lineId'] != 'L10') g
    ],
    'boardingDisputes': [
      ...active['boardingDisputes'] as List,
      ...ref['terminalConflicts'] as List
    ],
  };
}
