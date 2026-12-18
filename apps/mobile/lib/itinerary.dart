part of 'main.dart';

class _RouteSummary extends StatelessWidget {
  const _RouteSummary({required this.route, required this.assets});
  final CandidateRoute route;
  final _NetworkAssets assets;

  @override
  Widget build(BuildContext context) {
    final seconds = route.operatorPlannedRideSec;
    final rides = <String>[];
    for (final step in route.steps.where((s) => s.isRide)) {
      final id = assets.network.stationById[step.fromId]!.lineId;
      if (rides.isEmpty || rides.last != id) rides.add(id);
    }
    return _Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Expanded(
                child: Text(
                  '乘车计划用时',
                  style: TextStyle(
                    fontSize: 15,
                    color: transitInk,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              Text(
                seconds == null ? '暂无完整数据' : '约 ${(seconds / 60).ceil()} 分钟',
                style: const TextStyle(
                  color: transitGreen,
                  fontSize: 20,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          LineStrip([
            for (final id in rides)
              (
                name: assets.lineName(id),
                color: assets.lineColor(id),
                weight: 1,
              ),
          ]),
          const SizedBox(height: 12),
          const Text('仅计乘车时间，不含候车及换乘步行。'),
        ],
      ),
    );
  }
}

class _RouteItinerary extends StatelessWidget {
  const _RouteItinerary({required this.route, required this.assets});

  final CandidateRoute route;
  final _NetworkAssets assets;

  @override
  Widget build(BuildContext context) {
    final nodes = assets.network.stationById;
    final tiles = <Widget>[];
    var index = 0;
    while (index < route.steps.length) {
      final step = route.steps[index];
      final origin = nodes[step.fromId]!;
      var destination = nodes[step.toId]!;
      if (step.isRide) {
        var stops = destination.canBoard ? 1 : 0;
        index++;
        while (index < route.steps.length &&
            route.steps[index].isRide &&
            nodes[route.steps[index].fromId]!.lineId == origin.lineId) {
          destination = nodes[route.steps[index].toId]!;
          if (destination.canBoard) stops++;
          index++;
        }
        tiles.add(
          _stepTile(
            Icons.train_outlined,
            assets.lineName(origin.lineId),
            '${origin.name} → ${destination.name} · 经停 $stops 站',
          ),
        );
      } else {
        final type = step.transferType == 'in_station' ? '站内换乘' : '站外换乘';
        final place = origin.name == destination.name
            ? origin.name
            : '${origin.name} → ${destination.name}';
        tiles.add(
          _stepTile(
            Icons.directions_walk_rounded,
            '$place · $type',
            '${assets.lineName(origin.lineId)} → ${assets.lineName(destination.lineId)}',
          ),
        );
        index++;
      }
    }
    return Column(children: tiles);
  }

  Widget _stepTile(IconData icon, String title, String subtitle) {
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(icon, color: _mint),
      title: Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
      subtitle: Text(subtitle, style: const TextStyle(color: _muted)),
    );
  }
}
