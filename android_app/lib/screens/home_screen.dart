import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:share_plus/share_plus.dart';
import '../models/models.dart';
import '../services/ai_service.dart';
import '../services/alignment_engine.dart';
import '../services/database_service.dart';
import '../services/newspaper_service.dart';
import '../services/ocr_service.dart';
import '../services/voice_service.dart';
import '../services/word_lookup_service.dart';
import '../theme/theme_manager.dart';
import '../widgets/bangla_panel.dart';
import '../widgets/explanation_sheet.dart';
import '../widgets/history_sheet.dart';
import '../widgets/newspaper_sheet.dart';
import '../widgets/touchable_english_panel.dart';
import '../widgets/word_details_panel.dart';
import 'settings_screen.dart';

class HomeScreen extends StatefulWidget {
  final DatabaseService db;
  final AppSettings initialSettings;
  final void Function(AppSettings settings) onSettingsUpdated;

  const HomeScreen({
    super.key,
    required this.db,
    required this.initialSettings,
    required this.onSettingsUpdated,
  });

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late AppSettings _settings;
  late UnifiedAiService _aiService;
  late DailyStarScraperService _newspaperService;
  late WordLookupService _wordLookupService;
  final OcrService _ocrService = OcrService();
  final VoiceService _voiceService = VoiceService();

  final TextEditingController _englishCtrl = TextEditingController();
  final TextEditingController _searchCtrl = TextEditingController();

  TranslationDocument? _currentDoc;
  AlignmentLookupIndex _alignmentIndex = AlignmentLookupIndex(null);
  bool _translationDirty = false;
  bool _settingProgrammatically = false;

  bool _translating = false;
  bool _busyOther = false;
  CancelToken? _translateCancelToken;
  int _translateSeq = 0;
  String _loadingMessage = '';

  List<NewspaperHeadline> _cachedHeadlines = [];
  String _cachedHeadlinesScraper = '';
  final Map<String, NewspaperArticle> _newspaperArticleCache = {};
  List<String> _inlineImageUrls = const [];
  List<String> _inlineImageCaptions = const [];
  int _articleHeadlineLen = 0;
  int? _articleMetaStart;
  int? _articleMetaEnd;
  bool _voiceActive = false;
  String _statusBarText = 'Ready — paste or scan English text, then tap Translate.';
  String _alignmentBadge = 'Not translated';
  int _wordCount = 0;

  int? _enHighlightStart;
  int? _enHighlightEnd;
  int? _bnHighlightStart;
  int? _bnHighlightEnd;
  int _highlightNonce = 0;
  bool _bnSentenceFallback = false;

  WordLookupResult? _detailsResult;
  String? _detailsLoadingWord;
  String? _detailsGrammarHint;
  int _lookupSeq = 0;
  int _lastVoiceMatchPos = -1;
  String _lastVoiceMatchWord = '';
  DateTime _lastVoiceMatchTime = DateTime.fromMillisecondsSinceEpoch(0);

  bool _showSearch = false;
  String _searchTarget = 'english';
  List<(int, int)> _searchMatches = [];
  int _activeSearchIdx = 0;

  Timer? _autoTranslateTimer;
  Timer? _saveMetaTimer;
  Timer? _wordCountTimer;

  @override
  void initState() {
    super.initState();
    _settings = widget.initialSettings;
    _aiService = UnifiedAiService(widget.db);
    _newspaperService = DailyStarScraperService(
      aiService: _aiService,
      aiProvider: _settings.newspaperAiProvider,
      aiModel: _settings.newspaperAiModel,
    );
    _wordLookupService = WordLookupService(widget.db);
    _englishCtrl.addListener(_onEnglishTextEdited);
    _restoreLastWorkspace();
  }

  @override
  void dispose() {
    _autoTranslateTimer?.cancel();
    _saveMetaTimer?.cancel();
    _wordCountTimer?.cancel();
    _translateCancelToken?.cancel();
    _voiceService.stop();
    _englishCtrl.dispose();
    _searchCtrl.dispose();
    super.dispose();
  }

  Future<void> _restoreLastWorkspace() async {
    final raw = await widget.db.getMeta('last_workspace');
    if (raw != null && raw.isNotEmpty) {
      try {
        final decoded = jsonDecode(raw);
        if (decoded is Map<String, dynamic>) {
          final src = decoded['source_text']?.toString() ?? '';
          final bn = decoded['translated_text']?.toString() ?? '';
          final docJson = decoded['document_json']?.toString() ?? '';
          _restoreSavedWorkspace(src, bn, docJson);
          return;
        }
      } catch (_) {}
    }
    await _loadSampleArticle();
  }

  void _writeWorkspaceMetaNow() {
    final payload = jsonEncode({
      'source_text': _englishCtrl.text,
      'translated_text': _currentDoc?.translatedText ?? '',
      'document_json': (_currentDoc != null && !_translationDirty)
          ? _currentDoc!.toJsonString()
          : '',
    });
    widget.db.setMeta('last_workspace', payload);
  }

  void _saveWorkspaceMeta({bool immediate = false}) {
    _saveMetaTimer?.cancel();
    if (immediate) {
      _writeWorkspaceMetaNow();
      return;
    }
    _saveMetaTimer = Timer(
      const Duration(milliseconds: 600),
      () {
        if (mounted) _writeWorkspaceMetaNow();
      },
    );
  }

  void _clearInlineArticleMeta() {
    _inlineImageUrls = const [];
    _inlineImageCaptions = const [];
    _articleHeadlineLen = 0;
    _articleMetaStart = null;
    _articleMetaEnd = null;
  }

  int _countWords(String text) {
    return RegExp(r'\b\w+\b').allMatches(text.replaceAll('\uFFFC', ' ')).length;
  }

  void _onEnglishTextEdited() {
    if (_settingProgrammatically) return;
    final currentObjCount = '\uFFFC'.allMatches(_englishCtrl.text).length;
    final objChanged = _inlineImageUrls.isNotEmpty &&
        currentObjCount != _inlineImageUrls.length;
    final needsStateUpdate = !_translationDirty ||
        objChanged ||
        _enHighlightStart != null ||
        _enHighlightEnd != null ||
        _bnHighlightStart != null ||
        _bnHighlightEnd != null ||
        (_currentDoc != null && _alignmentBadge != 'Edited (re-translate)');
    if (needsStateUpdate) {
      setState(() {
        _translationDirty = true;
        if (objChanged) {
          _clearInlineArticleMeta();
        }
        _enHighlightStart = null;
        _enHighlightEnd = null;
        _bnHighlightStart = null;
        _bnHighlightEnd = null;
        if (_currentDoc != null) {
          _alignmentBadge = 'Edited (re-translate)';
        }
      });
    }
    _wordCountTimer?.cancel();
    _wordCountTimer = Timer(const Duration(milliseconds: 160), () {
      if (!mounted) return;
      final words = _countWords(_englishCtrl.text);
      if (words != _wordCount) {
        setState(() => _wordCount = words);
      }
    });
    _saveWorkspaceMeta();
    if (_settings.autoTranslate &&
        !_translating &&
        _englishCtrl.text.replaceAll('\uFFFC', '').trim().isNotEmpty) {
      _autoTranslateTimer?.cancel();
      _autoTranslateTimer = Timer(
        Duration(milliseconds: _settings.autoTranslateDelayMs),
        _translateCurrentText,
      );
    }
  }

  Future<void> _loadSampleArticle() async {
    _stopTranslation(silent: true);
    String sample;
    try {
      sample = await rootBundle.loadString('assets/sample_article.txt');
    } catch (_) {
      sample =
          'Reading well-crafted journalism every morning is one of the most rewarding ways to expand your vocabulary.\n\n'
          'When you encounter unfamiliar idioms in context, try to understand the whole sentence before checking individual meanings.';
    }
    _settingProgrammatically = true;
    _englishCtrl.text = sample;
    _settingProgrammatically = false;
    setState(() {
      _clearInlineArticleMeta();
      _currentDoc = null;
      _alignmentIndex = AlignmentLookupIndex(null);
      _translationDirty = false;
      _wordCount = _countWords(sample);
      _alignmentBadge = 'Not translated';
      _enHighlightStart = null;
      _enHighlightEnd = null;
      _bnHighlightStart = null;
      _bnHighlightEnd = null;
      _statusBarText = 'Sample article loaded — tap Translate.';
    });
    _saveWorkspaceMeta();
  }

  void _restoreSavedWorkspace(
    String sourceText,
    String translatedText,
    String docJson,
  ) {
    _stopTranslation(silent: true);
    TranslationDocument? doc;
    if (docJson.trim().isNotEmpty) {
      try {
        final decoded = jsonDecode(docJson);
        if (decoded is Map<String, dynamic>) {
          doc = TranslationDocument.fromJson(decoded);
        }
      } catch (_) {}
    }
    // Preserve exact character offsets for alignments while removing tofu glyphs
    final cleanSrc = sourceText.replaceAll('\uFFFC', ' ');
    if (doc != null && doc.sourceText.contains('\uFFFC')) {
      doc = TranslationDocument(
        sourceText: doc.sourceText.replaceAll('\uFFFC', ' '),
        translatedText: doc.translatedText,
        sentences: doc.sentences,
        modelUsed: doc.modelUsed,
        alignmentWarnings: doc.alignmentWarnings,
        createdAt: doc.createdAt,
      );
    }
    _settingProgrammatically = true;
    _englishCtrl.text = doc?.sourceText ?? cleanSrc;
    _settingProgrammatically = false;
    setState(() {
      _clearInlineArticleMeta();
      _currentDoc = doc ??
          (translatedText.isNotEmpty
              ? TranslationDocument(
                  sourceText: cleanSrc,
                  translatedText: translatedText,
                  sentences: const [],
                )
              : null);
      _alignmentIndex = AlignmentLookupIndex(doc);
      _translationDirty = false;
      _wordCount = _countWords(cleanSrc);
      _alignmentBadge = doc != null
          ? 'Aligned (${doc.sentences.length} sentences)'
          : 'Loaded';
      _enHighlightStart = null;
      _enHighlightEnd = null;
      _bnHighlightStart = null;
      _bnHighlightEnd = null;
      _statusBarText = 'Loaded workspace. Touch words in Read Mode!';
    });
    unawaited(_wordLookupService.prefetchWordsForText(cleanSrc));
  }

  void _stopTranslation({bool silent = false}) {
    if (!_translating) return;
    _translateSeq++;
    final token = _translateCancelToken;
    _translateCancelToken = null;
    token?.cancel();
    if (mounted) {
      setState(() {
        _translating = false;
        if (!silent) {
          _statusBarText = 'Translation stopped.';
        }
      });
    } else {
      _translating = false;
    }
  }

  Future<void> _translateCurrentText() async {
    if (_translating) {
      _stopTranslation();
      return;
    }
    final source = _englishCtrl.text.replaceAll('\uFFFC', '').trim();
    if (source.isEmpty) return;

    final seq = ++_translateSeq;
    final token = CancelToken();
    _translateCancelToken = token;

    setState(() {
      _translating = true;
      _loadingMessage = 'Translating (${_settings.aiProvider})...';
    });

    unawaited(_wordLookupService.prefetchWordsForText(source));

    try {
      final doc = await _aiService.translateAndAlign(
        englishText: _englishCtrl.text,
        settings: _settings,
        cancelToken: token,
        onProgress: (done, total) {
          if (!mounted || seq != _translateSeq || token.isCancelled) return;
          setState(() {
            _loadingMessage = 'Translating sentence $done of $total...';
          });
        },
      );
      if (!mounted || seq != _translateSeq || token.isCancelled) return;
      await widget.db.addHistory(doc);
      if (!mounted || seq != _translateSeq || token.isCancelled) return;
      setState(() {
        _currentDoc = doc;
        _alignmentIndex = AlignmentLookupIndex(doc);
        _translationDirty = false;
        _translating = false;
        _translateCancelToken = null;
        _alignmentBadge =
            'Aligned (${doc.sentences.length} sentences • ${doc.modelUsed})';
        _statusBarText = _settings.readModeEnabled
            ? 'Translated — touch any English word to highlight!'
            : 'Translation ready!';
      });
      _saveWorkspaceMeta(immediate: true);
    } on TranslationCancelledException {
      if (!mounted || seq != _translateSeq) return;
      setState(() {
        _translating = false;
        _translateCancelToken = null;
      });
    } catch (exc) {
      if (!mounted || seq != _translateSeq || token.isCancelled) return;
      setState(() {
        _translating = false;
        _translateCancelToken = null;
      });
      _showMessage(exc.toString());
    }
  }

  void _openNewspaperMode() {
    final preset =
        kThemePresets[_settings.themeName] ?? kThemePresets['Newspaper']!;
    showNewspaperSheet(
      context: context,
      db: widget.db,
      aiService: _aiService,
      scraperService: _newspaperService,
      settings: _settings,
      theme: preset,
      initialHeadlines: _cachedHeadlines,
      initialScraperLabel: _cachedHeadlinesScraper,
      articleCache: _newspaperArticleCache,
      onHeadlinesUpdated: (headlines, label) {
        _cachedHeadlines = headlines;
        _cachedHeadlinesScraper = label;
      },
      onScraperConfigChanged: (provider, model) {
        setState(() {
          _settings.newspaperAiProvider = provider;
          _settings.newspaperAiModel = model;
          _statusBarText = provider == 'auto'
              ? 'Newspaper scraper set to Auto (Active AI).'
              : provider == 'none'
                  ? 'Newspaper scraper set to No AI (Fast Parser).'
                  : 'Newspaper scraper set to $provider ($model).';
        });
        widget.onSettingsUpdated(_settings);
      },
      onArticleLoaded: _loadNewspaperArticle,
    );
  }

  void _loadNewspaperArticle(NewspaperArticle article) {
    _stopTranslation(silent: true);
    final payload = article.buildEditorPayload();
    _settingProgrammatically = true;
    _englishCtrl.text = payload.text;
    _settingProgrammatically = false;
    setState(() {
      _currentDoc = null;
      _alignmentIndex = AlignmentLookupIndex(null);
      _translationDirty = false;
      _inlineImageUrls = payload.imageUrls;
      _inlineImageCaptions = payload.imageCaptions;
      _articleHeadlineLen = payload.headlineLength;
      _articleMetaStart = payload.metaStart;
      _articleMetaEnd = payload.metaEnd;
      _settings.readModeEnabled = true;
      _wordCount = _countWords(payload.text);
      _enHighlightStart = null;
      _enHighlightEnd = null;
      _bnHighlightStart = null;
      _bnHighlightEnd = null;
      final photoNote = payload.imageUrls.isNotEmpty
          ? ' • ${payload.imageUrls.length} photo(s)'
          : '';
      _alignmentBadge = 'Daily Star loaded$photoNote — tap Translate';
      _statusBarText =
          'Loaded via ${article.scraperUsed.isNotEmpty ? article.scraperUsed : "Adaptive Parser"}$photoNote — tap Translate.';
    });
    unawaited(widget.db.saveSettings(_settings));
    widget.onSettingsUpdated(_settings);
    _saveWorkspaceMeta(immediate: true);
    unawaited(
      _wordLookupService.prefetchWordsForText(
        payload.text.replaceAll('\uFFFC', ' '),
      ),
    );
  }

  Future<void> _inspectEnglishAtOffset(
    int charPos, {
    String statusPrefix = '',
  }) async {
    final text = _englishCtrl.text;
    final bounds = extractEnglishWordBounds(text, charPos);
    if (bounds == null) {
      setState(() {
        _enHighlightStart = null;
        _enHighlightEnd = null;
        _bnHighlightStart = null;
        _bnHighlightEnd = null;
      });
      return;
    }

    final seq = ++_lookupSeq;
    final (wStart, wEnd) = bounds;
    final touchedWord = text.substring(wStart, wEnd);

    // 0ms synchronous cache hit avoids SQLite delay during rapid word tapping
    final syncCached = _wordLookupService.getCachedSync(touchedWord);
    final syncMeanings =
        (syncCached != null && syncCached.banglaMeaning.isNotEmpty)
            ? [syncCached.banglaMeaning, ...syncCached.extraMeanings]
            : null;

    int? bnStart;
    int? bnEnd;
    var bnFallback = false;
    var preview = '';

    if (_alignmentIndex.isReady && !_translationDirty) {
      final match = _alignmentIndex.lookupAtEnglishPos(
        text,
        charPos,
        wordMeanings: syncMeanings,
      );
      if (match != null) {
        bnStart = match.bnStart;
        bnEnd = match.bnEnd;
        bnFallback = match.isSentenceFallback;
        preview = match.bnMatchedText;
      }
    }

    setState(() {
      _highlightNonce++;
      _enHighlightStart = wStart;
      _enHighlightEnd = wEnd;
      _bnHighlightStart = bnStart;
      _bnHighlightEnd = bnEnd;
      _bnSentenceFallback = bnFallback;
      if (preview.isNotEmpty) {
        final shortPrev =
            preview.length > 75 ? '${preview.substring(0, 72)}...' : preview;
        _statusBarText = '$statusPrefix"$touchedWord" -> $shortPrev';
      } else {
        _statusBarText = '${statusPrefix}Word: "$touchedWord"';
      }
      if (syncCached != null) {
        _detailsResult = syncCached;
        _detailsLoadingWord = null;
        _detailsGrammarHint = null;
      } else {
        _detailsResult = null;
        _detailsLoadingWord = touchedWord;
        _detailsGrammarHint = classifyGrammaticalIdentity(touchedWord);
      }
    });

    if (syncCached == null) {
      final lookedUp = await _wordLookupService.lookupWord(touchedWord);
      if (!mounted || seq != _lookupSeq) return;

      // Refine Bangla phrase highlight once SQLite/Google Translate meaning arrives
      int? refinedStart = _bnHighlightStart;
      int? refinedEnd = _bnHighlightEnd;
      var refinedFallback = _bnSentenceFallback;
      var refinedPrev = '';
      if (_alignmentIndex.isReady &&
          !_translationDirty &&
          lookedUp.banglaMeaning.isNotEmpty) {
        final refined = _alignmentIndex.lookupAtEnglishPos(
          text,
          charPos,
          wordMeanings: [lookedUp.banglaMeaning, ...lookedUp.extraMeanings],
        );
        if (refined != null) {
          refinedStart = refined.bnStart;
          refinedEnd = refined.bnEnd;
          refinedFallback = refined.isSentenceFallback;
          refinedPrev = refined.bnMatchedText;
        }
      }

      setState(() {
        _detailsResult = lookedUp;
        _detailsLoadingWord = null;
        _detailsGrammarHint = null;
        if (refinedStart != null && refinedEnd != null) {
          _bnHighlightStart = refinedStart;
          _bnHighlightEnd = refinedEnd;
          _bnSentenceFallback = refinedFallback;
          if (refinedPrev.isNotEmpty) {
            final shortPrev = refinedPrev.length > 75
                ? '${refinedPrev.substring(0, 72)}...'
                : refinedPrev;
            _statusBarText = '$statusPrefix"$touchedWord" -> $shortPrev';
          }
        }
      });
    }
  }

  Future<void> _toggleVoiceMode() async {
    if (_voiceActive) {
      await _voiceService.stop();
      if (!mounted) return;
      setState(() {
        _voiceActive = false;
        _statusBarText = 'Voice Mode disabled.';
      });
      return;
    }

    setState(() {
      _voiceActive = true;
      _statusBarText = 'Starting Voice Mode...';
    });

    unawaited(_wordLookupService.prefetchWordsForText(_englishCtrl.text));

    await _voiceService.start(
      onReady: () {
        if (!mounted) return;
        setState(() {
          _statusBarText =
              'Voice listening — say any visible English word out loud.';
        });
      },
      onWords: (words, _) {
        if (!mounted || !_voiceActive || words.isEmpty) return;
        final text = _englishCtrl.text;
        final anchor = _enHighlightStart;
        final match = findSpokenWordMatch(text, words, anchorPos: anchor);
        if (match == null) {
          setState(() {
            _statusBarText =
                'Voice heard: "${words.last}" (not found in English text)';
          });
          return;
        }
        final now = DateTime.now();
        if (match.word.toLowerCase() == _lastVoiceMatchWord &&
            match.start == _lastVoiceMatchPos &&
            now.difference(_lastVoiceMatchTime).inMilliseconds < 1400) {
          return;
        }
        _lastVoiceMatchWord = match.word.toLowerCase();
        _lastVoiceMatchPos = match.start;
        _lastVoiceMatchTime = now;
        unawaited(_inspectEnglishAtOffset(match.start, statusPrefix: 'Voice: '));
      },
      onStatus: (status) {
        if (!mounted || !_voiceActive) return;
        setState(() => _statusBarText = status);
      },
      onError: (err) {
        if (!mounted) return;
        setState(() {
          _voiceActive = false;
          _statusBarText = 'Voice Mode stopped.';
        });
        _showMessage(err);
      },
    );
  }

  Future<void> _pickImageForOcr() async {
    final theme = kThemePresets[_settings.themeName] ?? kThemePresets['Newspaper']!;
    final source = await showModalBottomSheet<ImageSource>(
      context: context,
      backgroundColor: parseHexColor(theme.chromeSurface),
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.camera_alt_outlined),
              title: const Text('Take Photo with Camera (OCR)'),
              onTap: () => Navigator.of(ctx).pop(ImageSource.camera),
            ),
            ListTile(
              leading: const Icon(Icons.photo_library_outlined),
              title: const Text('Choose Image from Gallery (OCR)'),
              onTap: () => Navigator.of(ctx).pop(ImageSource.gallery),
            ),
          ],
        ),
      ),
    );
    if (source == null) return;

    setState(() {
      _busyOther = true;
      _loadingMessage = 'Extracting English text from image (ML Kit OCR)...';
    });

    try {
      final extracted = await _ocrService.pickAndRecognizeText(source);
      if (!mounted) return;
      setState(() => _busyOther = false);
      if (extracted == null) return;
      _stopTranslation(silent: true);
      _settingProgrammatically = true;
      _englishCtrl.text = extracted;
      _settingProgrammatically = false;
      setState(() {
        _clearInlineArticleMeta();
        _currentDoc = null;
        _alignmentIndex = AlignmentLookupIndex(null);
        _translationDirty = false;
        _wordCount = _countWords(extracted);
        _alignmentBadge = 'OCR loaded';
        _statusBarText = 'Extracted $_wordCount words from image — tap Translate.';
      });
      _saveWorkspaceMeta();
    } catch (exc) {
      if (!mounted) return;
      setState(() => _busyOther = false);
      _showMessage(exc.toString());
    }
  }

  Future<void> _importTxtFile() async {
    try {
      final res = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['txt'],
      );
      if (res == null || res.files.single.path == null) return;
      final content = await File(res.files.single.path!).readAsString();
      if (!mounted) return;
      _stopTranslation(silent: true);
      _settingProgrammatically = true;
      _englishCtrl.text = content;
      _settingProgrammatically = false;
      setState(() {
        _clearInlineArticleMeta();
        _currentDoc = null;
        _alignmentIndex = AlignmentLookupIndex(null);
        _translationDirty = false;
        _wordCount = _countWords(content);
        _alignmentBadge = 'Not translated';
        _statusBarText = 'Imported ${res.files.single.name}.';
      });
      _saveWorkspaceMeta();
    } catch (exc) {
      if (!mounted) return;
      _showMessage('Could not import text file: $exc');
    }
  }

  Future<void> _exportAndShare() async {
    final en = _englishCtrl.text.replaceAll('\uFFFC', '').trim();
    final bn = _currentDoc?.translatedText.trim() ?? '';
    if (en.isEmpty && bn.isEmpty) {
      _showMessage('Nothing to export yet.');
      return;
    }
    final combined = 'ENGLISH:\n$en\n\nBANGLA TRANSLATION:\n$bn';
    await SharePlus.instance.share(
      ShareParams(text: combined, subject: 'CholoPori Bilingual Reading'),
    );
  }

  Future<void> _saveCurrentSession() async {
    final nameCtrl = TextEditingController(
      text: 'Session ${DateTime.now().toLocal().toString().substring(0, 16)}',
    );
    final name = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Save Reading Session'),
        content: TextField(
          controller: nameCtrl,
          decoration: const InputDecoration(labelText: 'Session Name'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(nameCtrl.text.trim()),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    nameCtrl.dispose();
    if (name == null || name.isEmpty) return;
    await widget.db.saveSession(
      name,
      _englishCtrl.text.replaceAll('\uFFFC', ' '),
      _currentDoc?.translatedText ?? '',
      _currentDoc?.toJsonString() ?? '',
    );
    if (!mounted) return;
    setState(() => _statusBarText = 'Saved session "$name".');
  }

  void _clearBoth() {
    _stopTranslation(silent: true);
    _settingProgrammatically = true;
    _englishCtrl.clear();
    _settingProgrammatically = false;
    setState(() {
      _clearInlineArticleMeta();
      _currentDoc = null;
      _alignmentIndex = AlignmentLookupIndex(null);
      _translationDirty = false;
      _wordCount = 0;
      _alignmentBadge = 'Cleared';
      _enHighlightStart = null;
      _enHighlightEnd = null;
      _bnHighlightStart = null;
      _bnHighlightEnd = null;
      _detailsResult = null;
      _detailsLoadingWord = null;
      _statusBarText = 'Cleared English and Bangla panels.';
    });
    _saveWorkspaceMeta();
  }

  void _runSearch(String query) {
    final q = query.trim().toLowerCase();
    final haystack = (_searchTarget == 'english'
            ? _englishCtrl.text
            : (_currentDoc?.translatedText ?? ''))
        .toLowerCase();
    if (q.isEmpty || haystack.isEmpty) {
      setState(() {
        _searchMatches = [];
        _activeSearchIdx = 0;
      });
      return;
    }
    final hits = <(int, int)>[];
    var idx = 0;
    while (true) {
      final found = haystack.indexOf(q, idx);
      if (found == -1) break;
      hits.add((found, found + q.length));
      idx = found + q.length;
    }
    setState(() {
      _searchMatches = hits;
      _activeSearchIdx = 0;
    });
  }

  void _openSettings({int tab = 0}) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => SettingsScreen(
          initialSettings: _settings,
          db: widget.db,
          aiService: _aiService,
          initialTab: tab,
          onSettingsChanged: (updated) {
            setState(() => _settings = updated);
            _newspaperService.configureAi(
              updated.newspaperAiProvider,
              updated.newspaperAiModel,
            );
            widget.onSettingsUpdated(updated);
          },
        ),
      ),
    );
  }

  Future<void> _showQuickThemePicker() async {
    final chosen = await showModalBottomSheet<String>(
      context: context,
      builder: (ctx) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          children: kThemePresets.keys
              .map(
                (name) => ListTile(
                  leading: Icon(
                    _settings.themeName == name
                        ? Icons.radio_button_checked
                        : Icons.radio_button_off,
                  ),
                  title: Text(name),
                  onTap: () => Navigator.of(ctx).pop(name),
                ),
              )
              .toList(),
        ),
      ),
    );
    if (chosen == null) return;
    setState(() => applyThemePreset(_settings, chosen));
    await widget.db.saveSettings(_settings);
    widget.onSettingsUpdated(_settings);
  }

  void _openEasyBangla(String selectedBangla) {
    final theme =
        kThemePresets[_settings.themeName] ?? kThemePresets['Newspaper']!;
    final enContext = _englishCtrl.text.trim();
    final bnContext = _currentDoc?.translatedText ?? '';
    showEasyBanglaSheet(
      context: context,
      selectedText: selectedBangla,
      theme: theme,
      loader: () => _aiService.explainInEasyBangla(
        selectedBangla: selectedBangla,
        settings: _settings,
        banglaContext: bnContext.length > 400 ? bnContext.substring(0, 400) : bnContext,
        englishContext: enContext.length > 400 ? enContext.substring(0, 400) : enContext,
      ),
    );
  }

  void _showMessage(String msg) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(msg), duration: const Duration(seconds: 4)),
    );
  }

  @override
  Widget build(BuildContext context) {
    final preset =
        kThemePresets[_settings.themeName] ?? kThemePresets['Newspaper']!;
    final bg = parseHexColor(preset.chromeBg);
    final surface = parseHexColor(preset.chromeSurface);
    final border = parseHexColor(preset.chromeBorder);
    final text = parseHexColor(preset.chromeText);
    final muted = parseHexColor(preset.chromeMutedText);
    final accent = parseHexColor(preset.accentColor);
    final accentText = parseHexColor(preset.accentText);

    return Scaffold(
      backgroundColor: bg,
      appBar: AppBar(
        backgroundColor: surface,
        foregroundColor: text,
        titleSpacing: 12,
        title: Text(
          'CholoPori',
          style: TextStyle(
            fontSize: 18,
            fontWeight: FontWeight.w800,
            color: text,
          ),
        ),
        actions: [
          // Compact responsive primary actions + 3-dot overflow menu
          _AppBarPillButton(
            label: _translating ? 'Stop' : 'Translate',
            icon: _translating ? Icons.stop_rounded : Icons.translate_rounded,
            active: _translating,
            bg: _translating ? const Color(0xFFDC2626) : accent,
            fg: _translating ? Colors.white : accentText,
            border: _translating ? const Color(0xFFB91C1C) : accent,
            onTap: _translating ? _stopTranslation : _translateCurrentText,
          ),
          const SizedBox(width: 4),
          _AppBarPillButton(
            label: 'Read',
            icon: Icons.touch_app_rounded,
            active: _settings.readModeEnabled,
            bg: _settings.readModeEnabled
                ? const Color(0xFF0F766E)
                : parseHexColor(preset.chromeSurfaceAlt),
            fg: _settings.readModeEnabled ? Colors.white : text,
            border: border,
            onTap: () async {
              setState(
                () => _settings.readModeEnabled = !_settings.readModeEnabled,
              );
              await widget.db.saveSettings(_settings);
              widget.onSettingsUpdated(_settings);
            },
          ),
          const SizedBox(width: 4),
          _AppBarPillButton(
            label: 'Voice',
            icon: _voiceActive ? Icons.mic : Icons.mic_none_rounded,
            active: _voiceActive,
            bg: _voiceActive
                ? const Color(0xFFDC2626)
                : parseHexColor(preset.chromeSurfaceAlt),
            fg: _voiceActive ? Colors.white : text,
            border: border,
            onTap: _toggleVoiceMode,
          ),
          PopupMenuButton<String>(
            icon: Icon(Icons.more_vert_rounded, color: text),
            tooltip: 'More Options',
            onSelected: (value) async {
              switch (value) {
                case 'newspaper':
                  _openNewspaperMode();
                  break;
                case 'history':
                  showHistoryAndSessionsSheet(
                    context: context,
                    db: widget.db,
                    theme: preset,
                    onLoad: _restoreSavedWorkspace,
                  );
                  break;
                case 'ocr':
                  await _pickImageForOcr();
                  break;
                case 'details':
                  setState(
                    () =>
                        _settings.showDetailsPanel = !_settings.showDetailsPanel,
                  );
                  await widget.db.saveSettings(_settings);
                  break;
                case 'find':
                  setState(() => _showSearch = !_showSearch);
                  break;
                case 'rotate_left':
                  setState(
                    () => _settings.rotationTurns =
                        _settings.rotationTurns == 3 ? 0 : 3,
                  );
                  await widget.db.saveSettings(_settings);
                  break;
                case 'rotate_right':
                  setState(
                    () => _settings.rotationTurns =
                        _settings.rotationTurns == 1 ? 0 : 1,
                  );
                  await widget.db.saveSettings(_settings);
                  break;
                case 'theme':
                  await _showQuickThemePicker();
                  break;
                case 'sample':
                  await _loadSampleArticle();
                  break;
                case 'import_txt':
                  await _importTxtFile();
                  break;
                case 'export':
                  await _exportAndShare();
                  break;
                case 'save_session':
                  await _saveCurrentSession();
                  break;
                case 'clear':
                  _clearBoth();
                  break;
                case 'settings':
                  _openSettings(tab: 0);
                  break;
              }
            },
            itemBuilder: (_) => [
              const PopupMenuItem(
                value: 'newspaper',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.newspaper_rounded),
                  title: Text('Newspaper Mode (The Daily Star)'),
                ),
              ),
              const PopupMenuItem(
                value: 'history',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.history),
                  title: Text('History (Past 20) & Sessions'),
                ),
              ),
              const PopupMenuItem(
                value: 'ocr',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.document_scanner_outlined),
                  title: Text('Scan / Upload Image (OCR)'),
                ),
              ),
              PopupMenuItem(
                value: 'details',
                child: ListTile(
                  dense: true,
                  leading: Icon(
                    _settings.showDetailsPanel
                        ? Icons.visibility_off_outlined
                        : Icons.visibility_outlined,
                  ),
                  title: Text(
                    _settings.showDetailsPanel
                        ? 'Hide Word Details Section'
                        : 'Show Word Details Section',
                  ),
                ),
              ),
              const PopupMenuItem(
                value: 'find',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.search),
                  title: Text('Find in Article'),
                ),
              ),
              const PopupMenuDivider(),
              PopupMenuItem(
                value: 'rotate_left',
                child: ListTile(
                  dense: true,
                  leading: const Icon(Icons.rotate_left),
                  title: Text(
                    _settings.rotationTurns == 3
                        ? 'Reset Rotation (0°)'
                        : 'Rotate Left 90° (Bed Mode)',
                  ),
                ),
              ),
              PopupMenuItem(
                value: 'rotate_right',
                child: ListTile(
                  dense: true,
                  leading: const Icon(Icons.rotate_right),
                  title: Text(
                    _settings.rotationTurns == 1
                        ? 'Reset Rotation (0°)'
                        : 'Rotate Right 90° (Bed Mode)',
                  ),
                ),
              ),
              PopupMenuItem(
                value: 'theme',
                child: ListTile(
                  dense: true,
                  leading: const Icon(Icons.palette_outlined),
                  title: Text('Theme (${_settings.themeName})'),
                ),
              ),
              const PopupMenuDivider(),
              const PopupMenuItem(
                value: 'sample',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.article_outlined),
                  title: Text('Load Sample Article'),
                ),
              ),
              const PopupMenuItem(
                value: 'import_txt',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.file_open_outlined),
                  title: Text('Import .txt File'),
                ),
              ),
              const PopupMenuItem(
                value: 'save_session',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.bookmark_add_outlined),
                  title: Text('Save Reading Session'),
                ),
              ),
              const PopupMenuItem(
                value: 'export',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.share_outlined),
                  title: Text('Export & Share'),
                ),
              ),
              const PopupMenuItem(
                value: 'clear',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.clear_all),
                  title: Text('Clear Both Sections'),
                ),
              ),
              const PopupMenuDivider(),
              const PopupMenuItem(
                value: 'settings',
                child: ListTile(
                  dense: true,
                  leading: Icon(Icons.settings_outlined),
                  title: Text('Settings & AI Models'),
                ),
              ),
            ],
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            if (_translating || _busyOther)
              Container(
                color: surface,
                padding:
                    const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      _loadingMessage,
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: text,
                      ),
                    ),
                    const SizedBox(height: 4),
                    const LinearProgressIndicator(minHeight: 3),
                  ],
                ),
              ),
            if (_showSearch)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  color: surface,
                  border: Border(bottom: BorderSide(color: border)),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _searchCtrl,
                        decoration: const InputDecoration(
                          isDense: true,
                          hintText: 'Find in text...',
                          border: OutlineInputBorder(),
                          contentPadding:
                              EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                        ),
                        onChanged: _runSearch,
                      ),
                    ),
                    const SizedBox(width: 6),
                    ChoiceChip(
                      label: Text(_searchTarget == 'english' ? 'EN' : 'BN'),
                      selected: true,
                      onSelected: (_) {
                        setState(() {
                          _searchTarget = _searchTarget == 'english'
                              ? 'bangla'
                              : 'english';
                        });
                        _runSearch(_searchCtrl.text);
                      },
                    ),
                    IconButton(
                      icon: const Icon(Icons.keyboard_arrow_up, size: 20),
                      onPressed: _searchMatches.isEmpty
                          ? null
                          : () => setState(() {
                                _activeSearchIdx = (_activeSearchIdx - 1) %
                                    _searchMatches.length;
                              }),
                    ),
                    IconButton(
                      icon: const Icon(Icons.keyboard_arrow_down, size: 20),
                      onPressed: _searchMatches.isEmpty
                          ? null
                          : () => setState(() {
                                _activeSearchIdx = (_activeSearchIdx + 1) %
                                    _searchMatches.length;
                              }),
                    ),
                    IconButton(
                      icon: const Icon(Icons.close, size: 20),
                      onPressed: () => setState(() {
                        _showSearch = false;
                        _searchMatches = [];
                        _searchCtrl.clear();
                      }),
                    ),
                  ],
                ),
              ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.all(6),
                child: RotatedBox(
                  quarterTurns: _settings.rotationTurns,
                  child: LayoutBuilder(
                    builder: (ctx, constraints) {
                      final isWide = constraints.maxWidth >= 700;
                      final enPanel = RepaintBoundary(
                        child: TouchableEnglishPanel(
                          controller: _englishCtrl,
                          style: _settings.englishPanel,
                          theme: preset,
                          readMode: _settings.readModeEnabled,
                          sourceText: _englishCtrl.text,
                          highlightedStart: _enHighlightStart,
                          highlightedEnd: _enHighlightEnd,
                          searchMatches: _searchTarget == 'english'
                              ? _searchMatches
                              : const [],
                          activeSearchIdx: _activeSearchIdx,
                          wordCount: _wordCount,
                          inlineImageUrls: _inlineImageUrls,
                          inlineImageCaptions: _inlineImageCaptions,
                          headlineLength: _articleHeadlineLen,
                          metaStart: _articleMetaStart,
                          metaEnd: _articleMetaEnd,
                          onWordTouched: (offset) =>
                              _inspectEnglishAtOffset(offset),
                          onCopy: () {
                            Clipboard.setData(
                              ClipboardData(
                                text: _englishCtrl.text.replaceAll('\uFFFC', ''),
                              ),
                            );
                            _showMessage('English text copied.');
                          },
                          onUploadImageOcr: _pickImageForOcr,
                        ),
                      );

                      final bnPanel = RepaintBoundary(
                        child: BanglaPanel(
                          style: _settings.banglaPanel,
                          theme: preset,
                          translatedText: _currentDoc?.translatedText ?? '',
                          highlightedStart: _bnHighlightStart,
                          highlightedEnd: _bnHighlightEnd,
                          highlightNonce: _highlightNonce,
                          isSentenceFallback: _bnSentenceFallback,
                          alignmentStatus: _alignmentBadge,
                          searchMatches: _searchTarget == 'bangla'
                              ? _searchMatches
                              : const [],
                          activeSearchIdx: _activeSearchIdx,
                          onCopy: () {
                            Clipboard.setData(
                              ClipboardData(
                                text: _currentDoc?.translatedText ?? '',
                              ),
                            );
                            _showMessage('Bangla translation copied.');
                          },
                          onExplainRequested: _openEasyBangla,
                        ),
                      );

                      final detailsPanel = RepaintBoundary(
                        child: WordDetailsPanel(
                          style: _settings.detailsPanel,
                          theme: preset,
                          result: _detailsResult,
                          loadingWord: _detailsLoadingWord,
                          grammarHint: _detailsGrammarHint,
                          onCustomizeStyle: () => _openSettings(tab: 3),
                        ),
                      );

                      Future<void> resetSectionSizes() async {
                        setState(() {
                          _settings.portraitEnRatio = 0.40;
                          _settings.portraitBnRatio = 0.38;
                          _settings.wideEnRatio = 0.45;
                          _settings.wideBnRatio = 0.68;
                          _statusBarText =
                              'Section sizes reset (double-tap divider anytime).';
                        });
                        await widget.db.saveSettings(_settings);
                      }

                      if (isWide) {
                        final usableW = (constraints.maxWidth - 18.0)
                            .clamp(200.0, double.infinity);
                        final wideEnR = _settings.wideEnRatio.clamp(0.22, 0.78);
                        final wideRightR = 1.0 - wideEnR;
                        final rightH = (constraints.maxHeight -
                                (_settings.showDetailsPanel ? 18.0 : 0.0))
                            .clamp(120.0, double.infinity);
                        final wideBnR = _settings.wideBnRatio.clamp(0.25, 0.82);
                        final wideDetR = 1.0 - wideBnR;

                        return Row(
                          children: [
                            Expanded(
                              flex: (wideEnR * 1000).round(),
                              child: enPanel,
                            ),
                            _SectionDragHandle(
                              axis: Axis.vertical,
                              borderColor: border,
                              accentColor: accent,
                              onDragDelta: (dx) {
                                setState(() {
                                  _settings.wideEnRatio =
                                      (_settings.wideEnRatio + dx / usableW)
                                          .clamp(0.22, 0.78);
                                });
                              },
                              onDragEnd: () => widget.db.saveSettings(_settings),
                              onDoubleTap: resetSectionSizes,
                            ),
                            Expanded(
                              flex: (wideRightR * 1000).round(),
                              child: Column(
                                children: [
                                  Expanded(
                                    flex: _settings.showDetailsPanel
                                        ? (wideBnR * 1000).round()
                                        : 1,
                                    child: bnPanel,
                                  ),
                                  if (_settings.showDetailsPanel) ...[
                                    _SectionDragHandle(
                                      axis: Axis.horizontal,
                                      borderColor: border,
                                      accentColor: accent,
                                      onDragDelta: (dy) {
                                        setState(() {
                                          _settings.wideBnRatio =
                                              (_settings.wideBnRatio +
                                                      dy / rightH)
                                                  .clamp(0.25, 0.82);
                                        });
                                      },
                                      onDragEnd: () =>
                                          widget.db.saveSettings(_settings),
                                      onDoubleTap: resetSectionSizes,
                                    ),
                                    Expanded(
                                      flex: (wideDetR * 1000).round(),
                                      child: detailsPanel,
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ],
                        );
                      }

                      // Draggable & adjustable 3-section portrait layout for all Android phone dimensions
                      final enR = _settings.portraitEnRatio.clamp(0.14, 0.72);
                      final bnR =
                          _settings.portraitBnRatio.clamp(0.14, 0.86 - enR);
                      final detR = (1.0 - enR - bnR).clamp(0.14, 0.72);

                      if (!_settings.showDetailsPanel) {
                        final usableH = (constraints.maxHeight - 18.0)
                            .clamp(120.0, double.infinity);
                        final pairSum = (enR + bnR).clamp(0.28, 0.86);
                        final enFrac = (enR / pairSum).clamp(0.18, 0.82);
                        return Column(
                          children: [
                            Expanded(
                              flex: (enFrac * 1000).round(),
                              child: enPanel,
                            ),
                            _SectionDragHandle(
                              axis: Axis.horizontal,
                              borderColor: border,
                              accentColor: accent,
                              onDragDelta: (dy) {
                                setState(() {
                                  final next = (enFrac + dy / usableH)
                                      .clamp(0.18, 0.82);
                                  _settings.portraitEnRatio = pairSum * next;
                                  _settings.portraitBnRatio =
                                      pairSum * (1.0 - next);
                                });
                              },
                              onDragEnd: () => widget.db.saveSettings(_settings),
                              onDoubleTap: resetSectionSizes,
                            ),
                            Expanded(
                              flex: ((1.0 - enFrac) * 1000).round(),
                              child: bnPanel,
                            ),
                          ],
                        );
                      }

                      final usableH = (constraints.maxHeight - 36.0)
                          .clamp(120.0, double.infinity);
                      return Column(
                        children: [
                          Expanded(
                            flex: (enR * 1000).round(),
                            child: enPanel,
                          ),
                          _SectionDragHandle(
                            axis: Axis.horizontal,
                            borderColor: border,
                            accentColor: accent,
                            onDragDelta: (dy) {
                              setState(() {
                                final totalEnBn = enR + bnR;
                                final nextEn = (enR + dy / usableH)
                                    .clamp(0.14, totalEnBn - 0.14);
                                _settings.portraitEnRatio = nextEn;
                                _settings.portraitBnRatio = totalEnBn - nextEn;
                              });
                            },
                            onDragEnd: () => widget.db.saveSettings(_settings),
                            onDoubleTap: resetSectionSizes,
                          ),
                          Expanded(
                            flex: (bnR * 1000).round(),
                            child: bnPanel,
                          ),
                          _SectionDragHandle(
                            axis: Axis.horizontal,
                            borderColor: border,
                            accentColor: accent,
                            onDragDelta: (dy) {
                              setState(() {
                                final totalBnDet = bnR + detR;
                                final nextBn = (bnR + dy / usableH)
                                    .clamp(0.14, totalBnDet - 0.14);
                                _settings.portraitBnRatio = nextBn;
                              });
                            },
                            onDragEnd: () => widget.db.saveSettings(_settings),
                            onDoubleTap: resetSectionSizes,
                          ),
                          Expanded(
                            flex: (detR * 1000).round(),
                            child: detailsPanel,
                          ),
                        ],
                      );
                    },
                  ),
                ),
              ),
            ),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              decoration: BoxDecoration(
                color: surface,
                border: Border(top: BorderSide(color: border)),
              ),
              child: Text(
                _statusBarText,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 12, color: muted),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _AppBarPillButton extends StatelessWidget {
  final String label;
  final IconData icon;
  final bool active;
  final Color bg;
  final Color fg;
  final Color border;
  final VoidCallback onTap;

  const _AppBarPillButton({
    required this.label,
    required this.icon,
    required this.active,
    required this.bg,
    required this.fg,
    required this.border,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final compactWidth = MediaQuery.of(context).size.width < 390;
    return Material(
      color: bg,
      borderRadius: BorderRadius.circular(8),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(8),
        child: Container(
          padding: EdgeInsets.symmetric(
            horizontal: compactWidth ? 7 : 9,
            vertical: 6,
          ),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(8),
            border: Border.all(color: border),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(icon, size: 15, color: fg),
              if (!compactWidth) ...[
                const SizedBox(width: 4),
                Text(
                  label,
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: fg,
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

class _SectionDragHandle extends StatefulWidget {
  final Axis axis;
  final Color borderColor;
  final Color accentColor;
  final void Function(double delta) onDragDelta;
  final VoidCallback onDragEnd;
  final VoidCallback onDoubleTap;

  const _SectionDragHandle({
    required this.axis,
    required this.borderColor,
    required this.accentColor,
    required this.onDragDelta,
    required this.onDragEnd,
    required this.onDoubleTap,
  });

  @override
  State<_SectionDragHandle> createState() => _SectionDragHandleState();
}

class _SectionDragHandleState extends State<_SectionDragHandle> {
  bool _dragging = false;

  @override
  Widget build(BuildContext context) {
    final isHorizontalBar = widget.axis == Axis.horizontal;
    final pillColor =
        _dragging ? widget.accentColor : widget.borderColor.withValues(alpha: 0.9);

    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onVerticalDragStart:
          isHorizontalBar ? (_) => setState(() => _dragging = true) : null,
      onVerticalDragUpdate: isHorizontalBar
          ? (details) => widget.onDragDelta(details.delta.dy)
          : null,
      onVerticalDragEnd: isHorizontalBar
          ? (_) {
              setState(() => _dragging = false);
              widget.onDragEnd();
            }
          : null,
      onVerticalDragCancel:
          isHorizontalBar ? () => setState(() => _dragging = false) : null,
      onHorizontalDragStart:
          !isHorizontalBar ? (_) => setState(() => _dragging = true) : null,
      onHorizontalDragUpdate: !isHorizontalBar
          ? (details) => widget.onDragDelta(details.delta.dx)
          : null,
      onHorizontalDragEnd: !isHorizontalBar
          ? (_) {
              setState(() => _dragging = false);
              widget.onDragEnd();
            }
          : null,
      onHorizontalDragCancel:
          !isHorizontalBar ? () => setState(() => _dragging = false) : null,
      onDoubleTap: widget.onDoubleTap,
      child: SizedBox(
        height: isHorizontalBar ? 18 : double.infinity,
        width: isHorizontalBar ? double.infinity : 18,
        child: Center(
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 120),
            width: isHorizontalBar ? (_dragging ? 58 : 42) : (_dragging ? 5 : 4),
            height: isHorizontalBar ? (_dragging ? 5 : 4) : (_dragging ? 58 : 42),
            decoration: BoxDecoration(
              color: pillColor,
              borderRadius: BorderRadius.circular(99),
            ),
          ),
        ),
      ),
    );
  }
}
