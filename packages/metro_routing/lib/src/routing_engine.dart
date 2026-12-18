import 'package:metro_domain/metro_domain.dart';

import 'priority_queue.dart';

class _LineInfo {
  const _LineInfo({
    required this.id,
    required this.name,
    required this.avgWaitSec,
    required this.fareType,
    required this.independentPriceYuan,
  });

  final String id;
  final String name;
  final int avgWaitSec;
  final String fareType;
  final int independentPriceYuan;

  factory _LineInfo.fromJson(Map<String, dynamic> json) => _LineInfo(
        id: json['id'] as String,
        name: json['name'] as String,
        avgWaitSec: json['avgWaitSec'] as int,
        fareType: json['fareType'] as String,
        independentPriceYuan: json['independentPriceYuan'] as int,
      );
}

class _GraphEdge {
  const _GraphEdge({
    required this.id,
    required this.toNode,
    required this.type,
    required this.lineId,
    required this.durationSec,
    required this.walkSec,
    required this.waitSec,
    required this.distanceMeters,
    required this.continuousBilling,
    required this.accessible,
    this.tip = '',
  });

  final String id;
  final String toNode;
  final String type;
  final String lineId;
  final int durationSec;
  final int walkSec;
  final int waitSec;
  final int distanceMeters;
  final bool continuousBilling;
  final bool accessible;
  final String tip;

  int get totalWeightSec => durationSec + walkSec + waitSec;
  bool get countsAsTransfer => type == 'in_station' || type == 'virtual';
  bool get isRide => type == 'ride';
}

class _Cost {
  const _Cost(this.transfers, this.timeSec);

  final int transfers;
  final int timeSec;
}

class _QueueEntry {
  const _QueueEntry(this.node, this.cost, this.sequence);

  final String node;
  final _Cost cost;
  final int sequence;
}

class _Previous {
  const _Previous(this.fromNode, this.edge);

  final String fromNode;
  final _GraphEdge edge;
}

class _FareCalculator {
  _FareCalculator(Map<String, dynamic> rules)
      : _tiers = (rules['baseTiers'] as List<dynamic>)
            .map((tier) => Map<String, dynamic>.from(tier as Map))
            .toList()
          ..sort((a, b) =>
              (a['maxMeters'] as int).compareTo(b['maxMeters'] as int)),
        _extraStepMeters = rules['extraStepMeters'] as int,
        _extraStepPriceYuan = rules['extraStepPriceYuan'] as int {
    if (_tiers.isEmpty || _extraStepMeters <= 0 || _extraStepPriceYuan < 0) {
      throw const FormatException('票价规则无效');
    }
  }

  final List<Map<String, dynamic>> _tiers;
  final int _extraStepMeters;
  final int _extraStepPriceYuan;

  int _standardFare(int meters) {
    if (meters <= 0) return 0;
    for (final tier in _tiers) {
      if (meters <= (tier['maxMeters'] as int)) {
        return tier['priceYuan'] as int;
      }
    }
    final last = _tiers.last;
    final extraMeters = meters - (last['maxMeters'] as int);
    final extraSteps = (extraMeters + _extraStepMeters - 1) ~/ _extraStepMeters;
    return (last['priceYuan'] as int) + extraSteps * _extraStepPriceYuan;
  }

  int calculate(List<_GraphEdge> edges, Map<String, _LineInfo> lines) {
    var total = 0;
    var standardMeters = 0;
    final billedIndependentLines = <String>{};

    for (final edge in edges) {
      if (edge.isRide) {
        final line = lines[edge.lineId];
        if (line == null) {
          throw FormatException('区间引用未知线路: ${edge.lineId}');
        }
        if (line.fareType == 'independent') {
          if (billedIndependentLines.add(line.id)) {
            total += line.independentPriceYuan;
          }
        } else {
          standardMeters += edge.distanceMeters;
        }
      } else if (!edge.continuousBilling) {
        total += _standardFare(standardMeters);
        standardMeters = 0;
        // A non-continuous exit starts a new billing journey segment.
        billedIndependentLines.clear();
      }
    }
    return total + _standardFare(standardMeters);
  }
}

/// Pure-Dart, deterministic route planner over station-line graph nodes.
class MetroRoutingEngine implements MetroRoutePlanner {
  static Future<MetroRoutingEngine> fromRepository(
    MetroNetworkRepository repository,
  ) async {
    final metadata = await repository.getMetadata();
    final lines = await repository.getLines();
    final stations = await repository.getStations();
    final segments = await repository.getSegments();
    final transfers = await repository.getTransfers();
    final fareRules = await repository.getFareRules();

    String evidence(EvidenceLevel level) => switch (level) {
          EvidenceLevel.a => 'A',
          EvidenceLevel.b => 'B',
          EvidenceLevel.c => 'C',
        };

    return MetroRoutingEngine.fromNetworkJson({
      'meta': {
        'cityId': metadata.cityId,
        'version': metadata.version,
        'schemaVersion': metadata.schemaVersion,
        'generatedAt': metadata.generatedAt.toIso8601String(),
      },
      'lines': lines
          .map((line) => {
                'id': line.id,
                'name': line.name,
                'color': line.color,
                'avgWaitSec': line.averageWaitSec,
                'isLoop': line.isLoop,
                'fareType': line.fareType == MetroFareType.standard
                    ? 'standard'
                    : 'independent',
                'independentPriceYuan': line.independentPriceYuan,
              })
          .toList(),
      'stations': stations
          .map((station) => {
                'id': station.id,
                'name': station.name,
                'aliases': station.aliases,
                'schematicX': station.schematicX,
                'schematicY': station.schematicY,
                'toilet': station.toilet,
                'exits': station.exits,
              })
          .toList(),
      'segments': segments
          .map((segment) => {
                'id': segment.id,
                'lineId': segment.lineId,
                'fromStation': segment.fromStationId,
                'toStation': segment.toStationId,
                'durationSec': segment.durationSec,
                'distanceMeters': segment.distanceMeters,
                'bidirectional': segment.bidirectional,
                'accessible': segment.accessible,
                'pathPoints': segment.pathPoints,
                'evidenceLevel': evidence(segment.evidenceLevel),
                'sourceId': segment.sourceId,
              })
          .toList(),
      'transfers': transfers
          .map((transfer) => {
                'stationId': transfer.stationId,
                'fromLine': transfer.fromLineId,
                'toLine': transfer.toLineId,
                'transferType': switch (transfer.type) {
                  MetroTransferType.inStation => 'in_station',
                  MetroTransferType.virtual => 'virtual',
                  MetroTransferType.throughRunning => 'through_running',
                },
                'walkSec': transfer.walkSec,
                'continuousBilling': transfer.continuousBilling,
                'accessible': transfer.accessible,
                'tip': transfer.tip,
                'evidenceLevel': evidence(transfer.evidenceLevel),
              })
          .toList(),
      'fareRules': {
        'baseTiers': fareRules.baseTiers
            .map((tier) => {
                  'maxMeters': tier.maxMeters,
                  'priceYuan': tier.priceYuan,
                })
            .toList(),
        'extraStepMeters': fareRules.extraStepMeters,
        'extraStepPriceYuan': fareRules.extraStepPriceYuan,
      },
    });
  }

  MetroRoutingEngine.fromNetworkJson(Map<String, dynamic> data)
      : cityId = (data['meta'] as Map<String, dynamic>)['cityId'] as String,
        dataVersion =
            (data['meta'] as Map<String, dynamic>)['version'] as String,
        _fareCalculator = _FareCalculator(
          Map<String, dynamic>.from(data['fareRules'] as Map),
        ) {
    for (final raw in data['lines'] as List<dynamic>) {
      final line = _LineInfo.fromJson(Map<String, dynamic>.from(raw as Map));
      if (_lines.containsKey(line.id)) {
        throw FormatException('线路 ID 重复: ${line.id}');
      }
      if (line.avgWaitSec < 0 ||
          line.independentPriceYuan < 0 ||
          !const {'standard', 'independent'}.contains(line.fareType)) {
        throw FormatException('线路配置无效: ${line.id}');
      }
      _lines[line.id] = line;
    }

    for (final raw in data['stations'] as List<dynamic>) {
      final station = Map<String, dynamic>.from(raw as Map);
      final id = station['id'] as String;
      if (_stationNames.containsKey(id)) {
        throw FormatException('站点 ID 重复: $id');
      }
      _stationNames[id] = station['name'] as String;
    }

    _buildGraph(data);
  }

  final String cityId;
  final String dataVersion;
  final Map<String, _LineInfo> _lines = {};
  final Map<String, String> _stationNames = {};
  final Map<String, Set<String>> _stationLines = {};
  final Map<String, List<_GraphEdge>> _graph = {};
  final _FareCalculator _fareCalculator;

  String _node(String stationId, String lineId) => '$stationId@$lineId';

  void _registerNode(String stationId, String lineId) {
    if (!_stationNames.containsKey(stationId)) {
      throw FormatException('区间或换乘引用未知站点: $stationId');
    }
    if (!_lines.containsKey(lineId)) {
      throw FormatException('区间或换乘引用未知线路: $lineId');
    }
    final key = _node(stationId, lineId);
    _graph.putIfAbsent(key, () => <_GraphEdge>[]);
    _stationLines.putIfAbsent(stationId, () => <String>{}).add(lineId);
  }

  void _addEdge(String fromNode, _GraphEdge edge) {
    _graph.putIfAbsent(fromNode, () => <_GraphEdge>[]).add(edge);
  }

  void _buildGraph(Map<String, dynamic> data) {
    for (final raw in data['segments'] as List<dynamic>) {
      final segment = Map<String, dynamic>.from(raw as Map);
      final id = segment['id'] as String;
      final lineId = segment['lineId'] as String;
      final fromStation = segment['fromStation'] as String;
      final toStation = segment['toStation'] as String;
      final duration = segment['durationSec'] as int;
      final distance = segment['distanceMeters'] as int;
      if (duration <= 0 || distance <= 0) {
        throw FormatException('区间耗时和里程必须大于 0: $id');
      }

      _registerNode(fromStation, lineId);
      _registerNode(toStation, lineId);
      final fromNode = _node(fromStation, lineId);
      final toNode = _node(toStation, lineId);
      _addEdge(
          fromNode,
          _GraphEdge(
            id: id,
            toNode: toNode,
            type: 'ride',
            lineId: lineId,
            durationSec: duration,
            walkSec: 0,
            waitSec: 0,
            distanceMeters: distance,
            continuousBilling: true,
            accessible: segment['accessible'] as bool? ?? false,
          ));
      if (segment['bidirectional'] == true) {
        _addEdge(
            toNode,
            _GraphEdge(
              id: id,
              toNode: fromNode,
              type: 'ride',
              lineId: lineId,
              durationSec: duration,
              walkSec: 0,
              waitSec: 0,
              distanceMeters: distance,
              continuousBilling: true,
              accessible: segment['accessible'] as bool? ?? false,
            ));
      }
    }

    for (final raw in data['transfers'] as List<dynamic>) {
      final transfer = Map<String, dynamic>.from(raw as Map);
      final stationId = transfer['stationId'] as String;
      final fromLine = transfer['fromLine'] as String;
      final toLine = transfer['toLine'] as String;
      final type = transfer['transferType'] as String;
      final walkSec = transfer['walkSec'] as int;
      if (!const {'in_station', 'virtual', 'through_running'}.contains(type) ||
          walkSec < 0 ||
          (type == 'through_running' && walkSec != 0)) {
        throw FormatException('换乘类型或步行时间无效: $stationId');
      }

      _registerNode(stationId, fromLine);
      _registerNode(stationId, toLine);
      final fromNode = _node(stationId, fromLine);
      final toNode = _node(stationId, toLine);
      final targetLine = _lines[toLine]!;
      final waitSec = type == 'through_running' ? 0 : targetLine.avgWaitSec;

      _addEdge(
          fromNode,
          _GraphEdge(
            id: 'transfer:$stationId:$fromLine:$toLine',
            toNode: toNode,
            type: type,
            lineId: toLine,
            durationSec: 0,
            walkSec: walkSec,
            waitSec: waitSec,
            distanceMeters: 0,
            continuousBilling: transfer['continuousBilling'] as bool? ?? true,
            accessible: transfer['accessible'] as bool? ?? false,
            tip: transfer['tip'] as String? ?? '',
          ));
    }
  }

  bool _isBetter(_Cost candidate, _Cost current, RouteOptimization mode) {
    if (mode == RouteOptimization.fewestTransfers) {
      if (candidate.transfers != current.transfers) {
        return candidate.transfers < current.transfers;
      }
      return candidate.timeSec < current.timeSec;
    }
    if (candidate.timeSec != current.timeSec) {
      return candidate.timeSec < current.timeSec;
    }
    return candidate.transfers < current.transfers;
  }

  int _compareCost(_Cost a, _Cost b, RouteOptimization mode) {
    if (mode == RouteOptimization.fewestTransfers) {
      final transferCompare = a.transfers.compareTo(b.transfers);
      return transferCompare != 0
          ? transferCompare
          : a.timeSec.compareTo(b.timeSec);
    }
    final timeCompare = a.timeSec.compareTo(b.timeSec);
    return timeCompare != 0 ? timeCompare : a.transfers.compareTo(b.transfers);
  }

  @override
  Future<RouteResult> plan(RouteRequest request) async {
    if (request.cityId != cityId) {
      return _emptyResult(RouteStatus.invalidRequest);
    }
    return planRoute(
      startStationId: request.startStationId,
      endStationId: request.endStationId,
      optimization: request.optimization,
      accessibleOnly: request.accessibleOnly,
    );
  }

  RouteResult planRoute({
    required String startStationId,
    required String endStationId,
    RouteOptimization optimization = RouteOptimization.fastest,
    bool accessibleOnly = false,
  }) {
    if (startStationId.trim().isEmpty || endStationId.trim().isEmpty) {
      return _emptyResult(RouteStatus.invalidRequest);
    }
    if (!_stationLines.containsKey(startStationId) ||
        !_stationLines.containsKey(endStationId)) {
      return _emptyResult(RouteStatus.stationUnavailable);
    }
    if (startStationId == endStationId) {
      return _emptyResult(RouteStatus.sameStation);
    }

    final best = <String, _Cost>{};
    final previous = <String, _Previous>{};
    final queue = PriorityQueue<_QueueEntry>((a, b) {
      final costOrder = _compareCost(a.cost, b.cost, optimization);
      return costOrder != 0 ? costOrder : a.sequence.compareTo(b.sequence);
    });
    final startLines = _stationLines[startStationId]!.toList()..sort();
    var queueSequence = 0;

    for (final lineId in startLines) {
      final startNode = _node(startStationId, lineId);
      final initialCost = _Cost(0, _lines[lineId]!.avgWaitSec);
      best[startNode] = initialCost;
      queue.add(_QueueEntry(startNode, initialCost, queueSequence++));
    }

    String? targetNode;
    while (queue.isNotEmpty) {
      final current = queue.removeFirst();
      final known = best[current.node];
      if (known == null ||
          _compareCost(current.cost, known, optimization) != 0) {
        continue;
      }

      if (current.node.startsWith('$endStationId@')) {
        targetNode = current.node;
        break;
      }

      for (final edge in _graph[current.node] ?? const <_GraphEdge>[]) {
        if (accessibleOnly && !edge.accessible) continue;
        final candidate = _Cost(
          current.cost.transfers + (edge.countsAsTransfer ? 1 : 0),
          current.cost.timeSec + edge.totalWeightSec,
        );
        final old = best[edge.toNode];
        if (old == null || _isBetter(candidate, old, optimization)) {
          best[edge.toNode] = candidate;
          previous[edge.toNode] = _Previous(current.node, edge);
          queue.add(_QueueEntry(edge.toNode, candidate, queueSequence++));
        }
      }
    }

    if (targetNode == null) return _emptyResult(RouteStatus.unreachable);
    return _buildResult(targetNode, previous, best[targetNode]!);
  }

  RouteResult _emptyResult(RouteStatus status) => RouteResult(
        status: status,
        dataVersion: dataVersion,
      );

  RouteResult _buildResult(
    String targetNode,
    Map<String, _Previous> previous,
    _Cost cost,
  ) {
    final edges = <_GraphEdge>[];
    final nodes = <String>[targetNode];
    var current = targetNode;
    while (previous.containsKey(current)) {
      final record = previous[current]!;
      edges.insert(0, record.edge);
      nodes.insert(0, record.fromNode);
      current = record.fromNode;
    }

    final firstLineId = nodes.first.split('@').last;
    var waitDuration = _lines[firstLineId]!.avgWaitSec;
    var rideDuration = 0;
    var walkDuration = 0;
    final steps = <RouteStep>[];
    final linesUsed = <String>[];

    var index = 0;
    while (index < edges.length) {
      final edge = edges[index];
      final fromStation = nodes[index].split('@').first;
      final toStation = edge.toNode.split('@').first;

      if (edge.isRide) {
        final lineId = edge.lineId;
        if (linesUsed.isEmpty || linesUsed.last != lineId) {
          linesUsed.add(lineId);
        }
        final startStation = fromStation;
        var endStation = toStation;
        var segmentDuration = 0;
        final edgeIds = <String>[];
        while (index < edges.length &&
            edges[index].isRide &&
            edges[index].lineId == lineId) {
          final rideEdge = edges[index];
          segmentDuration += rideEdge.durationSec;
          rideDuration += rideEdge.durationSec;
          endStation = rideEdge.toNode.split('@').first;
          edgeIds.add(rideEdge.id);
          index++;
        }
        steps.add(RouteStep(
          type: RouteStepType.ride,
          summary:
              '乘坐 ${_lines[lineId]!.name}：${_stationNames[startStation]} → ${_stationNames[endStation]}（${edgeIds.length}站）',
          durationSec: segmentDuration,
          fromStationId: startStation,
          toStationId: endStation,
          lineId: lineId,
          edgeIds: edgeIds,
        ));
      } else {
        walkDuration += edge.walkSec;
        waitDuration += edge.waitSec;
        final isThrough = edge.type == 'through_running';
        steps.add(RouteStep(
          type:
              isThrough ? RouteStepType.throughRunning : RouteStepType.transfer,
          summary: isThrough
              ? '在 ${_stationNames[fromStation]} 贯通直达 ${_lines[edge.lineId]!.name}（无需下车）'
              : '在 ${_stationNames[fromStation]} 换乘 ${_lines[edge.lineId]!.name}（步行约 ${(edge.walkSec / 60).ceil()} 分钟）',
          durationSec: edge.totalWeightSec,
          tip: edge.tip,
          fromStationId: fromStation,
          toStationId: toStation,
          lineId: edge.lineId,
          edgeIds: [edge.id],
        ));
        index++;
      }
    }

    final fare = _fareCalculator.calculate(edges, _lines);
    return RouteResult(
      status: RouteStatus.ok,
      dataVersion: dataVersion,
      totalDurationSec: cost.timeSec,
      rideDurationSec: rideDuration,
      waitDurationSec: waitDuration,
      walkDurationSec: walkDuration,
      transferCount: cost.transfers,
      totalFareYuan: fare,
      linesUsed: linesUsed,
      steps: steps,
    );
  }
}
