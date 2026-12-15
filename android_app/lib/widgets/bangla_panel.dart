import 'package:flutter/material.dart';
import '../models/models.dart';
import '../theme/theme_manager.dart';

class BanglaPanel extends StatefulWidget {
  final PanelStyleSettings style;
  final ThemePreset theme;
  final String translatedText;
  final int? highlightedStart;
  final int? highlightedEnd;
  final bool isSentenceFallback;
  final String alignmentStatus;
  final List<(int, int)> searchMatches;
  final int activeSearchIdx;
  final VoidCallback onCopy;
  final void Function(String selectedText) onExplainRequested;

  const BanglaPanel({
    super.key,
    required this.style,
    required this.theme,
    required this.translatedText,
    required this.highlightedStart,
    required this.highlightedEnd,
    required this.isSentenceFallback,
    required this.alignmentStatus,
    required this.searchMatches,
    required this.activeSearchIdx,
    required this.onCopy,
    required this.onExplainRequested,
  });

  @override
  State<BanglaPanel> createState() => _BanglaPanelState();
}

class _BanglaPanelState extends State<BanglaPanel> {
  final ScrollController _scrollController = ScrollController();
  String _selectedBangla = '';

  TextSpan? _cachedSpan;
  String? _cachedText;
  int? _cachedHlStart;
  int? _cachedHlEnd;
  bool? _cachedFallback;
  List<(int, int)>? _cachedMatches;
  int? _cachedMatchesLen;
  int? _cachedActiveIdx;
  String? _cachedStyleSig;

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant BanglaPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.highlightedStart != oldWidget.highlightedStart &&
        widget.highlightedStart != null &&
        widget.translatedText.isNotEmpty &&
        _scrollController.hasClients) {
      final pos = _scrollController.position;
      final maxExtent = pos.maxScrollExtent;
      if (maxExtent > 0) {
        final ratio = (widget.highlightedStart! / widget.translatedText.length)
            .clamp(0.0, 1.0);
        final target = (maxExtent * ratio - 40).clamp(0.0, maxExtent);
        if ((target - pos.pixels).abs() >= pos.viewportDimension * 0.35) {
          _scrollController.animateTo(
            target,
            duration: const Duration(milliseconds: 180),
            curve: Curves.easeOut,
          );
        }
      }
    }
  }

  TextSpan _buildBanglaSpan(TextStyle baseStyle) {
    final text = widget.translatedText;
    final hlStart = widget.highlightedStart;
    final hlEnd = widget.highlightedEnd;
    final fallback = widget.isSentenceFallback;
    final matches = widget.searchMatches;
    final activeIdx = widget.activeSearchIdx;
    final sig = widget.style.visualSignature;

    if (_cachedSpan != null &&
        _cachedText == text &&
        _cachedHlStart == hlStart &&
        _cachedHlEnd == hlEnd &&
        _cachedFallback == fallback &&
        identical(_cachedMatches, matches) &&
        _cachedMatchesLen == matches.length &&
        _cachedActiveIdx == activeIdx &&
        _cachedStyleSig == sig) {
      return _cachedSpan!;
    }

    final TextSpan built;
    if (text.isEmpty) {
      built = TextSpan(
        text:
            'এখানে বাংলা অনুবাদ দেখা যাবে।\n\nইংরেজি লেখা দিয়ে Translate চাপুন — তারপর Read Mode বা Voice Mode দিয়ে শব্দের সাথে সাথে বাংলা অর্থ দেখুন।',
        style: baseStyle.copyWith(
          color: baseStyle.color?.withValues(alpha: 0.45),
        ),
      );
    } else {
      final hasHl =
          hlStart != null && hlEnd != null && hlEnd > hlStart && hlStart >= 0 && hlEnd <= text.length;

      final boundaries = <int>{0, text.length};
      if (hasHl) {
        boundaries.add(hlStart);
        boundaries.add(hlEnd);
      }
      for (final (s, e) in matches) {
        if (s >= 0 && e <= text.length && e > s) {
          boundaries.add(s);
          boundaries.add(e);
        }
      }
      final sorted = boundaries.toList()..sort();

      final hlBg = fallback
          ? parseHexColor(widget.style.fallbackHighlightBgColor)
          : parseHexColor(widget.style.highlightBgColor);
      final hlFg = parseHexColor(widget.style.highlightTextColor);
      final spans = <InlineSpan>[];

      for (var i = 0; i < sorted.length - 1; i++) {
        final a = sorted[i];
        final b = sorted[i + 1];
        if (b <= a) continue;
        final slice = text.substring(a, b);
        final inHl = hasHl && a >= hlStart && b <= hlEnd;

        var inSearch = false;
        var isActiveSearch = false;
        for (var k = 0; k < matches.length; k++) {
          final (ms, me) = matches[k];
          if (a >= ms && b <= me) {
            inSearch = true;
            if (k == activeIdx) isActiveSearch = true;
            break;
          }
        }

        if (inHl) {
          spans.add(
            TextSpan(
              text: slice,
              style: baseStyle.copyWith(
                backgroundColor: hlBg,
                color: hlFg,
                fontWeight: FontWeight.w600,
              ),
            ),
          );
        } else if (inSearch) {
          spans.add(
            TextSpan(
              text: slice,
              style: baseStyle.copyWith(
                backgroundColor: isActiveSearch
                    ? const Color(0xFFFB923C)
                    : const Color(0xFFFDE68A),
                color: const Color(0xFF111827),
              ),
            ),
          );
        } else {
          spans.add(TextSpan(text: slice, style: baseStyle));
        }
      }
      built = TextSpan(children: spans);
    }

    _cachedSpan = built;
    _cachedText = text;
    _cachedHlStart = hlStart;
    _cachedHlEnd = hlEnd;
    _cachedFallback = fallback;
    _cachedMatches = matches;
    _cachedMatchesLen = matches.length;
    _cachedActiveIdx = activeIdx;
    _cachedStyleSig = sig;
    return built;
  }

  @override
  Widget build(BuildContext context) {
    final panelBg = parseHexColor(widget.style.backgroundColor);
    final chromeSurface = parseHexColor(widget.theme.chromeSurface);
    final border = parseHexColor(widget.theme.chromeBorder);
    final muted = parseHexColor(widget.theme.chromeMutedText);
    final accent = parseHexColor(widget.theme.accentColor);
    final accentText = parseHexColor(widget.theme.accentText);
    final baseStyle = buildPanelTextStyle(widget.style);
    final textAlign = mapTextAlign(widget.style.textAlignment);

    return Container(
      decoration: BoxDecoration(
        color: panelBg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: border),
      ),
      clipBehavior: Clip.antiAlias,
      child: Stack(
        children: [
          Column(
            children: [
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  color: chromeSurface,
                  border: Border(bottom: BorderSide(color: border)),
                ),
                child: Row(
                  children: [
                    Text(
                      'BANGLA TRANSLATION',
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.8,
                        color: muted,
                      ),
                    ),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        widget.alignmentStatus,
                        textAlign: TextAlign.right,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 11, color: muted),
                      ),
                    ),
                    const SizedBox(width: 4),
                    InkWell(
                      onTap: widget.onCopy,
                      borderRadius: BorderRadius.circular(6),
                      child: Padding(
                        padding: const EdgeInsets.all(5),
                        child: Icon(Icons.copy_rounded, size: 17, color: muted),
                      ),
                    ),
                  ],
                ),
              ),
              Expanded(
                child: Scrollbar(
                  controller: _scrollController,
                  child: SingleChildScrollView(
                    controller: _scrollController,
                    padding: EdgeInsets.symmetric(
                      horizontal:
                          widget.style.marginHorizontal + widget.style.padding,
                      vertical: widget.style.padding,
                    ),
                    child: SizedBox(
                      width: double.infinity,
                      child: SelectableText.rich(
                        _buildBanglaSpan(baseStyle),
                        textAlign: textAlign,
                        onSelectionChanged: (selection, _) {
                          final t = widget.translatedText;
                          if (selection.start >= 0 &&
                              selection.end > selection.start &&
                              selection.end <= t.length) {
                            final picked =
                                t.substring(selection.start, selection.end).trim();
                            if (picked != _selectedBangla) {
                              setState(() => _selectedBangla = picked);
                            }
                          } else if (_selectedBangla.isNotEmpty) {
                            setState(() => _selectedBangla = '');
                          }
                        },
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
          if (_selectedBangla.isNotEmpty)
            Positioned(
              right: 12,
              bottom: 10,
              child: FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: accent,
                  foregroundColor: accentText,
                  padding:
                      const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                ),
                onPressed: () => widget.onExplainRequested(_selectedBangla),
                icon: const Icon(Icons.auto_awesome, size: 16),
                label: const Text(
                  'Explain in Easy Bangla',
                  style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
