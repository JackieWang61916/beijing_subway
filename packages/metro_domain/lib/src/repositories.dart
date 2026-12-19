import 'network_models.dart';
import 'realtime_models.dart';
import 'route_models.dart';

abstract interface class MetroNetworkRepository {
  Future<MetroNetworkMetadata> getMetadata();

  Future<List<MetroStation>> getStations();

  Future<List<MetroLine>> getLines();

  Future<List<MetroSegment>> getSegments();

  Future<List<MetroTransfer>> getTransfers();

  Future<MetroFareRules> getFareRules();
}

abstract interface class MetroRoutePlanner {
  Future<RouteResult> plan(RouteRequest request);
}

/// Optional online source for arrivals and operational announcements.
/// Returning null means that no provider is configured or reachable. It must
/// not be interpreted as an empty live network.
abstract interface class MetroRealtimeRepository {
  Future<RealtimeSnapshot?> getSnapshot({DateTime? now});
}
