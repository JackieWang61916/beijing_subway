import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:metro_data/metro_data.dart';
import 'package:metro_routing/metro_routing.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';

void main() {
  test('external SQLite timetable payload reaches the time-dependent engine',
      () async {
    final directory =
        await Directory.systemTemp.createTemp('metromind_external_timetable_');
    try {
      final dbFile = File('${directory.path}/beijing.sqlite');
      final db = sqlite3.open(dbFile.path);
      db.execute('''
        CREATE TABLE lines (id TEXT PRIMARY KEY, name TEXT NOT NULL, color TEXT NOT NULL,
          avg_wait_sec INTEGER NOT NULL, is_loop INTEGER NOT NULL, fare_type TEXT NOT NULL,
          independent_price_yuan INTEGER NOT NULL);
        CREATE TABLE stations (id TEXT PRIMARY KEY, name TEXT NOT NULL, aliases_json TEXT NOT NULL,
          schematic_x REAL NOT NULL, schematic_y REAL NOT NULL, toilet TEXT, exits_json TEXT NOT NULL);
        CREATE TABLE segments (id TEXT PRIMARY KEY, line_id TEXT NOT NULL, from_station TEXT NOT NULL,
          to_station TEXT NOT NULL, duration_sec INTEGER NOT NULL, distance_meters INTEGER NOT NULL,
          bidirectional INTEGER NOT NULL, accessible INTEGER, path_points_json TEXT NOT NULL,
          evidence_level TEXT NOT NULL, source_id TEXT NOT NULL);
        CREATE TABLE transfers (station_id TEXT NOT NULL, from_line TEXT NOT NULL, to_line TEXT NOT NULL,
          transfer_type TEXT NOT NULL, walk_sec INTEGER NOT NULL, continuous_billing INTEGER NOT NULL,
          accessible INTEGER NOT NULL, tip TEXT, evidence_level TEXT NOT NULL,
          PRIMARY KEY (station_id, from_line, to_line));
        CREATE TABLE timetable_package (id INTEGER PRIMARY KEY CHECK (id = 1), payload_json TEXT NOT NULL);
      ''');
      db.execute(
          "INSERT INTO lines VALUES ('L1','1号线','#A4343A',120,0,'standard',0)");
      db.execute("INSERT INTO stations VALUES ('a','甲','[]',0,0,NULL,'[]')");
      db.execute("INSERT INTO stations VALUES ('b','乙','[]',1,0,NULL,'[]')");
      db.execute(
          "INSERT INTO segments VALUES ('s1','L1','a','b',60,1000,1,NULL,'[]','C','dev_sample')");
      final timetable = {
        'schema': 'metromind.network_timetable.v11',
        'routingEligible': false,
        'productionPromotionAllowed': false,
        'physicalTripIdentity': 'not_proven',
        'timeBasis': 'station_departure_minutes',
        'asOf': '2026-12-19',
        'patterns': [
          {
            'lineId': 'L1',
            'direction': '东行',
            'dateGroup': '工作日',
            'weekdays': [1],
            'routeNames': ['全程车'],
            'nodes': ['a@L1', 'b@L1'],
            'passing': [],
            'boardLimit': 2,
            'runs': [
              [1, 0, 100, 110]
            ],
          }
        ],
        'walks': [],
      };
      db.execute('INSERT INTO timetable_package VALUES (1, ?)',
          [jsonEncode(timetable)]);
      db.dispose();
      final digest = (await sha256.bind(dbFile.openRead()).first).toString();
      await File('${directory.path}/manifest.json').writeAsString(jsonEncode({
        'city': 'beijing',
        'version': 'external-test',
        'schemaVersion': '1.1',
        'generatedAt': '2026-12-19T00:00:00Z',
        'database': {
          'filename': 'beijing.sqlite',
          'sizeBytes': await dbFile.length(),
          'sha256': digest
        },
      }));

      final graph =
          await SqliteCandidateNetworkAdapter.loadDirectory(directory);
      final payload =
          await SqliteCandidateNetworkAdapter.loadTimetableDirectory(directory);
      final network = CandidateMetroNetwork.fromJson(graph);
      final planner = NetworkTimetable.fromJson(network, payload!);
      final result = planner.compare(
        network.stationGroups.firstWhere((group) => group.name == '甲'),
        network.stationGroups.firstWhere((group) => group.name == '乙'),
        1,
        1,
      );
      expect(result, isNotEmpty);
      expect(result.first.steps.last.to, '乙');
    } finally {
      await directory.delete(recursive: true);
    }
  });
}
