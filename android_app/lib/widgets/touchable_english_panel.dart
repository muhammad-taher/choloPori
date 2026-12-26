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
  final List<String> inlineImageUrls;
  final List<String> inlineImageCaptions;
  final int headlineLength;
  final int? metaStart;
  final int? metaEnd;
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
    this.inlineImageUrls = const [],
    this.inlineImageCaptions = const [],
    this.headlineLength = 0,
    this.metaStart,
    this.metaEnd,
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
  String? _cachedNewsSig;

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
      if (text[offset] == '\uFFFC') return;
      widget.onWordTouched(offset);
    }
  }

  TextSpan _buildHighlightedSpan(TextStyle baseStyle, double maxImageWidth) {
    final text = widget.sourceText;
    final hlStart = widget.highlightedStart;
    final hlEnd = widget.highlightedEnd;
    final matches = widget.searchMatches;
    final activeIdx = widget.activeSearchIdx;
    final sig = widget.style.visualSignature;
    final newsSig =
        '${widget.headlineLength}|${widget.metaStart}|${widget.metaEnd}|'
        '${widget.inlineImageUrls.join(",")}|${maxImageWidth.round()}';

    if (_cachedSpan != null &&
        _cachedText == text &&
        _cachedHlStart == hlStart &&
        _cachedHlEnd == hlEnd &&
        identical(_cachedMatches, matches) &&
        _cachedMatchesLen == matches.length &&
        _cachedActiveIdx == activeIdx &&
        _cachedStyleSig == sig &&
        _cachedNewsSig == newsSig) {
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

      // Build boundary points from highlighted word, search matches, article styles, and \uFFFC image tokens
      final boundaries = <int>{0, text.length};
      if (hasWordHl) {
        boundaries.add(hlStart);
        boundaries.add(hlEnd);
      }
      if (widget.headlineLength > 0 && widget.headlineLength <= text.length) {
        boundaries.add(widget.headlineLength);
      }
      if (widget.metaStart != null &&
          widget.metaEnd != null &&
          widget.metaStart! >= 0 &&
          widget.metaEnd! <= text.length &&
          widget.metaEnd! > widget.metaStart!) {
        boundaries.add(widget.metaStart!);
        boundaries.add(widget.metaEnd!);
      }
      for (var i = 0; i < text.length; i++) {
        if (text.codeUnitAt(i) == 0xFFFC) {
          boundaries.add(i);
          boundaries.add(i + 1);
        }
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
      final border = parseHexColor(widget.theme.chromeBorder);
      final muted = parseHexColor(widget.theme.chromeMutedText);
      final spans = <InlineSpan>[];
      var imgIdx = 0;

      for (var i = 0; i < sorted.length - 1; i++) {
        final a = sorted[i];
        final b = sorted[i + 1];
        if (b <= a) continue;
        final slice = text.substring(a, b);

        if (slice == '\uFFFC') {
          final url = imgIdx < widget.inlineImageUrls.length
              ? widget.inlineImageUrls[imgIdx]
              : '';
          final caption = imgIdx < widget.inlineImageCaptions.length
              ? widget.inlineImageCaptions[imgIdx]
              : '';
          imgIdx++;
          spans.add(
            WidgetSpan(
              alignment: PlaceholderAlignment.middle,
              child: url.isEmpty
                  ? const SizedBox.shrink()
                  : _InlineNewsImage(
                      url: url,
                      caption: caption,
                      maxWidth: maxImageWidth,
                      borderColor: border,
                      mutedColor: muted,
                    ),
            ),
          );
          continue;
        }

        final inHeadline = widget.headlineLength > 0 && b <= widget.headlineLength;
        final inMeta = widget.metaStart != null &&
            widget.metaEnd != null &&
            a >= widget.metaStart! &&
            b <= widget.metaEnd!;
        var segStyle = baseStyle;
        if (inHeadline) {
          segStyle = baseStyle.copyWith(
            fontSize: (baseStyle.fontSize ?? 17.0) + 4.0,
            fontWeight: FontWeight.w700,
            height: 1.3,
          );
        } else if (inMeta) {
          segStyle = baseStyle.copyWith(
            fontSize: ((baseStyle.fontSize ?? 17.0) - 2.5).clamp(11.0, 24.0),
            fontStyle: FontStyle.italic,
            color: muted,
          );
        }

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
              style: segStyle.copyWith(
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
              style: segStyle.copyWith(
                backgroundColor: isActiveSearch
                    ? const Color(0xFFFB923C)
                    : const Color(0xFFFDE68A),
                color: const Color(0xFF111827),
              ),
            ),
          );
        } else {
          spans.add(TextSpan(text: slice, style: segStyle));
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
    _cachedNewsSig = newsSig;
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
    final horizPad = widget.style.marginHorizontal + widget.style.padding;

    return Container(
      decoration: BoxDecoration(
        color: panelBg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: border),
      ),
      clipBehavior: Clip.hardEdge,
      child: Stack(
        children: [
          Positioned.fill(
            child: widget.readMode
                ? LayoutBuilder(
                    builder: (ctx, boxConstraints) {
                      final maxImgW =
                          (boxConstraints.maxWidth - horizPad * 2)
                              .clamp(160.0, 560.0);
                      return GestureDetector(
                        behavior: HitTestBehavior.opaque,
                        onTapUp: _handleSingleTouch,
                        child: Scrollbar(
                          controller: _scrollController,
                          child: SingleChildScrollView(
                            controller: _scrollController,
                            padding: EdgeInsets.symmetric(
                              horizontal: horizPad,
                              vertical: widget.style.padding,
                            ),
                            child: SizedBox(
                              width: double.infinity,
                              child: RepaintBoundary(
                                child: RichText(
                                  key: _richTextKey,
                                  textAlign: textAlign,
                                  text: _buildHighlightedSpan(baseStyle, maxImgW),
                                ),
                              ),
                            ),
                          ),
                        ),
                      );
                    },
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
          Positioned(
            top: 4,
            right: 4,
            child: Container(
              decoration: BoxDecoration(
                color: chromeSurface.withValues(alpha: 0.78),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  _MiniIconButton(
                    icon: Icons.document_scanner_outlined,
                    tooltip: 'Scan / Upload Image (OCR)',
                    color: accent,
                    onTap: widget.onUploadImageOcr,
                  ),
                  _MiniIconButton(
                    icon: Icons.copy_rounded,
                    tooltip: 'Copy English text',
                    color: muted,
                    onTap: widget.onCopy,
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _InlineNewsImage extends StatelessWidget {
  final String url;
  final String caption;
  final double maxWidth;
  final Color borderColor;
  final Color mutedColor;

  const _InlineNewsImage({
    required this.url,
    required this.caption,
    required this.maxWidth,
    required this.borderColor,
    required this.mutedColor,
  });

  @override
  Widget build(BuildContext context) {
    final cacheW = (maxWidth * MediaQuery.devicePixelRatioOf(context))
        .round()
        .clamp(240, 1440);
    return RepaintBoundary(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: SizedBox(
          width: maxWidth,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              ClipRRect(
                borderRadius: BorderRadius.circular(8),
                child: ConstrainedBox(
                  constraints: BoxConstraints(
                    maxWidth: maxWidth,
                    maxHeight: 280,
                  ),
                  child: Image.network(
                    url,
                    cacheWidth: cacheW,
                    gaplessPlayback: true,
                    filterQuality: FilterQuality.medium,
                    fit: BoxFit.contain,
                    loadingBuilder: (ctx, child, progress) {
                      if (progress == null) return child;
                      return Container(
                        width: maxWidth,
                        height: 150,
                        decoration: BoxDecoration(
                          border: Border.all(color: borderColor),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: const Center(
                          child: SizedBox(
                            width: 22,
                            height: 22,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          ),
                        ),
                      );
                    },
                    errorBuilder: (_, __, ___) => const SizedBox.shrink(),
                  ),
                ),
              ),
              if (caption.trim().isNotEmpty) ...[
                const SizedBox(height: 4),
                Text(
                  caption.trim(),
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    fontSize: 11.5,
                    fontStyle: FontStyle.italic,
                    color: mutedColor,
                    height: 1.25,
                  ),
                ),
              ],
            ],
          ),
        ),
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
