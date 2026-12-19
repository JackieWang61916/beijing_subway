import 'dart:convert';
import 'dart:io';

import 'package:sqlite3/sqlite3.dart';

/// Converts the verified SQLite release schema into the small candidate graph
/// consumed by the pure-Dart routing module. Timetable data remains separate.
class SqliteCandidateNetworkAdapter {
  const SqliteCandidateNetworkAdapter._();

  static Future<Map<String, dynamic>> loadDirectory(Directory directory) async {
    final manifest =
        File('${directory.path}${Platform.pathSeparator}manifest.json');
    if (!await manifest.exists())
      throw const FormatException('数据包缺少 manifest.json');
    final decoded =
        jsonDecode(await manifest.readAsString()) as Map<String, dynamic>;
    final database = decoded['database'] as Map<String, dynamic>?;
    final filename = database?['filename'] as String?;
    if (filename == null)
      throw const FormatException('manifest 缺少 database.filename');
    final db = sqlite3.open(
        '${directory.path}${Platform.pathSeparator}$filename',
        mode: OpenMode.readOnly);
    try {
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
        'asOf': decoded['generatedAt'] as String?,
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
    final decoded =
        jsonDecode(await manifest.readAsString()) as Map<String, dynamic>;
    final filename =
        (decoded['database'] as Map<String, dynamic>?)?['filename'] as String?;
    if (filename == null) return null;
    final db = sqlite3.open(
      '${directory.path}${Platform.pathSeparator}$filename',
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
      return payload;
    } finally {
      db.dispose();
    }
  }
}
