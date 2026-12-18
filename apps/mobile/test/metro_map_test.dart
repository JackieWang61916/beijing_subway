import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:metromind_mobile/metro_map.dart';

void main() {
  testWidgets(
    'station taps follow the painted marker, label and zoom, never a drag',
    (tester) async {
      final picks = <MetroMapSelection>[];
      await _show(
        tester,
        _map('测试', 'Z', [
          (0, 0, '甲', true),
          (50, 50, '乙', true),
          (100, 100, '丙', true),
        ]),
        onTap: picks.add,
      );
      final viewer = find.byType(InteractiveViewer);
      final center = tester.getCenter(viewer);
      await tester.tapAt(center);
      expect(
        picks.single,
        const MetroMapSelection(lineId: 'Z', stationName: '乙'),
      );
      await tester.tapAt(center + const Offset(60, 0));
      expect(picks.length, 1);
      for (var i = 0; i < 3; i++) {
        await tester.tap(find.byTooltip('放大线网图'));
        await tester.pumpAndSettle();
      }
      await tester.tapAt(center + const Offset(16, -15));
      expect(picks.length, 2);
      await tester.dragFrom(center, const Offset(80, 0));
      await tester.pumpAndSettle();
      expect(picks.length, 2);
    },
  );
  testWidgets('invalid schematic coordinates show the map fallback', (
    tester,
  ) async {
    await _show(tester, '{"coordinateSystem": 99, "lines": []}');

    expect(find.text('线网图暂不可用'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('airport inbound highlight follows the returning branch', (
    tester,
  ) async {
    final mapJson = _map('首都机场线', '98', [
      (0, 100, '三元桥', true),
      (100, 100, null, true),
      (200, 0, '3号航站楼', true),
      (200, 180, null, true),
      (150, 180, '2号航站楼', true),
      (100, 100, null, true),
    ]);
    await _show(tester, mapJson);
    final overviewPathCount = _paintedPaths(tester).length;

    await _show(
      tester,
      mapJson,
      legs: [
        const MetroMapLeg(
          lineId: 'candidate-airport',
          fromStation: '2号航站楼',
          toStation: '三元桥',
        ),
      ],
    );

    final paths = _paintedPaths(tester);
    expect(paths.length, greaterThan(overviewPathCount));
    final highlightedBounds = paths.last.getBounds();
    expect(
      highlightedBounds.width / highlightedBounds.height,
      closeTo(150 / 80, 0.01),
    );
  });

  testWidgets(
    'route overlays cross a nonboarding station only on a supplied ride',
    (tester) async {
      final mapJson = _map('测试线', 'custom', [
        (0, 0, '甲', true),
        (40, 20, '暂停站', false),
        (80, 0, '乙', true),
        (150, 0, '丙', true),
      ]);
      await _show(tester, mapJson);
      final overviewPathCount = _paintedPaths(tester).length;

      await _show(
        tester,
        mapJson,
        legs: [
          const MetroMapLeg(lineId: 'custom', fromStation: '甲', toStation: '乙'),
        ],
      );
      final supportedPaths = _paintedPaths(tester);
      expect(supportedPaths.length, greaterThan(overviewPathCount));
      final highlightedBounds = supportedPaths.last.getBounds();
      expect(
        highlightedBounds.width / highlightedBounds.height,
        closeTo(4, 0.01),
      );

      await _show(
        tester,
        mapJson,
        legs: [
          const MetroMapLeg(lineId: 'custom', fromStation: '甲', toStation: '丙'),
        ],
      );
      expect(_paintedPaths(tester), hasLength(overviewPathCount));
    },
  );

  testWidgets('schematic camera zooms and resets to the full network', (
    tester,
  ) async {
    await _show(
      tester,
      _map('测试线', 'custom', [(0, 0, '甲', true), (100, 20, '乙', true)]),
    );
    final finder = find.byType(InteractiveViewer);
    final viewer = tester.widget<InteractiveViewer>(finder);
    final zoom = viewer.transformationController!;
    final initial = zoom.value.clone();

    await tester.sendEventToBinding(
      PointerScrollEvent(
        position: tester.getCenter(finder),
        scrollDelta: const Offset(0, -160),
      ),
    );
    await tester.pumpAndSettle();
    expect(zoom.value.getMaxScaleOnAxis(), greaterThan(1));

    await tester.tap(find.byTooltip('重置线网图视图'));
    await tester.pumpAndSettle();
    expect(zoom.value, initial);
  });
}

String _map(
  String name,
  String code,
  List<(int, int, String?, bool)> vertices,
) {
  final stations = <Map<String, Object>>[];
  final geometry = <Map<String, Object?>>[];
  for (final (x, y, name, isOpen) in vertices) {
    int? stationIndex;
    if (name != null) {
      stationIndex = stations.length + 1;
      stations.add({
        'sequenceIndex': stationIndex,
        'stationName': name,
        'schematicX': x,
        'schematicY': y,
        'sourceAttributes': {'iu': '$isOpen'},
      });
    }
    geometry.add({'x': x, 'y': y, 'stationSequenceIndex': stationIndex});
  }
  return jsonEncode({
    'coordinateSystem': {'type': 'operator_schematic'},
    'lines': [
      {
        'lineName': name,
        'lineCode': code,
        'sourceAttributes': {'lc': '0xA29BBB', 'loop': 'false'},
        'stations': stations,
        'schematicGeometry': geometry,
      },
    ],
  });
}

Future<void> _show(
  WidgetTester tester,
  String json, {
  List<MetroMapLeg> legs = const [],
  ValueChanged<MetroMapSelection>? onTap,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: SizedBox(
          height: 360,
          width: 540,
          child: MetroSchematicMap(
            mapJson: json,
            onStationTap: onTap,
            lineIdsByMapName: const {'首都机场线': 'candidate-airport'},
            highlighted: const [],
            highlightedLegs: legs,
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

List<Path> _paintedPaths(WidgetTester tester) {
  final finder = find.descendant(
    of: find.byType(MetroSchematicMap),
    matching: find.byWidgetPredicate(
      (widget) => widget is CustomPaint && widget.painter != null,
    ),
  );
  final paint = tester.widget<CustomPaint>(finder.first);
  final canvas = TestRecordingCanvas();
  paint.painter!.paint(canvas, tester.getSize(finder.first));
  return [
    for (final entry in canvas.invocations)
      if (entry.invocation.memberName == #drawPath)
        entry.invocation.positionalArguments.first as Path,
  ];
}
