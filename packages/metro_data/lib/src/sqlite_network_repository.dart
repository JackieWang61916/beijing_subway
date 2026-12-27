import 'dart:convert';

import 'package:metro_domain/metro_domain.dart';
import 'package:sqlite3/sqlite3.dart';

class SqliteMetroNetworkRepository implements MetroNetworkRepository {
  SqliteMetroNetworkRepository(this._database);

  final Database _database;

  Map<String, String> _metadata() {
    final rows = _database.select('SELECT key, value FROM meta');
    return {
      for (final row in rows) row['key'] as String: row['value'] as String,
    };
  }

  List<Map<String, dynamic>> _rows(String table) {
    if (_metadata()['payloadFormat'] == 'candidate_v11') {
      throw const FormatException(
          '研究包需通过 SqliteCandidateNetworkAdapter 读取，缺失运营字段不能作为正式值。');
    }
    return _database
        .select('SELECT * FROM $table')
        .map((row) => Map<String, dynamic>.from(row))
        .toList(growable: false);
  }

  List<dynamic> _decodeList(Object? value, String field) {
    if (value is! String) {
      throw FormatException('SQLite 字段 $field 不是 JSON 字符串');
    }
    final decoded = jsonDecode(value);
    if (decoded is! List<dynamic>) {
      throw FormatException('SQLite 字段 $field 不是 JSON 数组');
    }
    return decoded;
  }

  EvidenceLevel _evidence(Object? value) => switch (value) {
        'A' => EvidenceLevel.a,
        'B' => EvidenceLevel.b,
        'C' => EvidenceLevel.c,
        _ => throw FormatException('未知可信度等级: $value'),
      };

  @override
  Future<MetroNetworkMetadata> getMetadata() async {
    final values = _metadata();
    return MetroNetworkMetadata(
      cityId: values['cityId']!,
      version: values['version']!,
      schemaVersion: values['schemaVersion']!,
      generatedAt: DateTime.parse(values['generatedAt']!),
    );
  }

  @override
  Future<List<MetroStation>> getStations() async {
    return _rows('stations').map((row) {
      final aliases = _decodeList(row['aliases_json'], 'aliases_json');
      final exits = _decodeList(row['exits_json'], 'exits_json');
      return MetroStation(
        id: row['id'] as String,
        name: row['name'] as String,
        aliases: aliases.cast<String>(),
        schematicX: (row['schematic_x'] as num).toDouble(),
        schematicY: (row['schematic_y'] as num).toDouble(),
        toilet: row['toilet'] as String?,
        exits: exits.cast<String>(),
      );
    }).toList(growable: false);
  }

  @override
  Future<List<MetroLine>> getLines() async {
    return _rows('lines').map((row) {
      final fareType = switch (row['fare_type']) {
        'standard' => MetroFareType.standard,
        'independent' => MetroFareType.independent,
        final value => throw FormatException('未知票价类型: $value'),
      };
      return MetroLine(
        id: row['id'] as String,
        name: row['name'] as String,
        color: row['color'] as String,
        averageWaitSec: row['avg_wait_sec'] as int,
        isLoop: (row['is_loop'] as int) != 0,
        fareType: fareType,
        independentPriceYuan: row['independent_price_yuan'] as int,
      );
    }).toList(growable: false);
  }

  @override
  Future<List<MetroSegment>> getSegments() async {
    return _rows('segments').map((row) {
      final pathPoints =
          _decodeList(row['path_points_json'], 'path_points_json')
              .map((point) => (point as List<dynamic>)
                  .map((coordinate) => (coordinate as num).toDouble())
                  .toList(growable: false))
              .toList(growable: false);
      final accessibleValue = row['accessible'];
      return MetroSegment(
        id: row['id'] as String,
        lineId: row['line_id'] as String,
        fromStationId: row['from_station'] as String,
        toStationId: row['to_station'] as String,
        durationSec: row['duration_sec'] as int,
        distanceMeters: row['distance_meters'] as int,
        bidirectional: (row['bidirectional'] as int) != 0,
        accessible:
            accessibleValue == null ? null : (accessibleValue as int) != 0,
        pathPoints: pathPoints,
        evidenceLevel: _evidence(row['evidence_level']),
        sourceId: row['source_id'] as String,
      );
    }).toList(growable: false);
  }

  @override
  Future<List<MetroTransfer>> getTransfers() async {
    return _rows('transfers').map((row) {
      final type = switch (row['transfer_type']) {
        'in_station' => MetroTransferType.inStation,
        'virtual' => MetroTransferType.virtual,
        'through_running' => MetroTransferType.throughRunning,
        final value => throw FormatException('未知换乘类型: $value'),
      };
      return MetroTransfer(
        stationId: row['station_id'] as String,
        fromLineId: row['from_line'] as String,
        toLineId: row['to_line'] as String,
        type: type,
        walkSec: row['walk_sec'] as int,
        continuousBilling: (row['continuous_billing'] as int) != 0,
        accessible: (row['accessible'] as int) != 0,
        tip: row['tip'] as String? ?? '',
        evidenceLevel: _evidence(row['evidence_level']),
      );
    }).toList(growable: false);
  }

  @override
  Future<MetroFareRules> getFareRules() async {
    final values = _metadata();
    final raw = values['fare_rules_json'];
    if (raw == null) {
      throw const FormatException('SQLite 缺少 fare_rules_json');
    }
    final decoded = jsonDecode(raw);
    if (decoded is! Map<String, dynamic>) {
      throw const FormatException('fare_rules_json 格式无效');
    }
    final tiers = decoded['baseTiers'];
    if (tiers is! List<dynamic>) {
      throw const FormatException('票价阶梯配置无效');
    }
    return MetroFareRules(
      baseTiers: tiers.map((tier) {
        final item = Map<String, dynamic>.from(tier as Map);
        return MetroFareTier(
          maxMeters: item['maxMeters'] as int,
          priceYuan: item['priceYuan'] as int,
        );
      }).toList(growable: false),
      extraStepMeters: decoded['extraStepMeters'] as int,
      extraStepPriceYuan: decoded['extraStepPriceYuan'] as int,
    );
  }
}
