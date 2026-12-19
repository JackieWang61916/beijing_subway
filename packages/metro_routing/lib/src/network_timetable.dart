import 'candidate_metro_network.dart';
import 'priority_queue.dart';

/// An offline comparison of candidate station clocks. Not a RouteResult or an
/// assertion about a physical train, a service date, or exact arrival times.
class TimetableStep {
  final String from, to, lineId, direction;
  final List<String> nodeIds;
  final int startSeconds, endSeconds, waitSeconds, bufferSeconds;
  final String? walkBasis, transferType, topologyStatus;
  final int? sourceRowId, firstEventId, loopContinuationId;
  final bool reboard;
  final List<String> passing;
  int get durationSeconds => endSeconds - startSeconds;
  bool get isWalk => walkBasis != null;
  int get rideStops => isWalk ? 0 : nodeIds.length - 1 - passing.length;
  TimetableStep._(
      this.from,
      this.to,
      this.lineId,
      this.direction,
      this.nodeIds,
      this.startSeconds,
      this.endSeconds,
      this.waitSeconds,
      this.bufferSeconds,
      this.walkBasis,
      this.transferType,
      this.topologyStatus,
      this.sourceRowId,
      this.firstEventId,
      this.loopContinuationId,
      this.reboard,
      this.passing);
}

class TimetableOption {
  final List<TimetableStep> steps;
  final int querySeconds;
  TimetableOption._(this.steps, this.querySeconds);
  int get endSeconds => steps.last.endSeconds;
  int get elapsedSeconds => endSeconds - querySeconds;
  int get walkSeconds =>
      steps.where((s) => s.isWalk).fold(0, (sum, s) => sum + s.durationSeconds);
  int get rideStops => steps.fold(0, (sum, s) => sum + s.rideStops);
  int get transfers => steps.where((s) => s.isWalk || s.reboard).length;
  bool get hasAssumption => steps.any((s) => s.walkBasis == 'unknown');
  String get via =>
      steps.where((s) => s.isWalk || s.reboard).map((s) => s.from).join(' · ');
}

class _Pattern {
  final String direction;
  final List<String> nodes;
  final List<List<int>> rows;
  final Set<int> passing;
  final int boardLimit;
  _Pattern(Map<String, dynamic> p)
      : direction = p['direction'] as String,
        nodes = List<String>.from(p['nodes'] as List),
        passing = Set<int>.from(p['passing'] as List),
        boardLimit = p['boardLimit'] as int,
        rows = [
          for (final row in p['runs'] as List) List<int>.from(row as List)
        ] {
    if (boardLimit < 2 || boardLimit > nodes.length || rows.isEmpty)
      throw const FormatException('交路不完整');
    List<int>? prior;
    for (final row in rows) {
      if (row.length != nodes.length + 2 ||
          row[2] < 0 ||
          row.last >= 2880 ||
          row[0] <= 0 ||
          (nodes.length > boardLimit) != (row[1] > 0)) {
        throw const FormatException('缺少班次或跨环线依据');
      }
      for (var j = 2; j < row.length; j++) {
        if ((j > 2 && row[j] <= row[j - 1]) ||
            (prior != null && row[j] < prior[j])) {
          throw const FormatException('时刻或班序错误');
        }
      }
      prior = row;
    }
  }

  // Every column is ordered, so later trains of this exact stopping pattern
  // cannot improve any downstream clock. Express patterns are searched separately.
  List<int>? next(int at, int seconds) {
    var low = 0, high = rows.length;
    while (low < high) {
      final mid = (low + high) ~/ 2;
      if (rows[mid][at + 2] * 60 < seconds) {
        low = mid + 1;
      } else {
        high = mid;
      }
    }
    return low < rows.length ? rows[low] : null;
  }
}

typedef _Board = ({_Pattern pattern, int at});
typedef _Walk = ({
  String to,
  String basis,
  String kind,
  String topologyStatus,
  int? seconds,
  int? row
});
typedef _Ride = ({_Board board, int end, List<int> run});

class _Label {
  final String id;
  final int clock, changes;
  final _Label? prev;
  final _Ride? ride;
  final _Walk? walk;
  _Label(this.id, this.clock, this.changes, {this.prev, this.ride, this.walk});

  static int compare(_Label a, _Label b) {
    final time = a.clock.compareTo(b.clock);
    if (time != 0) return time;
    final transfers = a.changes.compareTo(b.changes);
    return transfers != 0 ? transfers : a.id.compareTo(b.id);
  }
}

typedef StationService = ({
  String direction,
  String nextStop,
  int firstMinute,
  int lastMinute
});

class NetworkTimetable {
  final CandidateMetroNetwork network;
  final String asOf;
  final _boarding = List.generate(7, (_) => <String, List<_Board>>{});
  final _walking = <String, List<_Walk>>{};

  NetworkTimetable.fromJson(this.network, Map<String, dynamic> data)
      : asOf = data['asOf'] as String {
    if (data['schema'] != 'metromind.network_timetable.v11' ||
        data['routingEligible'] != false ||
        data['productionPromotionAllowed'] != false ||
        data['physicalTripIdentity'] != 'not_proven' ||
        data['timeBasis'] != 'station_departure_minutes') {
      throw const FormatException('不支持的试算数据');
    }
    final nodes = network.stationById;
    for (final item
        in (data['patterns'] as List).cast<Map<String, dynamic>>()) {
      final pattern = _Pattern(item);
      final line = nodes[pattern.nodes.first]?.lineId;
      if (pattern.nodes.any(
          (id) => nodes[id]?.canBoard != true || nodes[id]!.lineId != line)) {
        throw const FormatException('交路与线网不符');
      }
      for (final day in (item['weekdays'] as List).cast<int>()) {
        final board = _boarding[day - 1];
        for (int i = 0;
            i < pattern.boardLimit && i < pattern.nodes.length - 1;
            i++) {
          if (!pattern.passing.contains(i)) {
            (board[pattern.nodes[i]] ??= []).add((pattern: pattern, at: i));
          }
        }
      }
    }
    for (final item in (data['walks'] as List).cast<Map<String, dynamic>>()) {
      final from = item['fromNode'] as String, to = item['toNode'] as String;
      final seconds = item['seconds'] as int?;
      final basis = item['basis'] as String;
      if (nodes[from]?.canBoard != true ||
          nodes[to]?.canBoard != true ||
          (seconds == null) != (basis == 'unknown') ||
          (seconds != null && seconds <= 0)) {
        throw const FormatException('换乘记录有误');
      }
      (_walking[from] ??= []).add((
        to: to,
        seconds: seconds,
        basis: basis,
        kind: item['kind'] as String,
        topologyStatus: item['topologyStatus'] as String? ?? 'candidate',
        row: item['sourceRowId'] as int?
      ));
    }
  }

  /// Candidate departures by direction and next passenger stop. A terminal
  /// clock without an onward ride is never advertised as a departure.
  List<StationService> stationServices(String nodeId, int weekday) {
    if (weekday < 1 || weekday > 7)
      throw ArgumentError.value(weekday, 'weekday');
    final groups = <(String, String), StationService>{};
    for (final board in _boarding[weekday - 1][nodeId] ?? const <_Board>[]) {
      final p = board.pattern;
      var next = board.at + 1;
      while (next < p.nodes.length && p.passing.contains(next)) {
        next++;
      }
      if (next >= p.nodes.length) continue;
      final key = (p.direction, p.nodes[next]);
      final prev = groups[key];
      final first = p.rows.first[board.at + 2],
          last = p.rows.last[board.at + 2];
      groups[key] = (
        direction: p.direction,
        nextStop: network.stationById[p.nodes[next]]!.name,
        firstMinute:
            prev != null && prev.firstMinute < first ? prev.firstMinute : first,
        lastMinute:
            prev != null && prev.lastMinute > last ? prev.lastMinute : last
      );
    }
    return groups.values.toList()
      ..sort((a, b) => a.firstMinute.compareTo(b.firstMinute));
  }

  // Walk-ready and just-alighted states differ: changing trains on the same
  // line requires a later departure. Staying aboard is one downstream scan.
  Map<String, _Label> _search(CandidateStationGroup origin, int day, int minute,
      int margin, int unknown,
      {Set<String>? targets,
      Set<(String, String)> blocked = const <(String, String)>{}}) {
    if (day < 1 ||
        day > 7 ||
        minute < 0 ||
        minute >= 1440 ||
        margin < 0 ||
        unknown <= 0) {
      throw ArgumentError('无效的星期、站台时间或换乘时间');
    }
    final board = _boarding[day - 1];
    final queue = PriorityQueue<_Label>(_Label.compare);
    final best = <(String, bool), _Label>{};
    final found = <String, _Label>{};
    void relax(_Label entry) {
      final key = (entry.id, entry.ride != null);
      final old = best[key];
      if (old != null && _Label.compare(old, entry) <= 0) return;
      best[key] = entry;
      queue.add(entry);
    }

    for (final id in origin.stationIds) {
      relax(_Label(id, minute * 60, 0));
    }
    while (queue.isNotEmpty) {
      final x = queue.removeFirst();
      final reboard = x.ride != null;
      if (best[(x.id, reboard)] != x) continue;
      found.putIfAbsent(x.id, () => x);
      if (targets?.contains(x.id) == true) break;
      for (final walk in _walking[x.id] ?? const <_Walk>[]) {
        // A transfer is a platform-to-platform estimate, not a pedestrian
        // network. Never combine two of them to invent a shortcut.
        if (x.walk != null) break;
        if (blocked.contains((x.id, walk.to))) continue;
        // No interchange buffer is required after the final walk.
        final elapsed = (walk.seconds ?? unknown) +
            (targets?.contains(walk.to) == true ? 0 : margin);
        relax(_Label(walk.to, x.clock + elapsed, x.changes + 1,
            prev: x, walk: walk));
      }
      final ready = x.clock + (reboard ? (margin == 0 ? 1 : margin) : 0);
      for (final entry in board[x.id] ?? const <_Board>[]) {
        final p = entry.pattern;
        final run = p.next(entry.at, ready);
        if (run == null) continue;
        for (var i = entry.at + 1; i < p.nodes.length; i++) {
          final id = p.nodes[i];
          if (id == x.id) break;
          if (p.passing.contains(i)) continue;
          final t = run[i + 2] * 60;
          final changes = x.changes + (reboard ? 1 : 0);
          final old = best[(id, true)];
          if (old != null &&
              (old.clock < t || old.clock == t && old.changes <= changes))
            continue;
          relax(_Label(id, t, changes,
              prev: x, ride: (board: entry, end: i, run: run)));
        }
      }
    }
    return found;
  }

  TimetableOption _unpack(_Label end, int margin) {
    final reversed = <TimetableStep>[];
    final names = network.stationById;
    var x = end;
    while (x.prev != null) {
      final prev = x.prev!;
      final ride = x.ride, walk = x.walk;
      final p = ride?.board.pattern;
      final at = ride?.board.at;
      final ids =
          p == null ? [prev.id, x.id] : p.nodes.sublist(at!, ride!.end + 1);
      final start = ride == null ? prev.clock : ride.run[at! + 2] * 60;
      final reboard = ride != null && prev.ride != null;
      final buffer = reboard || (walk != null && x != end) ? margin : 0;
      reversed.add(TimetableStep._(
          names[prev.id]!.name,
          names[x.id]!.name,
          names[prev.id]!.lineId,
          p?.direction ?? '',
          ids,
          start,
          x.clock - (walk == null ? 0 : buffer),
          start - prev.clock - (reboard ? buffer : 0),
          buffer,
          walk?.basis,
          walk?.kind,
          walk?.topologyStatus,
          walk?.row,
          ride?.run.first,
          p != null && ride!.end >= p.boardLimit ? ride.run[1] : null,
          reboard, [
        if (p != null)
          for (final i in p.passing)
            if (i > at! && i < ride!.end) names[p.nodes[i]]!.name
      ]));
      x = prev;
    }
    return TimetableOption._(reversed.reversed.toList(), x.clock);
  }

  /// Audit all destinations with a single search. No OD list is stored.
  Set<CandidateStationGroup> reachable(
      CandidateStationGroup origin, int day, int minute) {
    final found = _search(origin, day, minute, 0, 300);
    return {
      for (final g in network.stationGroups)
        if (g != origin && g.stations.any((n) => found.containsKey(n.id))) g
    };
  }

  List<TimetableOption> compare(CandidateStationGroup origin,
      CandidateStationGroup destination, int weekday, int minute,
      {int bufferSeconds = 0,
      int unknownWalkSeconds = 300,
      int maxRoutes = 3,
      bool paretoOnly = false}) {
    // Generate K route deviations by blocking each transfer edge from every
    // accepted route, then retain only non-dominated time/transfer/walk
    // profiles. This keeps the interface small while exposing Pareto options.
    if (maxRoutes < 1) throw ArgumentError.value(maxRoutes, 'maxRoutes');
    final targets = destination.stationIds.toSet();
    if (origin.stationIds.any(targets.contains)) return [];
    TimetableOption? plan(Set<(String, String)> blocked) {
      final found = _search(
          origin, weekday, minute, bufferSeconds, unknownWalkSeconds,
          targets: targets, blocked: blocked);
      for (final id in targets) {
        final result = found[id];
        if (result != null) return _unpack(result, bufferSeconds);
      }
      return null;
    }

    final first = plan(const <(String, String)>{});
    if (first == null) return [];
    final options = <TimetableOption>[first];
    final candidates = <TimetableOption>[];
    final seen = {first.via};
    void addDeviations(TimetableOption route) {
      for (final step in route.steps.where((s) => s.isWalk)) {
        final other = plan({(step.nodeIds.first, step.nodeIds.last)});
        if (other != null && seen.add(other.via)) candidates.add(other);
      }
    }

    addDeviations(first);
    while (options.length < maxRoutes && candidates.isNotEmpty) {
      candidates.sort((a, b) {
        final time = a.endSeconds.compareTo(b.endSeconds);
        return time == 0 ? a.transfers.compareTo(b.transfers) : time;
      });
      final next = candidates.removeAt(0);
      options.add(next);
      addDeviations(next);
    }

    final pareto = (paretoOnly
            ? options.where((candidate) {
                return !options.any((other) {
                  if (identical(candidate, other)) return false;
                  final dominates =
                      other.elapsedSeconds <= candidate.elapsedSeconds &&
                          other.transfers <= candidate.transfers &&
                          other.walkSeconds <= candidate.walkSeconds;
                  return dominates &&
                      (other.elapsedSeconds < candidate.elapsedSeconds ||
                          other.transfers < candidate.transfers ||
                          other.walkSeconds < candidate.walkSeconds);
                });
              })
            : options)
        .toList();
    pareto.sort((a, b) {
      final time = a.endSeconds.compareTo(b.endSeconds);
      return time == 0 ? a.transfers.compareTo(b.transfers) : time;
    });
    return pareto.take(maxRoutes).toList();
  }
}
