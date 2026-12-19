import 'priority_queue.dart';

/// A scheduled, directed train movement between two line-station nodes.
///
/// A connection is one adjacent passenger-stop leg. Consecutive legs operated
/// by the same physical train share [tripId], allowing the planner to preserve
/// onboard continuity and distinguish dwell from platform waiting.
class ScheduledRideConnection {
  const ScheduledRideConnection({
    required this.id,
    required this.tripId,
    required this.lineId,
    required this.fromNodeId,
    required this.toNodeId,
    required this.departureAt,
    required this.arrivalAt,
    this.dateGroup,
    this.direction,
    this.sourceId,
    this.accessible,
    this.crowdLevel,
    this.routingEligible = false,
  });

  final String id;
  final String tripId;
  final String lineId;
  final String fromNodeId;
  final String toNodeId;
  final DateTime departureAt;
  final DateTime arrivalAt;
  final String? dateGroup;
  final String? direction;
  final String? sourceId;
  final bool? accessible;
  final int? crowdLevel;

  /// Must be true only after source rights and timetable quality are reviewed.
  final bool routingEligible;
}

/// A local-time availability window for a directed interchange passage.
///
/// Minutes are wall-clock minutes in [0, 1439]. If [endMinute] is less than or
/// equal to [startMinute], the window crosses midnight. An empty [dateGroups]
/// set means all service-day groups.
class TransferAvailabilityWindow {
  const TransferAvailabilityWindow({
    required this.startMinute,
    required this.endMinute,
    this.dateGroups = const {},
  })  : assert(startMinute >= 0 && startMinute < 1440),
        assert(endMinute >= 0 && endMinute < 1440);

  final int startMinute;
  final int endMinute;
  final Set<String> dateGroups;

  bool appliesTo(String dateGroup) =>
      dateGroups.isEmpty || dateGroups.contains(dateGroup);
}

/// A directed interchange between two line-station nodes.
class ScheduledTransferEdge {
  const ScheduledTransferEdge({
    required this.id,
    required this.fromNodeId,
    required this.toNodeId,
    required this.walkSeconds,
    this.fromDirection,
    this.toDirection,
    this.windows = const [],
    this.sourceId,
    this.accessible,
    this.routingEligible = false,
  }) : assert(walkSeconds > 0);

  final String id;
  final String fromNodeId;
  final String toNodeId;
  final int walkSeconds;
  final String? fromDirection;
  final String? toDirection;
  final List<TransferAvailabilityWindow> windows;
  final String? sourceId;
  final bool? accessible;

  /// Must be true only after the transfer path and operating rules are reviewed.
  final bool routingEligible;

  /// Returns the earliest instant the passage may be entered.
  ///
  /// With no windows, the passage is always available. When windows exist,
  /// the current instant is accepted if it is inside any applicable window;
  /// otherwise the next opening within the following 48 hours is returned.
  DateTime? nextEntryAt(DateTime readyAt, String dateGroup) {
    if (windows.isEmpty) return readyAt;

    final applicable = windows.where((window) => window.appliesTo(dateGroup));
    if (applicable.isEmpty) return null;

    DateTime? best;
    final midnight = DateTime(
      readyAt.year,
      readyAt.month,
      readyAt.day,
    );

    for (var dayOffset = -1; dayOffset <= 2; dayOffset++) {
      final day = midnight.add(Duration(days: dayOffset));
      for (final window in applicable) {
        final start = day.add(Duration(minutes: window.startMinute));
        var end = day.add(Duration(minutes: window.endMinute));
        if (window.endMinute <= window.startMinute) {
          end = end.add(const Duration(days: 1));
        }

        final candidate = readyAt.isBefore(start)
            ? start
            : readyAt.isBefore(end)
                ? readyAt
                : null;
        if (candidate == null) continue;
        if (best == null || candidate.isBefore(best)) best = candidate;
      }
    }
    return best;
  }
}

enum TimeDependentStepType { ride, transfer }

class TimeDependentRouteStep {
  const TimeDependentRouteStep({
    required this.type,
    required this.edgeId,
    required this.fromNodeId,
    required this.toNodeId,
    required this.startedAt,
    required this.endedAt,
    required this.waitSeconds,
    required this.movementSeconds,
    this.lineId,
    this.tripId,
    this.sourceId,
    this.accessible,
    this.crowdLevel,
  });

  final TimeDependentStepType type;
  final String edgeId;
  final String fromNodeId;
  final String toNodeId;
  final DateTime startedAt;
  final DateTime endedAt;
  final int waitSeconds;
  final int movementSeconds;
  final String? lineId;
  final String? tripId;
  final String? sourceId;
  final bool? accessible;
  final int? crowdLevel;
}

class TimeDependentRoute {
  const TimeDependentRoute({
    required this.departureAt,
    required this.arrivalAt,
    required this.waitSeconds,
    required this.rideSeconds,
    required this.dwellSeconds,
    required this.walkSeconds,
    required this.steps,
  });

  final DateTime departureAt;
  final DateTime arrivalAt;
  final int waitSeconds;
  final int rideSeconds;
  final int dwellSeconds;
  final int walkSeconds;
  final List<TimeDependentRouteStep> steps;

  int get totalSeconds => arrivalAt.difference(departureAt).inSeconds;
}

/// Earliest-arrival Dijkstra over exact, dated train connections.
///
/// This engine deliberately accepts already matched adjacent-stop connections.
/// It does not infer train trips from station headways or aggregate planner
/// deltas. Unverified transfer candidates should not be supplied as edges.
class TimeDependentRoutingEngine {
  TimeDependentRoutingEngine({
    required Iterable<ScheduledRideConnection> rides,
    required Iterable<ScheduledTransferEdge> transfers,
  }) {
    for (final ride in rides) {
      if (ride.id.isEmpty ||
          ride.tripId.isEmpty ||
          ride.lineId.isEmpty ||
          ride.fromNodeId.isEmpty ||
          ride.toNodeId.isEmpty ||
          ride.departureAt.isUtc ||
          ride.arrivalAt.isUtc ||
          !ride.arrivalAt.isAfter(ride.departureAt) ||
          !ride.routingEligible) {
        throw FormatException('列车连接无效: ${ride.id}');
      }
      (_ridesByOrigin[ride.fromNodeId] ??= []).add(ride);
    }
    for (final options in _ridesByOrigin.values) {
      options.sort((a, b) {
        final departure = a.departureAt.compareTo(b.departureAt);
        return departure != 0 ? departure : a.id.compareTo(b.id);
      });
    }

    for (final transfer in transfers) {
      if (transfer.id.isEmpty ||
          transfer.fromNodeId.isEmpty ||
          transfer.toNodeId.isEmpty ||
          transfer.walkSeconds <= 0 ||
          !transfer.routingEligible) {
        throw FormatException('换乘连接无效: ${transfer.id}');
      }
      (_transfersByOrigin[transfer.fromNodeId] ??= []).add(transfer);
    }
  }

  final Map<String, List<ScheduledRideConnection>> _ridesByOrigin = {};
  final Map<String, List<ScheduledTransferEdge>> _transfersByOrigin = {};

  TimeDependentRoute? findEarliestArrival({
    required String fromNodeId,
    required String toNodeId,
    required DateTime departureAt,
    required String dateGroup,
    bool accessibleOnly = false,
    int? maxCrowdLevel,
  }) {
    if (fromNodeId.isEmpty || toNodeId.isEmpty || dateGroup.isEmpty) {
      throw ArgumentError('起终点和日期组不能为空');
    }
    if (departureAt.isUtc) {
      throw ArgumentError('时刻表查询必须使用城市本地时间，不能直接传 UTC');
    }
    if (fromNodeId == toNodeId) {
      return TimeDependentRoute(
        departureAt: departureAt,
        arrivalAt: departureAt,
        waitSeconds: 0,
        rideSeconds: 0,
        dwellSeconds: 0,
        walkSeconds: 0,
        steps: const [],
      );
    }

    final start = (
      node: fromNodeId,
      tripId: null as String?,
      direction: null as String?,
      requiredDirection: null as String?,
    );
    final arrivals = <({
      String node,
      String? tripId,
      String? direction,
      String? requiredDirection
    }),
        DateTime>{
      start: departureAt,
    };
    final previous = <({
      String node,
      String? tripId,
      String? direction,
      String? requiredDirection
    }),
        _TimedPrevious>{};
    final queue = PriorityQueue<_TimedQueueEntry>((a, b) {
      final time = a.arrivalAt.compareTo(b.arrivalAt);
      return time != 0 ? time : a.sequence.compareTo(b.sequence);
    });
    var sequence = 0;
    queue.add(_TimedQueueEntry(start, departureAt, sequence++));

    ({
      String node,
      String? tripId,
      String? direction,
      String? requiredDirection
    })? destinationState;
    while (queue.isNotEmpty) {
      final current = queue.removeFirst();
      final known = arrivals[current.state];
      if (known == null || known != current.arrivalAt) continue;

      if (current.state.node == toNodeId) {
        destinationState = current.state;
        break;
      }

      for (final ride in _ridesByOrigin[current.state.node] ??
          const <ScheduledRideConnection>[]) {
        if (ride.dateGroup != null && ride.dateGroup != dateGroup) continue;
        if (ride.departureAt.isBefore(current.arrivalAt)) continue;
        if (current.state.requiredDirection != null &&
            ride.direction != current.state.requiredDirection) {
          continue;
        }
        if (accessibleOnly && ride.accessible != true) continue;
        if (maxCrowdLevel != null &&
            (ride.crowdLevel == null || ride.crowdLevel! > maxCrowdLevel)) {
          continue;
        }

        final stayingOnTrain =
            current.state.tripId != null && current.state.tripId == ride.tripId;
        final boardingWait = stayingOnTrain
            ? 0
            : ride.departureAt.difference(current.arrivalAt).inSeconds;
        final dwell = stayingOnTrain
            ? ride.departureAt.difference(current.arrivalAt).inSeconds
            : 0;
        final nextState = (
          node: ride.toNodeId,
          tripId: ride.tripId,
          direction: ride.direction,
          requiredDirection: null as String?,
        );
        _relax(
          state: nextState,
          arrivalAt: ride.arrivalAt,
          previousStep: _TimedPrevious(
            current.state,
            TimeDependentRouteStep(
              type: TimeDependentStepType.ride,
              edgeId: ride.id,
              fromNodeId: ride.fromNodeId,
              toNodeId: ride.toNodeId,
              startedAt: ride.departureAt,
              endedAt: ride.arrivalAt,
              waitSeconds: boardingWait,
              movementSeconds:
                  ride.arrivalAt.difference(ride.departureAt).inSeconds,
              lineId: ride.lineId,
              tripId: ride.tripId,
              sourceId: ride.sourceId,
              accessible: ride.accessible,
              crowdLevel: ride.crowdLevel,
            ),
            dwellSeconds: dwell,
          ),
          arrivals: arrivals,
          previousByState: previous,
          queue: queue,
          sequence: sequence++,
        );
      }

      for (final transfer in _transfersByOrigin[current.state.node] ??
          const <ScheduledTransferEdge>[]) {
        if (transfer.fromDirection != null &&
            current.state.direction != transfer.fromDirection) {
          continue;
        }
        if (accessibleOnly && transfer.accessible != true) continue;
        final entryAt = transfer.nextEntryAt(current.arrivalAt, dateGroup);
        if (entryAt == null) continue;
        final transferWait = entryAt.difference(current.arrivalAt).inSeconds;
        final arrivalAt = entryAt.add(Duration(seconds: transfer.walkSeconds));
        final nextState = (
          node: transfer.toNodeId,
          tripId: null as String?,
          direction: null as String?,
          requiredDirection: transfer.toDirection,
        );
        _relax(
          state: nextState,
          arrivalAt: arrivalAt,
          previousStep: _TimedPrevious(
            current.state,
            TimeDependentRouteStep(
              type: TimeDependentStepType.transfer,
              edgeId: transfer.id,
              fromNodeId: transfer.fromNodeId,
              toNodeId: transfer.toNodeId,
              startedAt: entryAt,
              endedAt: arrivalAt,
              waitSeconds: transferWait,
              movementSeconds: transfer.walkSeconds,
              sourceId: transfer.sourceId,
              accessible: transfer.accessible,
            ),
          ),
          arrivals: arrivals,
          previousByState: previous,
          queue: queue,
          sequence: sequence++,
        );
      }
    }

    if (destinationState == null) return null;

    final reversed = <_TimedPrevious>[];
    var cursor = destinationState;
    while (previous.containsKey(cursor)) {
      final record = previous[cursor]!;
      reversed.add(record);
      cursor = record.from;
    }
    final path = reversed.reversed.toList(growable: false);
    final steps = path.map((item) => item.step).toList(growable: false);
    var wait = 0;
    var ride = 0;
    var dwell = 0;
    var walk = 0;
    for (final item in path) {
      wait += item.step.waitSeconds;
      dwell += item.dwellSeconds;
      if (item.step.type == TimeDependentStepType.ride) {
        ride += item.step.movementSeconds;
      } else {
        walk += item.step.movementSeconds;
      }
    }

    return TimeDependentRoute(
      departureAt: departureAt,
      arrivalAt: arrivals[destinationState]!,
      waitSeconds: wait,
      rideSeconds: ride,
      dwellSeconds: dwell,
      walkSeconds: walk,
      steps: List.unmodifiable(steps),
    );
  }

  void _relax({
    required ({
      String node,
      String? tripId,
      String? direction,
      String? requiredDirection
    }) state,
    required DateTime arrivalAt,
    required _TimedPrevious previousStep,
    required Map<
            ({
              String node,
              String? tripId,
              String? direction,
              String? requiredDirection
            }),
            DateTime>
        arrivals,
    required Map<
            ({
              String node,
              String? tripId,
              String? direction,
              String? requiredDirection
            }),
            _TimedPrevious>
        previousByState,
    required PriorityQueue<_TimedQueueEntry> queue,
    required int sequence,
  }) {
    final known = arrivals[state];
    if (known != null && !arrivalAt.isBefore(known)) return;
    arrivals[state] = arrivalAt;
    previousByState[state] = previousStep;
    queue.add(_TimedQueueEntry(state, arrivalAt, sequence));
  }
}

class _TimedPrevious {
  const _TimedPrevious(
    this.from,
    this.step, {
    this.dwellSeconds = 0,
  });

  final ({
    String node,
    String? tripId,
    String? direction,
    String? requiredDirection
  }) from;
  final TimeDependentRouteStep step;
  final int dwellSeconds;
}

class _TimedQueueEntry {
  const _TimedQueueEntry(this.state, this.arrivalAt, this.sequence);

  final ({
    String node,
    String? tripId,
    String? direction,
    String? requiredDirection
  }) state;
  final DateTime arrivalAt;
  final int sequence;
}
