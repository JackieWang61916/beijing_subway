import 'dart:convert';

import 'package:crypto/crypto.dart';

import 'candidate_metro_network.dart';

/// Line 13 eastbound and Airport Express city-bound station departures.
/// A single train row can carry evidence for both T2 and Sanyuanqiao.
/// No outbound terminal or physical train identifier is inferred.
class DepartureReview {
  final sources = <int, Map<String, String>>{};
  final held = <(String, int), String>{};
  final messages = <(String, int), List<String>>{};
  final boundaries = <(String, int),
      List<({String label, int summary, int posted, String warning})>>{};
  late final String checkedOn;
  late final Map<String, dynamic> data;

  static String _hash(String value) =>
      sha256.convert(utf8.encode(value)).toString();
  static String _clock(int minute) =>
      '${(minute ~/ 60).toString().padLeft(2, '0')}:${(minute % 60).toString().padLeft(2, '0')}';

  DepartureReview(CandidateMetroNetwork network, Map<String, dynamic> base,
      Map<String, dynamic> active, dynamic reference) {
    if (reference is! Map<String, dynamic> ||
        reference['schema'] != 'metromind.line13_airport_reference.v1' ||
        reference['timePrecision'] != 'minute' ||
        reference['clockBasis'] != 'posted_departure' ||
        reference['serviceMonth'] != null ||
        reference['operatorTripId'] != null ||
        reference['physicalTripIdentity'] != 'not_proven' ||
        reference['arrivalSemantics'] != 'not_proven' ||
        reference['outboundTerminalChanged'] != false ||
        reference['routingEligible'] != false ||
        reference['productionPromotionAllowed'] != false ||
        _hash('${jsonEncode(reference)}\n') !=
            'fd0ff7092388ef3b81ce94782f5a83444482ddc9411bf22b599807ed0081440d') {
      throw const FormatException('13号线与首都机场线发车资料未通过核验');
    }
    // Previously applied readers validated these pins against the original
    // V11 bytes. An isolated supplement must verify the base for itself.
    final pin = base['loopReference']?['baseTimetableSha256'] ??
        base['stationReference']?['baseTimetableSha256'] ??
        _hash('${jsonEncode(base)}\n');
    if (reference['baseTimetableSha256'] != pin) {
      throw const FormatException('发车分钟与时刻底表不匹配');
    }
    checkedOn = reference['asOf'] as String;
    final byEvent = <int, List<(Map, Map)>>{};
    final previous = (active['boardingGaps'] as List).cast<Map>();
    final indexed = {for (final g in previous) g['sourceKey']: g};
    final retired = <String>{};
    final retained = <Map<String, dynamic>>[];
    for (final scope in (reference['stations'] as List).cast<Map>()) {
      final id = scope['node'] as String;
      final file = scope['sourceKey'] as String;
      final station = network.stationById[id];
      final gap = indexed[file];
      if (station?.name != scope['station'] ||
          station?.lineId != scope['lineId'] ||
          gap == null ||
          !retired.add(file) ||
          ['node', 'lineId', 'dateGroup', 'direction']
              .any((k) => scope[k] != gap[k])) {
        throw const FormatException('发车站位、方向、日期组或原始提示错误');
      }
      final original = <List<int>>[];
      final pending = <List<int>>[];
      final discrepancies =
          <({String label, int summary, int posted, String warning})>[];
      for (final item in (scope['decisions'] as List).cast<Map>()) {
        final eid = item['firstEventId'] as int;
        final before = item['previous'] as int;
        final printed = item['posted'] as int;
        original.add([eid, before]);
        (byEvent[eid] ??= []).add((scope, item));
        if (item['disposition'] == 'use_departure') {
          (sources[eid] ??= {})[id] = file;
        } else {
          pending.add([eid, before]);
          final value = switch (item['disposition']) {
            'hold_first' => '首班',
            'hold_full_last' => '东直门末班',
            'hold_short_last' => '霍营末班',
            _ => throw const FormatException('未知的首末班冲突类型'),
          };
          final warning =
              '西直门东行$value，官网汇总 ${_clock(before)}，站图 ${_clock(printed)}。按较早时刻试算，请提前到站。';
          held[(id, eid)] = warning;
          discrepancies.add((
            label: value,
            summary: before,
            posted: printed,
            warning: warning
          ));
        }
      }
      original.sort((a, b) => a.first.compareTo(b.first));
      if (jsonEncode(gap['firstEventIds']) !=
              jsonEncode([for (final row in original) row.first]) ||
          gap['eventMinutesSha256'] != _hash(jsonEncode(original))) {
        throw const FormatException('原始预警与发车记录不一致');
      }
      if (pending.isNotEmpty) {
        pending.sort((a, b) => a.first.compareTo(b.first));
        retained.add({
          ...gap.cast<String, dynamic>(),
          'firstEventIds': [for (final row in pending) row.first],
          'eventMinutesSha256': _hash(jsonEncode(pending))
        });
      }
      for (final day in (scope['weekdays'] as List).cast<int>()) {
        if (discrepancies.isNotEmpty) {
          boundaries[(id, day)] = List.unmodifiable(discrepancies);
        } else {
          final label = scope['dateGroup'] == '星期五' ? '周五' : '周一至周四及周末';
          (messages[(id, day)] ??= []).add('进城按$label站图发车分钟试算。到站时间为估算。');
        }
      }
    }
    Map<String, dynamic> modify(Map<String, dynamic> p) {
      if (p['lineId'] != 'L13' && p['lineId'] != 'CAE') return p;
      final nodes = p['nodes'] as List;
      final rows = <List>[];
      for (final raw in (p['runs'] as List).cast<List>()) {
        final corrections = byEvent.remove(raw.first);
        if (corrections == null) {
          rows.add(raw);
          continue;
        }
        final row = List<int>.from(raw);
        final airport = p['lineId'] == 'CAE';
        if (corrections.length != (airport ? 2 : 1))
          throw const FormatException('发车对照不完整');
        for (final (scope, item) in corrections) {
          final at = nodes.indexOf(scope['node']);
          if (p['lineId'] != scope['lineId'] ||
              p['direction'] != scope['direction'] ||
              p['dateGroup'] != scope['dateGroup'] ||
              jsonEncode(p['weekdays']) != jsonEncode(scope['weekdays']) ||
              (p['routeNames'] as List).singleOrNull != item['route'] ||
              (airport
                  ? (p['direction'] != '进城' || (at != 1 && at != 2))
                  : (p['direction'] != '东行' || at != 0)) ||
              at >= nodes.length - 1 ||
              at >= p['boardLimit'] ||
              (p['passing'] as List).contains(at) ||
              row[at + 2] != item['previous']) {
            throw const FormatException('发车乘降范围或班次序号不符');
          }
          if (item['disposition'] == 'use_departure')
            row[at + 2] = item['posted'] as int;
        }
        rows.add(row);
      }
      return {...p, 'runs': rows};
    }

    final patterns = (active['patterns'] as List)
        .cast<Map<String, dynamic>>()
        .map(modify)
        .toList();
    if (byEvent.isNotEmpty || sources.length != 337 || held.length != 6) {
      throw const FormatException('未完整应用经核对的发车分钟');
    }
    data = {
      ...active,
      'patterns': patterns,
      'boardingGaps': [
        for (final gap in previous)
          if (!retired.contains(gap['sourceKey'])) gap,
        ...retained
      ]
    };
  }
}
