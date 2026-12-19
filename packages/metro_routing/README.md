# Metro Routing

## Offline network timetable comparison

`NetworkTimetable.fromJson(network, data)` loads the local V11 timetable. Pass two station groups, weekday (1–7), and minute at the origin platform (0–1439) to `compare`. Optional buffer and missing-walk assumptions are in seconds. `maxRoutes` controls K route deviations, while `paretoOnly` retains only non-dominated time, transfer and walking profiles. The default keeps the UI's three-route slice. An empty list means the data cannot support a connection under those inputs.

The experiment uses candidate departure clocks and keeps both event keys for inferred loop joins. It does not instantiate production scheduled connections. The V10 corridor fixture remains for historical regression tests and is excluded from the app bundle.

## Existing topology planner

`MetroRoutingEngine` and `CandidateMetroNetwork` provide the current directed topology / candidate route functionality. They remain unchanged by the experimental scheduled engine.

## Experimental time-dependent engine

`TimeDependentRoutingEngine` is a separate pure-Dart earliest-arrival search over exact, dated connections. It is exported from `metro_routing.dart`, but is not wired into `MetroRoutePlanner`, `MetroRoutingEngine.fromRepository`, the SQLite repository, Flutter UI, or release data.

### Input contract

- `ScheduledRideConnection` represents one adjacent passenger-stop leg with an exact local departure timestamp, exact local arrival timestamp, line, direction, date group and physical `tripId`.
- Consecutive legs on the same physical train must share `tripId`. This lets the engine distinguish onboard dwell from platform waiting.
- `ScheduledTransferEdge` is a directed edge between line-station nodes. It has a positive walking duration, optional source/destination directions and one or more local-time availability windows.
- `TransferAvailabilityWindow` uses local wall-clock minute values in [0, 1439]. End earlier than or equal to start denotes a midnight-crossing window. Date-group restrictions are explicit; an empty set applies to every group.
- Query timestamps must be city-local `DateTime` values, not UTC. The caller supplies the service date group.
- Every ride and transfer edge must set `routingEligible: true`. The default is false; the engine rejects unreviewed candidates. Only set true after data rights, source provenance, service pattern, timing semantics and operating conditions have been reviewed.

### Search behavior

The engine runs earliest-arrival Dijkstra over states containing station-line node, current trip identity/direction and any direction constraint imposed by the last transfer. It:
- boards only connections departing at or after passenger arrival;
- continues on the same trip without adding platform wait;
- counts intermediate same-trip station dwell separately;
- considers boarding a different trip and records the wait;
- waits for the next applicable transfer opening;
- enforces transfer source and destination directions;
- filters ride connections by service date group;
- returns null when no valid connection reaches the destination.

### Current limitations — do not use as Beijing production routing yet

V6 has 395,415 station-level departure events, but these are not train-trip identities. They do not yet contain a verified per-trip sequence of adjacent-stop departure and arrival timestamps. The 1,031 operator planner observations are calculated as elapsed-time differences between consecutive station rows in each queried path, so they are adjacent-stop run-time candidates; however, the precise timestamp semantics (origin departure, destination arrival, and whether dwell is included) remain unverified, and they do not identify the physical train.

Likewise, the 226 community transfer candidates include 12 records without a positive walking time, 58 directed topology edges without a candidate record, and unresolved source reuse rights. The source `apply_time` specification allows omitted start/end values to default to the first/last train; the adapter must resolve those defaults against verified service calendars before constructing windows.

Therefore this engine is currently validated only with synthetic fixtures. It must not be fed the V6 departure index directly or marked production-ready until a trip-matching and adjacent-stop arrival/departure data pipeline exists, and all supplied edges have approved provenance and `routingEligible=true`.

### Tests

Run from the repository root:

```powershell
cd packages/metro_routing
dart test
```

The root Flutter test command may run the package tests as part of the configured project, subject to the local build authorization.
