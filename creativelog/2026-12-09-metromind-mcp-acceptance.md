# 2026-12-09 MetroMind MCP 授权与模拟器验收

## 配置

项目 ID 为 `metro`，MCP 文件范围以 `E:\Github\beijing_subway` 为根，Flutter 工作目录为 `apps/mobile`。本机配置登记了可编辑范围、构建输入指纹和批准过的 APK SHA-256。模拟器操作限定到 `emulator-5556` 和 `app.metromind.metromind_mobile`。

## 实测

- `flutter analyze --no-pub` 通过，`flutter test --no-pub` 共 7 项通过。
- 将已校验的 Debug APK 安装到 Android 17 测试模拟器 `emulator-5556`。MCP 的 `run` 直接入队，安装成功，`MainActivity` 冷启动返回 `Status: ok`。
- 开机后的 Android SystemUI 无响应提示经等待处理后，成功通过 MCP 获取 1320 × 2868 的 MetroMind 首页截图，路线规划区和地铁地图可见。
- 查询该设备的 Android Java 崩溃缓冲区，未发现 MetroMind 的近期崩溃。

## 范围

验收使用已批准的 Debug APK。源码构建权限绑定本机批准的输入，卸载和清理需要本机确认。此次没有执行 Release 安装或 iOS 构建。
