import 'network_models.dart';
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
