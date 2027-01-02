import 'dart:convert';
import 'package:crypto/crypto.dart';

import 'candidate_metro_network.dart';
import 'minute_review.dart';
import 'transfer_reference.dart';

/// An old picture can describe a different service. Attach warnings to
/// boarding positions without replacing any station minutes or trip IDs.
class PlatformEvidence {
  static const pin =
      '7500ff15d6e51de0eb1994bd5793588114222b5a06ea468d78504d0a99d2acaf';
  final warnings = <(String, int), String>{};
  final firsts = <(String, int), String>{};
  final stationNotices = <(String, int), List<String>>{};
  late final String checkedOn;
  late final Map _trial;
  bool _bound = false;
  static String _hm(int m) =>
      '${(m ~/ 60).toString().padLeft(2, "0")}:${(m % 60).toString().padLeft(2, "0")}';

  PlatformEvidence(
      CandidateMetroNetwork network, Map<String, dynamic> data, dynamic ref) {
    if (ref is! Map<String, dynamic> ||
        ref['schema'] != 'metromind.platform_evidence.v1' ||
        ref['minuteReferenceSha256'] != MinuteReview.pin ||
        ref['walkMeasured'] != false ||
        ref['trialDefaultEnabled'] != false ||
        ref['retimed'] != false ||
        ref['productionPromotionAllowed'] != false ||
        ref['routingEligible'] != false ||
        ref['serviceMonth'] != null ||
        sha256.convert(utf8.encode('${jsonEncode(ref)}\n')).toString() != pin) {
      throw const FormatException('站位证据版本或精度不符');
    }
    _trial = ref['walkTrial'] as Map;
    checkedOn = ref['asOf'] as String;
    final runs = <int, (Map, List)>{};
    for (final p in (data['patterns'] as List)
        .cast<Map>()
        .where((p) => p['lineId'] == 'L15')) {
      for (final row in (p['runs'] as List).cast<List>()) {
        runs[row.first as int] = (p, row);
      }
    }
    final pending = <(String, int)>{
      for (final q in (data['boardingGaps'] as List).cast<Map>())
        if (q['lineId'] == 'L15')
          for (final evt in q['firstEventIds'] as List)
            (q['node'] as String, evt as int)
    };
    final perChain = <int, int>{};
    for (final scope in (ref['scopes'] as List).cast<Map>()) {
      final id = scope['node'] as String;
      final station = network.stationById[id];
      if (station?.name != scope['station'] ||
          station?.lineId != 'L15' ||
          scope['dateGroup'] != '双休日' ||
          scope['printedCount'] != 158 ||
          scope['boardingCount'] != 150) {
        throw const FormatException('15号线方向图没有对应站位');
      }
      for (final e in (scope['events'] as List).cast<Map>()) {
        final event = e['firstEventId'] as int;
        final owner = runs[event];
        if (!pending.remove((id, event)) || owner == null)
          throw const FormatException('风险标记越界或重复');
        final (p, row) = owner;
        final nodes = p['nodes'] as List;
        final pos = nodes.indexOf(id);
        if (pos <= 0 ||
            pos >= nodes.length - 1 ||
            nodes[pos - 1] != scope['leftNode'] ||
            nodes[pos + 1] != scope['rightNode'] ||
            p['direction'] != scope['direction'] ||
            p['dateGroup'] != '双休日' ||
            (p['weekdays'] as List).join(',') != '6,7' ||
            (p['routeNames'] as List).singleOrNull != '全程车' ||
            (p['passing'] as List).isNotEmpty ||
            row[pos + 1] != e['leftMinute'] ||
            row[pos + 2] != e['candidate'] ||
            row[pos + 3] != e['rightMinute']) {
          throw const FormatException('15号线邻站关系或发车时刻不符');
        }
        final printed = (e['betweenPrinted'] as List).cast<int>();
        final message = printed.isEmpty
            ? '旧版站图在两邻站分钟之间没有对应印次。'
            : '旧版站图另列 ${_hm(printed.single)}，无法确认同车。';
        warnings[(id, event)] =
            '15号线${station!.name}${p['direction']} ${_hm(e['candidate'])} 为候选。${message}请核对站台显示。';
        perChain[event] = (perChain[event] ?? 0) + 1;
      }
      for (final day in [6, 7]) {
        (stationNotices[(id, day)] ??= []).add(
            '${scope['direction']}站图和相邻站的班次版本有差异（158 班与 150 班），48 个候选分钟待核实。');
      }
    }
    if (pending.isNotEmpty ||
        perChain.length != 96 ||
        perChain.values.any((n) => n != 2)) {
      throw const FormatException('15号线站位核验范围不完整');
    }
    for (final first in (ref['firstBoundaries'] as List).cast<Map>()) {
      final event = first['firstEventId'] as int, id = first['node'] as String;
      final owner = runs[event];
      if (owner == null) throw const FormatException('未定位首班事件');
      final (p, row) = owner;
      final at = (p['nodes'] as List).indexOf(id);
      if (at < 0 ||
          at >= p['boardLimit'] ||
          row[at + 2] != first['minute'] ||
          p['dateGroup'] != first['dateGroup'] ||
          p['direction'] != first['direction'] ||
          (p['routeNames'] as List).singleOrNull != '马泉营出库车' ||
          jsonEncode(p['weekdays']) != jsonEncode(first['weekdays']) ||
          !(data['boundaryReferences'] as List).any((r) =>
              r['node'] == id &&
              r['direction'] == p['direction'] &&
              r['first'] == first['publishedFirst'])) {
        throw const FormatException('首班预警与本站日期组或来源不符');
      }
      final warning = first['message'] as String;
      firsts[(id, event)] = warning;
      for (final day in (p['weekdays'] as List).cast<int>()) {
        (stationNotices[(id, day)] ??= []).add(warning);
      }
    }
  }

  Iterable<ScopedWalk> includeTrial(Iterable<ScopedWalk> variants) sync* {
    for (final base in variants) {
      final row = base.row;
      if (row['fromNode'] != _trial['fromNode'] ||
          row['toNode'] != _trial['toNode']) {
        yield base;
        continue;
      }
      if (_bound ||
          base.scope != WalkScope.both ||
          row['kind'] != 'out_of_station' ||
          row['seconds'] != null ||
          row['basis'] != 'unknown' ||
          row['directionEstimates'] != null ||
          row['topologyStatus'] != 'official_confirmed' ||
          row['directionStatus'] != 'official_confirmed' ||
          jsonEncode(row['sourceRowIds']) != '[219,220]') {
        throw const FormatException('出站方向或原始未知步行记录不匹配');
      }
      _bound = true;
      yield (row: row, scope: WalkScope.manualOnly, days: base.days);
      yield (
        row: {...row, 'directionEstimates': _trial['directionEstimates']},
        scope: WalkScope.directionalTrial,
        days: base.days
      );
    }
  }

  void validate() {
    if (!_bound) throw const FormatException('未找到有向步行参考所属的换乘边');
  }
}
