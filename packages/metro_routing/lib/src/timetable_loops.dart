part of 'network_timetable.dart';

/// Loop suffixes are exact *copies* of an original pattern prefix. They may
/// be used by a rider already on board, never to create additional departures.
class _LoopJoins {
  final _originals = <int, ({_Pattern pattern, List<int> run, String scope})>{};
  final _joins = <int, ({_Pattern pattern, List<int> run, String scope})>{};
  final _allIds = <int>{};

  void add(CandidateMetroNetwork network, String line, Map source, _Pattern p) {
    final loop = line == 'L2' || line == 'L10';
    final n = p.boardLimit;
    if (loop) {
      final route = (source['routeNames'] as List?)?.singleOrNull;
      final first = network.stationById[p.nodes.first]!.name;
      final last = network.stationById[p.nodes[n - 1]]!.name;
      final days = (source['weekdays'] as List).join(',');
      final group = source['dateGroup'];
      if (route is! String ||
          source['lineId'] != line ||
          p.passing.isNotEmpty ||
          !const ['内环', '外环'].contains(p.direction) ||
          !((group == '工作日' && days == '1,2,3,4,5') ||
              (group == '双休日' && days == '6,7')) ||
          p.nodes.take(n).toSet().length != n ||
          (route.endsWith('回库车')
              ? (route != '${last}回库车' || p.nodes.length != n)
              : (p.nodes.length == n ||
                  (route != '环行' &&
                      route != '${first}出库车' &&
                      route != '${first}始发空车')))) {
        throw const FormatException('环线始发、回库、方向或日期不符');
      }
    }
    final scope =
        '$line/${p.direction}/${source['dateGroup']}/${source['weekdays']}';
    for (final r in p.rows) {
      if (!_allIds.add(r.first) || r[1] < 0 || (!loop && r[1] != 0)) {
        throw const FormatException('班次编号重复或接续范围无效');
      }
      if (!loop) continue;
      final part = (pattern: p, run: r, scope: scope);
      _originals[r.first] = part;
      if (r[1] == 0) {
        p.terminalEvents.add(r.first);
        continue;
      }
      final gap = r[n + 2] - r[n + 1];
      if (_joins.containsKey(r[1]) || (line == 'L10' && (gap < 2 || gap > 8))) {
        throw const FormatException('环线首尾重复配对或间隔异常');
      }
      _joins[r[1]] = part;
    }
  }

  void validate() {
    for (final e in _joins.entries) {
      final a = e.value, b = _originals[e.key];
      final n = a.pattern.boardLimit;
      if (b == null ||
          a.scope != b.scope ||
          a.pattern.nodes.length - n != b.pattern.boardLimit ||
          a.run.first == e.key) {
        throw const FormatException('环线引用班次、日期组或范围不符');
      }
      if (b.run[1] == 0) a.pattern.terminalEvents.add(a.run.first);
      for (var i = 0; i < b.pattern.boardLimit; i++) {
        if (a.pattern.nodes[n + i] != b.pattern.nodes[i] ||
            a.run[n + i + 2] != b.run[i + 2]) {
          throw const FormatException('跨环线接续与原始站序或时刻不符');
        }
      }
    }
  }
}
