import 'package:flutter/material.dart';
import '../models/models.dart';
import '../theme/theme_manager.dart';

Future<void> showEasyBanglaSheet({
  required BuildContext context,
  required String selectedText,
  required ThemePreset theme,
  required Future<EasyBanglaExplanation> Function() loader,
}) async {
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: parseHexColor(theme.chromeSurface),
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(18)),
    ),
    builder: (ctx) => _EasyBanglaSheetContent(
      selectedText: selectedText,
      theme: theme,
      loader: loader,
    ),
  );
}

class _EasyBanglaSheetContent extends StatefulWidget {
  final String selectedText;
  final ThemePreset theme;
  final Future<EasyBanglaExplanation> Function() loader;

  const _EasyBanglaSheetContent({
    required this.selectedText,
    required this.theme,
    required this.loader,
  });

  @override
  State<_EasyBanglaSheetContent> createState() =>
      _EasyBanglaSheetContentState();
}

class _EasyBanglaSheetContentState extends State<_EasyBanglaSheetContent> {
  EasyBanglaExplanation? _explanation;
  String? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final res = await widget.loader();
      if (!mounted) return;
      setState(() {
        _explanation = res;
        _loading = false;
      });
    } catch (exc) {
      if (!mounted) return;
      setState(() {
        _error = exc.toString();
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = parseHexColor(widget.theme.chromeText);
    final muted = parseHexColor(widget.theme.chromeMutedText);
    final accent = parseHexColor(widget.theme.accentColor);
    final border = parseHexColor(widget.theme.chromeBorder);
    final cardAlt = parseHexColor(widget.theme.chromeSurfaceAlt);

    return FractionallySizedBox(
      heightFactor: 0.78,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.auto_awesome, color: accent),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'সহজ বাংলা ব্যাখ্যা (Easy Bangla)',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w700,
                      color: text,
                    ),
                  ),
                ),
                IconButton(
                  onPressed: () => Navigator.of(context).pop(),
                  icon: Icon(Icons.close, color: muted),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: cardAlt,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: border),
              ),
              child: Text(
                widget.selectedText,
                style: TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w600,
                  color: text,
                ),
              ),
            ),
            const SizedBox(height: 12),
            Expanded(
              child: _loading
                  ? const Center(child: CircularProgressIndicator())
                  : _error != null
                      ? Center(
                          child: Text(
                            _error!,
                            style: const TextStyle(color: Color(0xFFDC2626)),
                          ),
                        )
                      : SingleChildScrollView(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              _SectionCard(
                                title: 'সহজ বাংলা অর্থ',
                                body: _explanation!.simpleMeaning,
                                text: text,
                                muted: muted,
                                border: border,
                              ),
                              if (_explanation!.detailedExplanation.isNotEmpty)
                                _SectionCard(
                                  title: 'সহজ ভাষায় বিস্তারিত ব্যাখ্যা',
                                  body: _explanation!.detailedExplanation,
                                  text: text,
                                  muted: muted,
                                  border: border,
                                ),
                              if (_explanation!.example.isNotEmpty)
                                _SectionCard(
                                  title: 'ছোট উদাহরণ',
                                  body: _explanation!.example,
                                  text: text,
                                  muted: muted,
                                  border: border,
                                ),
                              if (_explanation!.difficultWords.isNotEmpty)
                                _SectionCard(
                                  title: 'কঠিন শব্দের সহজ অর্থ',
                                  body: _explanation!.difficultWords
                                      .map((w) => '• ${w.word} — ${w.meaning}')
                                      .join('\n'),
                                  text: text,
                                  muted: muted,
                                  border: border,
                                ),
                              if (_explanation!.modelUsed.isNotEmpty)
                                Text(
                                  'Source: ${_explanation!.modelUsed}',
                                  style: TextStyle(fontSize: 11, color: muted),
                                ),
                            ],
                          ),
                        ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SectionCard extends StatelessWidget {
  final String title;
  final String body;
  final Color text;
  final Color muted;
  final Color border;

  const _SectionCard({
    required this.title,
    required this.body,
    required this.text,
    required this.muted,
    required this.border,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w700,
              color: muted,
            ),
          ),
          const SizedBox(height: 5),
          SelectableText(
            body,
            style: TextStyle(fontSize: 15, height: 1.5, color: text),
          ),
        ],
      ),
    );
  }
}
