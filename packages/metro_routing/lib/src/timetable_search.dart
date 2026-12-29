part of 'network_timetable.dart';

typedef _Handoff = (String, String);
typedef _StateKey = (String, bool, String?, int);

/// Partition alternatives by their ordered, directed interchanges. A new
/// search replays the shared prefix with all its feasible train times. At
/// the split it forbids every previously used next interchange at that prefix.
/// The same edge remains available at a different position in another trip.
class _Spur {
  final List<_Handoff> prefix;
  final Set<_Handoff?> excluded;
  _Spur(this.prefix, this.excluded);

  bool allows(int index, _Handoff edge) {
    if (index < prefix.length) return prefix[index] == edge;
    return index != prefix.length || !excluded.contains(edge);
  }

  bool canFinish(int index) =>
      index > prefix.length ||
      (index == prefix.length && !excluded.contains(null));
  int stage(int index) => index <= prefix.length ? index : prefix.length + 1;
}

/// Arrival, transfer count and time spent walking are independent costs.
/// Walk-ready and alighted labels use different keys. Platform direction
/// matters wherever a passage is directional or has a direction-specific cost.
class _TimetableLabels {
  final Set<String> sensitive;
  final Set<String>? targets;
  final _Spur? spur;
  final queue = PriorityQueue<_Label>(_Label.compare);
  final reached = <String, _Label>{};
  final destinations = <_Label>[];
  final _first = <_StateKey, _Label>{};
  final _labels = <_StateKey, List<_Label>>{};

  _TimetableLabels(this.sensitive, this.targets, this.spur);
  _StateKey keyFor(_Label x) => (
        x.id,
        x.ride != null,
        x.walk?.toDirection ??
            (sensitive.contains(x.id) ? x.ride?.board.pattern.direction : null),
        spur?.stage(x.walkCount) ?? 0
      );

  // A reachability sweep only needs the earliest feasible time per state.
  // It uses the same boarding and walking rules as the multi-objective search.
  bool active(_Label x) => targets == null
      ? identical(_first[keyFor(x)], x)
      : _labels[keyFor(x)]!.contains(x);

  bool dominatedAtGoal(_Label candidate) {
    for (final other in destinations) {
      if (other.covers(candidate.clock, candidate.changes, candidate.walking))
        return true;
    }
    return false;
  }

  bool dominatedRide(
      String id, String direction, int clock, int changes, _Label from) {
    final key = (
      id,
      true,
      sensitive.contains(id) ? direction : null,
      spur?.stage(from.walkCount) ?? 0
    );
    if (targets == null) {
      final best = _first[key];
      return best != null && best.clock <= clock;
    }
    for (final other in _labels[key] ?? const <_Label>[]) {
      if (other.covers(clock, changes, from.walking)) return true;
    }
    return false;
  }

  void add(_Label x) {
    final key = keyFor(x);
    if (targets == null) {
      final old = _first[key];
      if (old != null && old.clock <= x.clock) return;
      _first[key] = x;
    } else {
      if (dominatedAtGoal(x)) return;
      final values = _labels[key] ??= <_Label>[];
      for (final old in values) {
        if (old.covers(x.clock, x.changes, x.walking)) return;
      }
      if (values.isNotEmpty) {
        values.removeWhere(
            (old) => x.covers(old.clock, old.changes, old.walking));
      }
      values.add(x);
    }
    queue.add(x);
  }

  bool finish(_Label x) {
    if (targets == null) {
      reached.putIfAbsent(x.id, () => x);
      return false;
    }
    if (!targets!.contains(x.id)) return false;
    if ((spur?.canFinish(x.walkCount) ?? true) && !dominatedAtGoal(x)) {
      destinations.removeWhere((v) => x.covers(v.clock, v.changes, v.walking));
      destinations.add(x);
    }
    return true;
  }
}

List<_Handoff> _signature(TimetableOption o) => [
      for (final s in o.steps)
        if (s.isWalk) (s.nodeIds.first, s.nodeIds.last)
    ];

bool _hasPrefix(List<_Handoff> path, List<_Handoff> prefix) {
  if (path.length < prefix.length) return false;
  for (var i = 0; i < prefix.length; i++) {
    if (path[i] != prefix[i]) return false;
  }
  return true;
}

bool _samePath(List<_Handoff> a, List<_Handoff> b) =>
    a.length == b.length && _hasPrefix(a, b);

int _byArrival(TimetableOption a, TimetableOption b) {
  final t = a.endSeconds.compareTo(b.endSeconds);
  if (t != 0) return t;
  final changes = a.transfers.compareTo(b.transfers);
  if (changes != 0) return changes;
  final walk = a.walkSeconds.compareTo(b.walkSeconds);
  return walk != 0 ? walk : a.via.compareTo(b.via);
}

int _fewestChanges(TimetableOption a, TimetableOption b) {
  final changes = a.transfers.compareTo(b.transfers);
  return changes == 0 ? _byArrival(a, b) : changes;
}

/// Fill any remaining comparison slots with different transfer sequences.
/// A path can share an entire prefix with an accepted path, so excluding
/// one edge globally is insufficient. Each deviation re-solves the prefix
/// under the same service clock, walk windows and platform constraints.
List<TimetableOption> _alternatives(List<TimetableOption> profiles, int limit,
    TimetableOption? Function(_Spur) solve) {
  final accepted = List<TimetableOption>.of(profiles);
  final signatures = accepted.map(_signature).toList();
  final candidates = PriorityQueue<TimetableOption>(_byArrival);
  final pending = <_Spur>[];
  final seen = [...signatures];
  int cursor = 0;
  while (accepted.length < limit) {
    while (cursor < signatures.length) {
      final path = signatures[cursor++];
      for (var i = 0; i < path.length; i++) {
        final root = path.sublist(0, i);
        final excluded = <_Handoff?>{
          for (final seq in signatures)
            if (_hasPrefix(seq, root)) seq.length == i ? null : seq[i],
        };
        if (pending.any((s) =>
            s.prefix.length == i &&
            _hasPrefix(s.prefix, root) &&
            s.excluded.length == excluded.length &&
            s.excluded.containsAll(excluded))) continue;
        final split = _Spur(root, excluded);
        pending.add(split);
        final other = solve(split);
        if (other == null) continue;
        final signature = _signature(other);
        if (seen.any((s) => _samePath(s, signature))) continue;
        seen.add(signature);
        // Reject returning to the same platform as a detour to evade a ban.
        final visited = <String>{other.steps.first.nodeIds.first};
        if (other.steps
            .expand((s) => s.nodeIds.skip(1))
            .any((id) => !visited.add(id))) continue;
        candidates.add(other);
      }
    }
    if (!candidates.isNotEmpty) break;
    final next = candidates.removeFirst();
    accepted.add(next);
    signatures.add(_signature(next));
  }
  return accepted..sort(_byArrival);
}
