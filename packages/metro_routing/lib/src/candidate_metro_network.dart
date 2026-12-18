import 'priority_queue.dart';

class CandidateLine {
  const CandidateLine._(this.id, this.name);

  final String id;
  final String name;
}

/// A station instance on a single line, which may be a pass-through point.
class CandidateStation {
  const CandidateStation._({
    required this.id,
    required this.lineId,
    required this.name,
    required this.canBoard,
  });

  final String id;
  final String lineId;
  final String name;
  final bool canBoard;
}

class CandidateRouteStep {
  const CandidateRouteStep._(
      this.fromId, this.toId, this.kind, this.transferType);

  final String fromId;
  final String toId;
  final String kind;
  final String? transferType;

  bool get isRide => kind == 'ride';
}

/// A user-facing physical station group. Instances are joined only by an
/// explicit, queryable transfer edge in the candidate graph.
class CandidateStationGroup {
  const CandidateStationGroup({
    required this.name,
    required this.stations,
  });

  final String name;
  final List<CandidateStation> stations;

  List<String> get stationIds =>
      stations.map((station) => station.id).toList(growable: false);

  List<String> get lineIds => stations
      .map((station) => station.lineId)
      .toSet()
      .toList(growable: false);
}

class CandidateRoute {
  const CandidateRoute._({
    required this.transferCount,
    required this.rideStops,
    required this.operatorPlannedRideSec,
    required this.unobservedRideEdges,
    required this.steps,
  });

  final int transferCount;
  final int rideStops;

  /// The sum of matched riding observations, or null if any ride is unobserved.
  final int? operatorPlannedRideSec;
  final int unobservedRideEdges;
  final List<CandidateRouteStep> steps;
}

typedef _Cost = ({int transfers, int rideStops, int edges});
typedef _QueueEntry = ({String nodeId, _Cost cost});

int _compareCosts(_Cost a, _Cost b) {
  final transfers = a.transfers.compareTo(b.transfers);
  if (transfers != 0) return transfers;
  final rideStops = a.rideStops.compareTo(b.rideStops);
  if (rideStops != 0) return rideStops;
  return a.edges.compareTo(b.edges);
}

class _RideObservation {
  const _RideObservation(this.destinations, this.seconds);

  final List<String> destinations;
  final int seconds;

  bool matches(List<CandidateRouteStep> steps, int start) {
    if (start + destinations.length > steps.length) return false;
    for (var offset = 0; offset < destinations.length; offset++) {
      final step = steps[start + offset];
      if (!step.isRide || step.toId != destinations[offset]) return false;
    }
    return true;
  }
}

/// Directed topology query for the separately generated Beijing candidate graph.
class CandidateMetroNetwork {
  CandidateMetroNetwork._({
    required this.asOf,
    required this.lines,
    required this.stations,
    required this.stationById,
    required this.stationGroups,
    required Map<String, List<CandidateRouteStep>> adjacency,
    required Map<String, List<_RideObservation>> observations,
  })  : _adjacency = adjacency,
        _observations = observations;

  final String? asOf;
  final List<CandidateLine> lines;
  final List<CandidateStation> stations;
  final Map<String, CandidateStation> stationById;
  final List<CandidateStationGroup> stationGroups;
  final Map<String, List<CandidateRouteStep>> _adjacency;
  final Map<String, List<_RideObservation>> _observations;

  factory CandidateMetroNetwork.fromJson(Map<String, dynamic> data) {
    if (data['schema'] != 'metromind.beijing_route_candidate.v1') {
      throw const FormatException('北京候选路网版本不受支持');
    }

    final lines = _objects(data['lines']).map(
      (line) => CandidateLine._(line['id'] as String, line['name'] as String),
    );
    final stations = _objects(data['nodes'])
        .map(
          (node) => CandidateStation._(
            id: node['id'] as String,
            lineId: node['lineId'] as String,
            name: node['name'] as String,
            canBoard: node['canBoardInCandidate'] as bool,
          ),
        )
        .toList();
    final stationById = {for (final station in stations) station.id: station};
    final adjacency = <String, List<CandidateRouteStep>>{};
    final availableTransfers = _objects(data['transferEdges']).where(
      (edge) => edge['availableForTopologyQuery'] == true,
    );
    for (final edge in [
      ..._objects(data['rideEdges']),
      ...availableTransfers
    ]) {
      final from = edge['from'] as String;
      final to = edge['to'] as String;
      if (!stationById.containsKey(from) || !stationById.containsKey(to)) {
        throw FormatException('候选区间引用未知站位: $from → $to');
      }
      final step = CandidateRouteStep._(
        from,
        to,
        edge['kind'] as String,
        edge['transferType'] as String?,
      );
      (adjacency[from] ??= []).add(step);
    }

    final observations = <String, List<_RideObservation>>{};
    for (final edge in _objects(data['operatorPlannedEdges'] ?? const [])) {
      final seconds = edge['plannerDeltaSec'] as int?;
      if (seconds == null) continue;
      final from = edge['from'] as String;
      (observations[from] ??= []).add(_RideObservation([
        ...(edge['viaTrackNodeIds'] as List).cast<String>(),
        edge['to'] as String,
      ], seconds));
    }
    for (final paths in observations.values) {
      paths.sort(
          (a, b) => b.destinations.length.compareTo(a.destinations.length));
    }

    // Build user-facing station groups only from explicit, queryable transfer
    // edges. A repeated station name by itself is never treated as identity.
    final parent = {for (final station in stations) station.id: station.id};
    String rootOf(String id) {
      var root = id;
      while (parent[root] != root) {
        root = parent[root]!;
      }
      var current = id;
      while (parent[current] != root) {
        final next = parent[current]!;
        parent[current] = root;
        current = next;
      }
      return root;
    }

    for (final entry in adjacency.entries) {
      final from = stationById[entry.key]!;
      for (final step in entry.value.where((step) => !step.isRide)) {
        final to = stationById[step.toId]!;
        if (!from.canBoard ||
            !to.canBoard ||
            from.name != to.name) {
          continue;
        }
        final fromRoot = rootOf(from.id);
        final toRoot = rootOf(to.id);
        if (fromRoot != toRoot) parent[toRoot] = fromRoot;
      }
    }

    final groupedStations = <String, List<CandidateStation>>{};
    for (final station in stations.where((station) => station.canBoard)) {
      (groupedStations[rootOf(station.id)] ??= []).add(station);
    }
    final stationGroups = groupedStations.values
        .map((members) {
          members.sort((a, b) => a.lineId.compareTo(b.lineId));
          return CandidateStationGroup(
            name: members.first.name,
            stations: List.unmodifiable(members),
          );
        })
        .toList()
      ..sort((a, b) => a.name.compareTo(b.name));

    return CandidateMetroNetwork._(
      asOf: data['asOf'] as String?,
      lines: List.unmodifiable(lines),
      stations: List.unmodifiable(stations),
      stationById: Map.unmodifiable(stationById),
      stationGroups: List.unmodifiable(stationGroups),
      adjacency: adjacency,
      observations: observations,
    );
  }

  static Iterable<Map<String, dynamic>> _objects(Object? value) =>
      (value as List).cast<Map<String, dynamic>>();

  /// Finds a route between physical station groups without asking the user
  /// to choose a line-specific instance.
  CandidateRoute? findRouteBetweenGroups(
    CandidateStationGroup from,
    CandidateStationGroup to,
  ) =>
      findRouteBetweenStationIds(from.stationIds, to.stationIds);

  /// Compatibility entry point for callers that already have exact node IDs.
  CandidateRoute? findRoute(String fromId, String toId) =>
      findRouteBetweenStationIds([fromId], [toId]);

  /// Multi-source/multi-target directed search. Only instances connected into
  /// the supplied groups by explicit transfer edges may act as endpoints.
  CandidateRoute? findRouteBetweenStationIds(
    Iterable<String> fromIds,
    Iterable<String> toIds,
  ) {
    final starts = fromIds
        .where((id) => stationById[id]?.canBoard == true)
        .toSet()
        .toList()
      ..sort();
    final targets = toIds
        .where((id) => stationById[id]?.canBoard == true)
        .toSet();
    if (starts.isEmpty || targets.isEmpty) return null;

    const zero = (transfers: 0, rideStops: 0, edges: 0);
    final best = <String, _Cost>{};
    final previous = <String, CandidateRouteStep>{};
    final queue = PriorityQueue<_QueueEntry>((a, b) {
      final cost = _compareCosts(a.cost, b.cost);
      return cost == 0 ? a.nodeId.compareTo(b.nodeId) : cost;
    });
    for (final start in starts) {
      best[start] = zero;
      queue.add((nodeId: start, cost: zero));
    }

    while (queue.isNotEmpty) {
      final current = queue.removeFirst();
      if (best[current.nodeId] != current.cost) continue;
      if (targets.contains(current.nodeId)) {
        return _buildRoute(current.nodeId, current.cost, previous);
      }
      for (final step in _adjacency[current.nodeId] ?? const []) {
        final arrivesAtRideStop =
            step.isRide && stationById[step.toId]!.canBoard;
        final nextCost = (
          transfers: current.cost.transfers + (step.isRide ? 0 : 1),
          rideStops: current.cost.rideStops + (arrivesAtRideStop ? 1 : 0),
          edges: current.cost.edges + 1,
        );
        final knownCost = best[step.toId];
        if (knownCost == null || _compareCosts(nextCost, knownCost) < 0) {
          best[step.toId] = nextCost;
          previous[step.toId] = step;
          queue.add((nodeId: step.toId, cost: nextCost));
        }
      }
    }
    return null;
  }

  CandidateRoute _buildRoute(
    String endId,
    _Cost cost,
    Map<String, CandidateRouteStep> previous,
  ) {
    final reversedSteps = <CandidateRouteStep>[];
    for (var step = previous[endId];
        step != null;
        step = previous[step.fromId]) {
      reversedSteps.add(step);
    }
    final steps = List<CandidateRouteStep>.unmodifiable(reversedSteps.reversed);
    var plannedSeconds = 0;
    var unobservedEdges = 0;
    var index = 0;
    while (index < steps.length) {
      final step = steps[index];
      if (!step.isRide) {
        index++;
        continue;
      }
      final observation = _observations[step.fromId]
          ?.where((path) => path.matches(steps, index))
          .firstOrNull;
      if (observation == null) {
        unobservedEdges++;
        index++;
      } else {
        plannedSeconds += observation.seconds;
        index += observation.destinations.length;
      }
    }
    return CandidateRoute._(
      transferCount: cost.transfers,
      rideStops: cost.rideStops,
      operatorPlannedRideSec: unobservedEdges == 0 ? plannedSeconds : null,
      unobservedRideEdges: unobservedEdges,
      steps: steps,
    );
  }
}
