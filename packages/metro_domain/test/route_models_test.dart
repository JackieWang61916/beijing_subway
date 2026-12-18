import 'package:test/test.dart';
import 'package:metro_domain/metro_domain.dart';

void main() {
  group('RouteRequest', () {
    test('defaults to fastest and inaccessible filtering off', () {
      const request = RouteRequest(
        cityId: 'beijing',
        startStationId: 'a',
        endStationId: 'b',
      );
      expect(request.optimization, RouteOptimization.fastest);
      expect(request.accessibleOnly, isFalse);
    });
  });

  group('RouteResult', () {
    test('successful result preserves duration breakdown and provenance', () {
      const result = RouteResult(
        status: RouteStatus.ok,
        dataVersion: '1.1.0-dev',
        totalDurationSec: 600,
        rideDurationSec: 300,
        waitDurationSec: 180,
        walkDurationSec: 120,
        transferCount: 1,
        totalFareYuan: 4,
        linesUsed: ['L1', 'L2'],
        steps: [],
      );
      expect(result.totalDurationSec, 600);
      expect(result.dataVersion, '1.1.0-dev');
      expect(result.toJson()['status'], 'ok');
    });
  });
}
