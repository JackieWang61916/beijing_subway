import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import 'map_labels.dart';
import 'transit_widgets.dart';

class MetroMapSelection {
  const MetroMapSelection({required this.lineId, required this.stationName});

  final String lineId;
  final String stationName;

  @override
  bool operator ==(Object other) =>
      other is MetroMapSelection &&
      other.lineId == lineId &&
      other.stationName == stationName;

  @override
  int get hashCode => Object.hash(lineId, stationName);
}

class MetroMapLeg {
  const MetroMapLeg({
    required this.lineId,
    required this.fromStation,
    required this.toStation,
  });

  final String lineId;
  final String fromStation;
  final String toStation;

  @override
  bool operator ==(Object other) =>
      other is MetroMapLeg &&
      other.lineId == lineId &&
      other.fromStation == fromStation &&
      other.toStation == toStation;

  @override
  int get hashCode => Object.hash(lineId, fromStation, toStation);
}

class MetroSchematicMap extends StatefulWidget {
  const MetroSchematicMap({
    super.key,
    required this.mapJson,
    required this.highlighted,
    this.highlightedLegs = const [],
    this.lineIdsByMapName = const {},
    this.boardableStationsByLineId = const {},
    this.onStationTap,
    this.startName,
    this.endName,
    this.initialZoom = 3.3,
    this.showControls = true,
    this.focus,
  });

  final String mapJson;
  final List<MetroMapSelection> highlighted;
  final List<MetroMapLeg> highlightedLegs;
  final Map<String, String> lineIdsByMapName;
  final Map<String, Set<String>> boardableStationsByLineId;
  final ValueChanged<MetroMapSelection>? onStationTap;
  final String? startName;
  final String? endName;
  final double initialZoom;
  final bool showControls;
  final MetroMapSelection? focus;

  @override
  State<MetroSchematicMap> createState() => _MetroSchematicMapState();
}

const _mapBackground = Color(0xFFF5F8FC);
const _maximumZoom = 22.0;

// Both circles and displaced labels are stored in viewport coordinates on
// every paint, including paints caused by a camera transformation.
class _MapHits {
  final dots = <Offset, MetroMapSelection>{};
  final labels = <Rect, MetroMapSelection>{};

  MetroMapSelection? pick(Offset point) {
    for (final label in labels.entries) {
      if (label.key.contains(point)) return label.value;
    }
    var distance = 18.0 * 18;
    MetroMapSelection? result;
    for (final dot in dots.entries) {
      final delta = (point - dot.key).distanceSquared;
      if (delta < distance) {
        distance = delta;
        result = dot.value;
      }
    }
    return result;
  }
}

class _MetroSchematicMapState extends State<MetroSchematicMap> {
  final _hits = _MapHits();
  final _camera = TransformationController();
  _Schematic? _schematic;
  _RouteOverlay _route = _RouteOverlay.empty;
  Size? _viewport;
  bool _needsFraming = true;

  @override
  void initState() {
    super.initState();
    _readMap();
  }

  @override
  void didUpdateWidget(MetroSchematicMap oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.mapJson != oldWidget.mapJson ||
        !mapEquals(widget.lineIdsByMapName, oldWidget.lineIdsByMapName) ||
        !_sameStationSets(
          widget.boardableStationsByLineId,
          oldWidget.boardableStationsByLineId,
        )) {
      _readMap();
      _needsFraming = true;
    } else if (!listEquals(widget.highlighted, oldWidget.highlighted) ||
        !listEquals(widget.highlightedLegs, oldWidget.highlightedLegs) ||
        widget.startName != oldWidget.startName ||
        widget.endName != oldWidget.endName ||
        widget.focus != oldWidget.focus ||
        widget.initialZoom != oldWidget.initialZoom) {
      _readRoute();
      _needsFraming = true;
    }
  }

  void _readMap() {
    try {
      _schematic = _Schematic.fromJson(
        widget.mapJson,
        widget.lineIdsByMapName,
        widget.boardableStationsByLineId,
      );
    } on FormatException {
      _schematic = null;
    } on TypeError {
      _schematic = null;
    }
    _readRoute();
  }

  void _readRoute() {
    final schematic = _schematic;
    _route = schematic == null
        ? _RouteOverlay.empty
        : _RouteOverlay.fromSelection(schematic, widget);
  }

  @override
  void dispose() {
    _camera.dispose();
    super.dispose();
  }

  void _zoomAtCenter(Size size, double factor) {
    final current = _camera.value.getMaxScaleOnAxis();
    final zoom = (current * factor).clamp(1.0, _maximumZoom);
    _centerOn(size, _camera.toScene(size.center(Offset.zero)), zoom);
  }

  void _centerOn(Size size, Offset position, double zoom) {
    final center = size.center(Offset.zero);
    final offset = center - position * zoom;
    _camera.value = Matrix4.identity()
      ..translateByDouble(
        offset.dx.clamp(size.width * (1 - zoom), 0.0),
        offset.dy.clamp(size.height * (1 - zoom), 0.0),
        0,
        1,
      )
      ..scaleByDouble(zoom, zoom, 1, 1);
  }

  Offset? get schematicFocus {
    final map = _schematic!;
    if (map.stationMarkers.length < 100) return null;
    final hubs = map.stationMarkers
        .where((g) => g.length > 1)
        .map((g) => g.first.position)
        .toList();
    if (hubs.isEmpty) return null;
    return hubs.reduce((a, b) => a + b) / hubs.length.toDouble();
  }

  void _frameRoute(_MapProjection projection) {
    final focus = widget.focus;
    if (focus != null) {
      final station =
          _schematic?.linesById[focus.lineId]?.stations[focus.stationName];
      if (station != null) {
        _centerOn(
          projection.viewport,
          projection.project(station.position),
          widget.initialZoom,
        );
        return;
      }
    }
    final points = [
      for (final ride in _route.rides) ...ride.points.map(projection.project),
      for (final station in _route.stations)
        projection.project(station.position),
    ];
    if (points.isEmpty) {
      if (schematicFocus case final Offset center) {
        _centerOn(
          projection.viewport,
          projection.project(center),
          widget.initialZoom,
        );
      } else {
        _camera.value = Matrix4.identity();
      }
      return;
    }
    final bounds = _bounds(points);
    final size = projection.viewport;
    if (bounds.size == Size.zero) {
      _centerOn(size, bounds.center, 5);
      return;
    }
    final zoom = math
        .min(
          (size.width - 116) / math.max(bounds.width, 1),
          (size.height - 164) / math.max(bounds.height, 1),
        )
        .clamp(1.0, 12.0);
    _centerOn(size, bounds.center + Offset(0, 24 / zoom), zoom);
  }

  @override
  Widget build(BuildContext context) {
    final schematic = _schematic;
    if (schematic == null) {
      return const ColoredBox(
        color: _mapBackground,
        child: Center(
          child: Text('线网图暂不可用', style: TextStyle(color: Color(0xFF778395))),
        ),
      );
    }

    return LayoutBuilder(
      builder: (context, constraints) {
        final size = Size(
          constraints.hasBoundedWidth ? constraints.maxWidth : 360,
          constraints.hasBoundedHeight ? constraints.maxHeight : 360,
        );
        final projection = _MapProjection(schematic.bounds, size);
        if (_viewport != size || _needsFraming) {
          _viewport = size;
          _needsFraming = false;
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted && _viewport == size) _frameRoute(projection);
          });
        }

        return SizedBox.fromSize(
          size: size,
          child: ClipRect(
            child: Stack(
              fit: StackFit.expand,
              children: [
                RepaintBoundary(
                  child: CustomPaint(
                    painter: _MetroMapPainter(
                      schematic,
                      _route,
                      projection,
                      _camera,
                      _hits,
                      widget.focus,
                      widget.showControls,
                    ),
                  ),
                ),
                Semantics(
                  label: '北京轨道交通线网示意图',
                  hint: '点击站点查看线路并设置起终点，拖动平移，双指或滚轮缩放',
                  child: GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTapUp: (event) {
                      final station = _hits.pick(event.localPosition);
                      if (station != null) widget.onStationTap?.call(station);
                    },
                    child: InteractiveViewer(
                      transformationController: _camera,
                      minScale: 1,
                      maxScale: _maximumZoom,
                      child: const ColoredBox(color: Colors.transparent),
                    ),
                  ),
                ),
                if (widget.showControls)
                  Positioned(
                    right: 14,
                    bottom: 12,
                    child: Material(
                      color: Colors.white,
                      elevation: 2,
                      shadowColor: const Color(0x1A172437),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(25),
                        side: const BorderSide(color: mistBorder),
                      ),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          IconButton(
                            tooltip: '缩小线网图',
                            color: transitInk,
                            onPressed: () => _zoomAtCenter(size, 1 / 1.6),
                            icon: const Icon(Icons.remove, size: 18),
                          ),
                          IconButton(
                            tooltip: '放大线网图',
                            color: transitInk,
                            onPressed: () => _zoomAtCenter(size, 1.6),
                            icon: const Icon(Icons.add, size: 18),
                          ),
                          IconButton(
                            tooltip: '重置线网图视图',
                            color: transitInk,
                            onPressed: () => _camera.value = Matrix4.identity(),
                            icon: const Icon(Icons.fit_screen, size: 19),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}

bool _sameStationSets(
  Map<String, Set<String>> first,
  Map<String, Set<String>> second,
) =>
    identical(first, second) ||
    first.length == second.length &&
        first.entries.every(
          (entry) => setEquals(entry.value, second[entry.key]),
        );

class _Schematic {
  _Schematic(this.lines)
    : linesById = {for (final line in lines) line.id: line},
      stationMarkers = _groupStations(lines),
      bounds = _bounds(lines.expand((line) => line.points));

  factory _Schematic.fromJson(
    String source,
    Map<String, String> lineIds,
    Map<String, Set<String>> boardableStations,
  ) {
    final json = jsonDecode(source) as Map<String, dynamic>;
    final coordinates = json['coordinateSystem'];
    if (coordinates is! Map<String, dynamic> ||
        coordinates['type'] != 'operator_schematic') {
      throw const FormatException('Expected operator schematic coordinates');
    }
    return _Schematic([
      for (final line in json['lines'] as List<dynamic>)
        _SchematicLine.fromJson(
          line as Map<String, dynamic>,
          lineIds,
          boardableStations,
        ),
    ]);
  }

  final List<_SchematicLine> lines;
  final Map<String, _SchematicLine> linesById;
  final List<List<_MapStation>> stationMarkers;
  final Rect bounds;

  static List<List<_MapStation>> _groupStations(List<_SchematicLine> lines) {
    final stations = <(Offset, String), List<_MapStation>>{};
    for (final line in lines) {
      for (final station in line.stations.values) {
        (stations[(station.position, station.name)] ??= []).add(station);
      }
    }
    return stations.values.toList();
  }
}

class _MapStation {
  const _MapStation(this.lineId, this.name, this.position, this.boardable);

  final String lineId;
  final String name;
  final Offset position;
  final bool boardable;
}

class _SchematicLine {
  _SchematicLine(this.id, this.name, this.color, this.points, this.stations) {
    for (var index = 1; index < points.length; index++) {
      final from = points[index - 1];
      final to = points[index];
      if (from == to) continue;
      (_trackNeighbors[from] ??= {}).add(to);
      (_trackNeighbors[to] ??= {}).add(from);
    }
  }

  factory _SchematicLine.fromJson(
    Map<String, dynamic> json,
    Map<String, String> lineIds,
    Map<String, Set<String>> boardableStations,
  ) {
    final name = json['lineName'] as String;
    final code = json['lineCode'] as String;
    final id = lineIds[name] ?? _officialLineIds[code] ?? code;
    final attributes = json['sourceAttributes'] as Map<String, dynamic>;
    final colorCode = int.tryParse('${attributes['lc']}');
    final color = colorCode == null
        ? const Color(0xFF7694A9)
        : Color(0xFF000000 | colorCode);
    final vertices = [
      for (final item in json['schematicGeometry'] as List<dynamic>)
        item as Map<String, dynamic>,
    ];
    if (vertices.length < 2) {
      throw const FormatException('Incomplete track geometry');
    }
    final points = [
      for (final vertex in vertices)
        Offset(
          (vertex['x'] as num).toDouble(),
          (vertex['y'] as num).toDouble(),
        ),
    ];
    final trackByStation = {
      for (var index = 0; index < vertices.length; index++)
        if (vertices[index]['stationSequenceIndex'] case final int sequence)
          sequence: points[index],
    };
    // The operator file also flags Line 11 as a loop. Only Lines 2 and 10
    // have a closing track in the verified operational topology.
    if (const {'02', '10'}.contains(code) && attributes['loop'] == 'true') {
      points.add(points.first);
    }
    final boardable = boardableStations[id];
    final stations = <String, _MapStation>{};
    for (final item in json['stations'] as List<dynamic>) {
      final station = item as Map<String, dynamic>;
      final position = trackByStation[station['sequenceIndex']];
      if (position == null) continue;
      final stationName = station['stationName'] as String;
      final stationAttributes =
          station['sourceAttributes'] as Map<String, dynamic>?;
      stations[stationName] = _MapStation(
        id,
        stationName,
        position,
        boardable?.contains(stationName) ?? stationAttributes?['iu'] != 'false',
      );
    }
    return _SchematicLine(id, name, color, points, stations);
  }

  final String id;
  final String name;
  final Color color;
  final List<Offset> points;
  final Map<String, _MapStation> stations;
  final _trackNeighbors = <Offset, Set<Offset>>{};

  // Trace an already-planned ride through schematic bends and junctions.
  // Boarding stations stop the trace unless they are the requested endpoints.
  List<Offset>? traceRide(_MapStation from, _MapStation to) {
    final start = from.position;
    final end = to.position;
    if (!from.boardable || !to.boardable || start == end) return null;
    final barriers = {
      for (final station in stations.values)
        if (station.boardable && station != from && station != to)
          station.position,
    };
    final pending = {start: 0.0};
    final cameFrom = <Offset, Offset>{};
    final visited = <Offset>{};
    while (pending.isNotEmpty) {
      final next = pending.entries.reduce((a, b) => a.value <= b.value ? a : b);
      pending.remove(next.key);
      if (next.key == end) {
        final path = [end];
        while (path.last != start) {
          path.add(cameFrom[path.last]!);
        }
        return path.reversed.toList();
      }
      visited.add(next.key);
      for (final point in _trackNeighbors[next.key] ?? const <Offset>{}) {
        if (visited.contains(point) || barriers.contains(point)) continue;
        final distance = next.value + (next.key - point).distance;
        if (distance < (pending[point] ?? double.infinity)) {
          pending[point] = distance;
          cameFrom[point] = next.key;
        }
      }
    }
    return null;
  }
}

const _officialLineIds = {
  '01': 'L1-BT',
  '02': 'L2',
  '03': 'L3',
  '04': 'L4-DX',
  '05': 'L5',
  '06': 'L6',
  '07': 'L7',
  '08': 'L8',
  '09': 'L9',
  '10': 'L10',
  '11': 'L11',
  '12': 'L12',
  '13': 'L13',
  '14': 'L14',
  '15': 'L15',
  '16': 'L16',
  '17': 'L17',
  '73': 'L18',
  '19': 'L19',
  '79': 'YZ-T1',
  '88': 'DAE',
  '89': 'XJ',
  '91': 'S1',
  '92': 'YF',
  '94': 'CP',
  '95': 'FS',
  '96': 'YZ',
  '98': 'CAE',
};

class _RouteOverlay {
  const _RouteOverlay(
    this.rides,
    this.stations,
    this.startName,
    this.endName,
    this.changes,
  );

  factory _RouteOverlay.fromSelection(
    _Schematic schematic,
    MetroSchematicMap widget,
  ) {
    final rides = <({Color color, List<Offset> points})>[];
    final stations = <_MapStation>{};
    for (final selection in widget.highlighted) {
      final station = schematic
          .linesById[selection.lineId]
          ?.stations[selection.stationName];
      if (station != null && station.boardable) stations.add(station);
    }
    final changes = <_MapStation, _SchematicLine>{};
    String? previousLine;
    for (final leg in widget.highlightedLegs) {
      final line = schematic.linesById[leg.lineId];
      final from = line?.stations[leg.fromStation];
      final to = line?.stations[leg.toStation];
      if (line == null || from == null || to == null) continue;
      if (previousLine != null && previousLine != line.id) changes[from] = line;
      previousLine = line.id;
      final path = line.traceRide(from, to);
      if (path == null) continue;
      rides.add((color: line.color, points: path));
      stations.addAll([from, to]);
    }
    return _RouteOverlay(
      rides,
      stations,
      widget.startName,
      widget.endName,
      changes,
    );
  }

  static const empty = _RouteOverlay([], {}, null, null, {});
  final Map<_MapStation, _SchematicLine> changes;

  final List<({Color color, List<Offset> points})> rides;
  final Set<_MapStation> stations;
  final String? startName;
  final String? endName;
}

Rect _bounds(Iterable<Offset> points) {
  if (points.isEmpty) throw const FormatException('Empty schematic geometry');
  var minX = double.infinity;
  var minY = double.infinity;
  var maxX = double.negativeInfinity;
  var maxY = double.negativeInfinity;
  for (final point in points) {
    if (!point.isFinite) {
      throw const FormatException('Nonfinite schematic coordinates');
    }
    minX = math.min(minX, point.dx);
    minY = math.min(minY, point.dy);
    maxX = math.max(maxX, point.dx);
    maxY = math.max(maxY, point.dy);
  }
  return Rect.fromLTRB(minX, minY, maxX, maxY);
}

class _MapProjection {
  _MapProjection(this.bounds, this.viewport)
    : scale = math.min(
        math.max(viewport.width - 56, 1) / math.max(bounds.width, 1),
        math.max(viewport.height - 56, 1) / math.max(bounds.height, 1),
      );

  final Rect bounds;
  final Size viewport;
  final double scale;

  Offset project(Offset point) =>
      viewport.center(Offset.zero) + (point - bounds.center) * scale;
}

class _MetroMapPainter extends CustomPainter {
  _MetroMapPainter(
    this.schematic,
    this.route,
    this.projection,
    this.camera,
    this.hits,
    this.focus,
    this.showControls,
  ) : super(repaint: camera);

  final _Schematic schematic;
  final _RouteOverlay route;
  final _MapProjection projection;
  final TransformationController camera;
  final _MapHits hits;
  final MetroMapSelection? focus;
  final bool showControls;

  Offset _project(Offset point) =>
      MatrixUtils.transformPoint(camera.value, projection.project(point));

  @override
  void paint(Canvas canvas, Size size) {
    hits.dots.clear();
    hits.labels.clear();
    final viewport = Offset.zero & size;
    canvas.drawRect(viewport, Paint()..color = _mapBackground);
    final labelLayout = MapLabels(viewport.deflate(6));
    // Essential labels may cover the dim context layer on a long trip, but
    // never the active route, its markers, controls or an existing label.
    final activeLayout = MapLabels(viewport.deflate(6));
    if (showControls) {
      for (final layout in [labelLayout, activeLayout]) {
        layout.reserve(Rect.fromLTWH(0, size.height - 70, 70, 70));
        layout.reserve(
          Rect.fromLTWH(size.width - 170, size.height - 70, 170, 70),
        );
      }
    }
    final zoom = camera.value.getMaxScaleOnAxis();
    final hasRoute = route.rides.isNotEmpty;
    final trackWidth = (1.25 + (zoom - 1) * 0.74).clamp(1.25, 5.0);
    for (final line in schematic.lines) {
      final points = line.points.map(_project).toList();
      for (var i = 1; i < points.length; i++) {
        labelLayout.track(points[i - 1], points[i], trackWidth / 2 + 1);
      }
      final path = Path()..addPolygon(points, false);
      _drawTrack(
        canvas,
        path,
        Colors.white,
        trackWidth + (zoom < 2 ? 0.8 : 1.6),
      );
      _drawTrack(
        canvas,
        path,
        line.color.withValues(alpha: hasRoute ? 0.20 : 1.0),
        trackWidth,
      );
    }
    final routePaths = [
      for (final ride in route.rides)
        (points: ride.points.map(_project).toList(), color: ride.color),
    ];
    for (final ride in routePaths) {
      for (var i = 1; i < ride.points.length; i++) {
        labelLayout.track(ride.points[i - 1], ride.points[i], 4);
        activeLayout.track(ride.points[i - 1], ride.points[i], 4);
      }
      _drawTrack(
        canvas,
        Path()..addPolygon(ride.points, false),
        _mapBackground,
        8,
      );
    }
    for (final ride in routePaths) {
      _drawTrack(
        canvas,
        Path()..addPolygon(ride.points, false),
        ride.color,
        6.2,
      );
    }

    final labels =
        <
          ({
            Offset point,
            String name,
            int priority,
            Color ink,
            _SchematicLine? change,
          })
        >[];
    final activeNameIsOnRoute = {
      for (final station in route.stations) station.name,
    };
    for (final group in schematic.stationMarkers) {
      final station = group.first;
      final position = _project(station.position);
      if (!viewport.inflate(8).contains(position)) continue;
      final boardableCount = group.where((member) => member.boardable).length;
      final open = boardableCount > 0;
      final focused =
          focus?.stationName == station.name &&
          group.any((m) => m.lineId == focus?.lineId);
      final selected = focused || group.any(route.stations.contains);
      final endpoint =
          open && (selected || !activeNameIsOnRoute.contains(station.name));
      final start = endpoint && route.startName == station.name;
      final end = endpoint && route.endName == station.name;
      final interchange = boardableCount > 1;
      final changeNode = group.where(route.changes.containsKey).firstOrNull;
      final hit =
          changeNode ??
          group.firstWhere(route.stations.contains, orElse: () => station);
      hits.dots[position] = MetroMapSelection(
        lineId: hit.lineId,
        stationName: hit.name,
      );
      final transfer =
          changeNode != null || group.where(route.stations.contains).length > 1;
      if (focused) {
        canvas.drawCircle(
          position,
          20,
          Paint()..color = mistBlue.withValues(alpha: .20),
        );
        canvas.drawCircle(
          position,
          13,
          Paint()..color = const Color(0xffbac8e4),
        );
      }
      final ink = focused
          ? mistDeep
          : start
          ? const Color(0xFF00886D)
          : end
          ? const Color(0xFFE34D52)
          : selected
          ? const Color(0xFF172437)
          : const Color(0xFF283849).withValues(alpha: hasRoute ? 0.60 : 1.0);
      final radius = start || end
          ? 5.5
          : transfer
          ? 4.2
          : selected || interchange
          ? (zoom < 2 ? 1.55 : 3.1)
          : zoom >= 4
          ? 2.3
          : 1.5;
      if (!selected && !interchange && (zoom < 2.5 || hasRoute && zoom < 4)) {
        canvas.drawCircle(
          position,
          1.15,
          Paint()..color = hasRoute ? const Color(0xFFB7C3CE) : ink,
        );
        continue;
      }
      final marker = Rect.fromCircle(center: position, radius: radius + 1.5);
      labelLayout.reserve(marker);
      if (selected) activeLayout.reserve(marker);
      canvas.drawCircle(position, radius + 0.8, Paint()..color = Colors.white);
      canvas.drawCircle(
        position,
        radius,
        Paint()
          ..color = open ? ink : const Color(0xFFB8C1CC)
          ..strokeWidth = zoom < 2 ? 0.9 : 1.4
          ..style = start || end || transfer
              ? PaintingStyle.fill
              : PaintingStyle.stroke,
      );
      if (transfer || start || end) {
        canvas.drawCircle(position, 2.0, Paint()..color = Colors.white);
      }
      final priority = focused || start || end
          ? 4
          : transfer
          ? 3
          : selected
          ? 2
          : interchange
          ? 1
          : 0;
      if ((!open && !focused) ||
          (priority < 2 && (hasRoute || (!interchange && zoom < 4)))) {
        continue;
      }
      final name = start
          ? '起 · ${station.name}'
          : end
          ? '终 · ${station.name}'
          : station.name;
      labels.add((
        point: position,
        name: name,
        priority: priority,
        ink: ink,
        change: priority == 3 ? route.changes[changeNode] : null,
      ));
    }

    final center = viewport.center;
    labels.sort((a, b) {
      final priority = b.priority.compareTo(a.priority);
      if (priority != 0) return priority;
      return (a.point - center).distanceSquared.compareTo(
        (b.point - center).distanceSquared,
      );
    });
    final placed = <String>{};
    for (final label in labels) {
      if (placed.contains(label.name)) continue;
      final important = label.priority >= 3;
      final endpoint = label.priority == 4;
      final painter = TextPainter(
        text: TextSpan(
          text: label.name,
          style: TextStyle(
            color: endpoint ? Colors.white : label.ink,
            fontSize: important
                ? 13
                : zoom >= 5
                ? 12.5
                : 11.5,
            fontWeight: label.priority >= 1 ? FontWeight.w700 : FontWeight.w500,
            height: 1.15,
          ),
        ),
        textDirection: TextDirection.ltr,
        maxLines: 1,
      )..layout();
      final labelSize = Size(
        painter.width + (important ? 14 : 4),
        painter.height + (important ? 9 : 4),
      );
      Rect? place(Size dimensions) {
        final normal = labelLayout.place(
          label.point,
          dimensions,
          important: important,
          axial: label.priority == 2,
        );
        if (normal != null || !important) return normal;
        final fallback = activeLayout.place(
          label.point,
          dimensions,
          important: true,
        );
        if (fallback != null) labelLayout.reserve(fallback.inflate(3));
        return fallback;
      }

      TextPainter? lineTag;
      Rect? box;
      if (label.change case final line?) {
        final tag = TextPainter(
          text: TextSpan(
            text: line.name,
            style: TextStyle(
              color: Colors.white,
              shadows: lineTextShadows(line.color),
              fontWeight: FontWeight.w800,
              fontSize: 13,
              height: 1.2,
            ),
          ),
          textDirection: TextDirection.ltr,
        )..layout();
        box = place(
          Size(
            math.max(labelSize.width, tag.width + 12),
            labelSize.height + tag.height + 12,
          ),
        );
        if (box == null) {
          tag.dispose();
        } else {
          lineTag = tag;
        }
      }
      box ??= place(labelSize);
      if (box != null) {
        hits.labels[box] = hits.dots[label.point]!;
        placed.add(label.name);
        if (important) {
          activeLayout.reserve(box.inflate(3));
          activeLayout.track(label.point, box.center, 1.5);
          canvas.drawLine(
            label.point,
            box.center,
            Paint()
              ..color = label.ink
              ..strokeWidth = 1.25,
          );
          labelLayout.track(label.point, box.center, 1.5);
        }
        final shape = RRect.fromRectAndRadius(
          box,
          Radius.circular(important ? 7 : 3),
        );
        canvas.drawRRect(
          shape,
          Paint()
            ..color = endpoint
                ? label.ink
                : important
                ? Colors.white
                : _mapBackground,
        );
        if (important && !endpoint) {
          canvas.drawRRect(
            shape,
            Paint()
              ..color = label.ink
              ..style = PaintingStyle.stroke
              ..strokeWidth = 1,
          );
        }
        painter.paint(
          canvas,
          Offset(
            box.center.dx - painter.width / 2,
            box.top + (labelSize.height - painter.height) / 2,
          ),
        );
        if (lineTag != null) {
          final badge = Rect.fromCenter(
            center: Offset(box.center.dx, box.bottom - 6 - lineTag.height / 2),
            width: lineTag.width + 12,
            height: lineTag.height + 12,
          );
          canvas.drawRRect(
            RRect.fromRectAndRadius(badge, const Radius.circular(10)),
            Paint()..color = label.change!.color,
          );
          lineTag.paint(
            canvas,
            badge.center - lineTag.size.center(Offset.zero),
          );
          lineTag.dispose();
        }
      }
      painter.dispose();
    }
  }

  static void _drawTrack(Canvas canvas, Path path, Color color, double width) {
    canvas.drawPath(
      path,
      Paint()
        ..color = color
        ..strokeWidth = width
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round
        ..style = PaintingStyle.stroke,
    );
  }

  @override
  bool shouldRepaint(_MetroMapPainter oldDelegate) =>
      focus != oldDelegate.focus ||
      showControls != oldDelegate.showControls ||
      schematic != oldDelegate.schematic ||
      route != oldDelegate.route ||
      projection.viewport != oldDelegate.projection.viewport ||
      camera != oldDelegate.camera;
}
