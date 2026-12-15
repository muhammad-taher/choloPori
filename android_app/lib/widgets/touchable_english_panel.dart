import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import '../models/models.dart';
import '../theme/theme_manager.dart';

class TouchableEnglishPanel extends StatefulWidget {
  final TextEditingController controller;
  final PanelStyleSettings style;
  final ThemePreset theme;
  final bool readMode;
  final String sourceText;
  final int? highlightedStart;
  final int? highlightedEnd;
  final List<(int, int)> searchMatches;
  final int activeSearchIdx;
  final int wordCount;
  final void Function(int charOffset) onWordTouched;
  final VoidCallback onCopy;
  final VoidCallback onUploadImageOcr;

  const TouchableEnglishPanel({
    super.key,
    required this.controller,
    required this.style,
    required this.theme,
    required this.readMode,
    required this.sourceText,
    required this.highlightedStart,
    required this.highlightedEnd,
    required this.searchMatches,
    required this.activeSearchIdx,
    required this.wordCount,
    required this.onWordTouched,
    required this.onCopy,
    required this.onUploadImageOcr,
  });

  @override
  State<TouchableEnglishPanel> createState() => _TouchableEnglishPanelState();
}

class _TouchableEnglishPanelState extends State<TouchableEnglishPanel> {
  final GlobalKey _richTextKey = GlobalKey();
  final ScrollController _scrollController = ScrollController();

  TextSpan? _cachedSpan;
  String? _cachedText;
  int? _cachedHlStart;
  int? _cachedHlEnd;
  List<(int, int)>? _cachedMatches;
  int? _cachedMatchesLen;
  int? _cachedActiveIdx;
  String? _cachedStyleSig;

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  void _handleSingleTouch(TapUpDetails details) {
    final text = widget.sourceText;
    if (text.isEmpty) return;
    final renderObj = _richTextKey.currentContext?.findRenderObject();
    if (renderObj is RenderParagraph) {
      final localPos = renderObj.globalToLocal(details.globalPosition);
      final textPos = renderObj.getPositionForOffset(localPos);
      final offset = textPos.offset.clamp(0, text.length - 1);
      widget.onWordTouched(offset);
    }
  }

  TextSpan _buildHighlightedSpan(TextStyle baseStyle) {
    final text = widget.sourceText;
    final hlStart = widget.highlightedStart;
    final hlEnd = widget.highlightedEnd;
    final matches = widget.searchMatches;
    final activeIdx = widget.activeSearchIdx;
    final sig = widget.style.visualSignature;

    if (_cachedSpan != null &&
        _cachedText == text &&
        _cachedHlStart == hlStart &&
        _cachedHlEnd == hlEnd &&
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
            'Paste, type, or scan an English article here.\n\nTurn Read Mode ON and just touch any word to see its matching Bangla phrase & Word Details.',
        style: baseStyle.copyWith(
          color: baseStyle.color?.withValues(alpha: 0.45),
        ),
      );
    } else {
      final hasWordHl =
          hlStart != null && hlEnd != null && hlEnd > hlStart && hlStart >= 0 && hlEnd <= text.length;

      // Build boundary points from highlighted word + search matches
      final boundaries = <int>{0, text.length};
      if (hasWordHl) {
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

      final hlBg = parseHexColor(widget.style.highlightBgColor);
      final hlFg = parseHexColor(widget.style.highlightTextColor);
      final spans = <InlineSpan>[];

      for (var i = 0; i < sorted.length - 1; i++) {
        final a = sorted[i];
        final b = sorted[i + 1];
        if (b <= a) continue;
        final slice = text.substring(a, b);
        final inWordHl = hasWordHl && a >= hlStart && b <= hlEnd;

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

        if (inWordHl) {
          spans.add(
            TextSpan(
              text: slice,
              style: baseStyle.copyWith(
                backgroundColor: hlBg,
                color: hlFg,
                fontWeight: FontWeight.w700,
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
    final baseStyle = buildPanelTextStyle(widget.style);
    final textAlign = mapTextAlign(widget.style.textAlignment);

    return Container(
      decoration: BoxDecoration(
        color: panelBg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: border),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
            decoration: BoxDecoration(
              color: chromeSurface,
              border: Border(bottom: BorderSide(color: border)),
            ),
            child: Row(
              children: [
                Text(
                  'ENGLISH TEXT',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 0.8,
                    color: muted,
                  ),
                ),
                if (widget.readMode) ...[
                  const SizedBox(width: 6),
                  Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                    decoration: BoxDecoration(
                      color: const Color(0xFF0F766E).withValues(alpha: 0.15),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: const Text(
                      'Touch word',
                      style: TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.w600,
                        color: Color(0xFF0F766E),
                      ),
                    ),
                  ),
                ],
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    '${widget.wordCount} words',
                    textAlign: TextAlign.right,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 11, color: muted),
                  ),
                ),
                const SizedBox(width: 4),
                _MiniIconButton(
                  icon: Icons.document_scanner_outlined,
                  tooltip: 'Scan / Upload Image (OCR)',
                  color: accent,
                  onTap: widget.onUploadImageOcr,
                ),
                const SizedBox(width: 2),
                _MiniIconButton(
                  icon: Icons.copy_rounded,
                  tooltip: 'Copy English text',
                  color: muted,
                  onTap: widget.onCopy,
                ),
              ],
            ),
          ),
          Expanded(
            child: widget.readMode
                ? GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTapUp: _handleSingleTouch,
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
                          child: RichText(
                            key: _richTextKey,
                            textAlign: textAlign,
                            text: _buildHighlightedSpan(baseStyle),
                          ),
                        ),
                      ),
                    ),
                  )
                : Padding(
                    padding: EdgeInsets.symmetric(
                      horizontal: widget.style.marginHorizontal,
                      vertical: 4,
                    ),
                    child: TextField(
                      controller: widget.controller,
                      maxLines: null,
                      expands: true,
                      textAlign: textAlign,
                      style: baseStyle,
                      decoration: InputDecoration(
                        border: InputBorder.none,
                        contentPadding: EdgeInsets.all(widget.style.padding),
                        hintText:
                            'Paste, type, or scan an English article here...',
                        hintStyle: baseStyle.copyWith(
                          color: baseStyle.color?.withValues(alpha: 0.45),
                        ),
                      ),
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}

class _MiniIconButton extends StatelessWidget {
  final IconData icon;
  final String tooltip;
  final Color color;
  final VoidCallback onTap;

  const _MiniIconButton({
    required this.icon,
    required this.tooltip,
    required this.color,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(6),
        child: Padding(
          padding: const EdgeInsets.all(5),
          child: Icon(icon, size: 17, color: color),
        ),
      ),
    );
  }
}
