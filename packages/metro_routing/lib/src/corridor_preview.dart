/// A research comparison of station departure clocks, deliberately separate
/// from RoutePlanner and the engine requiring verified arrival timestamps.
typedef PreviewStep = ({
  String lineId,
  List<String> nodeIds,
  String direction,
  String from,
  String to,
  int startMinute,
  int endMinute,
  int waitSeconds,
  int walkSeconds,
  int bufferSeconds,
  int? sourceRowId,
  String? walkBasis,
  String chain,
  int startEvent,
  int endEvent,
});

class PreviewOption {
  PreviewOption._(List<PreviewStep> steps, int query)
      : steps = List.unmodifiable(steps),
        elapsedMinutes = steps.last.endMinute - query;
  final List<PreviewStep> steps;
  final int elapsedMinutes;
  int get endMinute => steps.last.endMinute;
  String get via => steps.skip(1).map((s) => s.from).join(' · ');
}

typedef _Run = ({int start, int end, String key, int first, int last});
typedef _Transfer = ({int seconds, int row, String basis});

class _Leg {
  _Leg(Map<String, dynamic> data, this.transfer)
      : lineId = data['lineId'] as String,
        nodeIds = List<String>.unmodifiable(data['nodeIds'] as List),
        direction = data['direction'] as String,
        from = data['fromStation'] as String,
        to = data['toStation'] as String {
    for (final day in CorridorPreview.days) {
      final rows = data['runs'][day] as List;
      runs[day] = rows.map((row) {
        if (row case [int start, int end, String key, int first, int last]) {
          if (start >= 0 &&
              start < end &&
              end < 2880 &&
              key.startsWith('v9-candidate-') &&
              first != last) {
            return (start: start, end: end, key: key, first: first, last: last);
          }
        }
        throw const FormatException('无效站点时刻');
      }).toList();
    }
  }
  final String lineId, direction, from, to;
  final List<String> nodeIds;
  final _Transfer? transfer;
  final runs = <String, List<_Run>>{};
}

class CorridorPreview {
  static const days = ['工作日', '双休日'];
  final _paths = <List<_Leg>>[];
  final String originId;
  final Set<String> _destinations = {};
  final List<String> missingTransfers;
  final String asOf;
  String get title => '${_paths.first.first.from} → ${_paths.first.last.to}';

  CorridorPreview.fromJson(Map<String, dynamic> json)
      : originId = json['paths'][0]['legs'][0]['nodeIds'][0] as String,
        asOf = (json['asOf'] as String).split('T').first,
        missingTransfers = List.unmodifiable((json['excluded'] as List)
            .expand((r) => (r['stations'] as List).cast<String>())) {
    if (json['schema'] != 'metromind.corridor_preview.v10' ||
        json['timeBasis'] != 'station_departure_minutes' ||
        json['physicalTripIdentity'] != 'not_proven' ||
        json['routingEligible'] != false ||
        json['productionPromotionAllowed'] != false) {
      throw const FormatException('仅允许时刻表对比数据');
    }
    for (final path in json['paths'] as List) {
      final legs = path['legs'] as List;
      final links = path['transfers'] as List;
      if (legs.length < 2 ||
          links.length != legs.length - 1 ||
          legs.first['nodeIds'][0] != originId) {
        throw const FormatException('路径不连续');
      }
      final parsed = <_Leg>[];
      for (var i = 0; i < legs.length; i++) {
        _Transfer? walk;
        if (i > 0) {
          final link = links[i - 1];
          final seconds = link['seconds'];
          if (seconds is! int ||
              seconds <= 0 ||
              !const ['github_spec_reverse', 'github_candidate']
                  .contains(link['basis']) ||
              link['fromNode'] != (legs[i - 1]['nodeIds'] as List).last ||
              link['toNode'] != legs[i]['nodeIds'][0] ||
              legs[i - 1]['toStation'] != legs[i]['fromStation']) {
            throw const FormatException('无效换乘');
          }
          walk = (
            seconds: seconds,
            row: link['sourceRowId'] as int,
            basis: link['basis'] as String
          );
        }
        parsed.add(_Leg(legs[i] as Map<String, dynamic>, walk));
      }
      _destinations.add((legs.last['nodeIds'] as List).last as String);
      _paths.add(parsed);
    }
  }

  bool supports(List<String> from, List<String> to) =>
      from.contains(originId) && to.toSet().containsAll(_destinations);

  List<PreviewOption> compare(String day, int minute, {int bufferSeconds = 0}) {
    if (!days.contains(day) ||
        minute < 0 ||
        minute >= 1440 ||
        bufferSeconds < 0) {
      throw ArgumentError('日期组、起始时间或换乘余量无效');
    }
    final results = <PreviewOption>[];
    for (final path in _paths) {
      var clock = minute * 60;
      final steps = <PreviewStep>[];
      for (final leg in path) {
        final walk = leg.transfer;
        final margin = walk == null ? 0 : bufferSeconds;
        final ready = clock + (walk?.seconds ?? 0) + margin;
        // Fixed path and time-independent walking: an earlier endpoint clock
        // can always wait for the same next train. Include overtaking runs.
        _Run? best;
        for (final run in leg.runs[day]!) {
          if (run.start * 60 < ready) continue;
          if (best == null ||
              run.end < best.end ||
              (run.end == best.end && run.start < best.start)) best = run;
        }
        if (best == null) break;
        steps.add((
          lineId: leg.lineId,
          nodeIds: leg.nodeIds,
          direction: leg.direction,
          from: leg.from,
          to: leg.to,
          startMinute: best.start,
          endMinute: best.end,
          waitSeconds: best.start * 60 - ready,
          walkSeconds: walk?.seconds ?? 0,
          bufferSeconds: margin,
          sourceRowId: walk?.row,
          walkBasis: walk?.basis,
          chain: best.key,
          startEvent: best.first,
          endEvent: best.last
        ));
        clock = best.end * 60;
      }
      if (steps.length == path.length)
        results.add(PreviewOption._(steps, minute));
    }
    results.sort((a, b) {
      final order = a.endMinute.compareTo(b.endMinute);
      return order == 0 ? a.via.compareTo(b.via) : order;
    });
    return results;
  }
}
