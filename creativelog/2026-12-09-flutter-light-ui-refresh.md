# MetroMind 开发日志

## 2026-12-09 — Flutter 移动端浅色高级 UI 全面升级

项目目录：`E:\\Github\\beijing_subway`
目标模块：`apps/mobile`
依据：仓库 `AGENTS.md`、现有 Flutter UI 与回归测试。

### 本次目标

在不改变 MetroMind 既有 Flutter + Dart 技术架构、离线数据加载方式和纯 Dart 路线计算能力的前提下，统一升级移动端视觉系统与现有页面呈现。设计方向为浅色高级风格：暖灰背景、白色内容面、北京红主色、深色高对比文字、青绿色辅助状态。

### 修改文件

- `apps/mobile/lib/main.dart`
  - 建立统一浅色 Material 3 ThemeData：ColorScheme、AppBar、TextTheme、CardTheme、InputDecorationTheme、BottomSheetTheme。
  - 重构首页视觉层级：品牌标识、英文眉题、北京地铁标题、离线状态与线路数量提示。
  - 重做路线规划面板、起终点选择控件、交换按钮、查询主按钮和错误提示。
  - 优化站点选择底部弹层的输入框、站点列表图标、标题及文字颜色。
  - 将路线结果改为指标卡片，呈现换乘次数、经停站数及运营商计划乘车时间；明确说明时间不含候车与换乘步行。
  - 路线指标区使用 LayoutBuilder + Wrap，在较窄屏幕自动切换双列布局，避免 360dp 手机上三列内容过度挤压。
  - 优化行程详情的页面层级和卡片间距。
  - 保留现有语义标识与测试 Key（origin-selector、destination-selector、station-search、plan-route、station:*）。
- `apps/mobile/lib/metro_map.dart`
  - 将线路示意图底色、网格、站点标注和地图缩放控件调整为浅色地图风格。
  - 保留原有 CustomPainter 线路几何、运营商示意图 JSON 解析、路线 overlay、缩放/平移、自动框选和重置行为。
  - 仅调整视觉色彩，不修改站点映射、线路拓扑或路径投影算法。
- `apps/mobile/test/metro_mind_app_test.dart`
  - 新增浅色 Material 3 主题和首页品牌/规划面板渲染测试。
  - 保留原有跨线离线路线回归测试与不可上下客站点过滤测试。

### 开源资源与设计依据

本轮以 Flutter 自带 Material 3 组件与 Material Icons 为主，没有新增运行时第三方依赖，避免无必要地增加包体积和维护面。

- Flutter 官方主题指南：https://docs.flutter.dev/cookbook/design/themes
- Flutter Material 3 主题说明：https://docs.flutter.dev/release/breaking-changes/material-3-default
- Flutter 官方隐式动画指南（供后续动效阶段参考）：https://docs.flutter.dev/ui/animations/implicit-animations
- Material Icons 使用 Flutter SDK 自带图标集；未复制外部图标文件。
- 已核查 Phosphor Flutter 图标资源及 MIT 许可，但本轮未引入，原因是现有 Material Icons 足以满足本次视觉统一，且避免为图标额外增加依赖。

### 明确保留的核心能力

- 仍从应用 assets 加载 `beijing_route_candidate.json` 与 `official_operator_map.json`。
- 仍使用 `CandidateMetroNetwork.fromJson` 和 `network.findRoute(origin.id, destination.id)` 完成现有离线路线查询。
- 未修改 `packages/metro_domain`、`packages/metro_routing`、`packages/metro_data`、`contracts/`、`data/`、`tools/data_pipeline/`。
- 未将开发候选数据标注为已核验的实时运营数据。
- 保留地图对运营商线路示意几何的解析、路径高亮和缩放交互。

### 验证状态与限制

- 已完成文件级修改和静态内容复核；检查确认旧深色主题主色值与无效的 `FontWeight.w750` 已清除。
- 新增 UI 主题测试；原有路线和站点过滤测试保持原断言，其中“3 次换乘”“经过 34 站”“乘车计划用时”文案继续保留。
- 首次尝试通过本地 MCP `run_command` 执行 Flutter/Dart/Git 命令返回 `WinError 2: 系统找不到指定的文件`。
- 用户终端已确认 Flutter SDK 正常启动，版本为 Flutter 3.50.2 stable、Dart 3.14.2（对应用户提供的终端输出）。
- MCP `run_command` 在本轮再次尝试 `F:\\flutter\\bin\\flutter.bat analyze --no-pub`，仍在进程启动阶段返回 `WinError 2`；说明 Flutter 本身可用，但当前 MCP 命令执行器与用户终端的执行环境不一致或其进程启动配置异常。
- 因此尚未获得 `dart format`、`flutter analyze`、`flutter test` 或 APK 构建结果，不将其标记为通过；需要在用户本机终端执行验证命令并反馈输出，或先修复 MCP 命令执行器。
- 当前变更未新增依赖，因此没有修改 `pubspec.yaml` 或 `pubspec.lock`。

### 后续工作

1. 恢复本地命令执行后运行 `dart format`、`flutter analyze --no-pub`、`flutter test --no-pub`。
2. 在 360dp、较窄屏幕及大字体缩放下做 UI 测试；重点检查路线指标卡片换行。
3. 在 Android 模拟器/真机检查地图颜色、站点标注对比度、系统状态栏和导航栏沉浸适配。
4. 如需加入额外图标库或字体，先核查许可证、Flutter/Dart 兼容性及对包体积的影响。
