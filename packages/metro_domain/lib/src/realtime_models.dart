/// Domain contracts for optional online operational data.
///
/// These objects deliberately do not contain routing logic. Static route
/// results remain valid when no realtime provider is configured, while a
/// caller can use the snapshot status to decide whether live information may
/// be shown to a user.
enum RealtimeDataStatus { fresh, stale, unavailable }

enum ServiceAlertSeverity { info, warning, critical }

class RealtimeArrival {
  const RealtimeArrival({
    required this.stationId,
    required this.lineId,
    required this.direction,
    required this.expectedAt,
    this.scheduledAt,
    this.tripId,
    this.sourceId,
    this.accessible,
  });

  final String stationId;
  final String lineId;
  final String direction;
  final DateTime expectedAt;
  final DateTime? scheduledAt;
  final String? tripId;
  final String? sourceId;
  final bool? accessible;
}

class ServiceAlert {
  const ServiceAlert({
    required this.id,
    required this.title,
    required this.description,
    required this.severity,
    required this.publishedAt,
    this.startsAt,
    this.endsAt,
    this.affectedLineIds = const [],
    this.affectedStationIds = const [],
    this.sourceUrl,
  });

  final String id;
  final String title;
  final String description;
  final ServiceAlertSeverity severity;
  final DateTime publishedAt;
  final DateTime? startsAt;
  final DateTime? endsAt;
  final List<String> affectedLineIds;
  final List<String> affectedStationIds;
  final String? sourceUrl;

  bool isActiveAt(DateTime now) {
    final afterStart = startsAt == null || !now.isBefore(startsAt!);
    final beforeEnd = endsAt == null || now.isBefore(endsAt!);
    return afterStart && beforeEnd;
  }
}

class RealtimeSnapshot {
  const RealtimeSnapshot({
    required this.fetchedAt,
    required this.sourceId,
    this.arrivals = const [],
    this.alerts = const [],
  });

  final DateTime fetchedAt;
  final String sourceId;
  final List<RealtimeArrival> arrivals;
  final List<ServiceAlert> alerts;

  RealtimeDataStatus status(
    DateTime now, {
    Duration maxAge = const Duration(minutes: 2),
  }) {
    if (maxAge.isNegative) {
      throw ArgumentError.value(maxAge, 'maxAge', 'must not be negative');
    }
    final age = now.difference(fetchedAt);
    return age <= maxAge ? RealtimeDataStatus.fresh : RealtimeDataStatus.stale;
  }
}
