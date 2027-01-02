part of 'main.dart';

class _NetworkAssets {
  _NetworkAssets(this.network, this.mapJson, this.preview)
    : lineNames = {for (final line in network.lines) line.id: line.name},
      mapLineIds = {
        for (final line in network.lines)
          line.name.replaceAll('/', ''): line.id,
      },
      boardableNames = {} {
    for (final group in network.stationGroups) {
      (stationGroups[group.name] ??= []).add(group);
    }
    final byStationId = {
      for (final group in network.stationGroups)
        for (final station in group.stations)
          (station.lineId, station.name): group,
    };
    // Use the operator's display order. Never infer transfers from a shared name.
    for (final line in (jsonDecode(mapJson)['lines'] as List)) {
      final id = mapLineIds[line['lineName']];
      final color = int.tryParse('${line['sourceAttributes']['lc']}');
      if (id != null && color != null) {
        lineColors[id] = Color(0xff000000 | color);
        final ordered = <CandidateStationGroup>{};
        for (final point in line['stations'] as List) {
          final group = byStationId[(id, point['stationName'] as String)];
          if (group != null) ordered.add(group);
        }
        if (ordered.isNotEmpty) {
          stationsByLine[id] = ordered.toList(growable: false);
        }
      }
    }
    for (final station in network.stations.where(
      (station) => station.canBoard,
    )) {
      (boardableNames[station.lineId] ??= {}).add(station.name);
    }
  }

  static Future<_NetworkAssets> load(AssetBundle bundle) async {
    final routeJson = await bundle.loadString(
      'assets/beijing_route_candidate.json',
    );
    final mapJson = await bundle.loadString(
      'assets/official_operator_map.json',
    );
    final network = CandidateMetroNetwork.fromJson(
      jsonDecode(routeJson) as Map<String, dynamic>,
    );
    NetworkTimetable? preview;
    try {
      final fixture = jsonDecode(
        await bundle.loadString('assets/network_timetable.json'),
      ) as Map<String, dynamic>;
      final extras = <String, dynamic>{};
      for (final (key, file) in const [
        ('stationReference', 'line9_weekend_reference.json'),
        ('loopReference', 'line10_loop_reference.json'),
        ('transferReference', 'network_transfer_reference.json'),
        ('departureReference', 'line13_airport_reference.json'),
        ('minuteReference', 'network_minute_reference.json'),
        ('platformEvidence', 'platform_evidence.json'),
      ]) {
        try {
          extras[key] = jsonDecode(
            await bundle.loadString('assets/$file'),
          ) as Map<String, dynamic>;
        } catch (error) {
          debugPrint('无法读取站图 $file，保留其他可用来源 $error');
        }
      }
      // The happy path validates the research supplements together. On failure
      // replay them incrementally, so two broken files do not hide two good ones.
      try {
        preview = NetworkTimetable.fromJson(network, {...fixture, ...extras});
      } catch (_) {
        preview = NetworkTimetable.fromJson(network, fixture);
        final good = <String, dynamic>{};
        for (final e in extras.entries) {
          try {
            final next = NetworkTimetable.fromJson(network, {
              ...fixture,
              ...good,
              e.key: e.value,
            });
            good[e.key] = e.value;
            preview = next;
          } catch (error) {
            debugPrint('补充数据校验失败 ${e.key} $error');
          }
        }
      }
    } catch (error) {
      debugPrint('时刻表对比暂不可用 $error');
    }
    return _NetworkAssets(network, mapJson, preview);
  }

  final CandidateMetroNetwork network;
  final String mapJson;
  final NetworkTimetable? preview;
  final Map<String, String> lineNames;
  final Map<String, String> mapLineIds;
  final stationsByLine = <String, List<CandidateStationGroup>>{};
  final lineColors = <String, Color>{};
  final stationGroups = <String, List<CandidateStationGroup>>{};
  Color lineColor(String id) => lineColors[id] ?? mistBlue;

  final Map<String, Set<String>> boardableNames;

  String lineName(String lineId) => lineNames[lineId] ?? lineId;
  String lineNamesFor(CandidateStationGroup group) =>
      group.lineIds.map(lineName).join(' · ');
}
