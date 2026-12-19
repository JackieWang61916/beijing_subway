import 'package:metro_domain/metro_domain.dart';
import 'package:test/test.dart';

void main() {
  final now = DateTime(2026, 12, 19, 10, 0);

  test('snapshot reports stale data without inventing live status', () {
    final snapshot = RealtimeSnapshot(
      fetchedAt: now.subtract(const Duration(minutes: 11)),
      sourceId: 'test',
      arrivals: const [],
      alerts: const [],
    );
    expect(snapshot.status(now, maxAge: const Duration(minutes: 5)),
        RealtimeDataStatus.stale);
  });

  test('service alert is active only inside its validity window', () {
    final alert = ServiceAlert(
      id: 'a1',
      title: '临时调整',
      description: '测试公告',
      severity: ServiceAlertSeverity.warning,
      publishedAt: DateTime(2026, 12, 19, 8),
      startsAt: DateTime(2026, 12, 19, 9),
      endsAt: DateTime(2026, 12, 19, 11),
      affectedLineIds: const ['L1-BT'],
      affectedStationIds: const [],
      sourceUrl: 'https://example.test/alert',
    );
    expect(alert.isActiveAt(DateTime(2026, 12, 19, 10)), isTrue);
    expect(alert.isActiveAt(DateTime(2026, 12, 19, 12)), isFalse);
  });
}
