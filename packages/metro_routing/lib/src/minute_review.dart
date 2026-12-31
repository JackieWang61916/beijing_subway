import 'dart:convert';

import 'package:crypto/crypto.dart';

import 'candidate_metro_network.dart';

/// Last layer over the four reviewed research supplements. Always validates
/// the original boarding positions before copying any clocks into the view.
class MinuteReview {
  static const pin =
      'f8f59051d0ff277b77d93e870d9780bc925b59e155a75c41b9f9fae71112a21e';
  static String _digest(String value) =>
      sha256.convert(utf8.encode(value)).toString();
  static bool _equal(Object? a, Object? b) => jsonEncode(a) == jsonEncode(b);
  final evidence = <(int, int), ({String key, String label})>{};
  final messages = <(String, int), List<String>>{};
  late final Map<String, dynamic> data;
  late final String checkedOn;

  MinuteReview(
      CandidateMetroNetwork network, Map<String, dynamic> active, dynamic ref) {
    if (ref is! Map<String, dynamic> ||
        ref['schema'] != 'metromind.network_minute_reference.v1' ||
        ref['clockBasis'] != 'posted_departure' ||
        ref['timePrecision'] != 'minute' ||
        ref['serviceMonth'] != null ||
        ref['operatorTripId'] != null ||
        ref['physicalTripIdentity'] != 'not_proven' ||
        ref['arrivalSemantics'] != 'not_proven' ||
        ref['walkingSecondsConfirmed'] != false ||
        ref['productionPromotionAllowed'] != false ||
        ref['routingEligible'] != false ||
        _digest('${jsonEncode(ref)}\n') != pin) {
      throw const FormatException('全网发车分钟补充资料校验失败');
    }
    checkedOn = ref['asOf'] as String;
    final notices = (active['boardingGaps'] as List).cast<Map>();
    final bySource = {for (final gap in notices) gap['sourceKey']: gap};
    final pending = <int, List<(Map, Map)>>{};
    final remaining = <Map>[];
    final lineNames = {for (final l in network.lines) l.id: l.name};
    for (final station in (ref['stations'] as List).cast<Map>()) {
      final id = station['node'] as String;
      final key = station['sourceKey'] as String;
      final gap = bySource.remove(key);
      final row = network.stationById[id];
      if (gap == null ||
          row?.name != station['station'] ||
          row?.lineId != station['lineId'] ||
          ['lineId', 'node', 'direction', 'dateGroup']
              .any((k) => gap[k] != station[k])) {
        throw const FormatException('分钟补充表与上车站位不符');
      }
      final original = <List<int>>[];
      final held = <int>[];
      final changes = <int>[];
      for (final edit in (station['decisions'] as List).cast<Map>()) {
        final eid = edit['firstEventId'] as int;
        if (edit['flagged'] == true)
          original.add([eid, edit['previous'] as int]);
        if (edit['disposition'] == 'use_departure') {
          (pending[eid] ??= []).add((station, edit));
          changes.add(edit['posted'] as int);
        } else {
          held.add(eid);
        }
      }
      original.sort((a, b) => a.first.compareTo(b.first));
      if (!_equal(gap['firstEventIds'], [for (final p in original) p.first]) ||
          gap['eventMinutesSha256'] != _digest(jsonEncode(original))) {
        throw const FormatException('已复核的发车记录与原始预警不一致');
      }
      if (held.isNotEmpty) {
        if (station['lineId'] != 'L13' || !_equal(gap['firstEventIds'], held)) {
          throw const FormatException('首末班冲突状态不符');
        }
        remaining.add(gap);
      }
      if (changes.isNotEmpty) {
        final text =
            '${station['direction']} ${changes.map(_clock).join('、')} 按站图发车分钟试算。';
        for (final day in (station['weekdays'] as List).cast<int>()) {
          (messages[(id, day)] ??= []).add(text);
        }
      }
    }
    if (bySource.isNotEmpty || notices.length != 24 || remaining.length != 2) {
      throw const FormatException('原始上车预警范围已变化');
    }
    final copies = <List<Object>>[];
    final used = <(String, int)>{};
    final patterns = <Map<String, dynamic>>[];
    for (final p in (active['patterns'] as List).cast<Map<String, dynamic>>()) {
      final rows = <List>[];
      final limit = p['boardLimit'] as int;
      final nodes = p['nodes'] as List;
      for (final raw in (p['runs'] as List).cast<List>()) {
        List? replacement;
        for (var role = 0; role < 2; role++) {
          final edits = pending[raw[role]];
          if (edits == null) continue;
          for (final (station, item) in edits) {
            final passenger = role == 0;
            final id = station['node'] as String;
            final pos = (item['position'] as int) + (passenger ? 0 : limit);
            if (pos < 0 ||
                pos >= nodes.length - 1 ||
                nodes[pos] != id ||
                nodes[pos + 1] != item['nextNode'] ||
                (passenger && pos >= limit) ||
                (!passenger && p['lineId'] != 'L2') ||
                (p['passing'] as List).contains(pos) ||
                (passenger && !_equal(p['routeNames'], item['routeNames'])) ||
                ['lineId', 'direction', 'dateGroup', 'weekdays']
                    .any((k) => !_equal(p[k], station[k])) ||
                raw[pos + 2] != item['previous']) {
              throw const FormatException('发车站序、日期或交路有误');
            }
            if (passenger) {
              if (!used.add((id, raw.first as int)))
                throw const FormatException('重复套用发车分钟');
            } else {
              copies.add([raw.first as int, raw[1] as int, id]);
            }
            (replacement ??= List<int>.from(raw))[pos + 2] = item['posted'];
            evidence[(raw.first as int, pos)] = (
              key: station['sourceKey'] as String,
              label: '${lineNames[p['lineId']]}${station['station']}'
            );
          }
        }
        rows.add(replacement ?? raw);
      }
      patterns.add({...p, 'runs': rows});
    }
    if (used.length != 28 ||
        copies.length != 3 ||
        !copies.every((pair) =>
            (ref['loopCopies'] as List).any((r) => _equal(r, pair)))) {
      throw const FormatException('未完整覆盖发车位置或跨环线复制区间');
    }
    _restrictTail(patterns, ref['turnback'] as Map);
    _addCautions(network, patterns, ref, remaining);
    final matched = List.of(ref['matchedBoundaries'] as List);
    final bounds = <Map>[];
    for (final boundary in (active['boundaryReferences'] as List).cast<Map>()) {
      final at = matched.indexWhere((r) => _equal(r, boundary));
      if (at >= 0) {
        matched.removeAt(at);
        bounds.add({...boundary, 'status': 'match'});
      } else {
        bounds.add(boundary);
      }
    }
    if (matched.isNotEmpty) throw const FormatException('未匹配首末车站位');
    final links = List.of(active['throughServices'] as List);
    final waiting = {
      for (final r in active['withheldThroughServices']) r['firstEventId']: r
    };
    for (final pair in ref['connections']) {
      final candidate = waiting.remove(pair['firstEventId']);
      final old = (candidate?['conflicts'] as List?)?.singleOrNull;
      if (candidate == null ||
          candidate['status'] != 'withheld_station_minute_conflict' ||
          candidate['nextEventId'] != pair['nextEventId'] ||
          candidate['seamMinute'] != pair['seamMinute'] ||
          old == null ||
          old['eventId'] != pair['conflictEventId'] ||
          old['sourceKey'] != pair['sourceKey'] ||
          old['node'] != pair['node'] ||
          old['chartMinute'] != pair['posted'] ||
          !used.contains((pair['node'], pair['firstEventId']))) {
        throw const FormatException('贯通站图与郭公庄接续不一致');
      }
      links.add({...candidate as Map, 'status': 'poster_matched_candidate'}
        ..remove('conflicts'));
    }
    if (links.length != 18 || waiting.isNotEmpty) {
      throw const FormatException('房山线与9号线跨线车数量不符');
    }
    data = {
      ...active,
      'patterns': patterns,
      'boardingGaps': remaining,
      'boundaryReferences': bounds,
      'throughServices': links,
      'withheldThroughServices': []
    };
  }

  void _restrictTail(List<Map<String, dynamic>> patterns, Map decision) {
    final eid = decision['firstEventId'] as int;
    final nodes = (decision['originalNodes'] as List).cast<String>();
    final legs = patterns.where((p) =>
        p['lineId'] == decision['lineId'] &&
        p['dateGroup'] == decision['dateGroup'] &&
        p['direction'] == decision['direction'] &&
        (p['passing'] as List).isEmpty &&
        _equal(p['weekdays'], [1, 2, 3, 4, 5]));
    final source = legs
        .where((p) =>
            _equal(p['routeNames'], ['新宫小交路']) && _equal(p['nodes'], nodes))
        .singleOrNull;
    final target = legs
        .where((p) =>
            _equal(p['routeNames'], ['公益西桥回库车']) &&
            _equal(p['nodes'], nodes.sublist(0, nodes.length - 1)))
        .singleOrNull;
    if (source == null ||
        target == null ||
        source['boardLimit'] != nodes.length ||
        target['boardLimit'] != nodes.length - 1 ||
        decision['retimed'] != false ||
        decision['physicalTripConfirmed'] != false ||
        decision['status'] != 'withhold_unproven_tail' ||
        !_equal(nodes.sublist(nodes.length - 3), [
          decision['lastBoardableNode'],
          decision['retainedTerminal'],
          decision['heldTerminal']
        ])) {
      throw const FormatException('公益西桥待核尾段与乘车范围不符');
    }
    final rows = source['runs'] as List;
    final original =
        rows.cast<List>().where((r) => r.first == eid).singleOrNull;
    if (original == null ||
        original[1] != 0 ||
        rows.length < 2 ||
        _digest(jsonEncode(original)) != decision['originalRunSha256']) {
      throw const FormatException('短交路原始时刻或事件不符');
    }
    // Both lists belong to this projection. Keep the input fixture immutable.
    rows.remove(original);
    final shortened = List<int>.from(original.take(original.length - 1));
    (target['runs'] as List)
      ..add(shortened)
      ..sort((a, b) => (a[2] as int).compareTo(b[2] as int));
    for (final id in [
      ...decision['conflictingMarkers'] as List,
      decision['retainedTerminal']
    ]) {
      for (final day in (target['weekdays'] as List).cast<int>()) {
        (messages[(id as String, day)] ??= [])
            .add('安河桥北 20:13 这班车的终点标记有出入，仅试算至公益西桥。');
      }
    }
  }

  void _addCautions(CandidateMetroNetwork network,
      List<Map<String, dynamic>> patterns, Map ref, List<Map> remaining) {
    for (final gap in (ref['additionalCautions'] as List).cast<Map>()) {
      final id = gap['node'] as String;
      final ids = (gap['firstEventIds'] as List).cast<int>().toSet();
      final values = <List<int>>[];
      final days = <int>{};
      for (final p in patterns) {
        if (p['lineId'] != gap['lineId'] ||
            p['direction'] != gap['direction'] ||
            p['dateGroup'] != gap['dateGroup']) continue;
        final nodes = p['nodes'] as List;
        final at = nodes.indexOf(id);
        if (at < 0 ||
            at >= nodes.length - 1 ||
            at >= p['boardLimit'] ||
            (p['passing'] as List).contains(at)) continue;
        for (final r in (p['runs'] as List).cast<List>()) {
          if (ids.contains(r.first)) {
            values.add([r.first as int, r[at + 2] as int]);
            days.addAll((p['weekdays'] as List).cast<int>());
          }
        }
      }
      values.sort((a, b) => a.first.compareTo(b.first));
      if (values.isEmpty ||
          !_equal(
              gap['firstEventIds'], [for (final row in values) row.first]) ||
          _digest(jsonEncode(values)) != gap['eventMinutesSha256']) {
        throw const FormatException('补充上车风险与原始班次、站序或时钟不符');
      }
      final reason = switch (gap['category']) {
        'weekend_poster_version' => '站图和相邻站的班次版本有差异',
        'dwell_supplement_scope' => '待避附表的停靠分钟与发车分钟口径不同',
        'printed_minute_conflict' => '个别发车分钟与站图有出入',
        _ => throw const FormatException('未知的上车风险类型'),
      };
      for (final day in days) {
        (messages[(id, day)] ??= []).add('${gap['direction']}$reason，请核对站台显示。');
      }
      remaining.add(gap);
    }
    final unverified =
        (ref['withoutStationCharts'] as List).cast<String>().toSet();
    for (final station in network.stations) {
      if (!unverified.contains(station.lineId)) continue;
      for (var day = 1; day <= 7; day++) {
        (messages[(station.id, day)] ??= []).add('暂缺运营方逐站图，发车分钟来自离线候选表。');
      }
    }
  }

  static String _clock(int minute) =>
      '${(minute ~/ 60).toString().padLeft(2, '0')}:${(minute % 60).toString().padLeft(2, '0')}';
}
