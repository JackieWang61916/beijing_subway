part of 'main.dart';

class _NetworkAssets {
  _NetworkAssets(this.network, this.mapJson, this.preview, this.packageManifest)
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
    Map<String, dynamic> candidateJson =
        jsonDecode(routeJson) as Map<String, dynamic>;
    if (Platform.environment['FLUTTER_TEST'] != 'true') {
      try {
        final documents = await getApplicationDocumentsDirectory().timeout(
          const Duration(seconds: 2),
        );
        final active = Directory('${documents.path}/metromind_active_package');
        if (await active.exists()) {
          candidateJson = await SqliteCandidateNetworkAdapter.loadDirectory(
            active,
          );
          debugPrint('已加载外部 SQLite 数据包路网');
        }
      } catch (error) {
        debugPrint('外部 SQLite 数据包不可用，回退内置 JSON: $error');
      }
    }
    final network = CandidateMetroNetwork.fromJson(candidateJson);
    NetworkTimetable? preview;
    try {
      Map<String, dynamic> fixture;
      final external = await _loadExternalTimetable();
      if (external != null) {
        fixture = external;
        debugPrint('已加载外部 SQLite 数据包时刻表');
      } else {
        fixture = jsonDecode(
          await bundle.loadString('assets/network_timetable.json'),
        ) as Map<String, dynamic>;
      }
      preview = NetworkTimetable.fromJson(network, fixture);
    } catch (error) {
      debugPrint('时刻表对比暂不可用 $error');
    }
    Map<String, dynamic> packageManifest = const {};
    try {
      packageManifest = jsonDecode(
        await bundle.loadString('assets/data_package_manifest.json'),
      ) as Map<String, dynamic>;
    } catch (error) {
      debugPrint('数据包清单暂不可用 $error');
    }
    return _NetworkAssets(network, mapJson, preview, packageManifest);
  }

  static Future<Map<String, dynamic>?> _loadExternalTimetable() async {
    if (Platform.environment['FLUTTER_TEST'] == 'true') return null;
    try {
      final documents = await getApplicationDocumentsDirectory().timeout(
        const Duration(seconds: 2),
      );
      final active = Directory('${documents.path}/metromind_active_package');
      if (!await active.exists()) return null;
      return await SqliteCandidateNetworkAdapter.loadTimetableDirectory(active);
    } catch (error) {
      debugPrint('外部 SQLite 时刻表不可用，回退内置候选: $error');
      return null;
    }
  }

  final CandidateMetroNetwork network;
  final String mapJson;
  final NetworkTimetable? preview;
  final Map<String, dynamic> packageManifest;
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
