import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:crypto/crypto.dart';
import 'package:material_ui/material_ui.dart';
import 'package:metro_data/metro_data.dart';
import 'package:metro_domain/metro_domain.dart';
import 'package:metro_routing/metro_routing.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'metro_map.dart';
import 'results_sheet.dart';
import 'transit_widgets.dart';

part 'network_assets.dart';
part 'local_user_data.dart';
part 'network_home.dart';
part 'itinerary.dart';
part 'timetable_screen.dart';
part 'travel_settings.dart';
part 'station_picker.dart';
part 'station_details.dart';

const _background = mistBackground;
const _surface = Colors.white;
const _border = mistBorder;
const _ink = transitInk;
const _muted = transitMuted;
const _accent = mistBlue;

void main() {
  runApp(const MetroMindApp());
}

class MetroMindApp extends StatefulWidget {
  const MetroMindApp({super.key, this.assetBundle});

  final AssetBundle? assetBundle;

  @override
  State<MetroMindApp> createState() => _MetroMindAppState();
}

class _MetroMindAppState extends State<MetroMindApp> {
  late Future<_NetworkAssets> _assets = _load();

  Future<_NetworkAssets> _load() =>
      _NetworkAssets.load(widget.assetBundle ?? rootBundle);

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'MetroMind',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.light,
        scaffoldBackgroundColor: _background,
        colorScheme:
            ColorScheme.fromSeed(
              seedColor: _accent,
              brightness: Brightness.light,
              surface: _surface,
            ).copyWith(
              primary: _accent,
              onPrimary: Colors.white,
              secondary: mistDeep,
              onSecondary: Colors.white,
              surface: _surface,
              onSurface: _ink,
              outline: _border,
            ),
        appBarTheme: const AppBarTheme(
          backgroundColor: _background,
          foregroundColor: _ink,
          surfaceTintColor: Colors.transparent,
          elevation: 0,
          centerTitle: true,
          titleTextStyle: TextStyle(
            color: _ink,
            fontSize: 19,
            fontWeight: FontWeight.w800,
            letterSpacing: -0.3,
          ),
        ),
        textTheme: const TextTheme(
          headlineMedium: TextStyle(
            color: _ink,
            fontSize: 29,
            height: 1.15,
            fontWeight: FontWeight.w800,
            letterSpacing: -0.8,
          ),
          titleLarge: TextStyle(
            color: _ink,
            fontSize: 19,
            fontWeight: FontWeight.w700,
          ),
          titleMedium: TextStyle(
            color: _ink,
            fontSize: 16,
            fontWeight: FontWeight.w700,
          ),
          bodyLarge: TextStyle(color: _ink, fontSize: 15),
          bodyMedium: TextStyle(color: _muted, fontSize: 13),
        ),
        cardTheme: CardThemeData(
          color: _surface,
          elevation: 0,
          surfaceTintColor: Colors.transparent,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(22),
            side: const BorderSide(color: _border),
          ),
        ),
        inputDecorationTheme: InputDecorationTheme(
          filled: true,
          fillColor: _background,
          hintStyle: const TextStyle(color: _muted),
          border: OutlineInputBorder(
            borderRadius: BorderRadius.circular(16),
            borderSide: const BorderSide(color: _border),
          ),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(16),
            borderSide: const BorderSide(color: _border),
          ),
          focusedBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(16),
            borderSide: const BorderSide(color: _accent, width: 1.5),
          ),
        ),
        bottomSheetTheme: const BottomSheetThemeData(
          backgroundColor: _surface,
          surfaceTintColor: Colors.transparent,
          modalBackgroundColor: _surface,
          showDragHandle: false,
        ),
      ),
      home: FutureBuilder(
        future: _assets,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            debugPrint('MetroMind asset load failed: ${snapshot.error}');
            return Scaffold(
              body: Center(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Text('本地线路数据读取失败'),
                    TextButton(
                      onPressed: () => setState(() => _assets = _load()),
                      child: const Text('重试'),
                    ),
                  ],
                ),
              ),
            );
          }
          final assets = snapshot.data;
          if (assets == null) {
            return const Scaffold(
              body: Center(
                child: CircularProgressIndicator(semanticsLabel: '读取本地线路数据'),
              ),
            );
          }
          return _NetworkHome(
            assets: assets,
            onPackageChanged: () => setState(() => _assets = _load()),
            realtimeEnabled: widget.assetBundle == null,
          );
        },
      ),
    );
  }
}
