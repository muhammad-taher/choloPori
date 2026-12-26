import 'package:flutter/material.dart';
import '../models/models.dart';
import '../services/ai_service.dart';
import '../services/database_service.dart';
import '../services/newspaper_service.dart';
import '../theme/theme_manager.dart';

Future<void> showNewspaperSheet({
  required BuildContext context,
  required DatabaseService db,
  required UnifiedAiService aiService,
  required DailyStarScraperService scraperService,
  required AppSettings settings,
  required ThemePreset theme,
  required List<NewspaperHeadline> initialHeadlines,
  required String initialScraperLabel,
  required Map<String, NewspaperArticle> articleCache,
  required void Function(List<NewspaperHeadline> headlines, String label)
      onHeadlinesUpdated,
  required void Function(String provider, String model) onScraperConfigChanged,
  required void Function(NewspaperArticle article) onArticleLoaded,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: parseHexColor(theme.chromeBg),
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(18)),
    ),
    builder: (ctx) => FractionallySizedBox(
      heightFactor: 0.92,
      child: _NewspaperSheetBody(
        db: db,
        aiService: aiService,
        scraperService: scraperService,
        settings: settings,
        theme: theme,
        initialHeadlines: initialHeadlines,
        initialScraperLabel: initialScraperLabel,
        articleCache: articleCache,
        onHeadlinesUpdated: onHeadlinesUpdated,
        onScraperConfigChanged: onScraperConfigChanged,
        onArticleLoaded: (article) {
          Navigator.of(ctx).pop();
          onArticleLoaded(article);
        },
        onClose: () => Navigator.of(ctx).pop(),
      ),
    ),
  );
}

class _NewspaperSheetBody extends StatefulWidget {
  final DatabaseService db;
  final UnifiedAiService aiService;
  final DailyStarScraperService scraperService;
  final AppSettings settings;
  final ThemePreset theme;
  final List<NewspaperHeadline> initialHeadlines;
  final String initialScraperLabel;
  final Map<String, NewspaperArticle> articleCache;
  final void Function(List<NewspaperHeadline> headlines, String label)
      onHeadlinesUpdated;
  final void Function(String provider, String model) onScraperConfigChanged;
  final void Function(NewspaperArticle article) onArticleLoaded;
  final VoidCallback onClose;

  const _NewspaperSheetBody({
    required this.db,
    required this.aiService,
    required this.scraperService,
    required this.settings,
    required this.theme,
    required this.initialHeadlines,
    required this.initialScraperLabel,
    required this.articleCache,
    required this.onHeadlinesUpdated,
    required this.onScraperConfigChanged,
    required this.onArticleLoaded,
    required this.onClose,
  });

  @override
  State<_NewspaperSheetBody> createState() => _NewspaperSheetBodyState();
}

class _NewspaperSheetBodyState extends State<_NewspaperSheetBody> {
  final TextEditingController _searchCtrl = TextEditingController();
  late List<NewspaperHeadline> _allHeadlines;
  late String _scraperLabel;
  String _categoryFilter = 'All Sections';
  bool _loadingHeadlines = false;
  bool _loadingArticle = false;
  String _loadingArticleTitle = '';
  String? _errorMsg;
  bool _fetchedLiveGemini = false;

  late String _scraperProvider;
  late String _scraperModel;

  @override
  void initState() {
    super.initState();
    _allHeadlines = List<NewspaperHeadline>.from(widget.initialHeadlines);
    _scraperLabel = widget.initialScraperLabel;
    _scraperProvider = widget.settings.newspaperAiProvider;
    _scraperModel = widget.settings.newspaperAiModel;
    if (_scraperProvider == 'gemini') {
      _maybeFetchLiveGeminiModels();
    }
    if (_allHeadlines.isEmpty) {
      _fetchHeadlines();
    }
  }

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  List<ModelOption> _catalogFor(String provider) {
    final seen = <String>{};
    final out = <ModelOption>[];
    void addAll(List<ModelOption> src, {bool skipM2m = false}) {
      for (final opt in src) {
        if (skipM2m && opt.id.toLowerCase().contains('m2m100')) continue;
        if (seen.add(opt.id)) out.add(opt);
      }
    }

    if (provider == 'gemini') {
      addAll(widget.aiService.cachedLiveGeminiModels);
      addAll(kSupportedGeminiModels);
    } else if (provider == 'cloudflare') {
      addAll(kSupportedCloudflareModels, skipM2m: true);
      addAll(widget.aiService.cachedLiveCloudflareModels, skipM2m: true);
    }
    return out;
  }

  String _defaultModelFor(String provider) {
    if (provider == 'gemini') return widget.settings.geminiModel;
    if (provider == 'cloudflare') {
      if (widget.settings.cloudflareModel.toLowerCase().contains('m2m100')) {
        return '@cf/meta/llama-3.3-70b-instruct-fp8-fast';
      }
      return widget.settings.cloudflareModel;
    }
    return '';
  }

  Future<void> _maybeFetchLiveGeminiModels() async {
    if (_fetchedLiveGemini ||
        widget.aiService.cachedLiveGeminiModels.isNotEmpty) {
      return;
    }
    _fetchedLiveGemini = true;
    try {
      await widget.aiService.fetchAvailableGeminiModels();
      if (mounted) setState(() {});
    } catch (_) {}
  }

  Future<void> _updateScraperConfig(String provider, String model) async {
    final cleanModel =
        (provider == 'auto' || provider == 'none') ? '' : model.trim();
    setState(() {
      _scraperProvider = provider;
      _scraperModel = cleanModel;
    });
    widget.settings.newspaperAiProvider = provider;
    widget.settings.newspaperAiModel = cleanModel;
    widget.scraperService.configureAi(provider, cleanModel);
    widget.articleCache.clear();
    await widget.db.saveSettings(widget.settings);
    widget.onScraperConfigChanged(provider, cleanModel);
    if (provider == 'gemini') {
      _maybeFetchLiveGeminiModels();
    }
  }

  Future<void> _fetchHeadlines() async {
    setState(() {
      _loadingHeadlines = true;
      _errorMsg = null;
    });
    try {
      final (headlines, label) =
          await widget.scraperService.fetchTodaysHeadlines(
        settings: widget.settings,
        useAi: true,
      );
      if (!mounted) return;
      setState(() {
        _allHeadlines = headlines;
        _scraperLabel = label;
        _loadingHeadlines = false;
        final cats = _availableCategories();
        if (!cats.contains(_categoryFilter)) {
          _categoryFilter = 'All Sections';
        }
      });
      widget.onHeadlinesUpdated(headlines, label);
    } catch (exc) {
      if (!mounted) return;
      setState(() {
        _loadingHeadlines = false;
        _errorMsg = exc.toString();
      });
    }
  }

  Future<void> _openArticle(NewspaperHeadline headline) async {
    final cached = widget.articleCache[headline.url];
    if (cached != null) {
      widget.onArticleLoaded(cached);
      return;
    }
    setState(() {
      _loadingArticle = true;
      _loadingArticleTitle = headline.headline;
      _errorMsg = null;
    });
    try {
      final article = await widget.scraperService.fetchArticle(
        headline: headline,
        settings: widget.settings,
        useAi: true,
      );
      widget.articleCache[headline.url] = article;
      if (!mounted) return;
      setState(() => _loadingArticle = false);
      widget.onArticleLoaded(article);
    } catch (exc) {
      if (!mounted) return;
      setState(() {
        _loadingArticle = false;
        _errorMsg = exc.toString();
      });
    }
  }

  List<String> _availableCategories() {
    final set = _allHeadlines
        .map((h) => h.category.trim())
        .where((c) => c.isNotEmpty)
        .toSet()
        .toList()
      ..sort();
    return ['All Sections', ...set];
  }

  List<NewspaperHeadline> _filteredHeadlines() {
    final q = _searchCtrl.text.trim().toLowerCase();
    return _allHeadlines.where((h) {
      final catOk =
          _categoryFilter == 'All Sections' || h.category == _categoryFilter;
      final qOk = q.isEmpty ||
          h.headline.toLowerCase().contains(q) ||
          h.category.toLowerCase().contains(q) ||
          h.summary.toLowerCase().contains(q);
      return catOk && qOk;
    }).toList();
  }

  @override
  Widget build(BuildContext context) {
    final preset = widget.theme;
    final surface = parseHexColor(preset.chromeSurface);
    final surfaceAlt = parseHexColor(preset.chromeSurfaceAlt);
    final border = parseHexColor(preset.chromeBorder);
    final textCol = parseHexColor(preset.chromeText);
    final muted = parseHexColor(preset.chromeMutedText);
    final accent = parseHexColor(preset.accentColor);
    final accentText = parseHexColor(preset.accentText);

    final categories = _availableCategories();
    final filtered = _filteredHeadlines();
    final catalog = _catalogFor(_scraperProvider);
    var activeModel = _scraperModel.trim();
    if (_scraperProvider != 'auto' && _scraperProvider != 'none') {
      if (activeModel.isEmpty) {
        activeModel = _defaultModelFor(_scraperProvider);
      }
      if (activeModel.isNotEmpty &&
          !catalog.any((opt) => opt.id == activeModel)) {
        catalog.insert(0, ModelOption(activeModel, activeModel));
      } else if (activeModel.isEmpty && catalog.isNotEmpty) {
        activeModel = catalog.first.id;
      }
    }

    final shortLabel = _scraperLabel.length > 26
        ? (_scraperLabel.contains('AI') ? 'AI' : '')
        : _scraperLabel;

    return Column(
      children: [
        // Drag handle
        Padding(
          padding: const EdgeInsets.only(top: 8, bottom: 2),
          child: Container(
            width: 40,
            height: 4,
            decoration: BoxDecoration(
              color: border,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
        ),
        // Header bar
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
          decoration: BoxDecoration(
            color: surface,
            border: Border(bottom: BorderSide(color: border)),
          ),
          child: Row(
            children: [
              Icon(Icons.newspaper_rounded, color: accent, size: 22),
              const SizedBox(width: 8),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'THE DAILY STAR',
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w800,
                        letterSpacing: 0.8,
                        color: textCol,
                      ),
                    ),
                    Text(
                      "Today's News",
                      style: TextStyle(fontSize: 11, color: muted),
                    ),
                  ],
                ),
              ),
              IconButton(
                onPressed: _loadingHeadlines ? null : _fetchHeadlines,
                tooltip: 'Refresh headlines',
                icon: const Icon(Icons.refresh_rounded, size: 21),
                color: textCol,
              ),
              IconButton(
                onPressed: widget.onClose,
                tooltip: 'Close',
                icon: const Icon(Icons.close_rounded, size: 21),
                color: textCol,
              ),
            ],
          ),
        ),
        // Separate Scraper AI selector + filters
        Container(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
          decoration: BoxDecoration(
            color: surface,
            border: Border(bottom: BorderSide(color: border)),
          ),
          child: Column(
            children: [
              Row(
                children: [
                  Text(
                    'Scraper AI:',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      color: muted,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: DropdownButtonFormField<String>(
                      value: _scraperProvider,
                      isExpanded: true,
                      isDense: true,
                      decoration: const InputDecoration(
                        isDense: true,
                        contentPadding:
                            EdgeInsets.symmetric(horizontal: 10, vertical: 7),
                        border: OutlineInputBorder(),
                      ),
                      items: const [
                        DropdownMenuItem(
                          value: 'auto',
                          child: Text('Auto (Active AI)',
                              overflow: TextOverflow.ellipsis),
                        ),
                        DropdownMenuItem(
                          value: 'gemini',
                          child: Text('Gemini', overflow: TextOverflow.ellipsis),
                        ),
                        DropdownMenuItem(
                          value: 'cloudflare',
                          child: Text('Cloudflare AI',
                              overflow: TextOverflow.ellipsis),
                        ),
                        DropdownMenuItem(
                          value: 'none',
                          child: Text('No AI (Fast Parser)',
                              overflow: TextOverflow.ellipsis),
                        ),
                      ],
                      onChanged: (prov) {
                        if (prov == null || prov == _scraperProvider) return;
                        final defModel = _defaultModelFor(prov);
                        _updateScraperConfig(prov, defModel);
                      },
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              if (_scraperProvider == 'auto' || _scraperProvider == 'none')
                Container(
                  width: double.infinity,
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
                  decoration: BoxDecoration(
                    color: surfaceAlt,
                    borderRadius: BorderRadius.circular(6),
                    border: Border.all(color: border),
                  ),
                  child: Text(
                    _scraperProvider == 'auto'
                        ? 'Uses active translation AI (or Adaptive Parser if none configured).'
                        : 'Adaptive HTML parser only — fastest, zero API usage.',
                    style: TextStyle(fontSize: 11.5, color: muted),
                  ),
                )
              else
                DropdownButtonFormField<String>(
                  key: ValueKey('news_model_$_scraperProvider'),
                  value: activeModel.isNotEmpty ? activeModel : null,
                  isExpanded: true,
                  isDense: true,
                  decoration: const InputDecoration(
                    isDense: true,
                    contentPadding:
                        EdgeInsets.symmetric(horizontal: 10, vertical: 7),
                    border: OutlineInputBorder(),
                  ),
                  items: catalog.map((opt) {
                    final shortDesc = opt.description.split('—').first.trim();
                    return DropdownMenuItem(
                      value: opt.id,
                      child: Text(
                        '$shortDesc (${opt.id})',
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontSize: 12),
                      ),
                    );
                  }).toList(),
                  onChanged: (mid) {
                    if (mid == null || mid == _scraperModel) return;
                    _updateScraperConfig(_scraperProvider, mid);
                  },
                ),
              const SizedBox(height: 8),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _searchCtrl,
                      decoration: InputDecoration(
                        isDense: true,
                        hintText: 'Filter headlines...',
                        prefixIcon: const Icon(Icons.search, size: 18),
                        suffixIcon: _searchCtrl.text.isEmpty
                            ? null
                            : IconButton(
                                icon: const Icon(Icons.clear, size: 16),
                                onPressed: () {
                                  _searchCtrl.clear();
                                  setState(() {});
                                },
                              ),
                        border: const OutlineInputBorder(),
                        contentPadding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 8,
                        ),
                      ),
                      onChanged: (_) => setState(() {}),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Flexible(
                    child: DropdownButtonFormField<String>(
                      value: categories.contains(_categoryFilter)
                          ? _categoryFilter
                          : 'All Sections',
                      isExpanded: true,
                      isDense: true,
                      decoration: const InputDecoration(
                        isDense: true,
                        contentPadding:
                            EdgeInsets.symmetric(horizontal: 8, vertical: 8),
                        border: OutlineInputBorder(),
                      ),
                      items: categories
                          .map(
                            (c) => DropdownMenuItem(
                              value: c,
                              child: Text(
                                c,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(fontSize: 12),
                              ),
                            ),
                          )
                          .toList(),
                      onChanged: (val) {
                        if (val != null) setState(() => _categoryFilter = val);
                      },
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 4),
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  '${filtered.length} stories${shortLabel.isNotEmpty ? ' • $shortLabel' : ''}',
                  style: TextStyle(fontSize: 11, color: muted),
                ),
              ),
            ],
          ),
        ),
        if (_loadingArticle)
          Container(
            width: double.infinity,
            color: surfaceAlt,
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Scraping article & photos: $_loadingArticleTitle',
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: textCol,
                  ),
                ),
                const SizedBox(height: 5),
                const LinearProgressIndicator(minHeight: 3),
              ],
            ),
          ),
        // Body list
        Expanded(
          child: _loadingHeadlines
              ? Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const CircularProgressIndicator(),
                      const SizedBox(height: 12),
                      Text(
                        "Scraping today's headlines from The Daily Star...",
                        style: TextStyle(color: muted, fontSize: 13),
                      ),
                    ],
                  ),
                )
              : (_errorMsg != null && _allHeadlines.isEmpty)
                  ? Center(
                      child: Padding(
                        padding: const EdgeInsets.all(24),
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text(
                              _errorMsg!,
                              textAlign: TextAlign.center,
                              style: TextStyle(color: textCol, fontSize: 13),
                            ),
                            const SizedBox(height: 12),
                            FilledButton.icon(
                              onPressed: _fetchHeadlines,
                              icon: const Icon(Icons.refresh),
                              label: const Text('Retry'),
                            ),
                          ],
                        ),
                      ),
                    )
                  : filtered.isEmpty
                      ? Center(
                          child: Text(
                            _allHeadlines.isEmpty
                                ? 'No headlines available. Tap Refresh to try again.'
                                : 'No matching headlines found.',
                            style: TextStyle(color: muted, fontSize: 13),
                          ),
                        )
                      : ListView.separated(
                          cacheExtent: 600,
                          padding: const EdgeInsets.all(10),
                          itemCount: filtered.length,
                          separatorBuilder: (_, __) =>
                              const SizedBox(height: 8),
                          itemBuilder: (_, idx) {
                            final item = filtered[idx];
                            return Material(
                              color: surface,
                              borderRadius: BorderRadius.circular(10),
                              child: InkWell(
                                borderRadius: BorderRadius.circular(10),
                                onTap: _loadingArticle
                                    ? null
                                    : () => _openArticle(item),
                                child: Container(
                                  padding: const EdgeInsets.all(12),
                                  decoration: BoxDecoration(
                                    borderRadius: BorderRadius.circular(10),
                                    border: Border.all(color: border),
                                  ),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Row(
                                        children: [
                                          Container(
                                            padding: const EdgeInsets.symmetric(
                                              horizontal: 6,
                                              vertical: 2,
                                            ),
                                            decoration: BoxDecoration(
                                              color: accent,
                                              borderRadius:
                                                  BorderRadius.circular(4),
                                            ),
                                            child: Text(
                                              item.category.isNotEmpty
                                                  ? item.category
                                                  : 'Top News',
                                              style: TextStyle(
                                                color: accentText,
                                                fontSize: 10,
                                                fontWeight: FontWeight.w700,
                                              ),
                                            ),
                                          ),
                                          const Spacer(),
                                          if (item.publishedTime.isNotEmpty)
                                            Text(
                                              item.publishedTime.length > 22
                                                  ? item.publishedTime
                                                      .substring(0, 22)
                                                  : item.publishedTime,
                                              style: TextStyle(
                                                fontSize: 10,
                                                color: muted,
                                              ),
                                            ),
                                        ],
                                      ),
                                      const SizedBox(height: 6),
                                      Text(
                                        item.headline,
                                        softWrap: true,
                                        style: TextStyle(
                                          fontSize: 14,
                                          fontWeight: FontWeight.w600,
                                          height: 1.32,
                                          color: textCol,
                                        ),
                                      ),
                                      if (item.summary.trim().isNotEmpty) ...[
                                        const SizedBox(height: 4),
                                        Text(
                                          item.summary.trim(),
                                          softWrap: true,
                                          style: TextStyle(
                                            fontSize: 12,
                                            height: 1.3,
                                            color: muted,
                                          ),
                                        ),
                                      ],
                                    ],
                                  ),
                                ),
                              ),
                            );
                          },
                        ),
        ),
        if (_errorMsg != null && _allHeadlines.isNotEmpty)
          Container(
            width: double.infinity,
            color: const Color(0xFFFEF2F2),
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
            child: Text(
              _errorMsg!,
              style: const TextStyle(fontSize: 11.5, color: Color(0xFF991B1B)),
            ),
          ),
      ],
    );
  }
}
