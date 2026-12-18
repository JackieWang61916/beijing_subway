// ScreenBench adapter only. The app's own pure Dart packages perform all searches.
import 'dart:convert';
import 'dart:js_interop';

import '../../packages/metro_routing/lib/src/candidate_metro_network.dart';
import '../../packages/metro_routing/lib/src/network_timetable.dart';

@JS('mmLoad')
external set _load(JSFunction f);
@JS('mmPlan')
external set _plan(JSFunction f);
@JS('mmServices')
external set _services(JSFunction f);

late CandidateMetroNetwork network;
NetworkTimetable? timetable;
late Map<String, CandidateStationGroup> groups;

String load(String graph, String schedule) {
  network = CandidateMetroNetwork.fromJson(jsonDecode(graph));
  timetable = null;
  if (schedule.isNotEmpty) {
    try {
      timetable = NetworkTimetable.fromJson(network, jsonDecode(schedule));
    } on Object {
      // Match the mobile fallback when the optional offline timetable is invalid.
      timetable = null;
    }
  }
  groups = {
    for (final group in network.stationGroups) group.stationIds.first: group,
  };
  return jsonEncode({
    'asOf': network.asOf,
    'available': timetable != null,
    'groups': [
      for (final entry in groups.entries)
        {
          'key': entry.key,
          'name': entry.value.name,
          'ids': entry.value.stationIds,
          'lines': entry.value.lineIds,
        },
    ],
  });
}

String services(String key, int day) {
  final group = groups[key];
  return jsonEncode([
    if (group != null)
      for (final station in group.stations)
        {
          'line': station.lineId,
          'rows': [
            for (final r
                in timetable?.stationServices(station.id, day) ??
                    const <StationService>[])
              {
                'direction': r.direction,
                'next': r.nextStop,
                'first': r.firstMinute,
                'last': r.lastMinute,
              },
          ],
        },
  ]);
}

Map<String, Object?> timed(TimetableOption option) => {
  'end': option.endSeconds,
  'time': option.elapsedSeconds,
  'stops': option.rideStops,
  'via': option.via,
  'changes': option.transfers,
  'walk': option.walkSeconds,
  'assumption': option.hasAssumption,
  'legs': [
    for (final s in option.steps)
      {
        'from': s.from,
        'to': s.to,
        'line': s.lineId,
        'toLine': network.stationById[s.nodeIds.last]!.lineId,
        'ids': s.nodeIds,
        'names': [for (final id in s.nodeIds) network.stationById[id]!.name],
        'walk': s.isWalk,
        'direction': s.direction,
        'start': s.startSeconds,
        'end': s.endSeconds,
        'seconds': s.durationSeconds,
        'wait': s.waitSeconds,
        'buffer': s.bufferSeconds,
        'stops': s.rideStops,
        'kind': s.transferType,
        'basis': s.walkBasis,
        'row': s.sourceRowId,
        'firstEvent': s.firstEventId,
        'continuation': s.loopContinuationId,
        'reboard': s.reboard,
        'passing': s.passing,
      },
  ],
};

// Collapse consecutive ride edges on the same line as in mobile/itinerary.dart.
// Pass-through nodes stay in ids for drawing, but do not add a stop.
Map<String, Object?> fewest(CandidateRoute route) {
  final legs = <Map<String, Object?>>[];
  final nodes = network.stationById;
  var i = 0;
  while (i < route.steps.length) {
    final step = route.steps[i++];
    final first = nodes[step.fromId]!;
    final ids = [step.fromId, step.toId];
    if (step.isRide) {
      while (i < route.steps.length &&
          route.steps[i].isRide &&
          nodes[route.steps[i].fromId]!.lineId == first.lineId) {
        ids.add(route.steps[i++].toId);
      }
    }
    final last = nodes[ids.last]!;
    legs.add({
      'from': first.name,
      'to': last.name,
      'line': first.lineId,
      'toLine': last.lineId,
      'ids': ids,
      'names': [for (final id in ids) nodes[id]!.name],
      'walk': !step.isRide,
      'kind': step.transferType,
      'stops': step.isRide
          ? ids.skip(1).where((id) => nodes[id]!.canBoard).length
          : 0,
      'passing': [
        for (final id in ids)
          if (!nodes[id]!.canBoard) nodes[id]!.name,
      ],
    });
  }
  return {
    'time': route.operatorPlannedRideSec,
    'changes': route.transferCount,
    'stops': route.rideStops,
    'legs': legs,
  };
}

String plan(
  String from,
  String to,
  int day,
  int minute,
  int margin,
  int unknown,
) {
  final a = groups[from], b = groups[to];
  if (a == null || b == null || a == b)
    return jsonEncode({'timed': [], 'fewest': null});
  final options = timetable?.compare(
    a,
    b,
    day,
    minute,
    bufferSeconds: margin,
    unknownWalkSeconds: unknown * 60,
  );
  final minimum = network.findRouteBetweenGroups(a, b);
  return jsonEncode({
    'timed': options?.map(timed).toList() ?? [],
    'fewest': minimum == null ? null : fewest(minimum),
  });
}

void main() {
  _load = load.toJS;
  _plan = plan.toJS;
  _services = services.toJS;
}
