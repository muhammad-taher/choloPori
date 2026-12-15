import 'package:flutter/material.dart';
import '../models/models.dart';
import '../services/ai_service.dart';
import '../services/database_service.dart';
import '../theme/theme_manager.dart';

class SettingsScreen extends StatefulWidget {
  final AppSettings initialSettings;
  final DatabaseService db;
  final UnifiedAiService aiService;
  final int initialTab;
  final void Function(AppSettings updated) onSettingsChanged;

  const SettingsScreen({
    super.key,
    required this.initialSettings,
    required this.db,
    required this.aiService,
    this.initialTab = 0,
    required this.onSettingsChanged,
  });

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen>
    with SingleTickerProviderStateMixin {
  late TabController _tabs;
  late AppSettings _settings;
  late TextEditingController _cfAccountCtrl;
  final TextEditingController _keyLabelCtrl = TextEditingController();
  final TextEditingController _keySecretCtrl = TextEditingController();
  List<ApiKeyRecord> _keys = [];
  bool _obscureKey = true;
  bool _fetchingCf = false;
  bool _geminiAutoFetched = false;

  @override
  void initState() {
    super.initState();
    _settings = widget.initialSettings.copyWith();
    _tabs = TabController(
      length: 5,
      vsync: this,
      initialIndex: widget.initialTab.clamp(0, 4),
    );
    _cfAccountCtrl =
        TextEditingController(text: _settings.cloudflareAccountId);
    _loadKeys();
  }

  @override
  void dispose() {
    _tabs.dispose();
    _cfAccountCtrl.dispose();
    _keyLabelCtrl.dispose();
    _keySecretCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadKeys() async {
    final rows = await widget.db.listApiKeys();
    if (!mounted) return;
    setState(() => _keys = rows);
    if (_settings.aiProvider == 'gemini' ||
        rows.any((k) => k.provider == 'gemini')) {
      _autoLoadGeminiModels();
    }
  }

  Future<void> _autoLoadGeminiModels({bool force = false}) async {
    if (!force &&
        (_geminiAutoFetched ||
            widget.aiService.cachedLiveGeminiModels.isNotEmpty)) {
      return;
    }
    _geminiAutoFetched = true;
    try {
      final fetched = await widget.aiService.fetchAvailableGeminiModels();
      if (!mounted || fetched.isEmpty) return;
      setState(() {});
    } catch (_) {}
  }

  Future<void> _persistAndNotify() async {
    _settings.cloudflareAccountId = _cfAccountCtrl.text.trim();
    await widget.db.saveSettings(_settings);
    widget.onSettingsChanged(_settings.copyWith());
  }

  @override
  Widget build(BuildContext context) {
    final preset =
        kThemePresets[_settings.themeName] ?? kThemePresets['Newspaper']!;
    final bg = parseHexColor(preset.chromeBg);
    final surface = parseHexColor(preset.chromeSurface);
    final text = parseHexColor(preset.chromeText);
    final muted = parseHexColor(preset.chromeMutedText);
    final accent = parseHexColor(preset.accentColor);

    return Scaffold(
      backgroundColor: bg,
      appBar: AppBar(
        backgroundColor: surface,
        foregroundColor: text,
        title: const Text('Settings & Customization'),
        actions: [
          TextButton(
            onPressed: () async {
              await _persistAndNotify();
              if (!context.mounted) return;
              Navigator.of(context).pop();
            },
            child: Text(
              'Done',
              style: TextStyle(color: accent, fontWeight: FontWeight.w700),
            ),
          ),
        ],
        bottom: TabBar(
          controller: _tabs,
          isScrollable: true,
          tabAlignment: TabAlignment.start,
          labelColor: accent,
          unselectedLabelColor: muted,
          indicatorColor: accent,
          tabs: const [
            Tab(text: 'General & Theme'),
            Tab(text: 'English Style'),
            Tab(text: 'Bangla Style'),
            Tab(text: 'Word Details Style'),
            Tab(text: 'AI & Keys'),
          ],
        ),
      ),
      body: TabBarView(
        controller: _tabs,
        children: [
          _buildGeneralTab(preset),
          _PanelStyleTab(
            style: _settings.englishPanel,
            theme: preset,
            onChanged: (updated) {
              setState(() => _settings.englishPanel = updated);
              _persistAndNotify();
            },
          ),
          _PanelStyleTab(
            style: _settings.banglaPanel,
            theme: preset,
            onChanged: (updated) {
              setState(() => _settings.banglaPanel = updated);
              _persistAndNotify();
            },
          ),
          _PanelStyleTab(
            style: _settings.detailsPanel,
            theme: preset,
            onChanged: (updated) {
              setState(() => _settings.detailsPanel = updated);
              _persistAndNotify();
            },
          ),
          _buildAiTab(preset),
        ],
      ),
    );
  }

  Widget _buildGeneralTab(ThemePreset preset) {
    final text = parseHexColor(preset.chromeText);
    final muted = parseHexColor(preset.chromeMutedText);
    final accent = parseHexColor(preset.accentColor);
    final border = parseHexColor(preset.chromeBorder);
    final surface = parseHexColor(preset.chromeSurface);

    return ListView(
      padding: const EdgeInsets.all(14),
      children: [
        _SettingsCard(
          surface: surface,
          border: border,
          title: 'Theme Presets',
          text: text,
          child: Wrap(
            spacing: 8,
            runSpacing: 8,
            children: kThemePresets.keys.map((name) {
              final selected = _settings.themeName == name;
              return ChoiceChip(
                label: Text(name),
                selected: selected,
                selectedColor: accent.withValues(alpha: 0.2),
                onSelected: (_) {
                  setState(() => applyThemePreset(_settings, name));
                  _persistAndNotify();
                },
              );
            }).toList(),
          ),
        ),
        const SizedBox(height: 12),
        _SettingsCard(
          surface: surface,
          border: border,
          title: 'Reading & Translation Behavior',
          text: text,
          child: Column(
            children: [
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text('Read Mode (Single-touch highlight)', style: TextStyle(color: text)),
                subtitle: Text(
                  'Touch any English word to highlight its Bangla phrase & Word Details',
                  style: TextStyle(color: muted, fontSize: 12),
                ),
                value: _settings.readModeEnabled,
                onChanged: (val) {
                  setState(() => _settings.readModeEnabled = val);
                  _persistAndNotify();
                },
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text('Show Word Details Panel (3rd section)', style: TextStyle(color: text)),
                value: _settings.showDetailsPanel,
                onChanged: (val) {
                  setState(() => _settings.showDetailsPanel = val);
                  _persistAndNotify();
                },
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text('Auto-Translate after typing', style: TextStyle(color: text)),
                value: _settings.autoTranslate,
                onChanged: (val) {
                  setState(() => _settings.autoTranslate = val);
                  _persistAndNotify();
                },
              ),
              if (_settings.autoTranslate)
                Row(
                  children: [
                    Text(
                      'Delay: ${_settings.autoTranslateDelayMs} ms',
                      style: TextStyle(color: muted, fontSize: 13),
                    ),
                    Expanded(
                      child: Slider(
                        min: 500,
                        max: 4000,
                        divisions: 14,
                        value: _settings.autoTranslateDelayMs
                            .clamp(500, 4000)
                            .toDouble(),
                        onChanged: (val) {
                          setState(
                            () => _settings.autoTranslateDelayMs = val.round(),
                          );
                          _persistAndNotify();
                        },
                      ),
                    ),
                  ],
                ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _SettingsCard(
          surface: surface,
          border: border,
          title: 'Bed-Reading 90° Rotation',
          text: text,
          child: Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              ChoiceChip(
                label: const Text('Normal (0°)'),
                selected: _settings.rotationTurns == 0,
                onSelected: (_) {
                  setState(() => _settings.rotationTurns = 0);
                  _persistAndNotify();
                },
              ),
              ChoiceChip(
                label: const Text('Rotate Left 90°'),
                selected: _settings.rotationTurns == 3,
                onSelected: (_) {
                  setState(() => _settings.rotationTurns = 3);
                  _persistAndNotify();
                },
              ),
              ChoiceChip(
                label: const Text('Rotate Right 90°'),
                selected: _settings.rotationTurns == 1,
                onSelected: (_) {
                  setState(() => _settings.rotationTurns = 1);
                  _persistAndNotify();
                },
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildAiTab(ThemePreset preset) {
    final text = parseHexColor(preset.chromeText);
    final muted = parseHexColor(preset.chromeMutedText);
    final accent = parseHexColor(preset.accentColor);
    final border = parseHexColor(preset.chromeBorder);
    final surface = parseHexColor(preset.chromeSurface);

    final geminiCatalog = _mergeOptions(
      widget.aiService.cachedLiveGeminiModels,
      kSupportedGeminiModels,
    );
    final cfCatalog = _mergeOptions(
      kSupportedCloudflareModels,
      widget.aiService.cachedLiveCloudflareModels,
    );

    return ListView(
      padding: const EdgeInsets.all(14),
      children: [
        _SettingsCard(
          surface: surface,
          border: border,
          title: 'Translation Engine',
          text: text,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              DropdownButtonFormField<String>(
                isExpanded: true,
                value: _settings.aiProvider,
                decoration: const InputDecoration(
                  labelText: 'AI Provider',
                  border: OutlineInputBorder(),
                ),
                items: const [
                  DropdownMenuItem(
                    value: 'google_translate',
                    child: Text('Google Translate — Instant Free (No API Key)'),
                  ),
                  DropdownMenuItem(
                    value: 'cloudflare',
                    child: Text('Cloudflare Workers AI (Free Hosted)'),
                  ),
                  DropdownMenuItem(
                    value: 'gemini',
                    child: Text('Google Gemini API'),
                  ),
                ],
                onChanged: (val) {
                  if (val == null) return;
                  setState(() => _settings.aiProvider = val);
                  _persistAndNotify();
                  if (val == 'gemini') {
                    _autoLoadGeminiModels();
                  }
                },
              ),
              if (_settings.aiProvider == 'gemini') ...[
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  isExpanded: true,
                  value: geminiCatalog.any((m) => m.id == _settings.geminiModel)
                      ? _settings.geminiModel
                      : geminiCatalog.first.id,
                  decoration: const InputDecoration(
                    labelText: 'Gemini Model (auto-loads all available models)',
                    border: OutlineInputBorder(),
                  ),
                  items: geminiCatalog
                      .map(
                        (m) => DropdownMenuItem(
                          value: m.id,
                          child: Text(
                            '${m.id} — ${m.description}',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  onChanged: (val) {
                    if (val == null) return;
                    setState(() => _settings.geminiModel = val);
                    _persistAndNotify();
                  },
                ),
              ],
              if (_settings.aiProvider == 'cloudflare') ...[
                const SizedBox(height: 12),
                TextField(
                  controller: _cfAccountCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Cloudflare Account ID',
                    border: OutlineInputBorder(),
                  ),
                  onChanged: (_) => _persistAndNotify(),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  isExpanded: true,
                  value: cfCatalog.any((m) => m.id == _settings.cloudflareModel)
                      ? _settings.cloudflareModel
                      : cfCatalog.first.id,
                  decoration: const InputDecoration(
                    labelText: 'Cloudflare Model',
                    border: OutlineInputBorder(),
                  ),
                  items: cfCatalog
                      .map(
                        (m) => DropdownMenuItem(
                          value: m.id,
                          child: Text(
                            '${m.id} — ${m.description}',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  onChanged: (val) {
                    if (val == null) return;
                    setState(() => _settings.cloudflareModel = val);
                    _persistAndNotify();
                  },
                ),
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  onPressed: _fetchingCf
                      ? null
                      : () async {
                          setState(() => _fetchingCf = true);
                          try {
                            final res = await widget.aiService
                                .fetchAvailableCloudflareModels(
                              _cfAccountCtrl.text.trim(),
                            );
                            if (!mounted) return;
                            ScaffoldMessenger.of(context).showSnackBar(
                              SnackBar(
                                content: Text(
                                  'Loaded ${res.length} Cloudflare models.',
                                ),
                              ),
                            );
                          } catch (exc) {
                            if (!mounted) return;
                            ScaffoldMessenger.of(context).showSnackBar(
                              SnackBar(content: Text(exc.toString())),
                            );
                          } finally {
                            if (mounted) setState(() => _fetchingCf = false);
                          }
                        },
                  icon: const Icon(Icons.refresh),
                  label: Text(
                    _fetchingCf
                        ? 'Fetching Cloudflare Models...'
                        : 'Fetch Live Cloudflare Models',
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 12),
        _SettingsCard(
          surface: surface,
          border: border,
          title: 'Add API Key / Token (Optional for Google Translate)',
          text: text,
          child: Column(
            children: [
              TextField(
                controller: _keyLabelCtrl,
                decoration: const InputDecoration(
                  labelText: 'Label (e.g. Personal Gemini / Free Cloudflare)',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: _keySecretCtrl,
                obscureText: _obscureKey,
                decoration: InputDecoration(
                  labelText: _settings.aiProvider == 'gemini'
                      ? 'Gemini API Key (AIza...)'
                      : 'Cloudflare API Token',
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    icon: Icon(
                      _obscureKey ? Icons.visibility : Icons.visibility_off,
                    ),
                    onPressed: () =>
                        setState(() => _obscureKey = !_obscureKey),
                  ),
                ),
              ),
              const SizedBox(height: 10),
              SizedBox(
                width: double.infinity,
                child: FilledButton(
                  style: FilledButton.styleFrom(backgroundColor: accent),
                  onPressed: () async {
                    final prov = _settings.aiProvider == 'gemini'
                        ? 'gemini'
                        : 'cloudflare';
                    try {
                      await widget.db.addApiKey(
                        provider: prov,
                        label: _keyLabelCtrl.text,
                        secret: _keySecretCtrl.text,
                        accountId: _cfAccountCtrl.text,
                      );
                      _keyLabelCtrl.clear();
                      _keySecretCtrl.clear();
                      await _loadKeys();
                      if (prov == 'gemini') {
                        await _autoLoadGeminiModels(force: true);
                      }
                    } catch (exc) {
                      if (!mounted) return;
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(content: Text(exc.toString())),
                      );
                    }
                  },
                  child: const Text('Save Key Securely'),
                ),
              ),
              const SizedBox(height: 10),
              if (_keys.isEmpty)
                Text(
                  'No keys added. Built-in Google Translate works without any keys.',
                  style: TextStyle(color: muted, fontSize: 12),
                )
              else
                ..._keys.map(
                  (k) => ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      '${k.provider.toUpperCase()} • ${k.label}',
                      style: TextStyle(color: text, fontWeight: FontWeight.w600),
                    ),
                    subtitle: Text(
                      k.maskedKey,
                      style: TextStyle(color: muted, fontSize: 12),
                    ),
                    trailing: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Switch(
                          value: k.enabled,
                          onChanged: (v) async {
                            await widget.db.toggleApiKey(k.keyId, v);
                            await _loadKeys();
                          },
                        ),
                        IconButton(
                          icon: Icon(Icons.delete_outline, color: muted),
                          onPressed: () async {
                            await widget.db.removeApiKey(k.keyId);
                            await _loadKeys();
                          },
                        ),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }

  List<ModelOption> _mergeOptions(
    List<ModelOption> primary,
    List<ModelOption> secondary,
  ) {
    final seen = <String>{};
    final out = <ModelOption>[];
    for (final m in [...primary, ...secondary]) {
      if (!seen.contains(m.id)) {
        seen.add(m.id);
        out.add(m);
      }
    }
    return out;
  }
}

class _SettingsCard extends StatelessWidget {
  final Color surface;
  final Color border;
  final String title;
  final Color text;
  final Widget child;

  const _SettingsCard({
    required this.surface,
    required this.border,
    required this.title,
    required this.text,
    required this.child,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: surface,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.w700,
              color: text,
            ),
          ),
          const SizedBox(height: 10),
          child,
        ],
      ),
    );
  }
}

class _PanelStyleTab extends StatelessWidget {
  final PanelStyleSettings style;
  final ThemePreset theme;
  final void Function(PanelStyleSettings updated) onChanged;

  const _PanelStyleTab({
    required this.style,
    required this.theme,
    required this.onChanged,
  });

  static const List<Color> _paletteSwatches = [
    Color(0xFFFDFBF7),
    Color(0xFFFFFFFF),
    Color(0xFFF4ECD8),
    Color(0xFFFAF7F0),
    Color(0xFF181A1F),
    Color(0xFF0C1018),
    Color(0xFF1A1916),
    Color(0xFFE8E6DF),
    Color(0xFFFDE047),
    Color(0xFFBAE6FD),
    Color(0xFF0C4A6E),
    Color(0xFF111827),
    Color(0xFF854D0E),
    Color(0xFF0E7490),
  ];

  @override
  Widget build(BuildContext context) {
    final text = parseHexColor(theme.chromeText);
    final surface = parseHexColor(theme.chromeSurface);
    final border = parseHexColor(theme.chromeBorder);

    return ListView(
      padding: const EdgeInsets.all(14),
      children: [
        _SettingsCard(
          surface: surface,
          border: border,
          title: 'Typography',
          text: text,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              DropdownButtonFormField<String>(
                isExpanded: true,
                value: kRecommendedFonts.contains(style.fontFamily)
                    ? style.fontFamily
                    : kRecommendedFonts.first,
                decoration: const InputDecoration(
                  labelText: 'Font Family',
                  border: OutlineInputBorder(),
                ),
                items: kRecommendedFonts
                    .map(
                      (f) => DropdownMenuItem(value: f, child: Text(f)),
                    )
                    .toList(),
                onChanged: (val) {
                  if (val != null) onChanged(style.copyWith(fontFamily: val));
                },
              ),
              const SizedBox(height: 10),
              _SliderRow(
                label: 'Font Size: ${style.fontSize.toStringAsFixed(0)} pt',
                min: 11,
                max: 32,
                value: style.fontSize.clamp(11, 32),
                onChanged: (v) => onChanged(style.copyWith(fontSize: v)),
              ),
              _SliderRow(
                label: 'Line Spacing: ${style.lineSpacing.toStringAsFixed(2)}',
                min: 1.1,
                max: 2.3,
                value: style.lineSpacing.clamp(1.1, 2.3),
                onChanged: (v) => onChanged(style.copyWith(lineSpacing: v)),
              ),
              _SliderRow(
                label:
                    'Letter Spacing: ${style.letterSpacing.toStringAsFixed(1)}',
                min: -0.5,
                max: 3.0,
                value: style.letterSpacing.clamp(-0.5, 3.0),
                onChanged: (v) => onChanged(style.copyWith(letterSpacing: v)),
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: ['left', 'justify', 'center', 'right'].map((al) {
                  return ChoiceChip(
                    label: Text(al[0].toUpperCase() + al.substring(1)),
                    selected: style.textAlignment == al,
                    onSelected: (_) =>
                        onChanged(style.copyWith(textAlignment: al)),
                  );
                }).toList(),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _SettingsCard(
          surface: surface,
          border: border,
          title: 'Spacing & Margins',
          text: text,
          child: Column(
            children: [
              _SliderRow(
                label:
                    'Horizontal Margin: ${style.marginHorizontal.toStringAsFixed(0)} px',
                min: 0,
                max: 40,
                value: style.marginHorizontal.clamp(0, 40),
                onChanged: (v) =>
                    onChanged(style.copyWith(marginHorizontal: v)),
              ),
              _SliderRow(
                label: 'Inner Padding: ${style.padding.toStringAsFixed(0)} px',
                min: 4,
                max: 30,
                value: style.padding.clamp(4, 30),
                onChanged: (v) => onChanged(style.copyWith(padding: v)),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _SettingsCard(
          surface: surface,
          border: border,
          title: 'Colors',
          text: text,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _ColorRow(
                label: 'Background Color',
                currentHex: style.backgroundColor,
                swatches: _paletteSwatches,
                onPick: (hex) =>
                    onChanged(style.copyWith(backgroundColor: hex)),
              ),
              _ColorRow(
                label: 'Text Color',
                currentHex: style.textColor,
                swatches: _paletteSwatches,
                onPick: (hex) => onChanged(style.copyWith(textColor: hex)),
              ),
              _ColorRow(
                label: 'Highlight Background',
                currentHex: style.highlightBgColor,
                swatches: _paletteSwatches,
                onPick: (hex) =>
                    onChanged(style.copyWith(highlightBgColor: hex)),
              ),
              _ColorRow(
                label: 'Highlight Text Color',
                currentHex: style.highlightTextColor,
                swatches: _paletteSwatches,
                onPick: (hex) =>
                    onChanged(style.copyWith(highlightTextColor: hex)),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _SliderRow extends StatelessWidget {
  final String label;
  final double min;
  final double max;
  final double value;
  final void Function(double) onChanged;

  const _SliderRow({
    required this.label,
    required this.min,
    required this.max,
    required this.value,
    required this.onChanged,
  });

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: const TextStyle(fontSize: 13)),
        Slider(min: min, max: max, value: value, onChanged: onChanged),
      ],
    );
  }
}

class _ColorRow extends StatelessWidget {
  final String label;
  final String currentHex;
  final List<Color> swatches;
  final void Function(String hex) onPick;

  const _ColorRow({
    required this.label,
    required this.currentHex,
    required this.swatches,
    required this.onPick,
  });

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('$label ($currentHex)', style: const TextStyle(fontSize: 12)),
          const SizedBox(height: 6),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: swatches.map((c) {
              final hex = colorToHex(c);
              final active = hex == currentHex.toUpperCase();
              return GestureDetector(
                onTap: () => onPick(hex),
                child: Container(
                  width: 26,
                  height: 26,
                  decoration: BoxDecoration(
                    color: c,
                    shape: BoxShape.circle,
                    border: Border.all(
                      color: active ? Colors.blueAccent : Colors.grey.shade400,
                      width: active ? 2.5 : 1,
                    ),
                  ),
                ),
              );
            }).toList(),
          ),
        ],
      ),
    );
  }
}
