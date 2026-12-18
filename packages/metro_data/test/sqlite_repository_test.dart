import 'package:metro_data/metro_data.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';

void main() {
  late Database database;
  late SqliteMetroNetworkRepository repository;

  setUp(() {
    database = sqlite3.openInMemory();
    database.execute('''
      CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
      CREATE TABLE lines (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, color TEXT NOT NULL,
        avg_wait_sec INTEGER NOT NULL, is_loop INTEGER NOT NULL,
        fare_type TEXT NOT NULL, independent_price_yuan INTEGER NOT NULL
      );
      CREATE TABLE stations (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, aliases_json TEXT NOT NULL,
        schematic_x REAL NOT NULL, schematic_y REAL NOT NULL,
        toilet TEXT, exits_json TEXT NOT NULL
      );
      CREATE TABLE segments (
        id TEXT PRIMARY KEY, line_id TEXT NOT NULL, from_station TEXT NOT NULL,
        to_station TEXT NOT NULL, duration_sec INTEGER NOT NULL,
        distance_meters INTEGER NOT NULL, bidirectional INTEGER NOT NULL,
        accessible INTEGER, path_points_json TEXT NOT NULL,
        evidence_level TEXT NOT NULL, source_id TEXT NOT NULL
      );
      CREATE TABLE transfers (
        station_id TEXT NOT NULL, from_line TEXT NOT NULL, to_line TEXT NOT NULL,
        transfer_type TEXT NOT NULL, walk_sec INTEGER NOT NULL,
        continuous_billing INTEGER NOT NULL, accessible INTEGER NOT NULL,
        tip TEXT, evidence_level TEXT NOT NULL,
        PRIMARY KEY (station_id, from_line, to_line)
      );
    ''');
    database.execute("INSERT INTO meta VALUES ('cityId', 'beijing')");
    database.execute("INSERT INTO meta VALUES ('version', 'test-1')");
    database.execute("INSERT INTO meta VALUES ('schemaVersion', '1.1')");
    database.execute(
        "INSERT INTO meta VALUES ('generatedAt', '2026-12-06T10:00:00+08:00')");
    database.execute(
        "INSERT INTO meta VALUES ('fare_rules_json', '{\"baseTiers\":[{\"maxMeters\":6000,\"priceYuan\":3}],\"extraStepMeters\":20000,\"extraStepPriceYuan\":1}')");
    database.execute(
        "INSERT INTO lines VALUES ('L1','1号线','#A4343A',120,0,'standard',0)");
    database.execute(
        "INSERT INTO stations VALUES ('a','甲','[\"A\"]',1,2,'', '[]')");
    database.execute(
        "INSERT INTO segments VALUES ('s1','L1','a','a',60,1000,1,NULL,'[[1,2]]','C','dev_sample')");
    repository = SqliteMetroNetworkRepository(database);
  });

  tearDown(() {
    database.dispose();
  });

  test('reads network metadata and nullable accessibility as unknown',
      () async {
    final metadata = await repository.getMetadata();
    final segments = await repository.getSegments();
    expect(metadata.cityId, 'beijing');
    expect(metadata.version, 'test-1');
    expect(segments.single.accessible, isNull);
    expect(segments.single.sourceId, 'dev_sample');
  });

  test('reads station and line domain entities', () async {
    expect((await repository.getStations()).single.aliases, ['A']);
    expect((await repository.getLines()).single.name, '1号线');
    expect((await repository.getFareRules()).baseTiers.single.maxMeters, 6000);
  });
}
