import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

DateTime _at(int hour, int minute) =>
    DateTime(2026, 12, 10, hour, minute);

ScheduledRideConnection _ride(
  String id,
  String trip,
  String from,
  String to,
  int departureHour,
  int departureMinute,
  int arrivalHour,
  int arrivalMinute, {
  String dateGroup = '工作日',
}) =>
    ScheduledRideConnection(
      id: id,
      tripId: trip,
      lineId: 'L1',
      fromNodeId: from,
      toNodeId: to,
      departureAt: _at(departureHour, departureMinute),
      arrivalAt: _at(arrivalHour, arrivalMinute),
      dateGroup: dateGroup,
      sourceId: 'test:$id',
      routingEligible: true,
    );

void main() {
  test('chooses earliest arrival rather than earliest departure', () {
    final engine = TimeDependentRoutingEngine(
      rides: [
        _ride('slow-ab', 'slow', 'A', 'B', 8, 0, 8, 20),
        _ride('fast-ab', 'fast', 'A', 'B', 8, 5, 8, 10),
        _ride('fast-bc', 'fast', 'B', 'C', 8, 12, 8, 20),
        _ride('other-bc', 'other', 'B', 'C', 8, 11, 8, 15),
      ],
      transfers: const [],
    );

    final route = engine.findEarliestArrival(
      fromNodeId: 'A',
      toNodeId: 'C',
      departureAt: _at(8, 0),
      dateGroup: '工作日',
    )!;

    expect(route.arrivalAt, _at(8, 15));
    expect(route.totalSeconds, 15 * 60);
    expect(route.steps.map((step) => step.edgeId), ['fast-ab', 'other-bc']);
    expect(route.waitSeconds, 6 * 60);
    expect(route.rideSeconds, 9 * 60);
    expect(route.dwellSeconds, 0);
  });

  test('same-trip continuation counts dwell but not platform wait', () {
    final engine = TimeDependentRoutingEngine(
      rides: [
        _ride('ab', 'trip-1', 'A', 'B', 8, 5, 8, 10),
        _ride('bc', 'trip-1', 'B', 'C', 8, 12, 8, 20),
      ],
      transfers: const [],
    );

    final route = engine.findEarliestArrival(
      fromNodeId: 'A',
      toNodeId: 'C',
      departureAt: _at(8, 0),
      dateGroup: '工作日',
    )!;

    expect(route.arrivalAt, _at(8, 20));
    expect(route.waitSeconds, 5 * 60);
    expect(route.rideSeconds, 13 * 60);
    expect(route.dwellSeconds, 2 * 60);
    expect(route.walkSeconds, 0);
    expect(route.totalSeconds,
        route.waitSeconds + route.rideSeconds + route.dwellSeconds);
  });

  test('waits for a direction-specific transfer window', () {
    final engine = TimeDependentRoutingEngine(
      rides: [
        _ride('ab', 'trip-1', 'A', 'B', 7, 45, 7, 55),
        _ride('cd', 'trip-2', 'C', 'D', 8, 10, 8, 20),
      ],
      transfers: [
        ScheduledTransferEdge(
          id: 'B-C',
          fromNodeId: 'B',
          toNodeId: 'C',
          walkSeconds: 120,
          routingEligible: true,
          windows: const [
            TransferAvailabilityWindow(
              startMinute: 8 * 60,
              endMinute: 9 * 60,
              dateGroups: {'工作日'},
            ),
          ],
        ),
      ],
    );

    final route = engine.findEarliestArrival(
      fromNodeId: 'A',
      toNodeId: 'D',
      departureAt: _at(7, 45),
      dateGroup: '工作日',
    )!;

    expect(route.arrivalAt, _at(8, 20));
    expect(route.steps.map((step) => step.type), [
      TimeDependentStepType.ride,
      TimeDependentStepType.transfer,
      TimeDependentStepType.ride,
    ]);
    expect(route.steps[1].startedAt, _at(8, 0));
    expect(route.steps[1].waitSeconds, 5 * 60);
    expect(route.walkSeconds, 2 * 60);
  });

  test('recognizes transfer windows that cross midnight', () {
    final overnight = ScheduledTransferEdge(
      id: 'overnight',
      fromNodeId: 'A',
      toNodeId: 'B',
      walkSeconds: 60,
      routingEligible: true,
      windows: const [
        TransferAvailabilityWindow(
          startMinute: 22 * 60,
          endMinute: 2 * 60,
          dateGroups: {'工作日'},
        ),
      ],
    );

    expect(
      overnight.nextEntryAt(_at(23, 30), '工作日'),
      _at(23, 30),
    );
    expect(
      overnight.nextEntryAt(_at(2, 30), '工作日'),
      _at(22, 0),
    );
  });

  test('enforces source and destination directions on a transfer edge', () {
    final engine = TimeDependentRoutingEngine(
      rides: [
        ScheduledRideConnection(
          id: 'east-ab',
          tripId: 'east-trip',
          lineId: 'L1',
          fromNodeId: 'A',
          toNodeId: 'B',
          departureAt: _at(7, 45),
          arrivalAt: _at(7, 50),
          direction: '东行',
          routingEligible: true,
        ),
        ScheduledRideConnection(
          id: 'west-ab',
          tripId: 'west-trip',
          lineId: 'L1',
          fromNodeId: 'A',
          toNodeId: 'B',
          departureAt: _at(7, 45),
          arrivalAt: _at(7, 50),
          direction: '西行',
          routingEligible: true,
        ),
        ScheduledRideConnection(
          id: 'north-cd',
          tripId: 'north-trip',
          lineId: 'L2',
          fromNodeId: 'C',
          toNodeId: 'D',
          departureAt: _at(7, 52),
          arrivalAt: _at(7, 58),
          direction: '北行',
          routingEligible: true,
        ),
        ScheduledRideConnection(
          id: 'south-cd',
          tripId: 'south-trip',
          lineId: 'L2',
          fromNodeId: 'C',
          toNodeId: 'D',
          departureAt: _at(7, 53),
          arrivalAt: _at(8, 0),
          direction: '南行',
          routingEligible: true,
        ),
      ],
      transfers: [
        ScheduledTransferEdge(
          id: 'B-C',
          fromNodeId: 'B',
          toNodeId: 'C',
          walkSeconds: 60,
          routingEligible: true,
          fromDirection: '西行',
          toDirection: '南行',
        ),
      ],
    );

    final route = engine.findEarliestArrival(
      fromNodeId: 'A',
      toNodeId: 'D',
      departureAt: _at(7, 45),
      dateGroup: '工作日',
    )!;

    expect(route.arrivalAt, _at(8, 0));
    expect(route.steps.first.edgeId, 'west-ab');
    expect(route.steps.last.edgeId, 'south-cd');
  });

  test('does not use a transfer window for a different date group', () {
    final engine = TimeDependentRoutingEngine(
      rides: [_ride('ab', 'trip-1', 'A', 'B', 7, 45, 7, 55)],
      transfers: [
        ScheduledTransferEdge(
          id: 'B-C',
          fromNodeId: 'B',
          toNodeId: 'C',
          walkSeconds: 60,
          routingEligible: true,
          windows: const [
            TransferAvailabilityWindow(
              startMinute: 8 * 60,
              endMinute: 9 * 60,
              dateGroups: {'工作日'},
            ),
          ],
        ),
      ],
    );

    expect(
      engine.findEarliestArrival(
        fromNodeId: 'A',
        toNodeId: 'C',
        departureAt: _at(7, 45),
        dateGroup: '双休日',
      ),
      isNull,
    );
  });

  test('returns null when no scheduled connection can be boarded', () {
    final engine = TimeDependentRoutingEngine(
      rides: [_ride('ab', 'trip-1', 'A', 'B', 8, 0, 8, 10)],
      transfers: const [],
    );

    expect(
      engine.findEarliestArrival(
        fromNodeId: 'A',
        toNodeId: 'B',
        departureAt: _at(8, 1),
        dateGroup: '工作日',
      ),
      isNull,
    );
  });

  test('rejects unreviewed ride and transfer candidates', () {
    expect(
      () => TimeDependentRoutingEngine(
        rides: [
          ScheduledRideConnection(
            id: 'unreviewed-ride',
            tripId: 'trip',
            lineId: 'L1',
            fromNodeId: 'A',
            toNodeId: 'B',
            departureAt: _at(8, 0),
            arrivalAt: _at(8, 5),
          ),
        ],
        transfers: const [],
      ),
      throwsFormatException,
    );

    expect(
      () => TimeDependentRoutingEngine(
        rides: const [],
        transfers: [
          ScheduledTransferEdge(
            id: 'unreviewed-transfer',
            fromNodeId: 'A',
            toNodeId: 'B',
            walkSeconds: 60,
          ),
        ],
      ),
      throwsFormatException,
    );
  });

  test('requires local city time rather than UTC timestamps', () {
    final engine = TimeDependentRoutingEngine(
      rides: const [],
      transfers: const [],
    );
    expect(
      () => engine.findEarliestArrival(
        fromNodeId: 'A',
        toNodeId: 'B',
        departureAt: DateTime.utc(2026, 12, 10, 8),
        dateGroup: '工作日',
      ),
      throwsArgumentError,
    );
  });

  test('same node returns a zero-duration route', () {
    final route = TimeDependentRoutingEngine(
      rides: const [],
      transfers: const [],
    ).findEarliestArrival(
      fromNodeId: 'A',
      toNodeId: 'A',
      departureAt: _at(8, 0),
      dateGroup: '工作日',
    )!;

    expect(route.totalSeconds, 0);
    expect(route.steps, isEmpty);
  });
}
