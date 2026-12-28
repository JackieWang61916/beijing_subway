import 'dart:convert';

import 'package:crypto/crypto.dart';

import 'candidate_metro_network.dart';

/// The source layer only contains boarding clocks. We create a separate
/// non-overtaking trial for Saturday/Sunday. No V6 event is reassigned.
Map<String, dynamic> line9WeekendView(
    Map<String, dynamic> source, CandidateMetroNetwork network) {
  final base = Map<String, dynamic>.of(source);
  final ref = base.remove('stationReference');
  if (ref is! Map<String, dynamic>) throw const FormatException('9号线站图无效');
  String hash(String text) => sha256.convert(utf8.encode(text)).toString();
  bool fingerprint(dynamic value) =>
      value is String && RegExp(r'^[a-f0-9]{64}$').hasMatch(value);
  if (ref['schema'] != 'metromind.line9_weekend_reference.v1' ||
      ref['lineId'] != 'L9' ||
      ref['dateGroup'] != '双休日' ||
      jsonEncode(ref['weekdays']) != '[6,7]' ||
      ref['timePrecision'] != 'minute' ||
      ref['timeBasis'] != 'posted_departure' ||
      ref['peerCommit'] != '4a2dcec6f3a7f74e781a26691f22a65d3e1ede1f' ||
      ref['sourceId'] != 'bjsubway_line9_station_charts_20261227' ||
      ref['evidenceLevel'] != 'published_station_minutes' ||
      ref['licenseStatus'] !=
          'publicly_viewable_reuse_permission_pending_review' ||
      ref['physicalTripIdentity'] != 'not_proven' ||
      !ref.containsKey('serviceMonth') ||
      !ref.containsKey('operatorTripId') ||
      ref['serviceMonth'] != null ||
      ref['operatorTripId'] != null ||
      ref['productionPromotionAllowed'] != false ||
      ref['routingEligible'] != false ||
      ref['checkedOn'] != '2026-12-27' ||
      ref['checkedOn'] != base['asOf'] ||
      ref['observationMonth'] != '2026-12' ||
      !fingerprint(ref['peerSha256']) ||
      !fingerprint(ref['receiptsSha256']) ||
      ref['baseTimetableSha256'] != hash('${jsonEncode(base)}\n')) {
    throw const FormatException('9号线站图与时刻底表版本或精度不符');
  }
  bool applies(Map p) => p['lineId'] == 'L9' && p['dateGroup'] == '双休日';
  final patterns = (base['patterns'] as List).cast<Map<String, dynamic>>();
  final ids = {
    for (final p in patterns)
      for (final run in p['runs'] as List) run[0] as int
  };
  final selected = patterns.where(applies).toList();
  final directions = ref['directions'];
  if (selected.length != 2 || directions is! List || directions.length != 2) {
    throw const FormatException('9号线缺少完整双向资料');
  }
  final replacements = <String, Map<String, dynamic>>{};
  final sources = <String>{};
  for (final p in selected) {
    final dr = p['direction'] as String;
    final north = dr == '北行';
    final namespace = north ? 3090000 : 3093000;
    final matched = directions.where((d) => d is Map && d['direction'] == dr);
    if ((!north && dr != '南行') ||
        replacements.containsKey(dr) ||
        matched.length != 1 ||
        jsonEncode(p['weekdays']) != '[6,7]' ||
        jsonEncode(p['routeNames']) != '["全程车"]' ||
        p['boardLimit'] != 13 ||
        (p['passing'] as List).isNotEmpty ||
        (p['nodes'] as List).length != 13 ||
        (p['runs'] as List).length != 151) {
      throw const FormatException('9号线双休日交路不符');
    }
    final sheet = matched.single as Map;
    final end = sheet['terminal'];
    final stations = sheet['stations'];
    final offset = north ? 2 : 3;
    if (stations is! List ||
        stations.length != 12 ||
        end is! Map ||
        end['node'] != p['nodes'].last ||
        end['boarding'] != false ||
        end['offsetMinutes'] != offset ||
        end['station'] != (north ? '国家图书馆' : '郭公庄') ||
        network.stationById[end['node']]?.name != end['station'] ||
        end['basis'] != 'peer_derived_terminal_estimate' ||
        sheet['namespace'] != namespace) {
      throw const FormatException('9号线终点估算字段不符');
    }
    final columns = <List<int>>[];
    final keys = <String>[];
    for (final (i, station) in stations.indexed) {
      if (station is! Map) throw const FormatException('9号线站图缺失');
      final key = station['sourceKey'];
      final minutes = station['minutes'];
      if (station['node'] != p['nodes'][i] ||
          network.stationById[station['node']]?.name != station['station'] ||
          key is! String ||
          !RegExp(r'^images/[0-9]+\.jpg$').hasMatch(key) ||
          !sources.add(key) ||
          !fingerprint(station['imageSha256']) ||
          minutes is! List ||
          minutes.length != 151 ||
          minutes.any((x) => x is! int || x < 0 || x >= 1440) ||
          minutes.first != p['runs'].first[i + 2] ||
          minutes.last != p['runs'].last[i + 2] ||
          minutes.first != station['first'] ||
          minutes.last != station['last'] ||
          hash(jsonEncode(minutes)) != station['minutesSha256']) {
        throw const FormatException('9号线站图摘要、站序或首末车范围不符');
      }
      final values = minutes.cast<int>();
      for (var j = 1; j < values.length; j++) {
        if (values[j] <= values[j - 1])
          throw const FormatException('9号线发车分钟不递增');
      }
      columns.add(values);
      keys.add(key);
    }
    final runs = <List<int>>[];
    for (var j = 0; j < 151; j++) {
      final id = namespace + columns.first[j];
      if (!ids.add(id)) throw const FormatException('站图事件编号冲突');
      runs.add(
          [id, 0, for (final c in columns) c[j], columns.last[j] + offset]);
    }
    // The regular pattern parser still enforces strictly increasing stops.
    replacements[dr] = {...p, 'runs': runs, 'posterKeys': keys};
  }
  base['patterns'] = [
    for (final p in patterns)
      if (applies(p)) replacements[p['direction']]! else p
  ];
  base['boardingGaps'] = [
    for (final r in base['boardingGaps'] as List)
      if (!applies(r as Map)) r
  ];
  return base;
}
