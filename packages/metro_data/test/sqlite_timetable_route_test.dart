import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:metro_data/metro_data.dart';
import 'package:metro_routing/metro_routing.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';

void main() {
  final releasePath = Platform.environment['METROMIND_P0_SQLITE'];
  if (releasePath != null) {
    test(
        'reviewed SQLite and bundled JSON have identical passenger data and cutoffs',
        () async {
      final directory = Directory(releasePath);
      final graph =
          await SqliteCandidateNetworkAdapter.loadDirectory(directory);
      final payload =
          await SqliteCandidateNetworkAdapter.loadTimetableDirectory(directory);
      final manifest = jsonDecode(
          await File('${directory.path}/manifest.json').readAsString());
      final hasCharts = manifest['inputs']
          .containsKey('line9_weekend_reference.json') as bool;
      final frozen = Map<String, dynamic>.of(payload!);
      final charts = frozen.remove('stationReference');
      expect(charts != null, hasCharts);
      final hasLoop =
          manifest['inputs'].containsKey('line10_loop_reference.json') as bool;
      final loop = frozen.remove('loopReference');
      final estimates = frozen.remove('transferReference');
      final departures = frozen.remove('departureReference');
      final evidence = frozen.remove('platformEvidence');
      expect(evidence != null,
          manifest['inputs'].containsKey('platform_evidence.json'));
      final minutes = frozen.remove('minuteReference');
      expect(minutes != null,
          manifest['inputs'].containsKey('network_minute_reference.json'));
      expect(departures != null,
          manifest['inputs'].containsKey('line13_airport_reference.json'));
      expect(estimates != null,
          manifest['inputs'].containsKey('network_transfer_reference.json'));
      expect(loop != null, hasLoop);
      for (final (name, document) in [
        ('beijing_route_candidate', graph),
        ('network_timetable', frozen),
        if (hasCharts) ('line9_weekend_reference', charts!),
        if (hasLoop) ('line10_loop_reference', loop!),
        if (estimates != null) ('network_transfer_reference', estimates),
        if (departures != null) ('line13_airport_reference', departures),
        if (minutes != null) ('network_minute_reference', minutes),
        if (evidence != null) ('platform_evidence', evidence)
      ]) {
        final asset = File('../../apps/mobile/assets/$name.json');
        expect(
            sha256.convert(utf8.encode(jsonEncode(document))).toString(),
            sha256
                .convert(utf8
                    .encode(jsonEncode(jsonDecode(await asset.readAsString()))))
                .toString());
      }
      final network = CandidateMetroNetwork.fromJson(graph);
      expect(network.stationGroups, hasLength(440));
      expect(network.stations.where((n) => n.canBoard), hasLength(561));
      final planner = NetworkTimetable.fromJson(network, payload);
      CandidateStationGroup group(String name) =>
          network.stationGroups.singleWhere((g) => g.name == name);
      if (evidence != null) {
        expect(planner.hasPlatformEvidence, isTrue);
        final risk = planner.compare(group('望京西'), group('关庄'), 6, 306).first;
        expect(risk.boardingWarnings.single, contains('05:06'));
        expect(risk.steps.first.startSeconds, 307 * 60);
        final trial = planner
            .compare(group('荣京东街'), group('亦创会展中心'), 5, 1325,
                useDirectionalTrial: true)
            .first;
        expect(trial.walkSeconds, 210);
        expect(trial.usesDirectionalTrial, isTrue);
        expect(
            planner
                .compare(group('亦创会展中心'), group('荣京东街'), 1, 465,
                    useDirectionalTrial: true)
                .first
                .walkSeconds,
            300);
      }
      if (minutes != null) {
        expect(planner.hasMinuteReference, isTrue);
        for (final day in [1, 5, 6, 7]) {
          final ride = planner
              .compare(group('昌平西山口'), group('朱辛庄'), day, 1416)
              .first
              .steps
              .single;
          expect(ride.startSeconds, 1416 * 60);
          expect(ride.limitedTo, '朱辛庄');
          expect(planner.compare(group('昌平西山口'), group('朱辛庄'), day, 1417),
              isEmpty);
        }
        final through =
            planner.compare(group('丰台科技园'), group('阎村东'), 1, 1108).first;
        expect(through.steps.last.through, isTrue);
        expect(through.transfers, 0);
        expect(through.steps.first.firstEventId, 369922);
      }
      if (departures != null) {
        for (final day in [1, 5, 6, 7]) {
          final inbound = planner
              .compare(group('2号航站楼'), group('三元桥'), day, 464,
                  avoidDisputedBoardings: true)
              .first;
          expect(inbound.steps.single.startSeconds, 465 * 60);
          expect(inbound.endSeconds, 483 * 60);
          expect(inbound.steps.single.posterSource,
              day == 5 ? 'images/2019.jpg' : 'images/2073.jpg');
        }
        expect(
            planner
                .compare(group('西直门'), group('大钟寺'), 1, 341)
                .first
                .steps
                .single
                .startSeconds,
            342 * 60);
        expect(planner.compare(group('西直门'), group('大钟寺'), 1, 1435), isEmpty);
      }
      if (estimates != null) {
        final query = planner
            .compare(group('天安门西'), group('阜成门'), 1, 700,
                useTransferEstimates: true)
            .first;
        expect(query.walkSeconds, 60);
        expect(query.usesTransferEstimate, true);
        expect(
            planner
                .compare(group('天安门西'), group('阜成门'), 1, 700)
                .first
                .walkSeconds,
            210);
      }
      final direct =
          planner.compare(group('阎村东'), group('国家图书馆'), 1, 439).first;
      expect(direct.transfers, 0);
      expect(direct.steps.last.through, isTrue);
      final trial = planner.compare(group('郭公庄'), group('丰台科技园'), 6, 356).first;
      expect(trial.boardingWarnings.isEmpty, hasCharts);
      expect(trial.steps.single.startSeconds, (hasCharts ? 362 : 356) * 60);
      expect(trial.usesPostedMinutes, hasCharts);
      expect(
          trial.steps.single.posterSource, hasCharts ? 'images/288.jpg' : null);
      for (final day in [6, 7]) {
        final train =
            planner.compare(group('十里河'), group('分钟寺'), day, 370).first;
        expect(train.steps.single.startSeconds, (hasLoop ? 371 : 370) * 60);
        expect(train.steps.single.posterSource,
            hasLoop ? 'images/2060.jpg' : null);
        expect(train.endSeconds, 373 * 60);
      }
      final db = sqlite3.open('${directory.path}/beijing.sqlite',
          mode: OpenMode.readOnly);
      try {
        expect(
            db
                .select('SELECT id FROM lines WHERE is_loop=1')
                .map((r) => r['id']),
            unorderedEquals(['L2', 'L10']));
        expect(db.select('SELECT id FROM stations WHERE can_board=1'),
            hasLength(561));
        expect(
            db.select(
                'SELECT id FROM stations WHERE can_board=1 AND schematic_x IS NULL'),
            isEmpty);
        expect(db.select('SELECT * FROM transfers WHERE walk_sec IS NULL'),
            hasLength(4));
        expect(db.select('SELECT * FROM lines WHERE avg_wait_sec IS NOT NULL'),
            isEmpty);
      } finally {
        db.dispose();
      }
      for (final day in [1, 5, 6, 7]) {
        expect(
            planner
                .compare(group('红庙'), group('平谷'), day, 1320)
                .first
                .steps
                .single
                .lineId,
            'L22');
        expect(planner.compare(group('红庙'), group('平谷'), day, 1321), isEmpty);
        expect(
            planner.compare(group('红庙'), group('潞源东'), day, 1380), isNotEmpty);
      }
    });
  }
  test(
      'compiled candidate snapshot keeps pass-through stops and verifies both reads',
      () async {
    final dir = await Directory.systemTemp.createTemp('metro-verified-');
    addTearDown(() => dir.delete(recursive: true));
    final file = File('${dir.path}/beijing.sqlite');
    final db = sqlite3.open(file.path);
    final graph = {
      'schema': 'metromind.beijing_route_candidate.v1',
      'nodes': [
        {'id': 'A:pass', 'canBoardInCandidate': false}
      ],
      'operatorPlannedEdges': [
        {'plannerDeltaSec': 135}
      ],
    };
    db.execute(
        'CREATE TABLE candidate_graph (id INTEGER PRIMARY KEY, payload_json TEXT NOT NULL)');
    db.execute('INSERT INTO candidate_graph VALUES(1,?)', [jsonEncode(graph)]);
    db.dispose();
    await File('${dir.path}/manifest.json').writeAsString(jsonEncode({
      'city': 'beijing',
      'version': 'p0',
      'schemaVersion': '1.1',
      'generatedAt': '2026-12-27T00:00:00Z',
      'database': {
        'filename': 'beijing.sqlite',
        'sizeBytes': await file.length(),
        'sha256': (await sha256.bind(file.openRead()).first).toString()
      }
    }));
    expect(await SqliteCandidateNetworkAdapter.loadDirectory(dir), graph);
    await file.writeAsBytes([0], mode: FileMode.append);
    await expectLater(SqliteCandidateNetworkAdapter.loadDirectory(dir),
        throwsA(isA<ReleaseVerificationException>()));
    await expectLater(SqliteCandidateNetworkAdapter.loadTimetableDirectory(dir),
        throwsA(isA<ReleaseVerificationException>()));
  });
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
      final manifestFile = File('${directory.path}/manifest.json');
      final stale = jsonDecode(await manifestFile.readAsString());
      stale['inputs'] = {'line13_airport_reference.json': 'a' * 64};
      await manifestFile.writeAsString(jsonEncode(stale));
      await expectLater(
          SqliteCandidateNetworkAdapter.loadTimetableDirectory(directory),
          throwsFormatException);
    } finally {
      await directory.delete(recursive: true);
    }
  });
}
