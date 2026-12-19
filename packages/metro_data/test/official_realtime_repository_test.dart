import 'dart:io';

import 'package:metro_data/metro_data.dart';
import 'package:metro_domain/metro_domain.dart';
import 'package:test/test.dart';

void main() {
  test('fetches official status and announcements, then writes a cache',
      () async {
    final directory = await Directory.systemTemp.createTemp('metro-realtime-');
    addTearDown(() => directory.delete(recursive: true));
    final responses = <Uri, String>{
      Uri.parse('https://official.test/status'):
          '{"r":[{"fs":"A","ts":"B","color":"red","update_at":"2026-12-19 10:00:00"}]}',
      Uri.parse('https://official.test/home'): '''
        <a href="/news/qyxw/yyzd/2026-12-19/1.html">地铁运营信息</a>
        <a href="/news/qyxw/yyzd/2026-12-18/2.html">地铁运营信息</a>
      ''',
      Uri.parse('https://official.test/mtr'):
          '<span class="line-name">4号线-大兴线</span><td data-state="delayed">延误</td>',
    };
    final repository = OfficialRealtimeRepository(
      cacheFile: File('${directory.path}/snapshot.json'),
      networkStatusUri: Uri.parse('https://official.test/status'),
      announcementsUri: Uri.parse('https://official.test/home'),
      operatorStatusUri: Uri.parse('https://official.test/mtr'),
      fetcher: (uri) async => responses[uri]!,
    );

    final snapshot = await repository.getSnapshot(
      now: DateTime(2026, 12, 19, 10, 1),
    );

    expect(snapshot, isNotNull);
    expect(snapshot!.status(DateTime(2026, 12, 19, 10, 2)),
        RealtimeDataStatus.fresh);
    expect(snapshot.alerts, hasLength(4));
    expect(
        snapshot.alerts
            .any((alert) => alert.severity == ServiceAlertSeverity.critical),
        isTrue);
    expect(await File('${directory.path}/snapshot.json').exists(), isTrue);
  });

  test('falls back to a cached snapshot and exposes it as stale', () async {
    final directory = await Directory.systemTemp.createTemp('metro-realtime-');
    addTearDown(() => directory.delete(recursive: true));
    final cache = File('${directory.path}/snapshot.json');
    final cachedAt = DateTime(2026, 12, 19, 8);
    await cache.writeAsString('''
      {"fetchedAt":"${cachedAt.toIso8601String()}","sourceId":"bjsubway_official",
       "arrivals":[],"alerts":[]}
    ''');
    final repository = OfficialRealtimeRepository(
      cacheFile: cache,
      networkStatusUri: Uri.parse('https://official.test/status'),
      announcementsUri: Uri.parse('https://official.test/home'),
      operatorStatusUri: Uri.parse('https://official.test/mtr'),
      fetcher: (_) async => throw const SocketException('offline'),
    );

    final snapshot = await repository.getSnapshot(
      now: DateTime(2026, 12, 19, 10),
    );

    expect(snapshot, isNotNull);
    expect(
      snapshot!.status(DateTime(2026, 12, 19, 10),
          maxAge: const Duration(minutes: 2)),
      RealtimeDataStatus.stale,
    );
  });

  test('parses only explicitly supplied arrival records', () async {
    final directory = await Directory.systemTemp.createTemp('metro-realtime-');
    addTearDown(() => directory.delete(recursive: true));
    final repository = OfficialRealtimeRepository(
      cacheFile: File('${directory.path}/snapshot.json'),
      networkStatusUri: Uri.parse('https://official.test/status'),
      announcementsUri: Uri.parse('https://official.test/home'),
      operatorStatusUri: Uri.parse('https://official.test/mtr'),
      arrivalUri: Uri.parse('https://official.test/arrivals'),
      fetcher: (uri) async {
        if (uri.toString().endsWith('/arrivals')) {
          return '{"arrivals":[{"stationId":"S1","lineId":"L1","direction":"up","minutes":3}]}';
        }
        if (uri.toString().endsWith('/status')) return '{"r":[]}';
        return '<html></html>';
      },
    );

    final snapshot = await repository.getSnapshot(
      now: DateTime(2026, 12, 19, 10),
    );

    expect(snapshot!.arrivals, hasLength(1));
    expect(snapshot.arrivals.single.expectedAt, DateTime(2026, 12, 19, 10, 3));
  });
}
