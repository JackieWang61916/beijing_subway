import 'dart:io';
import 'dart:convert';
import 'dart:math' as math;
import 'dart:ui' show SemanticsAction;

import 'package:flutter/widgets.dart' show InteractiveViewer, Matrix4;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart'
    show MaterialApp, Text, CustomPaint, RRect, Colors, Navigator, TimeOfDay;
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:metromind_mobile/main.dart';
import 'package:metromind_mobile/results_sheet.dart';
import 'package:metromind_mobile/metro_map.dart';

class _LocalFixtureBundle extends CachingAssetBundle {
  final files = {
    for (final key in [
      'assets/beijing_route_candidate.json',
      'assets/official_operator_map.json',
      'assets/network_timetable.json',
      'assets/line9_weekend_reference.json',
      'assets/line10_loop_reference.json',
      'assets/network_transfer_reference.json',
      'assets/line13_airport_reference.json',
      'assets/network_minute_reference.json',
      'assets/platform_evidence.json',
    ])
      key: File(key).readAsStringSync(),
  };

  @override
  Future<String> loadString(String key, {bool cache = true}) =>
      SynchronousFuture(files[key]!);

  @override
  Future<ByteData> load(String key) => throw UnsupportedError(key);
}

Future<void> _openApp(WidgetTester tester) async {
  await tester.pumpWidget(MetroMindApp(assetBundle: _LocalFixtureBundle()));
  await tester.pumpAndSettle();
}

Future<void> _tapMapStation(WidgetTester tester, String name) async {
  final map = jsonDecode(
    File('assets/official_operator_map.json').readAsStringSync(),
  );
  final vertices = [
    for (final l in map['lines'])
      for (final v in l['schematicGeometry']) Offset(v['x'], v['y']),
  ];
  final s = [
    for (final l in map['lines'])
      for (final v in l['stations'])
        if (v['stationName'] == name) v,
  ].first;
  final xs = vertices.map((v) => v.dx), ys = vertices.map((v) => v.dy);
  final bounds = Rect.fromLTRB(
    xs.reduce(math.min),
    ys.reduce(math.min),
    xs.reduce(math.max),
    ys.reduce(math.max),
  );
  final finder = find.byType(InteractiveViewer);
  final size = tester.getSize(finder);
  final scale = math.min(
    (size.width - 56) / bounds.width,
    (size.height - 56) / bounds.height,
  );
  final point =
      size.center(Offset.zero) +
      (Offset(s['schematicX'], s['schematicY']) - bounds.center) * scale;
  final shift = size.center(Offset.zero) - point * 7;
  tester
      .widget<InteractiveViewer>(finder)
      .transformationController!
      .value = Matrix4.identity()
    ..translateByDouble(shift.dx, shift.dy, 0, 1)
    ..scaleByDouble(7, 7, 1, 1);
  await tester.pumpAndSettle();
  await tester.tapAt(tester.getCenter(finder));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'Xizhimen shows both clocks and protects only the three boundary boardings',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '西直门');
      expect(find.textContaining('05:34 / 05:35'), findsOneWidget);
      expect(find.textContaining('22:41 / 22:42'), findsOneWidget);
      expect(find.textContaining('23:54 / 23:55'), findsOneWidget);
      expect(find.byKey(const Key('station-boundary-review')), findsOneWidget);
      expect(find.textContaining('官网东行首班 05:34'), findsNothing);
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '大钟寺');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('07:45').last);
      await tester.pumpAndSettle();
      Navigator.of(tester.element(find.text('到达起点站台的时间')))
          .pop(const TimeOfDay(hour: 5, minute: 41));
      await tester.pumpAndSettle();
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('05:42 上车'), findsOneWidget);
      expect(find.textContaining('13号线西直门按核验站图'), findsWidgets);
      expect(find.textContaining('发车时间与公开站图有出入'), findsNothing);
    },
  );
  testWidgets(
    'Xizhimen 23:55 explains the two clocks but cannot promise a train',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '西直门');
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '大钟寺');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('07:45').last);
      await tester.pumpAndSettle();
      Navigator.of(tester.element(find.text('到达起点站台的时间')))
          .pop(const TimeOfDay(hour: 23, minute: 55));
      await tester.pumpAndSettle();
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.text('暂无可接续的班次'), findsOneWidget);
      expect(find.textContaining('官网汇总 23:54，站图 23:55'), findsOneWidget);
      expect(find.textContaining('23:55 上车'), findsNothing);
    },
  );
  for (final s in [
    ('苏庄', '紫草坞', '阎村东站内同台换乘'),
    ('紫草坞', '苏庄', '阎村东站内同台换乘'),
    ('荣京东街', '亦庄同仁', '荣昌东街出站后经天桥换乘'),
    ('亦创会展中心', '同济南路', '荣昌东街出站后经天桥换乘'),
  ]) {
    testWidgets(
      'minute review distinguishes the walking assumption on ${s.$1} to ${s.$2}',
      (tester) async {
        await _openApp(tester);
        await _tapMapStation(tester, s.$1);
        await tester.tap(find.text('设为起点'));
        await tester.pumpAndSettle();
        await _tapMapStation(tester, s.$2);
        await tester.tap(find.text('设为终点'));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('option-0')));
        await tester.pumpAndSettle();
        expect(find.textContaining(s.$3), findsWidgets);
        expect(find.textContaining('上车与接续复核 2026-12-31'), findsWidgets);
        expect(find.textContaining('步行用时待核实，暂按 5'), findsWidgets);
      },
    );
  }
  testWidgets(
    'platform evidence shows both Wangjingxi first clocks and keeps printed departure',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '望京西');
      await tester.tap(find.text('周六'));
      await tester.pumpAndSettle();
      expect(find.textContaining('05:06 / 05:07'), findsOneWidget);
      expect(find.textContaining('158 班与 150 班'), findsNWidgets(2));
      await tester.tap(find.text('周五'));
      await tester.pumpAndSettle();
      expect(find.textContaining('05:06 / 05:07'), findsOneWidget);
      expect(find.textContaining('158 班与 150 班'), findsNothing);
    },
  );
  testWidgets(
    'platform evidence applies only an explicit forward walking trial',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '荣京东街');
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '亦创会展中心');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      expect(find.textContaining('含假设 5 分'), findsWidgets);
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      final control = find.byKey(const Key('directional-walk'));
      await tester.ensureVisible(control);
      await tester.pumpAndSettle();
      await tester.tap(control);
      await tester.pumpAndSettle();
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('荣昌东街方向试算'), findsWidgets);
      await tester.tap(find.byKey(const Key('option-0')));
      await tester.pumpAndSettle();
      expect(find.textContaining('荣昌东街出站后经天桥换乘'), findsWidgets);
      expect(find.textContaining('开源方向估值 3 分 30 秒'), findsWidgets);
      expect(find.textContaining('可用'), findsWidgets);
      expect(find.textContaining('非实测'), findsWidgets);
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('交换起终点'));
      await tester.pumpAndSettle();
      expect(find.textContaining('荣昌东街方向试算'), findsNothing);
      expect(find.textContaining('含假设 5 分'), findsWidgets);
    },
  );
  testWidgets(
    'platform evidence highlights a 30 second connection on the result card',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '同济南路');
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '亦创会展中心');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('07:45').last);
      await tester.pumpAndSettle();
      Navigator.of(tester.element(find.text('到达起点站台的时间')))
          .pop(const TimeOfDay(hour: 22, minute: 28));
      await tester.pumpAndSettle();
      final toggle = find.byKey(const Key('directional-walk'));
      await tester.ensureVisible(toggle);
      await tester.pumpAndSettle();
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('22:28 上车'), findsWidgets);
      expect(find.textContaining('按估值仅余 30 秒，建议提前一班'), findsWidgets);
    },
  );
  testWidgets(
    'platform evidence fails independently and leaves previous stations available',
    (tester) async {
      final bundle = _LocalFixtureBundle()
        ..files['assets/platform_evidence.json'] = '{}';
      await tester.pumpWidget(MetroMindApp(assetBundle: bundle));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '望京西');
      expect(find.textContaining('专项证据未加载'), findsOneWidget);
      expect(find.textContaining('05:06 / 05:07'), findsNothing);
      expect(find.text('设为起点'), findsOneWidget);
    },
  );
  testWidgets(
    'minute review warns about the 15 line schedule only on weekends',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '望京西');
      await tester.tap(find.text('周五'));
      await tester.pumpAndSettle();
      expect(find.textContaining('站图和相邻站的班次版本有差异'), findsNothing);
      await tester.tap(find.text('周日'));
      await tester.pumpAndSettle();
      expect(find.textContaining('站图和相邻站的班次版本有差异'), findsNWidgets(2));
    },
  );
  testWidgets(
    'minute review keeps full and short final trains separate on the map',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '昌平西山口');
      await tester.tap(find.text('周六'));
      await tester.pumpAndSettle();
      expect(find.textContaining('进城 22:51、23:36 按站图'), findsOneWidget);
      expect(find.textContaining('末班至蓟门桥 22:51'), findsOneWidget);
      expect(find.textContaining('区间至朱辛庄 23:36'), findsOneWidget);
      expect(find.textContaining('与候选表有出入'), findsNothing);
    },
  );
  testWidgets(
    'minute review falls back to the previous view on a damaged supplement',
    (tester) async {
      final fixture = _LocalFixtureBundle()
        ..files['assets/network_minute_reference.json'] = '{}';
      await tester.pumpWidget(MetroMindApp(assetBundle: fixture));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '昌平西山口');
      expect(find.textContaining('进城 22:51、23:36 按站图'), findsNothing);
      expect(find.textContaining('与候选表有出入'), findsOneWidget);
      expect(find.textContaining('全网发车分钟补充表未加载'), findsOneWidget);
    },
  );
  testWidgets(
    'Capital Airport charts distinguish Fridays and show the reviewed inbound ride',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '2号航站楼');
      await tester.tap(find.text('周五'));
      await tester.pumpAndSettle();
      expect(find.textContaining('进城按周五站图'), findsOneWidget);
      await tester.tap(find.text('周日'));
      await tester.pumpAndSettle();
      expect(find.textContaining('进城按周一至周四及周末站图'), findsOneWidget);
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '三元桥');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      expect(find.textContaining('07:45 上车'), findsWidgets);
      expect(find.textContaining('08:03 到达'), findsWidgets);
      expect(find.textContaining('首都机场线进城按核验站图'), findsWidgets);
      expect(find.textContaining('9号线按双休日站图'), findsNothing);
      await tester.tap(find.byKey(const Key('option-0')));
      await tester.pumpAndSettle();
      expect(find.textContaining('首都机场线进城按核验站图'), findsWidgets);
    },
  );
  testWidgets(
    'a corrupted departure supplement keeps valid station clocks on other lines',
    (tester) async {
      final bundle = _LocalFixtureBundle()
        ..files['assets/line13_airport_reference.json'] = '{}';
      await tester.pumpWidget(MetroMindApp(assetBundle: bundle));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '西直门');
      expect(find.textContaining('发车补充表未通过校验'), findsOneWidget);
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '十里河');
      await tester.tap(find.text('周六'));
      await tester.pumpAndSettle();
      expect(find.textContaining('内环 06:11'), findsOneWidget);
    },
  );
  testWidgets(
    'a later direct train appears under fewer changes with a timed handoff',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '阎村东');
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '国家图书馆');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('少换乘'));
      await tester.pumpAndSettle();
      final link = find.byKey(const Key('timed-fewest'));
      expect(link, findsOneWidget);
      expect(find.textContaining('跨线直达'), findsWidgets);
      await tester.tap(link);
      await tester.pumpAndSettle();
      expect(find.textContaining('无需下车'), findsWidgets);
      expect(find.text('09:00'), findsWidgets);
    },
  );
  testWidgets(
    'walking estimates are opt-in, replan immediately, and can reset',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '天安门西');
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '阜成门');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('07:45').last);
      await tester.pumpAndSettle();
      Navigator.of(tester.element(find.text('到达起点站台的时间')))
          .pop(const TimeOfDay(hour: 11, minute: 40));
      await tester.pumpAndSettle();
      expect(find.text('12:02'), findsWidgets);
      final toggle = find.byKey(const Key('walk-estimates'));
      await tester.ensureVisible(toggle);
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      expect(find.text('11:54'), findsWidgets);
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('含开源换乘估值'), findsWidgets);
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('重置'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('含开源换乘估值'), findsNothing);
    },
  );
  testWidgets(
    'Line 10 weekday warning can exclude only the disputed boarding',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '三元桥');
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '巴沟');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('07:45').last);
      await tester.pumpAndSettle();
      Navigator.of(tester.element(find.text('到达起点站台的时间')))
          .pop(const TimeOfDay(hour: 23, minute: 14));
      await tester.pumpAndSettle();
      expect(find.textContaining('相邻站色标指向巴沟'), findsWidgets);
      final toggle = find.byKey(const Key('avoid-disputed'));
      await tester.ensureVisible(toggle);
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      expect(find.textContaining('相邻站色标指向巴沟'), findsNothing);
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('23:14 上车'), findsNothing);
    },
  );
  testWidgets('Line 10 weekend uses the checked station minute', (
    tester,
  ) async {
    await _openApp(tester);
    await _tapMapStation(tester, '十里河');
    await tester.tap(find.text('周日'));
    await tester.pumpAndSettle();
    expect(find.textContaining('内环 06:11'), findsOneWidget);
    await tester.tap(find.text('设为起点'));
    await tester.pumpAndSettle();
    await _tapMapStation(tester, '分钟寺');
    await tester.tap(find.text('设为终点'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('travel-settings')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('周六'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('07:45').last);
    await tester.pumpAndSettle();
    Navigator.of(tester.element(find.text('到达起点站台的时间')))
        .pop(const TimeOfDay(hour: 6, minute: 10));
    await tester.pumpAndSettle();
    await tester.tap(find.text('应用设置'));
    await tester.pumpAndSettle();
    expect(find.textContaining('06:11 上车'), findsOneWidget);
    expect(find.textContaining('10号线十里河按双休日站图'), findsWidgets);
    expect(find.textContaining('10号线站图核验 2026-12-29'), findsOneWidget);
    expect(find.textContaining('9号线按双休日站图'), findsNothing);
    await tester.tap(find.byKey(const Key('option-0')));
    await tester.pumpAndSettle();
    expect(find.textContaining('10号线十里河按双休日站图'), findsWidgets);
  });
  testWidgets('Line 10 terminal conflicts are weekday and station specific', (
    tester,
  ) async {
    await _openApp(tester);
    await _tapMapStation(tester, '三元桥');
    await tester.tap(find.text('周五'));
    await tester.pumpAndSettle();
    expect(find.textContaining('相邻站色标指向成寿寺'), findsOneWidget);
    expect(find.textContaining('相邻站色标指向巴沟'), findsOneWidget);
    await tester.tap(find.text('周日'));
    await tester.pumpAndSettle();
    expect(find.textContaining('相邻站色标'), findsNothing);
  });
  testWidgets('a broken loop supplement keeps valid Line 9 clocks', (
    tester,
  ) async {
    final bundle = _LocalFixtureBundle()
      ..files['assets/line10_loop_reference.json'] = '{}';
    await tester.pumpWidget(MetroMindApp(assetBundle: bundle));
    await tester.pumpAndSettle();
    await _tapMapStation(tester, '十里河');
    await tester.tap(find.text('周六'));
    await tester.pumpAndSettle();
    expect(find.textContaining('10号线站图未通过校验'), findsOneWidget);
    await tester.tap(find.text('设为起点'));
    await tester.pumpAndSettle();
    await _tapMapStation(tester, '郭公庄');
    await tester.tap(find.text('周六'));
    await tester.pumpAndSettle();
    expect(find.textContaining('双休日站图 · 12 月核验'), findsOneWidget);
  });
  testWidgets(
    'Line 9 Saturday uses the posted clock and explains the estimate',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '郭公庄');
      expect(find.textContaining('双休日站图'), findsNothing);
      await tester.tap(find.text('周六'));
      await tester.pumpAndSettle();
      expect(find.textContaining('双休日站图'), findsOneWidget);
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '丰台科技园');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('周六'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('07:45').last);
      await tester.pumpAndSettle();
      Navigator.of(tester.element(find.text('到达起点站台的时间')))
          .pop(const TimeOfDay(hour: 5, minute: 56));
      await tester.pumpAndSettle();
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('06:02 上车'), findsOneWidget);
      expect(find.textContaining('05:56 上车'), findsNothing);
      expect(find.textContaining('与公开站图有出入'), findsNothing);
      expect(find.textContaining('双休日站图'), findsWidgets);
      await tester.tap(find.byKey(const Key('option-0')));
      await tester.pumpAndSettle();
      expect(find.text('06:02'), findsOneWidget);
      expect(find.textContaining('终点到达时间为估算'), findsOneWidget);
    },
  );
  testWidgets(
    'an invalid weekend reference retains the baseline with an explicit notice',
    (tester) async {
      final bundle = _LocalFixtureBundle()
        ..files['assets/line9_weekend_reference.json'] = '{}';
      await tester.pumpWidget(MetroMindApp(assetBundle: bundle));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '郭公庄');
      await tester.tap(find.text('周日'));
      await tester.pumpAndSettle();
      expect(find.textContaining('站图未通过校验'), findsOneWidget);
      expect(find.text('04:59'), findsWidgets);
    },
  );
  testWidgets(
    'a through train never tells the passenger to change at Guogongzhuang',
    (tester) async {
      await _openApp(tester);
      await _tapMapStation(tester, '阎村东');
      await tester.tap(find.text('设为起点'));
      await tester.pumpAndSettle();
      await _tapMapStation(tester, '国家图书馆');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('07:45').last);
      await tester.pumpAndSettle();
      Navigator.of(tester.element(find.text('到达起点站台的时间')))
          .pop(const TimeOfDay(hour: 7, minute: 19));
      await tester.pumpAndSettle();
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('房山线接9号线'), findsOneWidget);
      await tester.tap(find.byKey(const Key('option-0')));
      await tester.pumpAndSettle();
      expect(find.textContaining('郭公庄 换乘'), findsNothing);
      expect(find.text('郭公庄'), findsOneWidget);
      expect(find.text('07:54'), findsOneWidget);
      expect(find.textContaining('跨线直通'), findsWidgets);
      expect(find.textContaining('无需下车'), findsWidgets);
    },
  );
  testWidgets('the old Tongzhou Beiguan name finds its renamed interchange', (
    tester,
  ) async {
    await _openApp(tester);
    await tester.tap(find.byKey(const Key('origin-selector')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('station-search')), '通州北关');
    await tester.pumpAndSettle();
    expect(find.text('运河商务区'), findsOneWidget);
    expect(find.text('22号线'), findsWidgets);
  });

  testWidgets('the station sheet separates full and short last trains', (
    tester,
  ) async {
    await _openApp(tester);
    await _tapMapStation(tester, '红庙');
    expect(find.textContaining('平谷 22:00'), findsOneWidget);
    expect(find.textContaining('潞源东 23:00'), findsOneWidget);
    expect(find.textContaining('末班车离站前 10 分钟入闸'), findsOneWidget);
  });
  testWidgets('a disputed weekend Yanfang departure carries a warning', (
    tester,
  ) async {
    await _openApp(tester);
    await _tapMapStation(tester, '阎村东');
    expect(find.textContaining('双休日站图列至 22:19'), findsNothing);
    await tester.tap(find.text('周六'));
    await tester.pumpAndSettle();
    expect(find.textContaining('双休日站图列至 22:19'), findsOneWidget);
    await tester.tap(find.text('设为起点'));
    await tester.pumpAndSettle();
    await _tapMapStation(tester, '紫草坞');
    await tester.tap(find.text('设为终点'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('travel-settings')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('周六'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('07:45').last);
    await tester.pumpAndSettle();
    Navigator.of(tester.element(find.text('到达起点站台的时间')))
        .pop(const TimeOfDay(hour: 22, minute: 25));
    await tester.pumpAndSettle();
    expect(find.textContaining('双休日站图列至 22:19'), findsOneWidget);
    await tester.tap(find.text('应用设置'));
    await tester.pumpAndSettle();
    expect(find.textContaining('汇总表列至 22:30'), findsOneWidget);
    await tester.tap(find.byKey(const Key('option-0')));
    await tester.pumpAndSettle();
    expect(find.textContaining('建议提前一班'), findsOneWidget);
  });
  testWidgets(
    'Offline data sheet includes source credits and a user-accessible notice',
    (tester) async {
      await _openApp(tester);
      await tester.tap(find.byTooltip('数据说明'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Beijing-Subway-Tools'), findsWidgets);
      expect(find.textContaining('时刻底表 2026-12-08'), findsOneWidget);
      expect(find.textContaining('最近核验 2026-12-27'), findsOneWidget);
      expect(find.textContaining('非实时到站'), findsOneWidget);
      await tester.tap(find.text('数据来源与许可'));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Copyright (c) 2025 Yihe Li', findRichText: true),
        findsOneWidget,
      );
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.text('知道了'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('home-planner')), findsOneWidget);
    },
  );

  void phone(WidgetTester tester, {double width = 390, double height = 844}) {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = Size(width, height);
    tester.view.padding = const FakeViewPadding(top: 48, bottom: 26);
    tester.view.viewPadding = const FakeViewPadding(top: 48, bottom: 26);
    addTearDown(tester.view.reset);
  }

  Future<void> southToGuomao(WidgetTester tester) async {
    for (final pair in [
      ('origin-selector', '北京南站', 'L14:code:1445'),
      ('destination-selector', '国贸', 'L1-BT:code:122'),
    ]) {
      await tester.tap(find.byKey(Key(pair.$1)));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('station-search')), pair.$2);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(Key('station:${pair.$3}')));
      await tester.pumpAndSettle();
    }
  }

  testWidgets('Waylight planner keeps a 537px map at 390 by 844', (
    tester,
  ) async {
    phone(tester);
    await _openApp(tester);
    final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(app.theme!.colorScheme.primary.toARGB32(), 0xff4d679b);
    final panel = find.byKey(const Key('home-planner'));
    expect(tester.getSize(panel).height, closeTo(198, 1));
    expect(
      tester.getTopLeft(panel).dy -
          tester.getTopLeft(find.byKey(const Key('metro-fullscreen-map'))).dy,
      closeTo(537, 1),
    );
    expect(find.text('去哪一站？'), findsOneWidget);
    final a = tester.getRect(find.byKey(const Key('origin-selector')));
    final b = tester.getRect(find.byKey(const Key('destination-selector')));
    expect(a.top, b.top);
    expect(a.right, lessThan(b.left));
    expect(a.height, greaterThanOrEqualTo(44));
    await tester.tap(find.byTooltip('全屏看图').first);
    await tester.pumpAndSettle();
    expect(panel, findsNothing);
    await tester.tap(find.byTooltip('显示路线面板'));
    await tester.pumpAndSettle();
    expect(panel, findsOneWidget);
  });

  testWidgets(
    'Waylight picker follows the operator line order and preserves group identity',
    (tester) async {
      phone(tester);
      await _openApp(tester);
      await tester.tap(find.byKey(const Key('plan-route')));
      await tester.pumpAndSettle();
      expect(find.text('按线路选站'), findsOneWidget);
      for (final target in [
        find.bySemanticsLabel('1号线/八通线'),
        find.bySemanticsLabel('2号航站楼，首都机场线'),
      ]) {
        expect(
          tester
              .getSemantics(target)
              .getSemanticsData()
              .hasAction(SemanticsAction.tap),
          isTrue,
        );
      }
      await tester.tap(find.byKey(const Key('filter-L1-BT')));
      await tester.pumpAndSettle();
      expect(
        tester.getTopLeft(find.text('苹果园')).dy,
        lessThan(tester.getTopLeft(find.text('古城')).dy),
      );
      expect(find.text('八角游乐园'), findsNothing);
      await tester.enterText(find.byKey(const Key('station-search')), '国贸');
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('station:L1-BT:code:122')), findsOneWidget);
      expect(find.byKey(const Key('station:L10:code:1039')), findsNothing);
      expect(
        find.descendant(
          of: find.byKey(const Key('station:L1-BT:code:122')),
          matching: find.text('10号线'),
        ),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key('station:L1-BT:code:122')));
      await tester.pumpAndSettle();
      expect(find.text('选择到达站'), findsOneWidget);
      await tester.tap(find.byTooltip('交换起终点'));
      await tester.pumpAndSettle();
      expect(find.text('选择出发站'), findsOneWidget);
    },
  );

  testWidgets(
    'Waylight shows both cards, full journey and a live settings preview',
    (tester) async {
      phone(tester);
      await _openApp(tester);
      await southToGuomao(tester);
      for (final i in [0, 1]) {
        final card = find.byKey(Key('option-$i'));
        expect(card.hitTestable(), findsOneWidget);
        expect(tester.getBottomLeft(card).dy, lessThan(820));
      }
      expect(find.textContaining('08:14'), findsWidgets);
      expect(find.textContaining('08:13'), findsWidgets);
      expect(find.textContaining('试算 08:13 到达'), findsWidgets);
      expect(find.textContaining('表列 08:13 到达'), findsNothing);
      await tester.tap(find.byKey(const Key('option-0')));
      await tester.pumpAndSettle();
      expect(find.text('乘车详情'), findsOneWidget);
      expect(find.text('试算到达'), findsOneWidget);
      expect(find.text('十里河'), findsWidgets);
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      final result = find.byKey(const Key('settings-preview'));
      expect(
        find.descendant(of: result, matching: find.textContaining('08:13')),
        findsOneWidget,
      );
      await tester.tap(find.byTooltip('推后 5 分钟'));
      await tester.pumpAndSettle();
      expect(find.text('07:50'), findsOneWidget);
      await tester.tap(find.text('周六'));
      await tester.tap(find.text('+2 分钟'));
      await tester.pumpAndSettle();
      expect(
        find.descendant(of: result, matching: find.textContaining('08:21')),
        findsOneWidget,
      );
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      expect(find.textContaining('08:21'), findsWidgets);
      expect(find.textContaining('周六'), findsOneWidget);
    },
  );

  testWidgets('Waylight provides explicit next actions for a late trip', (
    tester,
  ) async {
    phone(tester, width: 360, height: 740);
    await _openApp(tester);
    await southToGuomao(tester);
    await tester.tap(find.byKey(const Key('travel-settings')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('07:45').last);
    await tester.pumpAndSettle();
    final help = find.text('到达起点站台的时间');
    Navigator.of(tester.element(help))
        .pop(const TimeOfDay(hour: 23, minute: 59));
    await tester.pumpAndSettle();
    await tester.tap(find.text('应用设置'));
    await tester.pumpAndSettle();
    expect(find.text('暂无可接续的班次'), findsOneWidget);
    expect(find.text('调整出发时间'), findsOneWidget);
    await tester.tap(find.text('查看少换乘路线'));
    await tester.pumpAndSettle();
    expect(find.text('乘车计划用时'), findsOneWidget);
    expect(find.text('最快'), findsNothing);
  });

  testWidgets('midnight uses the tail of the chosen schedule', (tester) async {
    phone(tester);
    await _openApp(tester);
    await southToGuomao(tester);
    await tester.tap(find.byKey(const Key('travel-settings')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('07:45').last);
    await tester.pumpAndSettle();
    Navigator.of(tester.element(find.text('到达起点站台的时间')))
        .pop(const TimeOfDay(hour: 0, minute: 6));
    await tester.pumpAndSettle();
    expect(find.text('次日 00:06'), findsWidgets);
    await tester.tap(find.text('应用设置'));
    await tester.pumpAndSettle();
    expect(find.text('暂无可接续的班次'), findsOneWidget);
  });

  testWidgets('Switching modes keeps the previously highlighted time option', (
    tester,
  ) async {
    phone(tester);
    await _openApp(tester);
    await southToGuomao(tester);
    await tester.tap(find.byKey(const Key('option-1')));
    await tester.pumpAndSettle();
    final selection = tester
        .widget<MetroSchematicMap>(find.byKey(const Key('preview-map')))
        .highlightedLegs;
    expect(selection.any((e) => e.fromStation == '宣武门'), isTrue);
    expect(selection.any((e) => e.fromStation == '建国门'), isTrue);
    await tester.tap(find.text('少换乘'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('路线详情'));
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.text('按时间比较'));
    await tester.pumpAndSettle();
    expect(
      tester
          .widget<MetroSchematicMap>(find.byKey(const Key('preview-map')))
          .highlightedLegs,
      equals(selection),
    );
    expect(
      tester.getTopLeft(find.byKey(const Key('option-1'))).dy,
      lessThan(tester.getTopLeft(find.byKey(const Key('option-0'))).dy),
    );
  });

  testWidgets(
    'A short static itinerary shows its destination without scrolling',
    (tester) async {
      phone(tester);
      await _openApp(tester);
      await southToGuomao(tester);
      await tester.tap(find.text('少换乘'));
      await tester.pumpAndSettle();
      final last = find.text('国贸');
      expect(last.hitTestable(), findsOneWidget);
      expect(tester.getBottomLeft(last).dy, lessThanOrEqualTo(818));
      await tester.tap(find.byKey(const Key('via-0')));
      await tester.pumpAndSettle();
      expect(find.text('陶然桥（通过不停）'), findsOneWidget);
    },
  );

  for (final size in [const Size(320, 640), const Size(844, 390)]) {
    testWidgets('Waylight planner and picker fit $size', (tester) async {
      phone(tester, width: size.width, height: size.height);
      await _openApp(tester);
      expect(find.text('去哪一站？'), findsOneWidget);
      await southToGuomao(tester);
      expect(
        find.byKey(const Key('travel-settings')).hitTestable(),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets(
    'tied durations have distinguishable tabs and share the fastest indication',
    (tester) async {
      tester.view.devicePixelRatio = 3;
      tester.view.physicalSize = const Size(1320, 2868);
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await _openApp(tester);
      for (final (name, action) in [('六道口', '设为起点'), ('车公庄', '设为终点')]) {
        await _tapMapStation(tester, name);
        await tester.tap(find.text(action));
        await tester.pumpAndSettle();
      }
      await tester.tap(find.byKey(const Key('travel-settings')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('周六'));
      await tester.tap(find.text('+1 分钟'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('应用设置'));
      await tester.pumpAndSettle();
      final strip = find.byKey(const Key('map-trip-summary'));
      expect(
        find.descendant(of: strip, matching: find.text('40分')),
        findsNWidgets(2),
      );
      expect(
        find.descendant(of: strip, matching: find.textContaining('西土城')),
        findsOneWidget,
      );
      expect(
        find.descendant(of: strip, matching: find.textContaining('蓟门桥')),
        findsOneWidget,
      );
      expect(find.text('并列最快'), findsWidgets);
      await tester.tap(find.text('少换乘'));
      await tester.pumpAndSettle();
      expect(find.text('2 次换乘'), findsOneWidget);
      expect(find.text('经过 10 站'), findsOneWidget);
      await tester.tap(find.text('按时间比较'));
      await tester.pumpAndSettle();
      expect(find.textContaining('周六'), findsOneWidget);
    },
  );
  testWidgets(
    'same station does not open a sheet and back preserves both fields',
    (tester) async {
      await _openApp(tester);
      for (final action in ['设为起点', '设为终点']) {
        await _tapMapStation(tester, '六道口');
        await tester.tap(find.text(action));
        await tester.pumpAndSettle();
      }
      expect(find.byType(ResultsSheet), findsNothing);
      expect(find.textContaining('起点和终点相同'), findsOneWidget);
      await _tapMapStation(tester, '望京');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      expect(find.text('最快'), findsOneWidget);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(find.byType(ResultsSheet), findsNothing);
      expect(find.text('六道口'), findsOneWidget);
      expect(find.text('望京'), findsOneWidget);
      await tester.tap(find.text('查看路线'));
      await tester.pumpAndSettle();
      expect(find.byType(ResultsSheet), findsOneWidget);
    },
  );
  testWidgets(
    'a missing timetable opens the static route without inventing a fastest time',
    (tester) async {
      final bundle = _LocalFixtureBundle()
        ..files['assets/network_timetable.json'] = '{}';
      await tester.pumpWidget(MetroMindApp(assetBundle: bundle));
      await tester.pumpAndSettle();
      for (final (station, action) in [('六道口', '设为起点'), ('望京', '设为终点')]) {
        await _tapMapStation(tester, station);
        await tester.tap(find.text(action));
        await tester.pumpAndSettle();
      }
      expect(find.text('最快'), findsNothing);
      expect(find.text('乘车计划用时'), findsOneWidget);
      expect(find.textContaining('时刻数据不可用'), findsOneWidget);
    },
  );
  testWidgets('time results snap over the map and change the visible path', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 3;
    tester.view.physicalSize = const Size(1320, 2868);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await _openApp(tester);
    await _tapMapStation(tester, '六道口');
    await tester.tap(find.text('设为起点'));
    await tester.pumpAndSettle();
    await _tapMapStation(tester, '车公庄');
    await tester.tap(find.text('设为终点'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('results-handle')), findsOneWidget);
    expect(find.text('最快'), findsOneWidget);
    final handle = find.byKey(const Key('results-handle'));
    final map = find.byKey(const Key('preview-map'));
    expect(handle, findsOneWidget);
    final middle = tester.getTopLeft(handle).dy;
    expect(middle, inInclusiveRange(300, 610));
    final first = tester.widget<MetroSchematicMap>(map).highlightedLegs;
    await tester.drag(handle, const Offset(0, 390));
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(handle).dy, greaterThan(middle + 180));
    await tester.tap(find.byKey(const Key('route-tab-1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('展开路线结果'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('option-1')).hitTestable(), findsOneWidget);
    expect(
      tester.getTopLeft(find.byKey(const Key('option-1'))).dy,
      lessThan(tester.getTopLeft(find.byKey(const Key('option-0'))).dy),
    );
    expect(
      tester.widget<MetroSchematicMap>(map).highlightedLegs,
      isNot(equals(first)),
    );
    await tester.drag(handle, const Offset(0, -750));
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(handle).dy, lessThan(middle - 150));
    await tester.drag(find.byKey(const Key('option-1')), const Offset(0, -360));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('option-2')).hitTestable(), findsOneWidget);
    await tester.drag(handle, const Offset(0, 750));
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(handle).dy, greaterThan(middle + 180));
    expect(tester.takeException(), isNull);
  });
  testWidgets('Liudaokou uses white text on both line badges', (tester) async {
    await _openApp(tester);
    await _tapMapStation(tester, '六道口');
    for (final line in ['昌平线', '15号线']) {
      expect(tester.widget<Text>(find.text(line)).style?.color, Colors.white);
    }
  });

  testWidgets('map opens interchange details and sets both endpoints', (
    tester,
  ) async {
    await _openApp(tester);
    await _tapMapStation(tester, '九龙山');
    expect(find.text('7号线'), findsWidgets);
    expect(find.text('14号线'), findsWidgets);
    await tester.tap(find.text('设为终点'));
    await tester.pumpAndSettle();
    expect(find.text('九龙山'), findsOneWidget);
    await _tapMapStation(tester, '沙河');
    expect(find.textContaining('巩华城'), findsWidgets);
    await tester.tap(find.text('设为起点'));
    await tester.pumpAndSettle();
    expect(find.text('沙河 → 九龙山'), findsOneWidget);
    expect(find.byKey(const Key('results-handle')), findsOneWidget);
    expect(find.text('最快'), findsOneWidget);
    expect(find.text('昌平线'), findsWidgets);
    expect(find.text('10号线'), findsWidgets);
    expect(find.textContaining('27 站'), findsWidgets);
  });
  testWidgets('profile keeps local station favorites and recent routes', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({});
    await _openApp(tester);
    await _tapMapStation(tester, '六道口');
    expect(find.byTooltip('收藏站点'), findsOneWidget);
    await tester.tap(find.byTooltip('收藏站点'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('关闭站点详情'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('收藏与历史'));
    await tester.pumpAndSettle();
    expect(find.text('收藏与历史'), findsOneWidget);
    expect(find.text('六道口'), findsOneWidget);
    expect(find.byTooltip('设为起点'), findsOneWidget);
  });
  testWidgets('older favorites resolve after interchange groups merge', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({
      'metromind.favorite_station_keys': <String>[
        'L10:code:1039',
        'L1-BT:code:122',
        'L6:code:665',
      ],
    });
    addTearDown(() => SharedPreferences.setMockInitialValues({}));
    await _openApp(tester);
    await tester.tap(find.byTooltip('收藏与历史'));
    await tester.pumpAndSettle();
    expect(find.text('国贸'), findsOneWidget);
    expect(find.text('运河商务区'), findsOneWidget);
  });
  testWidgets('closed map station cannot become an endpoint', (tester) async {
    await _openApp(tester);
    await _tapMapStation(tester, '八角游乐园');
    expect(find.text('八角游乐园'), findsOneWidget);
    expect(find.textContaining('不可上下车'), findsOneWidget);
    expect(find.text('设为起点'), findsNothing);
  });
  testWidgets(
    'airport to west-side route keeps endpoint and interchange callouts',
    (tester) async {
      tester.view.devicePixelRatio = 3;
      tester.view.physicalSize = const Size(1320, 2868);
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await _openApp(tester);
      for (final (key, name) in [
        ('origin-selector', '2号航站楼'),
        ('destination-selector', '万寿寺'),
      ]) {
        await tester.tap(find.byKey(Key(key)));
        await tester.pumpAndSettle();
        await tester.tap(find.text(name));
        await tester.pumpAndSettle();
      }
      expect(find.text('2号航站楼 → 万寿寺'), findsOneWidget);
      await tester.tap(find.byKey(const Key('option-0')));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('查看这条线路'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('查看这条线路'));
      await tester.pumpAndSettle();
      final view = find
          .descendant(
            of: find.byKey(const Key('preview-map')),
            matching: find.byWidgetPredicate(
              (w) => w is CustomPaint && w.painter != null,
            ),
          )
          .first;
      final canvas = TestRecordingCanvas();
      tester
          .widget<CustomPaint>(view)
          .painter!
          .paint(canvas, tester.getSize(view));
      final badges = canvas.invocations
          .where((e) => e.invocation.memberName == #drawRRect)
          .map((e) => e.invocation.positionalArguments.first as RRect)
          .where((rect) => rect.tlRadiusX == 7)
          .toSet();
      expect(badges.length, greaterThanOrEqualTo(4));
      final lineTags = canvas.invocations
          .where((e) => e.invocation.memberName == #drawRRect)
          .map((e) => e.invocation.positionalArguments.first as RRect)
          .where((r) => r.tlRadiusX == 10);
      expect(lineTags.length, greaterThanOrEqualTo(2));
      await _tapMapStation(tester, '三元桥');
      await tester.tap(find.text('设为终点'));
      await tester.pumpAndSettle();
      expect(find.text('2号航站楼 → 三元桥'), findsOneWidget);
      expect(find.byKey(const Key('preview-map')), findsOneWidget);
      expect(find.text('最快'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.text('2号航站楼'), findsOneWidget);
      expect(find.text('三元桥'), findsOneWidget);
      expect(find.byKey(const Key('preview-map')), findsNothing);
    },
  );
  testWidgets('opens a timetable scenario and draws the selected path', (
    tester,
  ) async {
    await _openApp(tester);
    expect(find.byKey(const Key('preview-shortcut')), findsNothing);
    for (final (key, name, id) in [
      ('origin-selector', '六道口', 'CP:code:9451'),
      ('destination-selector', '望京', 'L14:code:1487'),
    ]) {
      await tester.tap(find.byKey(Key(key)));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('station-search')), name);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(Key('station:$id')));
      await tester.pumpAndSettle();
    }
    expect(find.byKey(const Key('results-handle')), findsOneWidget);
    expect(find.text('最快'), findsOneWidget);
    expect(find.text('六道口 → 望京'), findsOneWidget);
    // Open the full sheet on short landscape screens before reading the leg.
    await tester.tapAt(
      tester.getTopLeft(find.byKey(const Key('results-handle'))) +
          const Offset(100, 12),
    );
    await tester.pumpAndSettle();
    expect(find.text('15号线直达').hitTestable(), findsOneWidget);
    await tester.tap(find.text('15号线直达'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('via-0')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('via-0')));
    await tester.pumpAndSettle();
    expect(find.textContaining('北沙滩'), findsWidgets);
    await tester.ensureVisible(find.text('查看这条线路'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('查看这条线路'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('preview-map')), findsOneWidget);
    expect(find.text('15号线直达'), findsOneWidget);
    expect(find.byKey(const Key('map-trip-summary')), findsOneWidget);
  });

  testWidgets('searches stations and renders an offline cross-line route', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(360, 760);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await _openApp(tester);

    await tester.tap(find.byKey(const Key('origin-selector')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('station-search')), '苹果园');
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('station:L1-BT:code:103')));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('destination-selector')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('station-search')), '燕山');
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('station:YF:code:9221')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('results-handle')), findsOneWidget);
    expect(find.text('最快'), findsOneWidget);
    final sheet = tester.state(find.byType(ResultsSheet));
    await tester.tap(find.text('少换乘'));
    await tester.pumpAndSettle();
    expect(tester.state(find.byType(ResultsSheet)), same(sheet));
    expect(find.text('3 次换乘'), findsOneWidget);
    expect(find.text('经过 34 站'), findsOneWidget);
    expect(find.text('乘车计划用时'), findsOneWidget);
    await tester.tap(find.text('按时间比较'));
    await tester.pumpAndSettle();
    expect(tester.state(find.byType(ResultsSheet)), same(sheet));
    expect(find.text('苹果园 → 燕山'), findsOneWidget);
    await tester.tap(find.byKey(const Key('travel-settings')));
    await tester.pumpAndSettle();
    expect(find.textContaining('缺少步行'), findsWidgets);
  });

  testWidgets('search excludes a station where trains pass without stopping', (
    tester,
  ) async {
    await _openApp(tester);
    await tester.tap(find.byKey(const Key('origin-selector')));
    await tester.pumpAndSettle();

    await tester.enterText(find.byKey(const Key('station-search')), '八角游乐园');
    await tester.pumpAndSettle();
    expect(find.text('未找到可上下客的站点'), findsOneWidget);
  });

  testWidgets('uses a full-screen map with a compact floating planner', (
    tester,
  ) async {
    await _openApp(tester);

    final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(app.theme?.brightness, Brightness.light);
    expect(app.theme?.useMaterial3, isTrue);
    expect(find.byKey(const Key('metro-fullscreen-map')), findsOneWidget);
    expect(find.byTooltip('放大线网图').hitTestable(), findsOneWidget);
    expect(find.byTooltip('重置线网图视图').hitTestable(), findsOneWidget);
    expect(find.text('MetroMind'), findsOneWidget);
    expect(find.byKey(const Key('origin-selector')), findsOneWidget);
    expect(find.byKey(const Key('destination-selector')), findsOneWidget);
    expect(find.byKey(const Key('plan-route')), findsOneWidget);
    expect(find.text('SMART CITY MOBILITY'), findsNothing);
    expect(find.text('规划行程'), findsNothing);
  });

  testWidgets('shows a validated interchange as one physical station', (
    tester,
  ) async {
    await _openApp(tester);
    await tester.tap(find.byKey(const Key('destination-selector')));
    await tester.pumpAndSettle();

    await tester.enterText(find.byKey(const Key('station-search')), '九龙山');
    await tester.pumpAndSettle();

    // The query field also contains "九龙山"; assert the single result row
    // by its stable station key instead of matching editable text.
    expect(find.byKey(const Key('station:L14:code:1465')), findsOneWidget);
    final row = find.byKey(const Key('station:L14:code:1465'));
    for (final name in ['7号线', '14号线']) {
      final badge = find.descendant(of: row, matching: find.text(name));
      expect(badge, findsOneWidget);
      expect(tester.widget<Text>(badge).style?.color, Colors.white);
    }
  });

  testWidgets('plans Shahe to Jiulongshan without choosing line 7 or 14', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(360, 760);
    addTearDown(tester.view.resetPhysicalSize);
    await _openApp(tester);

    await tester.tap(find.byKey(const Key('origin-selector')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('station-search')), '沙河');
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('station:CP:code:9433')));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('destination-selector')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('station-search')), '九龙山');
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('station:L14:code:1465')), findsOneWidget);
    await tester.tap(find.byKey(const Key('station:L14:code:1465')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('results-handle')), findsOneWidget);
    expect(find.text('最快'), findsOneWidget);
    expect(find.text('沙河 → 九龙山'), findsOneWidget);
    expect(find.byKey(const Key('option-0')), findsOneWidget);
    await tester.tap(find.byKey(const Key('travel-settings')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('周六'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('settings-preview')), findsOneWidget);
    await tester.tap(find.text('+1 分钟'));
    await tester.pumpAndSettle();
    expect(
      find.descendant(
        of: find.byKey(const Key('settings-preview')),
        matching: find.textContaining('试算到达'),
      ),
      findsOneWidget,
    );
    await tester.tap(find.text('应用设置'));
    await tester.pumpAndSettle();
    expect(find.textContaining('周六'), findsOneWidget);
    expect(find.byKey(const Key('option-0')), findsOneWidget);
    expect(find.byKey(const Key('option-1')), findsOneWidget);
    await tester.tap(find.text('少换乘'));
    await tester.pumpAndSettle();
    expect(find.text('乘车与换乘步骤'), findsOneWidget);
    await tester.tap(find.text('按时间比较'));
    await tester.pumpAndSettle();
    expect(find.textContaining('周六'), findsOneWidget);
    expect(find.textContaining('+1 分钟'), findsOneWidget);
    await tester.tap(find.byTooltip('交换起终点'));
    await tester.pumpAndSettle();
    expect(find.text('九龙山 → 沙河'), findsOneWidget);
    expect(find.text('最快'), findsOneWidget);
  });
}
