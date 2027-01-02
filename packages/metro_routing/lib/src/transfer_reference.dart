import 'dart:convert';

import 'package:crypto/crypto.dart';

/// Time-limited walking options are separate from station access rules.
/// They are never enabled by loading a bundle.
enum WalkScope { both, regular, optional, manualOnly, directionalTrial }

typedef ScopedWalk = ({
  Map<String, dynamic> row,
  WalkScope scope,
  List<int>? days
});

class TransferReference {
  final _edits = <(String, String), Map>{};
  TransferReference(Map<String, dynamic> base, dynamic profile) {
    String hash(Object? v) =>
        sha256.convert(utf8.encode('${jsonEncode(v)}\n')).toString();
    if (profile is! Map<String, dynamic> ||
        profile['schema'] != 'metromind.transfer_reference.v1' ||
        profile['measured'] != false ||
        profile['defaultEnabled'] != false ||
        profile['routingEligible'] != false ||
        profile['productionPromotionAllowed'] != false ||
        hash(profile) !=
            '61f28428b035ed1b29f22e4f66e4340cdc1e6688b6bbfd2c47d7dd7bf5a1115b') {
      throw const FormatException('换乘估值与复核资料不符');
    }
    // The corresponding schedule reader already verifies its V11 digest.
    final digest = base['loopReference']?['baseTimetableSha256'] ??
        base['stationReference']?['baseTimetableSha256'] ??
        hash(base);
    if (digest != profile['baseTimetableSha256']) {
      throw const FormatException('换乘估值与时刻底表不符');
    }
    for (final e in (profile['entries'] as List).cast<Map>()) {
      _edits[(e['fromNode'] as String, e['toNode'] as String)] = e;
    }
  }

  Iterable<ScopedWalk> forEdge(Map<String, dynamic> edge) sync* {
    final rule =
        _edits.remove((edge['fromNode'] as String, edge['toNode'] as String));
    if (rule == null) {
      yield (row: edge, scope: WalkScope.both, days: null);
      return;
    }
    if (edge['seconds'] == null || edge['seconds'] != rule['baseSeconds']) {
      throw const FormatException('缺少原始换乘时长，不能使用分时估值');
    }
    final timed = rule['kind'] == 'time_limited';
    yield (
      row: edge,
      scope: timed ? WalkScope.both : WalkScope.regular,
      days: null
    );
    final edit = {
      ...edge,
      'seconds': rule['seconds'],
      'sourceRowId': rule['sourceRowId']
    };
    if (!timed) {
      edit.remove('directionEstimates');
      if (rule.containsKey('directionEstimates'))
        edit['directionEstimates'] = rule['directionEstimates'];
      edit['basis'] = rule['reverse'] == true
          ? 'updated_reverse_estimate'
          : 'updated_estimate';
      yield (row: edit, scope: WalkScope.optional, days: null);
      return;
    }
    for (final range in rule['intervals'] as List) {
      final windows = <Map>[];
      for (final w
          in (edge['entryWindows'] as List? ?? const [{}]).cast<Map>()) {
        final gateOpen = w['startMinute'] as int? ?? 0;
        final gateClose = w['endMinute'] as int? ?? 2880;
        final start = range['startMinute'] as int;
        final end = range['endMinute'] as int;
        final open = gateOpen > start ? gateOpen : start;
        final close = gateClose < end ? gateClose : end;
        if (open < close)
          windows.add({...w, 'startMinute': open, 'endMinute': close});
      }
      if (windows.isNotEmpty) {
        yield (
          row: {
            ...edit,
            'entryWindows': windows,
            'basis': 'time_limited_estimate'
          },
          scope: WalkScope.optional,
          days: List<int>.from(range['weekdays'] as List)
        );
      }
    }
  }

  void validate() {
    if (_edits.isNotEmpty) throw const FormatException('缺少相应的换乘方向');
  }
}
