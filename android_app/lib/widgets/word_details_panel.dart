import 'package:flutter/material.dart';
import '../models/models.dart';
import '../theme/theme_manager.dart';

class WordDetailsPanel extends StatelessWidget {
  final PanelStyleSettings style;
  final ThemePreset theme;
  final WordLookupResult? result;
  final String? loadingWord;
  final String? grammarHint;
  final VoidCallback onCustomizeStyle;

  const WordDetailsPanel({
    super.key,
    required this.style,
    required this.theme,
    required this.result,
    required this.loadingWord,
    required this.grammarHint,
    required this.onCustomizeStyle,
  });

  @override
  Widget build(BuildContext context) {
    final panelBg = parseHexColor(style.backgroundColor);
    final chromeSurface = parseHexColor(theme.chromeSurface);
    final border = parseHexColor(theme.chromeBorder);
    final muted = parseHexColor(theme.chromeMutedText);
    final fg = parseHexColor(style.textColor);
    final badgeBg = parseHexColor(style.highlightBgColor);
    final badgeFg = parseHexColor(style.highlightTextColor);
    final textAlign = mapTextAlign(style.textAlignment);

    return Container(
      decoration: BoxDecoration(
        color: panelBg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: border),
      ),
      clipBehavior: Clip.antiAlias,
      child: Stack(
        children: [
          Positioned.fill(
            child: SingleChildScrollView(
              padding: EdgeInsets.only(
                left: style.marginHorizontal + style.padding,
                right: style.marginHorizontal + style.padding + 26,
                top: style.padding * 0.7,
                bottom: style.padding * 0.7,
              ),
              child: SizedBox(
                width: double.infinity,
                child: _buildBody(
                  fg: fg,
                  muted: muted,
                  badgeBg: badgeBg,
                  badgeFg: badgeFg,
                  textAlign: textAlign,
                ),
              ),
            ),
          ),
          Positioned(
            top: 4,
            right: 4,
            child: Tooltip(
              message: 'Customize Word Details style',
              child: Material(
                color: chromeSurface.withValues(alpha: 0.78),
                borderRadius: BorderRadius.circular(8),
                child: InkWell(
                  onTap: onCustomizeStyle,
                  borderRadius: BorderRadius.circular(8),
                  child: Padding(
                    padding: const EdgeInsets.all(5),
                    child: Icon(Icons.tune_rounded, size: 15, color: muted),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildBody({
    required Color fg,
    required Color muted,
    required Color badgeBg,
    required Color badgeFg,
    required TextAlign textAlign,
  }) {
    final baseStyle = buildPanelTextStyle(style);

    if (loadingWord != null && loadingWord!.isNotEmpty) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 8,
            runSpacing: 4,
            children: [
              Text(
                loadingWord!,
                style: baseStyle.copyWith(
                  fontSize: style.fontSize + 2,
                  fontWeight: FontWeight.w700,
                  color: fg,
                ),
              ),
              if (grammarHint != null && grammarHint!.isNotEmpty)
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                  decoration: BoxDecoration(
                    color: badgeBg,
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: Text(
                    grammarHint!,
                    style: TextStyle(
                      fontSize: (style.fontSize - 2).clamp(11.0, 18.0),
                      fontWeight: FontWeight.w600,
                      color: badgeFg,
                    ),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Looking up Google Translate meaning...',
            style: baseStyle.copyWith(color: muted, fontSize: style.fontSize - 1),
          ),
        ],
      );
    }

    if (result == null) {
      return Text(
        'Touch any English word (in Read Mode) or say it (in Voice Mode) to see its Bangla meaning and grammatical identity (e.g., Compound Noun, Copulative Verb).',
        textAlign: textAlign,
        style: baseStyle.copyWith(
          color: muted,
          fontSize: (style.fontSize - 1.5).clamp(12.0, 20.0),
        ),
      );
    }

    final item = result!;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 8,
          runSpacing: 4,
          children: [
            Text(
              item.word,
              style: baseStyle.copyWith(
                fontSize: style.fontSize + 2,
                fontWeight: FontWeight.w700,
                color: fg,
              ),
            ),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
              decoration: BoxDecoration(
                color: badgeBg,
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(
                item.grammaticalIdentity,
                style: TextStyle(
                  fontSize: (style.fontSize - 2).clamp(11.0, 18.0),
                  fontWeight: FontWeight.w600,
                  color: badgeFg,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 5),
        SelectableText(
          'Meaning: ${item.banglaMeaning}',
          textAlign: textAlign,
          style: baseStyle.copyWith(
            fontWeight: FontWeight.w600,
            color: fg,
          ),
        ),
        if (item.extraMeanings.isNotEmpty) ...[
          const SizedBox(height: 4),
          Text(
            'Other meanings: ${item.extraMeanings.take(5).join(' • ')}',
            textAlign: textAlign,
            style: baseStyle.copyWith(
              fontSize: (style.fontSize - 1.5).clamp(11.0, 20.0),
              color: muted,
            ),
          ),
        ],
      ],
    );
  }
}
