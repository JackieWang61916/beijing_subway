import 'candidate_metro_network.dart';
import 'line10_loop_reference.dart';
import 'departure_review.dart';
import 'minute_review.dart';
import 'platform_evidence.dart';
import 'priority_queue.dart';

import 'transfer_reference.dart';

part 'timetable_loops.dart';
part 'timetable_search.dart';

/// An offline comparison of candidate station clocks. Not a RouteResult or an
/// assertion about a physical train, a service date, or exact arrival times.
class TimetableStep {
  final String from, to, lineId, direction;
  final List<String> nodeIds;
  final int startSeconds, endSeconds, waitSeconds, bufferSeconds;
  final String? walkBasis, transferType, topologyStatus;
  final int? sourceRowId, firstEventId, loopContinuationId;
  final bool reboard, through;
  final String? posterSource;
  final String? _minuteLabel;

  /// Candidate short-turn terminus on this ride, never a physical train identifier.
  final String? limitedTo;
  final List<String> passing;
  // T3 to T2 is a shared segment, regardless of which underlying row supplied the estimate.
  String get passengerDirection => lineId == 'CAE' &&
          nodeIds.first == 'CAE:code:9827' &&
          nodeIds.last == 'CAE:code:9825'
      ? '航站楼间'
      : direction;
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
      this.through,
      this.posterSource,
      this._minuteLabel,
      this.limitedTo,
      this.passing);
}

class TimetableOption {
  final List<TimetableStep> steps;

  /// Choose among already computed, service-feasible plans. The clock
  /// comparison always retains a minimum-change option when space permits.
  static TimetableOption? fewestChanges(List<TimetableOption> choices) =>
      choices.isEmpty
          ? null
          : choices.reduce((a, b) => _fewestChanges(a, b) <= 0 ? a : b);
  final int querySeconds;
  final List<String> boardingWarnings;
  TimetableOption._(this.steps, this.querySeconds, this.boardingWarnings);
  int get endSeconds => steps.last.endSeconds;
  int get elapsedSeconds => endSeconds - querySeconds;
  int get walkSeconds =>
      steps.where((s) => s.isWalk).fold(0, (sum, s) => sum + s.durationSeconds);
  int get rideStops => steps.fold(0, (sum, s) => sum + s.rideStops);
  int get transfers => steps.where((s) => s.isWalk || s.reboard).length;
  bool get canTryDirectionalWalk => steps.any((s) =>
      s.isWalk &&
      s.nodeIds.first == 'YZ:code:9637' &&
      s.nodeIds.last == 'YZ-T1:code:7929');
  bool get usesDirectionalTrial =>
      steps.any((s) => s.walkBasis == 'directional_trial');
  bool get hasAssumption =>
      steps.any((s) => s.walkBasis == 'unknown') || usesDirectionalTrial;

  /// Maximum time from passage entry to the next candidate train after
  /// reserving the extra margin. Never interpreted as a measured duration.
  ({int availableSeconds, int slackSeconds})? transferBudget(
      TimetableStep walk) {
    final at = steps.indexOf(walk);
    if (!walk.isWalk ||
        at < 0 ||
        at + 1 >= steps.length ||
        steps[at + 1].isWalk) return null;
    final seconds =
        steps[at + 1].startSeconds - walk.startSeconds - walk.bufferSeconds;
    return (
      availableSeconds: seconds,
      slackSeconds: seconds - walk.durationSeconds
    );
  }

  bool get usesPostedMinutes => steps.any((s) => s.posterSource != null);
  bool get usesTransferEstimate => steps.any((s) => const {
        'updated_estimate',
        'updated_reverse_estimate',
        'time_limited_estimate'
      }.contains(s.walkBasis));
  bool get usesInferredLoop => steps.any((s) => s.loopContinuationId != null);
  String get postedMinuteScope => steps
      .where((s) => s.posterSource != null)
      .map((s) =>
          s._minuteLabel ??
          switch (s.lineId) {
            'L10' => '10号线十里河',
            'L13' => '13号线西直门',
            'CAE' => '首都机场线进城',
            _ => '9号线',
          })
      .toSet()
      .join('、');

  String get posterPeriod => steps.any((s) =>
          s.posterSource != null &&
          (s._minuteLabel != null || s.lineId == 'L13' || s.lineId == 'CAE'))
      ? '核验站图'
      : '双休日站图';

  /// Interchanges immediately before/after a poster-based leg for which
  /// the walk consumes the whole connection. Boarding is not guaranteed.
  List<String> get noSlackAt => [
        for (var i = 1; i + 1 < steps.length; i++)
          if (steps[i].isWalk &&
              steps[i].bufferSeconds == 0 &&
              steps[i + 1].startSeconds == steps[i].endSeconds &&
              (steps[i - 1].posterSource != null ||
                  steps[i + 1].posterSource != null))
            steps[i].to,
      ];
  String get via =>
      steps.where((s) => s.isWalk || s.reboard).map((s) => s.from).join(' · ');
}

class _Pattern {
  final List<String>? posterKeys;
  final String direction;
  final List<String> nodes;
  final List<List<int>> rows;
  final Set<int> passing;
  final int boardLimit;
  final terminalEvents = <int>{};
  final throughRuns = <int, List<int>>{};
  final connections = <int, ({_Pattern pattern, List<int> run})>{};
  _Pattern(Map<String, dynamic> p)
      : posterKeys = (p['posterKeys'] as List?)?.cast<String>(),
        direction = p['direction'] as String,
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
  List<int>? next(int at, int seconds, Set<int>? avoid) {
    var low = 0, high = rows.length;
    while (low < high) {
      final mid = (low + high) ~/ 2;
      if (rows[mid][at + 2] * 60 < seconds) {
        low = mid + 1;
      } else {
        high = mid;
      }
    }
    for (; low < rows.length; low++) {
      final row = rows[low];
      if (avoid?.contains(row.first) ?? false) continue;
      return row;
    }
    return null;
  }
}

typedef _Board = ({_Pattern pattern, int at});
typedef _Walk = ({
  String to,
  String basis,
  String kind,
  String topologyStatus,
  int? seconds,
  int? row,
  int opens,
  int closes,
  WalkScope scope,
  List<int>? days,
  String? fromDirection,
  String? toDirection,
});
typedef _Ride = ({_Board board, int end, List<int> run});

class _Label {
  final String id;
  final int clock, changes, walking, walkCount;
  final _Label? prev;
  final _Ride? ride;
  final _Walk? walk;
  final int? enteredAt;
  final bool through;
  _Label(this.id, this.clock, this.changes,
      {this.prev,
      this.ride,
      this.walk,
      this.enteredAt,
      this.through = false,
      int walkDuration = 0})
      : walking = (prev?.walking ?? 0) + walkDuration,
        walkCount = (prev?.walkCount ?? 0) + (walk == null ? 0 : 1);

  bool covers(int time, int transfers, int walkTime) =>
      clock <= time && changes <= transfers && walking <= walkTime;

  static int compare(_Label a, _Label b) {
    final time = a.clock.compareTo(b.clock);
    if (time != 0) return time;
    final transfers = a.changes.compareTo(b.changes);
    if (transfers != 0) return transfers;
    final walk = a.walking.compareTo(b.walking);
    return walk != 0 ? walk : a.id.compareTo(b.id);
  }
}

typedef StationService = ({
  String direction,
  String nextStop,
  int firstMinute,
  int lastMinute
});

/// Published station boundaries, independent of the candidate trip search.
typedef StationBoundary = ({
  String direction,
  int first,
  String fullTo,
  int fullLast,
  List<(String, int)> short,
  bool differs,
  String sourceKey,
});

typedef BoundaryDifference = ({
  String label,
  int summary,
  int posted,
  String direction,
  String advice,
  String warning
});

class NetworkTimetable {
  /// Beijing's day picker selects the operating schedule. In this snapshot
  /// all post-midnight service ends before 03:00; no new trains start then.
  static int serviceMinuteOf(int clock) {
    if (clock < 0 || clock >= 1440) throw ArgumentError.value(clock, 'clock');
    return clock < 180 ? clock + 1440 : clock;
  }

  final CandidateMetroNetwork network;
  final String asOf;
  final String? baseAsOf;
  final bool hasWeekendReference;
  final bool hasLoopReference;
  final bool hasTransferReference;
  final bool hasDepartureReference;
  final bool hasMinuteReference;
  final bool hasPlatformEvidence;
  late final String? platformCheckedOn;
  late final String? minutesReviewedOn;
  final _minuteEvidence = <(int, int), ({String key, String label})>{};
  late final String? departuresReviewedOn;
  late final String? loopReviewedOn, transfersReviewedOn;
  final _reviewedClocks = <int, Map<String, String>>{};
  final _boarding = List.generate(7, (_) => <String, List<_Board>>{});
  final _walking = <String, List<_Walk>>{};
  final _approachSensitive = <String>{};
  final _references = <(String, int), List<StationBoundary>>{};
  final _warnings = <(String, int), String>{};
  final _disputedRuns = <String, Set<int>>{};
  final _entryAdvice = <String, int>{};
  final _stationWarnings = <(String, int), List<String>>{};
  final _boundaryDifferences = <(String, int), List<BoundaryDifference>>{};

  List<BoundaryDifference> boundaryDifferences(String node, int weekday) =>
      _boundaryDifferences[(node, weekday)] ?? const <BoundaryDifference>[];

  /// Only explain an unavailable plan within the actual disputed window.
  String? disputedBoundary(
      CandidateStationGroup origin, int day, int serviceMinute) {
    for (final id in origin.stationIds) {
      for (final row in boundaryDifferences(id, day)) {
        if (row.summary <= serviceMinute && serviceMinute <= row.posted)
          return row.warning;
      }
    }
    return null;
  }

  /// Lead time at the entrance. The actual query already starts on the platform.
  int? entryLeadMinutes(String line) => _entryAdvice[line];

  List<String> stationWarnings(String node, int weekday) =>
      List.unmodifiable(_stationWarnings[(node, weekday)] ?? const <String>[]);

  List<StationBoundary> stationBoundaries(String node, int weekday) =>
      List.unmodifiable(
          _references[(node, weekday)] ?? const <StationBoundary>[]);

  NetworkTimetable.fromJson(this.network, Map<String, dynamic> data)
      : asOf = data['asOf'] as String,
        hasWeekendReference = data.containsKey('stationReference'),
        hasLoopReference = data.containsKey('loopReference'),
        hasTransferReference = data.containsKey('transferReference'),
        hasDepartureReference = data.containsKey('departureReference'),
        hasMinuteReference = data.containsKey('minuteReference'),
        hasPlatformEvidence = data.containsKey('platformEvidence'),
        baseAsOf = data['baseAsOf'] as String? {
    if (data['schema'] != 'metromind.network_timetable.v11' ||
        data['routingEligible'] != false ||
        data['productionPromotionAllowed'] != false ||
        data['physicalTripIdentity'] != 'not_proven' ||
        data['timeBasis'] != 'station_departure_minutes') {
      throw const FormatException('不支持的试算数据');
    }
    final nodes = network.stationById;
    final base = Map<String, dynamic>.of(data);
    final risk = base.remove('platformEvidence');
    if (hasPlatformEvidence && !hasMinuteReference)
      throw const FormatException('缺少同一版本的分钟复核表');
    final minutes = base.remove('minuteReference');
    if (hasMinuteReference &&
        !(hasDepartureReference &&
            hasLoopReference &&
            hasWeekendReference &&
            hasTransferReference)) {
      throw const FormatException('全网发车分钟与配套数据不完整');
    }
    final transfer = base.remove('transferReference');
    final ref = base.remove('departureReference');
    final loopRef = base['loopReference'];
    data = stationClockView(base, network);
    final review = hasDepartureReference
        ? DepartureReview(network, base, data, ref)
        : null;
    departuresReviewedOn = review?.checkedOn;
    if (review != null) {
      data = review.data;
      _reviewedClocks.addAll(review.sources);
      _stationWarnings.addAll(review.messages);
      for (final e in review.boundaries.entries) {
        _boundaryDifferences[e.key] = List.unmodifiable([
          for (final r in e.value)
            (
              label: r.label,
              summary: r.summary,
              posted: r.posted,
              warning: r.warning,
              direction: '东行',
              advice: '试算采用较早时刻，请提前到站。'
            )
        ]);
      }
    }
    final update =
        hasMinuteReference ? MinuteReview(network, data, minutes) : null;
    minutesReviewedOn = update?.checkedOn;
    if (update != null) {
      data = update.data;
      _minuteEvidence.addAll(update.evidence);
      for (final e in update.messages.entries) {
        (_stationWarnings[e.key] ??= []).addAll(e.value);
      }
    }
    final platform =
        hasPlatformEvidence ? PlatformEvidence(network, data, risk) : null;
    platformCheckedOn = platform?.checkedOn;
    if (platform != null) {
      // Replace only the older generic notifications at the two reviewed stops.
      for (final e in platform.stationNotices.entries) {
        _stationWarnings[e.key] = List.of(e.value);
      }
      for (final q in risk['firstBoundaries']) {
        for (final day in (q['weekdays'] as List).cast<int>()) {
          _boundaryDifferences[(q['node'] as String, day)] = [
            (
              label: '首班',
              direction: q['direction'] as String,
              summary: q['publishedFirst'] as int,
              posted: q['minute'] as int,
              warning: q['message'] as String,
              advice: '按站图 05:07 试算，建议在 05:06 前到站台。'
            )
          ];
        }
      }
      for (final e in platform.firsts.entries) {
        _warnings[e.key] = e.value;
        (_disputedRuns[e.key.$1] ??= {}).add(e.key.$2);
      }
    }
    loopReviewedOn = hasLoopReference ? loopRef['asOf'] as String : null;
    final profile =
        hasTransferReference ? TransferReference(base, transfer) : null;
    transfersReviewedOn =
        hasTransferReference ? transfer['asOf'] as String : null;
    if (hasLoopReference) {
      final change = loopRef['change'];
      _reviewedClocks[change['firstEventId'] as int] = {
        change['node'] as String: change['sourceKey'] as String
      };
      final m = change['newMinute'] as int;
      final clock =
          '${(m ~/ 60).toString().padLeft(2, '0')}:${(m % 60).toString().padLeft(2, '0')}';
      for (final day in const [6, 7]) {
        (_stationWarnings[(change['node'] as String, day)] ??= []).add(
            '${change['direction']} $clock 发车 · 双休日站图核验于 ${loopRef['asOf']}。');
      }
      for (final row in loopRef['boundaryIssues'] as List) {
        final id = row['node'] as String;
        if (nodes[id]?.lineId != 'L10') throw const FormatException('首末班站位错误');
        for (final day in row['dateGroup'] == '工作日'
            ? const [1, 2, 3, 4, 5]
            : const [6, 7]) {
          (_stationWarnings[(id, day)] ??= []).add(row['message'] as String);
        }
      }
    }
    for (final row in (data['entryAdvice'] as List? ?? const []).cast<Map>()) {
      final line = row['lineId'] as String;
      final minutes = row['leadMinutes'] as int;
      if (row['enforced'] != false ||
          minutes <= 0 ||
          _entryAdvice.containsKey(line) ||
          !nodes.values.any((n) => n.lineId == line)) {
        throw const FormatException('末班进站提示无效');
      }
      _entryAdvice[line] = minutes;
    }
    final disputed = <int, Map>{};
    final gaps = <int, List<Map>>{};
    for (final row in (data['boardingGaps'] as List? ?? const []).cast<Map>()) {
      final node = row['node'] as String;
      if (nodes[node]?.canBoard != true ||
          nodes[node]?.lineId != row['lineId'] ||
          row['status'] != 'missing_from_matched_poster' ||
          row['retimed'] != false) {
        throw const FormatException('站图差异缺少依据');
      }
      for (final id in (row['firstEventIds'] as List).cast<int>()) {
        (gaps[id] ??= []).add(row);
      }
    }
    for (final row
        in (data['boardingDisputes'] as List? ?? const []).cast<Map>()) {
      final id = row['node'] as String;
      final eid = row['firstEventId'] as int;
      if (disputed.containsKey(eid)) throw const FormatException('争议班次重复');
      disputed[eid] = row;
      _warnings[(id, eid)] = row['message'] as String;
      (_disputedRuns[id] ??= {}).add(eid);
    }
    for (final row
        in (data['boundaryReferences'] as List? ?? const []).cast<Map>()) {
      final id = row['node'] as String;
      if (nodes[id]?.canBoard != true) throw const FormatException('首末车站位无效');
      final boundary = (
        direction: row['direction'] as String,
        first: row['first'] as int,
        fullTo: row['fullTo'] as String,
        fullLast: row['fullLast'] as int,
        short: List<(String, int)>.unmodifiable([
          for (final item in row['short'] as List)
            (item[0] as String, item[1] as int)
        ]),
        differs: row['status'] != 'match',
        sourceKey: row['sourceKey'] as String,
      );
      for (final day in (row['weekdays'] as List).cast<int>()) {
        (_references[(id, day)] ??= []).add(boundary);
      }
    }
    final directions = <String, Set<String>>{};
    final through = (data['throughServices'] as List? ?? const []).cast<Map>();
    final held =
        (data['withheldThroughServices'] as List? ?? const []).cast<Map>();
    final requiredEvents = <int>{
      for (final row in [...through, ...held]) ...[
        row['firstEventId'] as int,
        row['nextEventId'] as int
      ]
    };
    final marked = <int, ({_Pattern pattern, List<int> run, Map source})>{};
    final loops = _LoopJoins();
    for (final item
        in (data['patterns'] as List).cast<Map<String, dynamic>>()) {
      final pattern = _Pattern(item);
      final line = nodes[pattern.nodes.first]?.lineId;
      if (pattern.nodes.any(
          (id) => nodes[id]?.canBoard != true || nodes[id]!.lineId != line)) {
        throw const FormatException('交路与线网不符');
      }
      loops.add(network, line!, item, pattern);
      final terminal = nodes[pattern.nodes.last]!.name;
      if ((line == 'L13' &&
              (item['routeNames'] as List).singleOrNull == '${terminal}回库车') ||
          (hasMinuteReference &&
              (line == 'CP' || line == 'L1-BT' || line == 'L4-DX') &&
              (item['routeNames'] as List).any((role) =>
                  role == '${terminal}回库车' || role == '${terminal}小交路'))) {
        pattern.terminalEvents.addAll(pattern.rows.map((r) => r.first));
      }
      if (disputed.isNotEmpty) {
        for (final run in pattern.rows) {
          final conflict = disputed.remove(run.first);
          if (conflict == null) continue;
          final id = conflict['node'] as String;
          final marker = conflict['status'] == 'conflicting_terminus_marker';
          final pos = marker ? pattern.nodes.indexOf(id) : 0;
          if (pos < 0 ||
              pos >= pattern.boardLimit ||
              pos == pattern.nodes.length - 1 ||
              pattern.passing.contains(pos) ||
              pattern.nodes[pos] != id ||
              (marker && (!hasLoopReference || line != 'L10')) ||
              conflict[marker ? 'minute' : 'publishedLast'] != run[pos + 2] ||
              conflict['direction'] != pattern.direction ||
              conflict['dateGroup'] != item['dateGroup']) {
            throw const FormatException('争议班次与站表不符');
          }
          for (final day in (item['weekdays'] as List).cast<int>()) {
            (_stationWarnings[(id, day)] ??= [])
                .add(conflict['message'] as String);
          }
        }
      }
      if (gaps.isNotEmpty) {
        for (final run in pattern.rows) {
          for (final gap in gaps.remove(run.first) ?? const <Map>[]) {
            final id = gap['node'] as String;
            final i = pattern.nodes.indexOf(id);
            if (i < 0 ||
                i >= pattern.boardLimit ||
                i == pattern.nodes.length - 1 ||
                pattern.passing.contains(i) ||
                item['dateGroup'] != gap['dateGroup'] ||
                pattern.direction != gap['direction'] ||
                !(_disputedRuns[id] ??= {}).add(run.first)) {
              throw const FormatException('站图差异与上车位置不符');
            }
            _warnings[(id, run.first)] = platform?.warnings[(id, run.first)] ??
                review?.held[(id, run.first)] ??
                '${nodes[id]!.name}的这班发车时间与公开站图有出入，请核对站台显示。';
          }
        }
      }
      if (requiredEvents.isNotEmpty) {
        for (final run in pattern.rows) {
          if (!requiredEvents.contains(run.first)) continue;
          if (marked.containsKey(run.first))
            throw const FormatException('跨线事件编号重复');
          marked[run.first] = (pattern: pattern, run: run, source: item);
        }
      }
      for (final id in pattern.nodes) {
        (directions[id] ??= {}).add(pattern.direction);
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
    loops.validate();
    if (disputed.isNotEmpty || gaps.isNotEmpty)
      throw const FormatException('未找到争议班次');
    final linked = <int>{};
    for (final row in [...through, ...held]) {
      final left = marked[row['firstEventId']],
          right = marked[row['nextEventId']];
      final a = row['fromNode'] as String, b = row['toNode'] as String;
      final withheld = held.contains(row);
      if (left == null ||
          right == null ||
          !linked.add(left.run.first) ||
          !linked.add(right.run.first) ||
          a == b ||
          left.pattern.nodes.last != a ||
          right.pattern.nodes.first != b ||
          nodes[a]!.lineId == nodes[b]!.lineId ||
          nodes[a]!.name != nodes[b]!.name ||
          left.run.last != right.run[2] ||
          row['seamMinute'] != right.run[2] ||
          left.run[1] != 0 ||
          right.run[1] != 0 ||
          left.pattern.passing.isNotEmpty ||
          right.pattern.passing.isNotEmpty ||
          left.source['dateGroup'] != row['dateGroup'] ||
          right.source['dateGroup'] != row['dateGroup'] ||
          !(left.source['routeNames'] as List).contains(row['routeName']) ||
          !(right.source['routeNames'] as List).contains(row['routeName']) ||
          (left.source['weekdays'] as List).join(',') !=
              (right.source['weekdays'] as List).join(',') ||
          (row['sourceKeys'] as List).toSet().length !=
              left.pattern.nodes.length + right.pattern.nodes.length - 2 ||
          row['status'] !=
              (withheld
                  ? 'withheld_station_minute_conflict'
                  : 'poster_matched_candidate') ||
          row.containsKey('conflicts') != withheld) {
        throw const FormatException('跨线班次与两段原始站表不符');
      }
      if (!withheld) {
        left.pattern.throughRuns[left.run.first] = left.run;
        left.pattern.connections[left.run.first] =
            (pattern: right.pattern, run: right.run);
      }
    }
    final seen = <(String, String)>{};
    for (final raw in (data['walks'] as List).cast<Map<String, dynamic>>()) {
      final from = raw['fromNode'] as String, to = raw['toNode'] as String;
      if (!seen.add((from, to))) throw const FormatException('换乘方向重复');
      final versions = profile?.forEdge(raw) ??
          <ScopedWalk>[(row: raw, scope: WalkScope.both, days: null)];
      for (final variant in platform?.includeTrial(versions) ?? versions) {
        final item = variant.row;
        final seconds = item['seconds'] as int?;
        final basis = item['basis'] as String;
        if (nodes[from]?.canBoard != true ||
            nodes[to]?.canBoard != true ||
            !network.allowsTransfer(from, to, item['kind'] as String) ||
            (seconds == null) != (basis == 'unknown') ||
            (seconds != null && seconds <= 0)) {
          throw const FormatException('换乘记录有误');
        }
        final windows =
            (item['entryWindows'] as List? ?? const [{}]).cast<Map>();
        final estimates =
            (item['directionEstimates'] as List? ?? const []).cast<Map>();
        final useFrom = estimates.any((e) => e['fromDirection'] != null);
        final useTo = estimates.any((e) => e['toDirection'] != null);
        if (useFrom) _approachSensitive.add(from);
        for (final e in estimates) {
          if ((e['fromDirection'] != null &&
                  directions[from]?.contains(e['fromDirection']) != true) ||
              (e['toDirection'] != null &&
                  directions[to]?.contains(e['toDirection']) != true) ||
              e['seconds'] is! int ||
              (e['seconds'] as int) <= 0 ||
              e['sourceRowId'] is! int) {
            throw const FormatException('定向步行估值有误');
          }
        }
        if (windows.isEmpty) throw const FormatException('换乘开放时间为空');
        for (final window in windows) {
          final start = window['startMinute'] as int? ?? 0;
          final end = window['endMinute'] as int? ?? 2880;
          if (start < 0 ||
              end <= start ||
              end > 2880 ||
              (item.containsKey('entryWindows') &&
                  (window['startMinute'] == null ||
                      window['endMinute'] == null))) {
            throw const FormatException('换乘通道时间有误');
          }
          final fixedTo = window['toDirection'] as String?;
          if (fixedTo != null && directions[to]?.contains(fixedTo) != true) {
            throw const FormatException('换乘通道指向未知方向');
          }
          final approaches =
              useFrom ? directions[from]! : const <String?>{null};
          final exits =
              useTo && fixedTo == null ? directions[to]! : <String?>{fixedTo};
          for (final approach in approaches) {
            for (final exit in exits) {
              final matched = estimates.where((e) =>
                  (e['fromDirection'] == null ||
                      e['fromDirection'] == approach) &&
                  (e['toDirection'] == null || e['toDirection'] == exit));
              if (matched.length > 1) throw const FormatException('定向步行估值冲突');
              final estimate = matched.firstOrNull;
              final directional = variant.scope == WalkScope.directionalTrial;
              if (directional && estimate == null)
                throw const FormatException('有轨电车方向缺少步行参考');
              (_walking[from] ??= []).add((
                to: to,
                seconds: estimate?['seconds'] as int? ?? seconds,
                basis: directional ? 'directional_trial' : basis,
                kind: item['kind'] as String,
                topologyStatus:
                    item['topologyStatus'] as String? ?? 'candidate',
                row: (estimate ?? item)['sourceRowId'] as int?,
                opens: start * 60,
                closes: end * 60,
                scope: variant.scope,
                days: variant.days,
                fromDirection: approach,
                toDirection: exit,
              ));
            }
          }
        }
      }
    }
    profile?.validate();
    platform?.validate();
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
      // Both public bounds list T3, but only one passenger poster exists for
      // the T3 → T2 departure. Keep both service records in the search.
      final direction = hasDepartureReference &&
              nodeId == 'CAE:code:9827' &&
              p.nodes[next] == 'CAE:code:9825'
          ? '进城'
          : p.direction;
      final key = (direction, p.nodes[next]);
      final prev = groups[key];
      final first = p.rows.first[board.at + 2],
          last = p.rows.last[board.at + 2];
      groups[key] = (
        direction: direction,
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
  _TimetableLabels _search(CandidateStationGroup origin, int day, int minute,
      int margin, int unknown,
      {Set<String>? targets,
      bool avoidDisputedBoardings = false,
      _Spur? spur,
      bool firstOnly = false,
      bool useTransferEstimates = false,
      bool useDirectionalTrial = false}) {
    if (day < 1 ||
        day > 7 ||
        minute < 0 ||
        minute >= 2880 ||
        margin < 0 ||
        unknown <= 0) {
      throw ArgumentError('无效的星期、站台时间或换乘时间');
    }
    if (useDirectionalTrial && !hasPlatformEvidence)
      throw StateError('尚未加载有向换乘证据');
    if (useTransferEstimates && !hasTransferReference)
      throw StateError('换乘估值尚未加载');
    final board = _boarding[day - 1];
    final labels = _TimetableLabels(_approachSensitive, targets, spur);
    for (final id in origin.stationIds) {
      labels.add(_Label(id, minute * 60, 0));
    }
    while (labels.queue.isNotEmpty) {
      final x = labels.queue.removeFirst();
      if (!labels.active(x) || labels.dominatedAtGoal(x)) continue;
      if (labels.finish(x)) {
        if (firstOnly && labels.destinations.isNotEmpty) break;
        continue;
      }
      final reboard = x.ride != null;
      // An interchange requires an incoming train. Transfer entry is
      // half-open; the clock never rolls over into tomorrow's timetable.
      if (reboard) {
        for (final walk in _walking[x.id] ?? const <_Walk>[]) {
          if (walk.scope == WalkScope.optional && !useTransferEstimates ||
              walk.scope == WalkScope.regular && useTransferEstimates ||
              walk.scope == WalkScope.manualOnly && useDirectionalTrial ||
              walk.scope == WalkScope.directionalTrial &&
                  !useDirectionalTrial ||
              walk.days != null && !walk.days!.contains(day)) continue;
          if (walk.fromDirection != null &&
              walk.fromDirection != x.ride!.board.pattern.direction) continue;
          if (x.clock >= walk.closes ||
              spur != null && !spur.allows(x.walkCount, (x.id, walk.to)))
            continue;
          final entry = x.clock < walk.opens ? walk.opens : x.clock;
          final duration = walk.seconds ?? unknown;
          final buffer = targets?.contains(walk.to) == true ? 0 : margin;
          labels.add(_Label(walk.to, entry + duration + buffer, x.changes + 1,
              prev: x, walk: walk, enteredAt: entry, walkDuration: duration));
        }
      }
      final ready = x.clock + (reboard ? (margin == 0 ? 1 : margin) : 0);
      final changes = x.changes + (reboard ? 1 : 0);
      final avoid = avoidDisputedBoardings ? _disputedRuns[x.id] : null;
      for (final entry in board[x.id] ?? const <_Board>[]) {
        final p = entry.pattern;
        if (x.walk?.toDirection != null && x.walk!.toDirection != p.direction)
          continue;
        final run = p.next(entry.at, ready, avoid);
        if (run == null) continue;
        for (var i = entry.at + 1; i < p.nodes.length; i++) {
          final id = p.nodes[i];
          if (id == x.id) break;
          if (p.passing.contains(i)) continue;
          final clock = run[i + 2] * 60;
          if (labels.dominatedRide(id, p.direction, clock, changes, x))
            continue;
          labels.add(_Label(id, clock, changes,
              prev: x, ride: (board: entry, end: i, run: run)));
        }
        // A through train is a new ride segment with its own direction but
        // without an additional boarding. Consider every distinct continuation.
        if (p.connections.isEmpty) continue;
        for (final link in p.connections.entries) {
          final lead = p.throughRuns[link.key]!;
          if (lead[entry.at + 2] * 60 < ready ||
              (avoid?.contains(lead.first) ?? false)) continue;
          final tail = link.value;
          final seam = _Label(p.nodes.last, lead.last * 60, changes,
              prev: x,
              ride: (board: entry, end: p.nodes.length - 1, run: lead));
          for (var j = 1; j < tail.pattern.nodes.length; j++) {
            final id = tail.pattern.nodes[j];
            final end = tail.run[j + 2] * 60;
            if (labels.dominatedRide(
                id, tail.pattern.direction, end, changes, x)) continue;
            labels.add(_Label(id, end, changes,
                prev: seam,
                through: true,
                ride: (
                  board: (pattern: tail.pattern, at: 0),
                  end: j,
                  run: tail.run
                )));
          }
        }
      }
    }
    return labels;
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
      final start = ride == null ? x.enteredAt! : ride.run[at! + 2] * 60;
      final reboard = ride != null && prev.ride != null && !x.through;
      final buffer = reboard || (walk != null && x != end) ? margin : 0;
      final review = _reviewedClocks[ride?.run.first];
      // A change strictly inside the ride does not alter the passenger's
      // boarding or exit minute. Keep evidence attached to the exact end.
      final minute = ride == null
          ? null
          : _minuteEvidence[(ride.run.first, at!)] ??
              _minuteEvidence[(ride.run.first, ride.end)];
      reversed.add(TimetableStep._(
          names[prev.id]!.name,
          names[x.id]!.name,
          names[ids.first]!.lineId,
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
          reboard,
          x.through,
          minute?.key ??
              (review == null
                  ? (p?.posterKeys?[at!])
                  : ids
                      .map((id) => review[id])
                      .whereType<String>()
                      .firstOrNull),
          minute?.label,
          p != null &&
                  p.terminalEvents.contains(ride!.run.first) &&
                  p.nodes.indexOf(ids.first, at! + 1) == -1
              ? names[p.nodes.last]!.name
              : null,
          [
            if (p != null)
              for (final i in p.passing)
                if (i > at! && i < ride!.end) names[p.nodes[i]]!.name
          ]));
      x = prev;
    }
    final steps = reversed.reversed.toList();
    return TimetableOption._(steps, x.clock, [
      for (final step in steps)
        if (!step.through)
          if (_warnings[(step.nodeIds.first, step.firstEventId)]
              case final String warning)
            warning
    ]);
  }

  /// Audit all destinations with a single search. No OD list is stored.
  Set<CandidateStationGroup> reachable(
      CandidateStationGroup origin, int day, int minute,
      {int bufferSeconds = 0,
      int unknownWalkSeconds = 300,
      bool avoidDisputedBoardings = false,
      bool useTransferEstimates = false,
      bool useDirectionalTrial = false}) {
    final found = _search(
        origin, day, minute, bufferSeconds, unknownWalkSeconds,
        avoidDisputedBoardings: avoidDisputedBoardings,
        useTransferEstimates: useTransferEstimates,
        useDirectionalTrial: useDirectionalTrial);
    return {
      for (final g in network.stationGroups)
        if (g != origin &&
            g.stations.any((n) => found.reached.containsKey(n.id)))
          g
    };
  }

  /// Complete set of non-dominated (arrival, transfers, walking time)
  /// profiles for this timetable. Equal cost triples have one representative.
  List<TimetableOption> frontier(CandidateStationGroup origin,
      CandidateStationGroup destination, int weekday, int minute,
      {int bufferSeconds = 0,
      int unknownWalkSeconds = 300,
      bool avoidDisputedBoardings = false,
      bool useTransferEstimates = false,
      bool useDirectionalTrial = false}) {
    final targets = destination.stationIds.toSet();
    if (origin.stationIds.any(targets.contains)) return [];
    final result = _search(
        origin, weekday, minute, bufferSeconds, unknownWalkSeconds,
        targets: targets,
        avoidDisputedBoardings: avoidDisputedBoardings,
        useTransferEstimates: useTransferEstimates,
        useDirectionalTrial: useDirectionalTrial);
    return [for (final end in result.destinations) _unpack(end, bufferSeconds)]
      ..sort(_byArrival);
  }

  /// [minute] uses service-day time. 1448 is 00:08 on the following civil
  /// day. Display limits never restrict the intermediate Pareto labels.
  List<TimetableOption> compare(CandidateStationGroup origin,
      CandidateStationGroup destination, int weekday, int minute,
      {int bufferSeconds = 0,
      int unknownWalkSeconds = 300,
      bool avoidDisputedBoardings = false,
      int maxRoutes = 3,
      bool paretoOnly = false,
      bool useTransferEstimates = false,
      bool useDirectionalTrial = false}) {
    if (maxRoutes < 1) throw ArgumentError.value(maxRoutes, 'maxRoutes');
    final targets = destination.stationIds.toSet();
    if (origin.stationIds.any(targets.contains)) return [];
    TimetableOption? first(_Spur? spur) {
      final search = _search(
          origin, weekday, minute, bufferSeconds, unknownWalkSeconds,
          targets: targets,
          spur: spur,
          firstOnly: true,
          avoidDisputedBoardings: avoidDisputedBoardings,
          useTransferEstimates: useTransferEstimates,
          useDirectionalTrial: useDirectionalTrial);
      final best = search.destinations.firstOrNull;
      return best == null ? null : _unpack(best, bufferSeconds);
    }

    if (maxRoutes == 1) {
      final result = first(null);
      return [if (result != null) result];
    }
    final profiles = frontier(origin, destination, weekday, minute,
        bufferSeconds: bufferSeconds,
        unknownWalkSeconds: unknownWalkSeconds,
        avoidDisputedBoardings: avoidDisputedBoardings,
        useTransferEstimates: useTransferEstimates,
        useDirectionalTrial: useDirectionalTrial);
    if (paretoOnly || profiles.isEmpty)
      return profiles.take(maxRoutes).toList();
    if (profiles.first.transfers == 0) return profiles.take(maxRoutes).toList();
    // Retain useful time alternatives (including ties) as well as the
    // earliest service with the minimum number of changes. A slower walk
    // trade-off must not hide the second-fastest connection.
    final available = _alternatives([profiles.first], maxRoutes, first);
    for (final profile in profiles) {
      final path = _signature(profile);
      if (!available.any((other) =>
          other.transfers == profile.transfers &&
          other.endSeconds == profile.endSeconds &&
          other.walkSeconds == profile.walkSeconds &&
          _samePath(_signature(other), path))) available.add(profile);
    }
    available.sort(_byArrival);
    final selected = available.take(maxRoutes).toList();
    final least = TimetableOption.fewestChanges(profiles)!;
    if (!selected.any((r) => _fewestChanges(r, least) == 0))
      selected.last = least;
    return selected..sort(_byArrival);
  }
}
