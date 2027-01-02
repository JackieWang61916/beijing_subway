import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:sqlite3/sqlite3.dart';

import 'release_manifest.dart';

/// Converts the verified SQLite release schema into the small candidate graph
/// consumed by the pure-Dart routing module. Timetable data remains separate.
class SqliteCandidateNetworkAdapter {
  const SqliteCandidateNetworkAdapter._();

  static Future<Map<String, dynamic>> loadDirectory(Directory directory) async {
    final release = await ReleaseVerifier.verify(directory);
    final db = sqlite3.open(release.databaseFile.path, mode: OpenMode.readOnly);
    try {
      if (db
          .select(
              "SELECT 1 FROM sqlite_master WHERE type='table' AND name='candidate_graph'")
          .isNotEmpty) {
        final rows =
            db.select('SELECT payload_json FROM candidate_graph WHERE id=1');
        if (rows.isEmpty) throw const FormatException('候选路网缺失');
        final graph = jsonDecode(rows.single['payload_json'] as String);
        if (graph is! Map<String, dynamic> ||
            graph['schema'] != 'metromind.beijing_route_candidate.v1') {
          throw const FormatException('不支持的候选路网');
        }
        return graph;
      }
      final lines = db.select('SELECT id, name FROM lines ORDER BY id');
      final stations = db.select('SELECT id, name FROM stations ORDER BY id');
      final segments = db.select(
          'SELECT id, line_id, from_station, to_station, bidirectional, accessible FROM segments ORDER BY id');
      final transferColumns = db
          .select("PRAGMA table_info(transfers)")
          .map((row) => row['name'] as String)
          .toSet();
      final transferSql = transferColumns.contains('from_node_id') &&
              transferColumns.contains('to_node_id')
          ? 'SELECT station_id, from_line, to_line, transfer_type, accessible, from_node_id, to_node_id FROM transfers ORDER BY station_id, from_line, to_line'
          : 'SELECT station_id, from_line, to_line, transfer_type, accessible FROM transfers ORDER BY station_id, from_line, to_line';
      final transfers = db.select(transferSql);
      final stationNames = {
        for (final row in stations) row['id'] as String: row['name'] as String,
      };
      final nodes = <String, Map<String, dynamic>>{};
      void node(String stationId, String lineId) {
        final id = stationId.contains('@') || stationId.startsWith('$lineId:')
            ? stationId
            : '$stationId@$lineId';
        nodes[id] ??= {
          'id': id,
          'lineId': lineId,
          'name': stationNames[stationId] ?? stationId,
          'canBoardInCandidate': true,
        };
      }

      final rideEdges = <Map<String, dynamic>>[];
      for (final row in segments) {
        final line = row['line_id'] as String;
        final from = row['from_station'] as String;
        final to = row['to_station'] as String;
        node(from, line);
        node(to, line);
        final fromNode = from.contains('@') || from.startsWith('$line:')
            ? from
            : '$from@$line';
        final toNode =
            to.contains('@') || to.startsWith('$line:') ? to : '$to@$line';
        rideEdges.add({'from': fromNode, 'to': toNode, 'kind': 'ride'});
        if ((row['bidirectional'] as int) != 0) {
          rideEdges.add({'from': toNode, 'to': fromNode, 'kind': 'ride'});
        }
      }
      final transferEdges = <Map<String, dynamic>>[];
      for (final row in transfers) {
        final station = row['station_id'] as String;
        final fromLine = row['from_line'] as String;
        final toLine = row['to_line'] as String;
        final fromRaw = row['from_node_id'] as String? ?? station;
        final toRaw = row['to_node_id'] as String? ?? station;
        final fromNode =
            fromRaw.contains('@') || fromRaw.startsWith('$fromLine:')
                ? fromRaw
                : '$fromRaw@$fromLine';
        final toNode = toRaw.contains('@') || toRaw.startsWith('$toLine:')
            ? toRaw
            : '$toRaw@$toLine';
        node(fromRaw, fromLine);
        node(toRaw, toLine);
        transferEdges.add({
          'from': fromNode,
          'to': toNode,
          'kind': 'transfer',
          'transferType': row['transfer_type'] as String,
          'availableForTopologyQuery': true,
          'evidence': [
            {'sourceType': 'sqlite_release', 'hasConditions': false},
          ],
        });
      }
      return {
        'schema': 'metromind.beijing_route_candidate.v1',
        'asOf': release.manifest.generatedAt.toIso8601String(),
        'lines': [
          for (final row in lines) {'id': row['id'], 'name': row['name']}
        ],
        'nodes': nodes.values.toList(),
        'rideEdges': rideEdges,
        'transferEdges': transferEdges,
        'operatorPlannedEdges': const [],
      };
    } finally {
      db.dispose();
    }
  }

  /// Reads an optional serialized network_timetable.v11 payload from an
  /// external release. Older SQLite packages simply return null and let the
  /// client keep its bundled candidate timetable.
  static Future<Map<String, dynamic>?> loadTimetableDirectory(
      Directory directory) async {
    final manifest =
        File('${directory.path}${Platform.pathSeparator}manifest.json');
    if (!await manifest.exists()) return null;
    final release = await ReleaseVerifier.verify(directory);
    final db = sqlite3.open(
      release.databaseFile.path,
      mode: OpenMode.readOnly,
    );
    try {
      final table = db.select(
          "SELECT name FROM sqlite_master WHERE type='table' AND name='timetable_package'");
      if (table.isEmpty) return null;
      final rows =
          db.select('SELECT payload_json FROM timetable_package WHERE id = 1');
      if (rows.isEmpty) return null;
      final payload = jsonDecode(rows.first['payload_json'] as String);
      if (payload is! Map<String, dynamic>) {
        throw const FormatException('SQLite timetable_package 不是 JSON 对象');
      }
      final manifestJson =
          jsonDecode(await manifest.readAsString()) as Map<String, dynamic>;
      for (final (tableName, filename, property) in const [
        (
          'station_reference',
          'line9_weekend_reference.json',
          'stationReference'
        ),
        ('loop_reference', 'line10_loop_reference.json', 'loopReference'),
        (
          'departure_reference',
          'line13_airport_reference.json',
          'departureReference'
        ),
        (
          'transfer_reference',
          'network_transfer_reference.json',
          'transferReference'
        ),
        (
          'minute_reference',
          'network_minute_reference.json',
          'minuteReference'
        ),
        ('platform_evidence', 'platform_evidence.json', 'platformEvidence'),
      ]) {
        final hasReference = db.select(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            [tableName]).isNotEmpty;
        final inputs = manifestJson['inputs'] as Map? ?? const {};
        if (hasReference != inputs.containsKey(filename) ||
            payload.containsKey(property)) {
          throw const FormatException('站图补充表与数据包清单不一致');
        }
        if (!hasReference) continue;
        final ref = db.select('SELECT id,payload_json FROM $tableName');
        if (ref.length != 1 || ref.single['id'] != 1)
          throw const FormatException('站图补充表缺失或重复');
        final raw = ref.single['payload_json'] as String;
        if (sha256.convert(utf8.encode('$raw\n')).toString() !=
            inputs[filename]) {
          throw const FormatException('站图补充表摘要不匹配');
        }
        final extension = jsonDecode(raw);
        if (extension is! Map<String, dynamic>)
          throw const FormatException('站图补充表格式错误');
        payload[property] = extension;
      }
      return payload;
    } finally {
      db.dispose();
    }
  }
}
