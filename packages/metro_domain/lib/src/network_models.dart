enum MetroFareType {
  standard,
  independent,
}

enum MetroTransferType {
  inStation,
  virtual,
  throughRunning,
}

enum EvidenceLevel {
  a,
  b,
  c,
}

class MetroNetworkMetadata {
  const MetroNetworkMetadata({
    required this.cityId,
    required this.version,
    required this.schemaVersion,
    required this.generatedAt,
  });

  final String cityId;
  final String version;
  final String schemaVersion;
  final DateTime generatedAt;
}

class MetroStation {
  const MetroStation({
    required this.id,
    required this.name,
    this.aliases = const [],
    required this.schematicX,
    required this.schematicY,
    this.toilet,
    this.exits = const [],
  });

  final String id;
  final String name;
  final List<String> aliases;
  final double schematicX;
  final double schematicY;
  final String? toilet;
  final List<String> exits;
}

class MetroLine {
  const MetroLine({
    required this.id,
    required this.name,
    required this.color,
    required this.averageWaitSec,
    required this.isLoop,
    required this.fareType,
    required this.independentPriceYuan,
  });

  final String id;
  final String name;
  final String color;
  final int averageWaitSec;
  final bool isLoop;
  final MetroFareType fareType;
  final int independentPriceYuan;
}

class MetroSegment {
  const MetroSegment({
    required this.id,
    required this.lineId,
    required this.fromStationId,
    required this.toStationId,
    required this.durationSec,
    required this.distanceMeters,
    required this.bidirectional,
    this.accessible,
    this.pathPoints = const [],
    required this.evidenceLevel,
    required this.sourceId,
  });

  final String id;
  final String lineId;
  final String fromStationId;
  final String toStationId;
  final int durationSec;
  final int distanceMeters;
  final bool bidirectional;

  /// Null means the accessibility status has not been verified.
  final bool? accessible;

  final List<List<double>> pathPoints;
  final EvidenceLevel evidenceLevel;
  final String sourceId;
}

class MetroTransfer {
  const MetroTransfer({
    required this.stationId,
    required this.fromLineId,
    required this.toLineId,
    required this.type,
    required this.walkSec,
    required this.continuousBilling,
    required this.accessible,
    this.tip = '',
    required this.evidenceLevel,
  });

  final String stationId;
  final String fromLineId;
  final String toLineId;
  final MetroTransferType type;
  final int walkSec;
  final bool continuousBilling;
  final bool accessible;
  final String tip;
  final EvidenceLevel evidenceLevel;
}

class MetroFareTier {
  const MetroFareTier({
    required this.maxMeters,
    required this.priceYuan,
  });

  final int maxMeters;
  final int priceYuan;
}

class MetroFareRules {
  const MetroFareRules({
    required this.baseTiers,
    required this.extraStepMeters,
    required this.extraStepPriceYuan,
  });

  final List<MetroFareTier> baseTiers;
  final int extraStepMeters;
  final int extraStepPriceYuan;
}
