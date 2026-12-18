enum RouteOptimization {
  fastest,
  fewestTransfers,
}

enum RouteStatus {
  ok,
  sameStation,
  unreachable,
  stationUnavailable,
  invalidRequest,
}

enum RouteStepType {
  ride,
  transfer,
  throughRunning,
}

class RouteRequest {
  const RouteRequest({
    required this.cityId,
    required this.startStationId,
    required this.endStationId,
    this.departureAt,
    this.optimization = RouteOptimization.fastest,
    this.accessibleOnly = false,
  });

  final String cityId;
  final String startStationId;
  final String endStationId;
  final DateTime? departureAt;
  final RouteOptimization optimization;
  final bool accessibleOnly;

  Map<String, dynamic> toJson() => {
        'cityId': cityId,
        'startStationId': startStationId,
        'endStationId': endStationId,
        'departureAt': departureAt?.toIso8601String(),
        'optimization': optimization == RouteOptimization.fastest
            ? 'fastest'
            : 'fewest_transfers',
        'accessibleOnly': accessibleOnly,
      };
}

class RouteStep {
  const RouteStep({
    required this.type,
    required this.summary,
    required this.durationSec,
    this.tip = '',
    this.fromStationId,
    this.toStationId,
    this.lineId,
    this.edgeIds = const [],
  });

  final RouteStepType type;
  final String summary;
  final int durationSec;
  final String tip;
  final String? fromStationId;
  final String? toStationId;
  final String? lineId;
  final List<String> edgeIds;

  Map<String, dynamic> toJson() => {
        'type': switch (type) {
          RouteStepType.ride => 'ride',
          RouteStepType.transfer => 'transfer',
          RouteStepType.throughRunning => 'through_running',
        },
        'summary': summary,
        'durationSec': durationSec,
        'tip': tip,
        'fromStationId': fromStationId,
        'toStationId': toStationId,
        'lineId': lineId,
        'edgeIds': edgeIds,
      };
}

class RouteResult {
  const RouteResult({
    required this.status,
    required this.dataVersion,
    this.routeId,
    this.totalDurationSec,
    this.rideDurationSec,
    this.waitDurationSec,
    this.walkDurationSec,
    this.transferCount,
    this.totalFareYuan,
    this.linesUsed = const [],
    this.steps = const [],
  });

  final RouteStatus status;
  final String dataVersion;
  final String? routeId;
  final int? totalDurationSec;
  final int? rideDurationSec;
  final int? waitDurationSec;
  final int? walkDurationSec;
  final int? transferCount;
  final int? totalFareYuan;
  final List<String> linesUsed;
  final List<RouteStep> steps;

  Map<String, dynamic> toJson() => {
        'status': switch (status) {
          RouteStatus.ok => 'ok',
          RouteStatus.sameStation => 'same_station',
          RouteStatus.unreachable => 'unreachable',
          RouteStatus.stationUnavailable => 'station_unavailable',
          RouteStatus.invalidRequest => 'invalid_request',
        },
        'routeId': routeId,
        'dataVersion': dataVersion,
        'totalDurationSec': totalDurationSec,
        'rideDurationSec': rideDurationSec,
        'waitDurationSec': waitDurationSec,
        'walkDurationSec': walkDurationSec,
        'transferCount': transferCount,
        'totalFareYuan': totalFareYuan,
        'linesUsed': linesUsed,
        'steps': steps.map((step) => step.toJson()).toList(),
      };
}
