import 'dart:convert';
import 'dart:io';

import 'package:metro_domain/metro_domain.dart';

typedef RealtimeTextFetcher = Future<String> Function(Uri uri);

/// Official Beijing Subway dynamic source adapter.
///
/// The public Beijing Subway map endpoint currently exposes operational line
/// and station status. It does not expose a public, station-by-station arrival
/// countdown. The optional [arrivalUri] is therefore deliberately opt-in and
/// accepts only a documented provider payload. No arrival is inferred from a
/// static timetable or from line colour.
class OfficialRealtimeRepository implements MetroRealtimeRepository {
  OfficialRealtimeRepository({
    required this.cacheFile,
    RealtimeTextFetcher? fetcher,
    Uri? networkStatusUri,
    Uri? announcementsUri,
    Uri? operatorStatusUri,
    this.arrivalUri,
    this.requestTimeout = const Duration(seconds: 8),
  })  : _fetcher = fetcher ?? _fetchText,
        networkStatusUri = networkStatusUri ??
            Uri.parse('https://map.bjsubway.com/getrealdatas'),
        announcementsUri =
            announcementsUri ?? Uri.parse('https://www.bjsubway.com/'),
        operatorStatusUri = operatorStatusUri ??
            Uri.parse('https://www.mtr.bj.cn/service/operation/');

  final File cacheFile;
  final RealtimeTextFetcher _fetcher;
  final Uri networkStatusUri;
  final Uri announcementsUri;
  final Uri operatorStatusUri;
  final Uri? arrivalUri;
  final Duration requestTimeout;

  @override
  Future<RealtimeSnapshot?> getSnapshot({DateTime? now}) async {
    final fetchedAt = now ?? DateTime.now();
    try {
      final statusText = await _tryFetch(networkStatusUri);
      final announcementText = await _tryFetch(announcementsUri);
      final operatorStatusText = await _tryFetch(operatorStatusUri);
      final arrivalText =
          arrivalUri == null ? null : await _tryFetch(arrivalUri!);
      if (statusText == null &&
          announcementText == null &&
          operatorStatusText == null &&
          arrivalText == null) {
        return await _readCache();
      }
      final snapshot = RealtimeSnapshot(
        fetchedAt: fetchedAt,
        sourceId: 'bjsubway_official',
        arrivals: arrivalText == null
            ? const []
            : _parseArrivals(arrivalText, fetchedAt),
        alerts: [
          if (statusText != null)
            ..._parseNetworkAlerts(
              statusText,
              fetchedAt,
              networkStatusUri.toString(),
            ),
          if (announcementText != null)
            ..._parseAnnouncementAlerts(announcementText, fetchedAt),
          if (operatorStatusText != null)
            ..._parseMtrAlerts(
              operatorStatusText,
              fetchedAt,
              operatorStatusUri.toString(),
            ),
        ],
      );
      await _writeCache(snapshot);
      return snapshot;
    } catch (_) {
      // A cache hit is intentionally returned as-is. The UI computes stale
      // status from fetchedAt and therefore cannot mistake it for live data.
      return _readCache();
    }
  }

  Future<String?> _tryFetch(Uri uri) async {
    try {
      return await _fetcher(uri).timeout(requestTimeout);
    } catch (_) {
      return null;
    }
  }

  Future<void> _writeCache(RealtimeSnapshot snapshot) async {
    await cacheFile.parent.create(recursive: true);
    await cacheFile.writeAsString(jsonEncode(_snapshotToJson(snapshot)));
  }

  Future<RealtimeSnapshot?> _readCache() async {
    try {
      if (!await cacheFile.exists()) return null;
      final decoded = jsonDecode(await cacheFile.readAsString());
      if (decoded is! Map<String, dynamic>) return null;
      return _snapshotFromJson(decoded);
    } catch (_) {
      return null;
    }
  }

  static Future<String> _fetchText(Uri uri) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
    try {
      final request = await client.getUrl(uri);
      request.headers
          .set(HttpHeaders.acceptHeader, 'application/json, text/html');
      request.headers
          .set(HttpHeaders.userAgentHeader, 'MetroMind/0.2 official-realtime');
      final response = await request.close();
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw HttpException('HTTP ${response.statusCode}', uri: uri);
      }
      final bytes = await response.fold<List<int>>(<int>[], (all, chunk) {
        return all..addAll(chunk);
      });
      return utf8.decode(bytes, allowMalformed: true);
    } finally {
      client.close(force: true);
    }
  }

  static List<ServiceAlert> _parseNetworkAlerts(
    String body,
    DateTime fetchedAt,
    String sourceUrl,
  ) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is! Map<String, dynamic>) return const [];
      final raw = decoded['r'];
      if (raw is! List) return const [];
      final alerts = <ServiceAlert>[];
      for (final item in raw) {
        if (item is! Map) continue;
        final color = item['color']?.toString().toLowerCase();
        if (color == null || color == 'green') continue;
        final updateAt = _parseDate(item['update_at']?.toString()) ?? fetchedAt;
        final severity = color == 'red' || color == 'black'
            ? ServiceAlertSeverity.critical
            : ServiceAlertSeverity.warning;
        final id = 'bjsubway-status-${item['fs']}-${item['ts']}';
        alerts.add(
          ServiceAlert(
            id: id,
            title: '北京地铁线路运行状态',
            description: '官方动态状态：$color',
            severity: severity,
            publishedAt: updateAt,
            startsAt: updateAt,
            affectedLineIds: const [],
            affectedStationIds: [
              if (item['fs'] != null) item['fs'].toString(),
              if (item['ts'] != null) item['ts'].toString(),
            ],
            sourceUrl: sourceUrl,
          ),
        );
      }
      return alerts;
    } catch (_) {
      return const [];
    }
  }

  static List<ServiceAlert> _parseAnnouncementAlerts(
    String body,
    DateTime fetchedAt,
  ) {
    // The Beijing Subway homepage is UTF-8 and publishes the current official
    // "地铁运营信息" links. Article bodies may use legacy GBK, so this first
    // version stores the official title, date and URL without guessing body
    // text or translating malformed bytes.
    final pattern = RegExp(
      r'''<a[^>]+href=["']([^"']+)["'][^>]*>\s*地铁运营信息\s*</a>''',
      caseSensitive: false,
    );
    final seen = <String>{};
    final alerts = <ServiceAlert>[];
    for (final match in pattern.allMatches(body)) {
      final href = match.group(1);
      if (href == null) continue;
      final uri = Uri.parse(href.startsWith('http')
          ? href
          : 'https://www.bjsubway.com${href.startsWith('/') ? href : '/$href'}');
      if (!seen.add(uri.toString())) continue;
      final date = _dateFromPath(uri.path) ?? fetchedAt;
      alerts.add(
        ServiceAlert(
          id: 'bjsubway-announcement-${uri.path}',
          title: '地铁运营信息',
          description: '北京地铁官方运营信息，请打开来源查看原文。',
          severity: ServiceAlertSeverity.info,
          publishedAt: date,
          startsAt: date,
          sourceUrl: uri.toString(),
        ),
      );
      if (alerts.length == 5) break;
    }
    return alerts;
  }

  static List<ServiceAlert> _parseMtrAlerts(
    String body,
    DateTime fetchedAt,
    String sourceUrl,
  ) {
    final pattern = RegExp(
      r'''<span class="line-name">([^<]+)</span>.*?<td[^>]+data-state="(delayed|warning|critical)"[^>]*>.*?</td>''',
      caseSensitive: false,
      dotAll: true,
    );
    final alerts = <ServiceAlert>[];
    for (final match in pattern.allMatches(body)) {
      final line = match.group(1)?.trim();
      final state = match.group(2)?.toLowerCase();
      if (line == null || state == null) continue;
      alerts.add(
        ServiceAlert(
          id: 'mtr-operation-${line.replaceAll(RegExp(r'\s+'), '-').toLowerCase()}',
          title: '京港地铁运营提示',
          description: '$line：$state',
          severity: state == 'critical'
              ? ServiceAlertSeverity.critical
              : ServiceAlertSeverity.warning,
          publishedAt: fetchedAt,
          startsAt: fetchedAt,
          affectedLineIds: [line],
          sourceUrl: sourceUrl,
        ),
      );
    }
    return alerts;
  }

  static List<RealtimeArrival> _parseArrivals(String body, DateTime fetchedAt) {
    try {
      final decoded = jsonDecode(body);
      final raw = decoded is List
          ? decoded
          : decoded is Map
              ? decoded['arrivals']
              : null;
      if (raw is! List) return const [];
      final arrivals = <RealtimeArrival>[];
      for (final item in raw) {
        if (item is! Map) continue;
        final stationId = item['stationId']?.toString();
        final lineId = item['lineId']?.toString();
        final direction = item['direction']?.toString();
        if (stationId == null || lineId == null || direction == null) continue;
        final expectedAt = _parseDate(item['expectedAt']?.toString()) ??
            _minutesAfter(
                fetchedAt, item['minutes'] ?? item['currentBusArriveTime']);
        if (expectedAt == null) continue;
        arrivals.add(
          RealtimeArrival(
            stationId: stationId,
            lineId: lineId,
            direction: direction,
            expectedAt: expectedAt,
            scheduledAt: _parseDate(item['scheduledAt']?.toString()),
            tripId: item['tripId']?.toString(),
            sourceId: 'bjsubway_official_maas',
            accessible:
                item['accessible'] is bool ? item['accessible'] as bool : null,
          ),
        );
      }
      return arrivals;
    } catch (_) {
      return const [];
    }
  }

  static DateTime? _minutesAfter(DateTime base, Object? value) {
    final minutes = int.tryParse(value?.toString() ?? '');
    return minutes == null || minutes < 0
        ? null
        : base.add(Duration(minutes: minutes));
  }

  static DateTime? _parseDate(String? value) {
    if (value == null || value.isEmpty) return null;
    return DateTime.tryParse(value.replaceFirst(' ', 'T'));
  }

  static DateTime? _dateFromPath(String path) {
    final match = RegExp(r'(20\d{2})-(\d{2})-(\d{2})').firstMatch(path);
    if (match == null) return null;
    return DateTime.tryParse(
        '${match.group(1)}-${match.group(2)}-${match.group(3)}');
  }

  static Map<String, dynamic> _snapshotToJson(RealtimeSnapshot snapshot) => {
        'fetchedAt': snapshot.fetchedAt.toIso8601String(),
        'sourceId': snapshot.sourceId,
        'arrivals': [
          for (final arrival in snapshot.arrivals)
            {
              'stationId': arrival.stationId,
              'lineId': arrival.lineId,
              'direction': arrival.direction,
              'expectedAt': arrival.expectedAt.toIso8601String(),
              if (arrival.scheduledAt != null)
                'scheduledAt': arrival.scheduledAt!.toIso8601String(),
              if (arrival.tripId != null) 'tripId': arrival.tripId,
              if (arrival.sourceId != null) 'sourceId': arrival.sourceId,
              if (arrival.accessible != null) 'accessible': arrival.accessible,
            },
        ],
        'alerts': [
          for (final alert in snapshot.alerts)
            {
              'id': alert.id,
              'title': alert.title,
              'description': alert.description,
              'severity': alert.severity.name,
              'publishedAt': alert.publishedAt.toIso8601String(),
              if (alert.startsAt != null)
                'startsAt': alert.startsAt!.toIso8601String(),
              if (alert.endsAt != null)
                'endsAt': alert.endsAt!.toIso8601String(),
              'affectedLineIds': alert.affectedLineIds,
              'affectedStationIds': alert.affectedStationIds,
              if (alert.sourceUrl != null) 'sourceUrl': alert.sourceUrl,
            },
        ],
      };

  static RealtimeSnapshot _snapshotFromJson(Map<String, dynamic> json) {
    final arrivals = <RealtimeArrival>[];
    final rawArrivals = json['arrivals'];
    if (rawArrivals is List) {
      for (final item in rawArrivals) {
        if (item is! Map) continue;
        final expectedAt = _parseDate(item['expectedAt']?.toString());
        if (expectedAt == null) continue;
        arrivals.add(
          RealtimeArrival(
            stationId: item['stationId'].toString(),
            lineId: item['lineId'].toString(),
            direction: item['direction'].toString(),
            expectedAt: expectedAt,
            scheduledAt: _parseDate(item['scheduledAt']?.toString()),
            tripId: item['tripId']?.toString(),
            sourceId: item['sourceId']?.toString(),
            accessible:
                item['accessible'] is bool ? item['accessible'] as bool : null,
          ),
        );
      }
    }
    final alerts = <ServiceAlert>[];
    final rawAlerts = json['alerts'];
    if (rawAlerts is List) {
      for (final item in rawAlerts) {
        if (item is! Map) continue;
        final publishedAt = _parseDate(item['publishedAt']?.toString());
        if (publishedAt == null) continue;
        final severity = ServiceAlertSeverity.values.firstWhere(
          (value) => value.name == item['severity'],
          orElse: () => ServiceAlertSeverity.info,
        );
        alerts.add(
          ServiceAlert(
            id: item['id'].toString(),
            title: item['title'].toString(),
            description: item['description'].toString(),
            severity: severity,
            publishedAt: publishedAt,
            startsAt: _parseDate(item['startsAt']?.toString()),
            endsAt: _parseDate(item['endsAt']?.toString()),
            affectedLineIds: _stringList(item['affectedLineIds']),
            affectedStationIds: _stringList(item['affectedStationIds']),
            sourceUrl: item['sourceUrl']?.toString(),
          ),
        );
      }
    }
    final fetchedAt = _parseDate(json['fetchedAt']?.toString());
    if (fetchedAt == null) throw const FormatException('缓存缺少 fetchedAt');
    return RealtimeSnapshot(
      fetchedAt: fetchedAt,
      sourceId: json['sourceId']?.toString() ?? 'bjsubway_official',
      arrivals: arrivals,
      alerts: alerts,
    );
  }

  static List<String> _stringList(Object? value) =>
      value is List ? [for (final item in value) item.toString()] : const [];
}
