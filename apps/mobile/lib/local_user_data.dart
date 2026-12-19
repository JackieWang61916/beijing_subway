part of 'main.dart';

class _LocalRouteHistory {
  const _LocalRouteHistory({
    required this.originIds,
    required this.originName,
    required this.destinationIds,
    required this.destinationName,
    required this.savedAt,
  });

  final List<String> originIds;
  final String originName;
  final List<String> destinationIds;
  final String destinationName;
  final DateTime savedAt;

  Map<String, Object?> toJson() => {
    'originIds': originIds,
    'originName': originName,
    'destinationIds': destinationIds,
    'destinationName': destinationName,
    'savedAt': savedAt.toIso8601String(),
  };

  static _LocalRouteHistory? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final originIds = raw['originIds'];
    final destinationIds = raw['destinationIds'];
    final savedAt = DateTime.tryParse('${raw['savedAt'] ?? ''}');
    if (originIds is! List || destinationIds is! List || savedAt == null) {
      return null;
    }
    return _LocalRouteHistory(
      originIds: originIds.whereType<String>().toList(growable: false),
      originName: '${raw['originName'] ?? ''}',
      destinationIds: destinationIds.whereType<String>().toList(
        growable: false,
      ),
      destinationName: '${raw['destinationName'] ?? ''}',
      savedAt: savedAt,
    );
  }
}

class _LocalUserData {
  _LocalUserData({
    required this.favoriteStationKeys,
    required this.recentRoutes,
  });

  static const _favoriteKey = 'metromind.favorite_station_keys';
  static const _historyKey = 'metromind.recent_routes';
  static const maxRecentRoutes = 8;

  final Set<String> favoriteStationKeys;
  final List<_LocalRouteHistory> recentRoutes;

  static Future<_LocalUserData> load() async {
    final prefs = await SharedPreferences.getInstance();
    final favorites = (prefs.getStringList(_favoriteKey) ?? const <String>[])
        .toSet();
    final rawHistory = prefs.getStringList(_historyKey) ?? const <String>[];
    final history = <_LocalRouteHistory>[];
    for (final raw in rawHistory) {
      try {
        final item = _LocalRouteHistory.fromJson(jsonDecode(raw));
        if (item != null &&
            item.originIds.isNotEmpty &&
            item.destinationIds.isNotEmpty) {
          history.add(item);
        }
      } catch (_) {
        // Ignore one corrupt local row and keep the remaining history usable.
      }
    }
    return _LocalUserData(
      favoriteStationKeys: favorites,
      recentRoutes: history,
    );
  }

  static String stationKey(CandidateStationGroup group) =>
      (group.stationIds.toList()..sort()).join('|');

  bool isFavorite(CandidateStationGroup group) =>
      favoriteStationKeys.contains(stationKey(group));

  Future<void> toggleFavorite(CandidateStationGroup group) async {
    final key = stationKey(group);
    if (!favoriteStationKeys.add(key)) favoriteStationKeys.remove(key);
    await _saveFavorites();
  }

  Future<void> addRecentRoute(
    CandidateStationGroup origin,
    CandidateStationGroup destination,
  ) async {
    bool same(_LocalRouteHistory a, _LocalRouteHistory b) =>
        a.originIds.toSet().containsAll(b.originIds) &&
        b.originIds.toSet().containsAll(a.originIds) &&
        a.destinationIds.toSet().containsAll(b.destinationIds) &&
        b.destinationIds.toSet().containsAll(a.destinationIds);
    recentRoutes.removeWhere(
      (item) => same(
        item,
        _LocalRouteHistory(
          originIds: origin.stationIds,
          originName: origin.name,
          destinationIds: destination.stationIds,
          destinationName: destination.name,
          savedAt: DateTime.now(),
        ),
      ),
    );
    recentRoutes.insert(
      0,
      _LocalRouteHistory(
        originIds: origin.stationIds,
        originName: origin.name,
        destinationIds: destination.stationIds,
        destinationName: destination.name,
        savedAt: DateTime.now(),
      ),
    );
    if (recentRoutes.length > maxRecentRoutes) {
      recentRoutes.removeRange(maxRecentRoutes, recentRoutes.length);
    }
    await _saveHistory();
  }

  Future<void> clearHistory() async {
    recentRoutes.clear();
    await _saveHistory();
  }

  Future<void> _saveFavorites() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(
      _favoriteKey,
      favoriteStationKeys.toList()..sort(),
    );
  }

  Future<void> _saveHistory() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(
      _historyKey,
      recentRoutes
          .map((item) => jsonEncode(item.toJson()))
          .toList(growable: false),
    );
  }
}
