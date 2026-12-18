import 'package:material_ui/material_ui.dart';

/// The map and the scrollable results share one screen. The handle is outside
/// the scroll view, so it stays draggable even at the end of a long itinerary.
class ResultsSheet extends StatefulWidget {
  const ResultsSheet({
    super.key,
    required this.map,
    required this.tabs,
    required this.content,
    required this.summary,
  });
  final Widget map;
  final Widget Function(VoidCallback resetScroll) tabs;
  final Widget Function(VoidCallback resetScroll) summary;
  final Widget Function(VoidCallback showMap, VoidCallback showDetails) content;

  @override
  State<ResultsSheet> createState() => _ResultsSheetState();
}

class _ResultsSheetState extends State<ResultsSheet> {
  final _sheet = DraggableScrollableController();
  static const _duration = Duration(milliseconds: 240);
  static const _headerHeight = 120.0;
  late double _low, _middle;
  static const _high = 1.0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _sheet.isAttached) _move(_middle);
    });
  }

  @override
  void dispose() {
    _sheet.dispose();
    super.dispose();
  }

  void _move(double extent) {
    if (_sheet.isAttached) {
      _sheet.animateTo(extent, duration: _duration, curve: Curves.easeOutCubic);
    }
  }

  void _settle(double velocity) {
    final current = _sheet.size;
    final stops = [_low, _middle, _high];
    final nearest = stops.reduce(
      (a, b) => (current - a).abs() < (current - b).abs() ? a : b,
    );
    if ((current - nearest).abs() < 0.035 || velocity.abs() < 450) {
      _move(nearest);
    } else if (velocity < 0) {
      _move(current < _middle ? _middle : _high);
    } else {
      _move(current > _middle ? _middle : _low);
    }
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, bounds) {
        final height = bounds.maxHeight;
        _low = (_headerHeight / height).clamp(0.0, 0.85);
        _middle = (450 / height).clamp(0.53, 0.69).clamp(_low + 0.025, 0.94);
        return Stack(
          fit: StackFit.expand,
          children: [
            ListenableBuilder(
              listenable: _sheet,
              child: widget.map,
              builder: (context, child) {
                final extent = _sheet.isAttached ? _sheet.size : _low;
                // Once the sheet covers the lower map, keep its geometry stable.
                return Align(
                  alignment: Alignment.topCenter,
                  child: SizedBox(
                    height: height * (1 - extent.clamp(_low, _middle)) + 8,
                    child: child,
                  ),
                );
              },
            ),
            DraggableScrollableSheet(
              controller: _sheet,
              initialChildSize: _low,
              minChildSize: _low,
              maxChildSize: _high,
              snap: true,
              snapSizes: [_middle],
              snapAnimationDuration: _duration,
              shouldCloseOnMinExtent: false,
              builder: (context, scroll) {
                void resetScroll() {
                  if (scroll.hasClients && scroll.offset > 0) scroll.jumpTo(0);
                }

                void showMap() {
                  resetScroll();
                  _move(_low);
                }

                void toggle() {
                  if (_sheet.size <= _low + 0.03) {
                    _move(_middle);
                  } else if (_sheet.size < _high - 0.03) {
                    _move(_high);
                  } else {
                    showMap();
                  }
                }

                return Material(
                  color: const Color(0xFFF3F6F9),
                  elevation: 12,
                  shadowColor: const Color(0x4D132E35),
                  borderRadius: const BorderRadius.vertical(
                    top: Radius.circular(25),
                  ),
                  clipBehavior: Clip.antiAlias,
                  child: Column(
                    children: [
                      GestureDetector(
                        key: const Key('results-handle'),
                        behavior: HitTestBehavior.opaque,
                        onVerticalDragUpdate: (details) {
                          _sheet.jumpTo(
                            (_sheet.size - details.delta.dy / height).clamp(
                              _low,
                              _high,
                            ),
                          );
                        },
                        onVerticalDragEnd: (details) {
                          if (_sheet.size < _high - 0.03) resetScroll();
                          _settle(details.primaryVelocity ?? 0);
                        },
                        onVerticalDragCancel: () => _settle(0),
                        onTap: toggle,
                        child: ColoredBox(
                          color: Colors.white,
                          child: SizedBox(
                            height: _headerHeight,
                            child: Column(
                              children: [
                                const SizedBox(height: 10),
                                Container(
                                  width: 42,
                                  height: 5,
                                  decoration: BoxDecoration(
                                    color: const Color(0xFFB8C3C7),
                                    borderRadius: BorderRadius.circular(5),
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Padding(
                                  padding: const EdgeInsets.only(
                                    left: 16,
                                    right: 4,
                                  ),
                                  child: Row(
                                    children: [
                                      Expanded(child: widget.tabs(resetScroll)),
                                      ListenableBuilder(
                                        listenable: _sheet,
                                        builder: (context, _) {
                                          final collapsed =
                                              !_sheet.isAttached ||
                                              _sheet.size <= _low + 0.03;
                                          return IconButton(
                                            tooltip: collapsed
                                                ? '展开路线结果'
                                                : '收起看地图',
                                            onPressed: collapsed
                                                ? () => _move(_middle)
                                                : showMap,
                                            icon: Icon(
                                              collapsed
                                                  ? Icons
                                                        .keyboard_arrow_up_rounded
                                                  : Icons
                                                        .keyboard_arrow_down_rounded,
                                            ),
                                          );
                                        },
                                      ),
                                    ],
                                  ),
                                ),
                                Padding(
                                  padding: const EdgeInsets.fromLTRB(
                                    16,
                                    4,
                                    16,
                                    0,
                                  ),
                                  child: widget.summary(resetScroll),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                      Expanded(
                        child: SingleChildScrollView(
                          key: const Key('results-scroll'),
                          controller: scroll,
                          physics: const ClampingScrollPhysics(
                            parent: AlwaysScrollableScrollPhysics(),
                          ),
                          padding: const EdgeInsets.fromLTRB(12, 10, 12, 28),
                          child: Align(
                            alignment: Alignment.topCenter,
                            child: ConstrainedBox(
                              constraints: const BoxConstraints(maxWidth: 640),
                              child: widget.content(showMap, () {
                                resetScroll();
                                _move(_high);
                              }),
                            ),
                          ),
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
          ],
        );
      },
    );
  }
}
