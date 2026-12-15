import 'package:flutter/material.dart';
import '../models/models.dart';

class ThemePreset {
  final String name;
  final bool isDark;
  final String chromeBg;
  final String chromeSurface;
  final String chromeSurfaceAlt;
  final String chromeBorder;
  final String chromeText;
  final String chromeMutedText;
  final String accentColor;
  final String accentText;
  final String enBg;
  final String enText;
  final String enHighlightBg;
  final String enHighlightText;
  final String enFallbackBg;
  final String bnBg;
  final String bnText;
  final String bnHighlightBg;
  final String bnHighlightText;
  final String bnFallbackBg;

  const ThemePreset({
    required this.name,
    required this.isDark,
    required this.chromeBg,
    required this.chromeSurface,
    required this.chromeSurfaceAlt,
    required this.chromeBorder,
    required this.chromeText,
    required this.chromeMutedText,
    required this.accentColor,
    required this.accentText,
    required this.enBg,
    required this.enText,
    required this.enHighlightBg,
    required this.enHighlightText,
    required this.enFallbackBg,
    required this.bnBg,
    required this.bnText,
    required this.bnHighlightBg,
    required this.bnHighlightText,
    required this.bnFallbackBg,
  });
}

const Map<String, ThemePreset> kThemePresets = {
  'Newspaper': ThemePreset(
    name: 'Newspaper',
    isDark: false,
    chromeBg: '#F4F1EA',
    chromeSurface: '#FAF8F3',
    chromeSurfaceAlt: '#ECE7DC',
    chromeBorder: '#DDD6C7',
    chromeText: '#1A1916',
    chromeMutedText: '#6B6559',
    accentColor: '#1D4ED8',
    accentText: '#FFFFFF',
    enBg: '#FDFBF7',
    enText: '#1A1916',
    enHighlightBg: '#FDE047',
    enHighlightText: '#111827',
    enFallbackBg: '#FEF3C7',
    bnBg: '#FAF7F0',
    bnText: '#1E1C18',
    bnHighlightBg: '#BAE6FD',
    bnHighlightText: '#0C4A6E',
    bnFallbackBg: '#E0F2FE',
  ),
  'Light': ThemePreset(
    name: 'Light',
    isDark: false,
    chromeBg: '#F3F4F6',
    chromeSurface: '#FFFFFF',
    chromeSurfaceAlt: '#E5E7EB',
    chromeBorder: '#E2E8F0',
    chromeText: '#111827',
    chromeMutedText: '#64748B',
    accentColor: '#2563EB',
    accentText: '#FFFFFF',
    enBg: '#FFFFFF',
    enText: '#111827',
    enHighlightBg: '#FDE68A',
    enHighlightText: '#111827',
    enFallbackBg: '#FEF3C7',
    bnBg: '#F8FAFC',
    bnText: '#0F172A',
    bnHighlightBg: '#BFDBFE',
    bnHighlightText: '#1E3A8A',
    bnFallbackBg: '#DBEAFE',
  ),
  'Warm Paper': ThemePreset(
    name: 'Warm Paper',
    isDark: false,
    chromeBg: '#F3ECE0',
    chromeSurface: '#FBF6EC',
    chromeSurfaceAlt: '#E9DFCE',
    chromeBorder: '#DFD3BE',
    chromeText: '#231F1A',
    chromeMutedText: '#6E6254',
    accentColor: '#B45309',
    accentText: '#FFFFFF',
    enBg: '#FBF6EC',
    enText: '#231F1A',
    enHighlightBg: '#FCD34D',
    enHighlightText: '#1F1912',
    enFallbackBg: '#FEF0C7',
    bnBg: '#F7F0E2',
    bnText: '#241E17',
    bnHighlightBg: '#A7F3D0',
    bnHighlightText: '#064E3B',
    bnFallbackBg: '#D1FAE5',
  ),
  'Sepia': ThemePreset(
    name: 'Sepia',
    isDark: false,
    chromeBg: '#EADEC4',
    chromeSurface: '#F4ECD8',
    chromeSurfaceAlt: '#E0D1B1',
    chromeBorder: '#D3C19E',
    chromeText: '#3B2F23',
    chromeMutedText: '#735F4A',
    accentColor: '#854D0E',
    accentText: '#FFFBEB',
    enBg: '#F4ECD8',
    enText: '#3B2F23',
    enHighlightBg: '#FBBF24',
    enHighlightText: '#291E12',
    enFallbackBg: '#FDE68A',
    bnBg: '#EFE4CA',
    bnText: '#362A1F',
    bnHighlightBg: '#99F6E4',
    bnHighlightText: '#134E4A',
    bnFallbackBg: '#CCFBF1',
  ),
  'Dark': ThemePreset(
    name: 'Dark',
    isDark: true,
    chromeBg: '#14161A',
    chromeSurface: '#1B1E24',
    chromeSurfaceAlt: '#262A33',
    chromeBorder: '#2E333E',
    chromeText: '#E8E6DF',
    chromeMutedText: '#9CA3AF',
    accentColor: '#3B82F6',
    accentText: '#FFFFFF',
    enBg: '#181A1F',
    enText: '#EAE8E1',
    enHighlightBg: '#854D0E',
    enHighlightText: '#FEF9C3',
    enFallbackBg: '#422006',
    bnBg: '#1E2128',
    bnText: '#E6E4DD',
    bnHighlightBg: '#075985',
    bnHighlightText: '#E0F2FE',
    bnFallbackBg: '#0C4A6E',
  ),
  'Midnight': ThemePreset(
    name: 'Midnight',
    isDark: true,
    chromeBg: '#090C12',
    chromeSurface: '#0F141F',
    chromeSurfaceAlt: '#1A2233',
    chromeBorder: '#242E42',
    chromeText: '#E2E8F0',
    chromeMutedText: '#94A3B8',
    accentColor: '#38BDF8',
    accentText: '#082F49',
    enBg: '#0C1018',
    enText: '#E5E9F0',
    enHighlightBg: '#92400E',
    enHighlightText: '#FEF3C7',
    enFallbackBg: '#451A03',
    bnBg: '#111622',
    bnText: '#E2E8F0',
    bnHighlightBg: '#0E7490',
    bnHighlightText: '#ECFEFF',
    bnFallbackBg: '#164E63',
  ),
};

const List<String> kRecommendedFonts = [
  'serif',
  'sans-serif',
  'monospace',
  'Roboto',
  'Noto Serif Bengali',
  'Noto Sans Bengali',
];

Color parseHexColor(String hex, {Color fallback = const Color(0xFF111827)}) {
  final cleaned = hex.trim().replaceFirst('#', '');
  if (cleaned.length == 6) {
    final val = int.tryParse('FF$cleaned', radix: 16);
    if (val != null) return Color(val);
  } else if (cleaned.length == 8) {
    final val = int.tryParse(cleaned, radix: 16);
    if (val != null) return Color(val);
  }
  return fallback;
}

String colorToHex(Color color) {
  final r = (color.r * 255).round().clamp(0, 255);
  final g = (color.g * 255).round().clamp(0, 255);
  final b = (color.b * 255).round().clamp(0, 255);
  final rgb = (r << 16) | (g << 8) | b;
  return '#${rgb.toRadixString(16).padLeft(6, '0').toUpperCase()}';
}

FontWeight mapFontWeight(int weight) {
  if (weight <= 300) return FontWeight.w300;
  if (weight <= 400) return FontWeight.w400;
  if (weight <= 500) return FontWeight.w500;
  if (weight <= 600) return FontWeight.w600;
  return FontWeight.w700;
}

TextAlign mapTextAlign(String alignment) {
  switch (alignment) {
    case 'justify':
      return TextAlign.justify;
    case 'center':
      return TextAlign.center;
    case 'right':
      return TextAlign.right;
    default:
      return TextAlign.left;
  }
}

TextStyle buildPanelTextStyle(PanelStyleSettings style) {
  return TextStyle(
    fontFamily: style.fontFamily.trim().isEmpty ? null : style.fontFamily,
    fontSize: style.fontSize,
    fontWeight: mapFontWeight(style.fontWeight),
    height: style.lineSpacing,
    letterSpacing: style.letterSpacing == 0.0 ? null : style.letterSpacing,
    color: parseHexColor(style.textColor),
  );
}

ThemePreset applyThemePreset(AppSettings settings, String presetName) {
  final preset = kThemePresets[presetName] ?? kThemePresets['Newspaper']!;
  settings.themeName = preset.name;

  settings.englishPanel.backgroundColor = preset.enBg;
  settings.englishPanel.textColor = preset.enText;
  settings.englishPanel.highlightBgColor = preset.enHighlightBg;
  settings.englishPanel.highlightTextColor = preset.enHighlightText;
  settings.englishPanel.fallbackHighlightBgColor = preset.enFallbackBg;

  settings.banglaPanel.backgroundColor = preset.bnBg;
  settings.banglaPanel.textColor = preset.bnText;
  settings.banglaPanel.highlightBgColor = preset.bnHighlightBg;
  settings.banglaPanel.highlightTextColor = preset.bnHighlightText;
  settings.banglaPanel.fallbackHighlightBgColor = preset.bnFallbackBg;

  settings.detailsPanel.backgroundColor = preset.chromeSurface;
  settings.detailsPanel.textColor = preset.bnText;
  settings.detailsPanel.highlightBgColor = preset.bnHighlightBg;
  settings.detailsPanel.highlightTextColor = preset.bnHighlightText;
  settings.detailsPanel.fallbackHighlightBgColor = preset.bnFallbackBg;
  return preset;
}

ThemeData buildMaterialTheme(ThemePreset preset) {
  final bg = parseHexColor(preset.chromeBg);
  final surface = parseHexColor(preset.chromeSurface);
  final surfaceAlt = parseHexColor(preset.chromeSurfaceAlt);
  final border = parseHexColor(preset.chromeBorder);
  final text = parseHexColor(preset.chromeText);
  final muted = parseHexColor(preset.chromeMutedText);
  final accent = parseHexColor(preset.accentColor);
  final accentText = parseHexColor(preset.accentText);

  final scheme = ColorScheme(
    brightness: preset.isDark ? Brightness.dark : Brightness.light,
    primary: accent,
    onPrimary: accentText,
    secondary: surfaceAlt,
    onSecondary: text,
    error: const Color(0xFFDC2626),
    onError: Colors.white,
    surface: surface,
    onSurface: text,
    outline: border,
  );

  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: bg,
    cardColor: surface,
    dividerColor: border,
    appBarTheme: AppBarTheme(
      backgroundColor: surface,
      foregroundColor: text,
      elevation: 0,
      surfaceTintColor: Colors.transparent,
    ),
    textTheme: TextTheme(
      bodyMedium: TextStyle(color: text),
      bodySmall: TextStyle(color: muted),
    ),
  );
}
