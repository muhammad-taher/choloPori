import 'dart:convert';

class PanelStyleSettings {
  String fontFamily;
  double fontSize;
  int fontWeight;
  double lineSpacing;
  double letterSpacing;
  String textAlignment; // 'left' | 'justify' | 'center' | 'right'
  String backgroundColor;
  String textColor;
  String highlightBgColor;
  String highlightTextColor;
  String fallbackHighlightBgColor;
  double marginHorizontal;
  double padding;

  PanelStyleSettings({
    this.fontFamily = 'serif',
    this.fontSize = 17.0,
    this.fontWeight = 400,
    this.lineSpacing = 1.55,
    this.letterSpacing = 0.0,
    this.textAlignment = 'left',
    this.backgroundColor = '#FDFBF7',
    this.textColor = '#1A1916',
    this.highlightBgColor = '#FDE047',
    this.highlightTextColor = '#111827',
    this.fallbackHighlightBgColor = '#FEF3C7',
    this.marginHorizontal = 12.0,
    this.padding = 12.0,
  });

  String get visualSignature =>
      '$fontFamily|$fontSize|$fontWeight|$lineSpacing|$letterSpacing|'
      '$textColor|$highlightBgColor|$highlightTextColor|$fallbackHighlightBgColor';

  PanelStyleSettings copyWith({
    String? fontFamily,
    double? fontSize,
    int? fontWeight,
    double? lineSpacing,
    double? letterSpacing,
    String? textAlignment,
    String? backgroundColor,
    String? textColor,
    String? highlightBgColor,
    String? highlightTextColor,
    String? fallbackHighlightBgColor,
    double? marginHorizontal,
    double? padding,
  }) {
    return PanelStyleSettings(
      fontFamily: fontFamily ?? this.fontFamily,
      fontSize: fontSize ?? this.fontSize,
      fontWeight: fontWeight ?? this.fontWeight,
      lineSpacing: lineSpacing ?? this.lineSpacing,
      letterSpacing: letterSpacing ?? this.letterSpacing,
      textAlignment: textAlignment ?? this.textAlignment,
      backgroundColor: backgroundColor ?? this.backgroundColor,
      textColor: textColor ?? this.textColor,
      highlightBgColor: highlightBgColor ?? this.highlightBgColor,
      highlightTextColor: highlightTextColor ?? this.highlightTextColor,
      fallbackHighlightBgColor:
          fallbackHighlightBgColor ?? this.fallbackHighlightBgColor,
      marginHorizontal: marginHorizontal ?? this.marginHorizontal,
      padding: padding ?? this.padding,
    );
  }

  Map<String, dynamic> toJson() => {
        'fontFamily': fontFamily,
        'fontSize': fontSize,
        'fontWeight': fontWeight,
        'lineSpacing': lineSpacing,
        'letterSpacing': letterSpacing,
        'textAlignment': textAlignment,
        'backgroundColor': backgroundColor,
        'textColor': textColor,
        'highlightBgColor': highlightBgColor,
        'highlightTextColor': highlightTextColor,
        'fallbackHighlightBgColor': fallbackHighlightBgColor,
        'marginHorizontal': marginHorizontal,
        'padding': padding,
      };

  factory PanelStyleSettings.fromJson(Map<String, dynamic> json) {
    return PanelStyleSettings(
      fontFamily: json['fontFamily'] as String? ?? 'serif',
      fontSize: (json['fontSize'] as num?)?.toDouble() ?? 17.0,
      fontWeight: (json['fontWeight'] as num?)?.toInt() ?? 400,
      lineSpacing: (json['lineSpacing'] as num?)?.toDouble() ?? 1.55,
      letterSpacing: (json['letterSpacing'] as num?)?.toDouble() ?? 0.0,
      textAlignment: json['textAlignment'] as String? ?? 'left',
      backgroundColor: json['backgroundColor'] as String? ?? '#FDFBF7',
      textColor: json['textColor'] as String? ?? '#1A1916',
      highlightBgColor: json['highlightBgColor'] as String? ?? '#FDE047',
      highlightTextColor: json['highlightTextColor'] as String? ?? '#111827',
      fallbackHighlightBgColor:
          json['fallbackHighlightBgColor'] as String? ?? '#FEF3C7',
      marginHorizontal: (json['marginHorizontal'] as num?)?.toDouble() ?? 12.0,
      padding: (json['padding'] as num?)?.toDouble() ?? 12.0,
    );
  }
}

class AppSettings {
  String themeName;
  String aiProvider; // 'google_translate' | 'cloudflare' | 'gemini'
  String cloudflareAccountId;
  String cloudflareModel;
  String geminiModel;
  String newspaperAiProvider; // 'auto' | 'gemini' | 'cloudflare' | 'none'
  String newspaperAiModel;
  bool autoTranslate;
  int autoTranslateDelayMs;
  bool readModeEnabled;
  bool showDetailsPanel;
  int rotationTurns; // 0, 1 (90° right), 3 (90° left)
  double portraitEnRatio;
  double portraitBnRatio;
  double wideEnRatio;
  double wideBnRatio;
  PanelStyleSettings englishPanel;
  PanelStyleSettings banglaPanel;
  PanelStyleSettings detailsPanel;

  AppSettings({
    this.themeName = 'Newspaper',
    this.aiProvider = 'google_translate',
    this.cloudflareAccountId = '',
    this.cloudflareModel = '@cf/meta/llama-3.3-70b-instruct-fp8-fast',
    this.geminiModel = 'gemini-2.5-flash',
    this.newspaperAiProvider = 'auto',
    this.newspaperAiModel = '',
    this.autoTranslate = false,
    this.autoTranslateDelayMs = 1200,
    this.readModeEnabled = true,
    this.showDetailsPanel = true,
    this.rotationTurns = 0,
    this.portraitEnRatio = 0.40,
    this.portraitBnRatio = 0.38,
    this.wideEnRatio = 0.45,
    this.wideBnRatio = 0.68,
    PanelStyleSettings? englishPanel,
    PanelStyleSettings? banglaPanel,
    PanelStyleSettings? detailsPanel,
  })  : englishPanel = englishPanel ?? PanelStyleSettings(),
        banglaPanel = banglaPanel ??
            PanelStyleSettings(
              fontFamily: 'sans-serif',
              fontSize: 17.0,
              backgroundColor: '#FAF7F0',
              textColor: '#1E1C18',
              highlightBgColor: '#BAE6FD',
              highlightTextColor: '#0C4A6E',
              fallbackHighlightBgColor: '#E0F2FE',
            ),
        detailsPanel = detailsPanel ??
            PanelStyleSettings(
              fontFamily: 'sans-serif',
              fontSize: 15.0,
              lineSpacing: 1.45,
              backgroundColor: '#FAF8F3',
              textColor: '#1E1C18',
              highlightBgColor: '#BAE6FD',
              highlightTextColor: '#0C4A6E',
              fallbackHighlightBgColor: '#E0F2FE',
              marginHorizontal: 8.0,
              padding: 10.0,
            );

  AppSettings copyWith({
    String? themeName,
    String? aiProvider,
    String? cloudflareAccountId,
    String? cloudflareModel,
    String? geminiModel,
    String? newspaperAiProvider,
    String? newspaperAiModel,
    bool? autoTranslate,
    int? autoTranslateDelayMs,
    bool? readModeEnabled,
    bool? showDetailsPanel,
    int? rotationTurns,
    double? portraitEnRatio,
    double? portraitBnRatio,
    double? wideEnRatio,
    double? wideBnRatio,
    PanelStyleSettings? englishPanel,
    PanelStyleSettings? banglaPanel,
    PanelStyleSettings? detailsPanel,
  }) {
    return AppSettings(
      themeName: themeName ?? this.themeName,
      aiProvider: aiProvider ?? this.aiProvider,
      cloudflareAccountId: cloudflareAccountId ?? this.cloudflareAccountId,
      cloudflareModel: cloudflareModel ?? this.cloudflareModel,
      geminiModel: geminiModel ?? this.geminiModel,
      newspaperAiProvider: newspaperAiProvider ?? this.newspaperAiProvider,
      newspaperAiModel: newspaperAiModel ?? this.newspaperAiModel,
      autoTranslate: autoTranslate ?? this.autoTranslate,
      autoTranslateDelayMs: autoTranslateDelayMs ?? this.autoTranslateDelayMs,
      readModeEnabled: readModeEnabled ?? this.readModeEnabled,
      showDetailsPanel: showDetailsPanel ?? this.showDetailsPanel,
      rotationTurns: rotationTurns ?? this.rotationTurns,
      portraitEnRatio: portraitEnRatio ?? this.portraitEnRatio,
      portraitBnRatio: portraitBnRatio ?? this.portraitBnRatio,
      wideEnRatio: wideEnRatio ?? this.wideEnRatio,
      wideBnRatio: wideBnRatio ?? this.wideBnRatio,
      englishPanel: englishPanel ?? this.englishPanel.copyWith(),
      banglaPanel: banglaPanel ?? this.banglaPanel.copyWith(),
      detailsPanel: detailsPanel ?? this.detailsPanel.copyWith(),
    );
  }

  Map<String, dynamic> toJson() => {
        'themeName': themeName,
        'aiProvider': aiProvider,
        'cloudflareAccountId': cloudflareAccountId,
        'cloudflareModel': cloudflareModel,
        'geminiModel': geminiModel,
        'newspaperAiProvider': newspaperAiProvider,
        'newspaperAiModel': newspaperAiModel,
        'autoTranslate': autoTranslate,
        'autoTranslateDelayMs': autoTranslateDelayMs,
        'readModeEnabled': readModeEnabled,
        'showDetailsPanel': showDetailsPanel,
        'rotationTurns': rotationTurns,
        'portraitEnRatio': portraitEnRatio,
        'portraitBnRatio': portraitBnRatio,
        'wideEnRatio': wideEnRatio,
        'wideBnRatio': wideBnRatio,
        'englishPanel': englishPanel.toJson(),
        'banglaPanel': banglaPanel.toJson(),
        'detailsPanel': detailsPanel.toJson(),
      };

  factory AppSettings.fromJson(Map<String, dynamic> json) {
    final rawNewsProvider =
        (json['newspaperAiProvider'] as String? ?? 'auto').trim().toLowerCase();
    const validNewsProviders = {'auto', 'gemini', 'cloudflare', 'none'};
    return AppSettings(
      themeName: json['themeName'] as String? ?? 'Newspaper',
      aiProvider: json['aiProvider'] as String? ?? 'google_translate',
      cloudflareAccountId: json['cloudflareAccountId'] as String? ?? '',
      cloudflareModel: json['cloudflareModel'] as String? ??
          '@cf/meta/llama-3.3-70b-instruct-fp8-fast',
      geminiModel: json['geminiModel'] as String? ?? 'gemini-2.5-flash',
      newspaperAiProvider: validNewsProviders.contains(rawNewsProvider)
          ? rawNewsProvider
          : 'auto',
      newspaperAiModel: (json['newspaperAiModel'] as String? ?? '').trim(),
      autoTranslate: json['autoTranslate'] as bool? ?? false,
      autoTranslateDelayMs:
          (json['autoTranslateDelayMs'] as num?)?.toInt() ?? 1200,
      readModeEnabled: json['readModeEnabled'] as bool? ?? true,
      showDetailsPanel: json['showDetailsPanel'] as bool? ?? true,
      rotationTurns: (json['rotationTurns'] as num?)?.toInt() ?? 0,
      portraitEnRatio:
          ((json['portraitEnRatio'] as num?)?.toDouble() ?? 0.40).clamp(0.14, 0.72),
      portraitBnRatio:
          ((json['portraitBnRatio'] as num?)?.toDouble() ?? 0.38).clamp(0.14, 0.72),
      wideEnRatio:
          ((json['wideEnRatio'] as num?)?.toDouble() ?? 0.45).clamp(0.22, 0.78),
      wideBnRatio:
          ((json['wideBnRatio'] as num?)?.toDouble() ?? 0.68).clamp(0.25, 0.82),
      englishPanel: json['englishPanel'] is Map<String, dynamic>
          ? PanelStyleSettings.fromJson(
              json['englishPanel'] as Map<String, dynamic>,
            )
          : null,
      banglaPanel: json['banglaPanel'] is Map<String, dynamic>
          ? PanelStyleSettings.fromJson(
              json['banglaPanel'] as Map<String, dynamic>,
            )
          : null,
      detailsPanel: json['detailsPanel'] is Map<String, dynamic>
          ? PanelStyleSettings.fromJson(
              json['detailsPanel'] as Map<String, dynamic>,
            )
          : null,
    );
  }
}

class AlignmentPair {
  final String enPhrase;
  final String bnPhrase;

  const AlignmentPair({required this.enPhrase, required this.bnPhrase});

  Map<String, dynamic> toJson() => {
        'en_phrase': enPhrase,
        'bn_phrase': bnPhrase,
      };

  factory AlignmentPair.fromJson(Map<String, dynamic> json) => AlignmentPair(
        enPhrase: (json['en_phrase'] ?? json['en'] ?? json['english'])
                ?.toString() ??
            '',
        bnPhrase: (json['bn_phrase'] ?? json['bn'] ?? json['bangla'])
                ?.toString() ??
            '',
      );
}

class AlignedPhrase {
  final int enStart;
  final int enEnd;
  final int bnStart;
  final int bnEnd;
  final String enText;
  final String bnText;
  final double confidence;

  const AlignedPhrase({
    required this.enStart,
    required this.enEnd,
    required this.bnStart,
    required this.bnEnd,
    required this.enText,
    required this.bnText,
    this.confidence = 1.0,
  });

  Map<String, dynamic> toJson() => {
        'en_start': enStart,
        'en_end': enEnd,
        'bn_start': bnStart,
        'bn_end': bnEnd,
        'en_text': enText,
        'bn_text': bnText,
        'confidence': confidence,
      };

  factory AlignedPhrase.fromJson(Map<String, dynamic> json) => AlignedPhrase(
        enStart: (json['en_start'] as num?)?.toInt() ?? 0,
        enEnd: (json['en_end'] as num?)?.toInt() ?? 0,
        bnStart: (json['bn_start'] as num?)?.toInt() ?? 0,
        bnEnd: (json['bn_end'] as num?)?.toInt() ?? 0,
        enText: json['en_text']?.toString() ?? '',
        bnText: json['bn_text']?.toString() ?? '',
        confidence: (json['confidence'] as num?)?.toDouble() ?? 1.0,
      );
}

class AlignedSentence {
  final int id;
  final int paragraphIndex;
  final int enStart;
  final int enEnd;
  final int bnStart;
  final int bnEnd;
  final String enText;
  final String bnText;
  final List<AlignedPhrase> phrases;
  final List<AlignmentPair> rawPairs;

  const AlignedSentence({
    required this.id,
    required this.paragraphIndex,
    required this.enStart,
    required this.enEnd,
    required this.bnStart,
    required this.bnEnd,
    required this.enText,
    required this.bnText,
    this.phrases = const [],
    this.rawPairs = const [],
  });

  Map<String, dynamic> toJson() => {
        'id': id,
        'paragraph_index': paragraphIndex,
        'en_start': enStart,
        'en_end': enEnd,
        'bn_start': bnStart,
        'bn_end': bnEnd,
        'en_text': enText,
        'bn_text': bnText,
        'phrases': phrases.map((p) => p.toJson()).toList(),
        'raw_pairs': rawPairs.map((p) => p.toJson()).toList(),
      };

  factory AlignedSentence.fromJson(Map<String, dynamic> json) =>
      AlignedSentence(
        id: (json['id'] as num?)?.toInt() ?? 0,
        paragraphIndex: (json['paragraph_index'] as num?)?.toInt() ?? 0,
        enStart: (json['en_start'] as num?)?.toInt() ?? 0,
        enEnd: (json['en_end'] as num?)?.toInt() ?? 0,
        bnStart: (json['bn_start'] as num?)?.toInt() ?? 0,
        bnEnd: (json['bn_end'] as num?)?.toInt() ?? 0,
        enText: json['en_text']?.toString() ?? '',
        bnText: json['bn_text']?.toString() ?? '',
        phrases: (json['phrases'] as List<dynamic>? ?? const [])
            .whereType<Map<String, dynamic>>()
            .map(AlignedPhrase.fromJson)
            .toList(),
        rawPairs: (json['raw_pairs'] as List<dynamic>? ?? const [])
            .whereType<Map<String, dynamic>>()
            .map(AlignmentPair.fromJson)
            .toList(),
      );
}

class TranslationDocument {
  final String sourceText;
  final String translatedText;
  final List<AlignedSentence> sentences;
  String modelUsed;
  final List<String> alignmentWarnings;
  final String createdAt;

  TranslationDocument({
    required this.sourceText,
    required this.translatedText,
    required this.sentences,
    this.modelUsed = '',
    List<String>? alignmentWarnings,
    String? createdAt,
  })  : alignmentWarnings = alignmentWarnings ?? [],
        createdAt = createdAt ?? DateTime.now().toUtc().toIso8601String();

  Map<String, dynamic> toJson() => {
        'source_text': sourceText,
        'translated_text': translatedText,
        'sentences': sentences.map((s) => s.toJson()).toList(),
        'model_used': modelUsed,
        'alignment_warnings': alignmentWarnings,
        'created_at': createdAt,
      };

  String toJsonString() => jsonEncode(toJson());

  factory TranslationDocument.fromJson(Map<String, dynamic> json) {
    return TranslationDocument(
      sourceText: json['source_text']?.toString() ?? '',
      translatedText: json['translated_text']?.toString() ?? '',
      sentences: (json['sentences'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(AlignedSentence.fromJson)
          .toList(),
      modelUsed: json['model_used']?.toString() ?? '',
      alignmentWarnings:
          (json['alignment_warnings'] as List<dynamic>? ?? const [])
              .map((e) => e.toString())
              .toList(),
      createdAt: json['created_at']?.toString(),
    );
  }
}

class AlignmentLookupMatch {
  final int sentenceId;
  final int enWordStart;
  final int enWordEnd;
  final String enWord;
  final int bnStart;
  final int bnEnd;
  final String bnMatchedText;
  final bool isSentenceFallback;
  final double confidence;

  const AlignmentLookupMatch({
    required this.sentenceId,
    required this.enWordStart,
    required this.enWordEnd,
    required this.enWord,
    required this.bnStart,
    required this.bnEnd,
    required this.bnMatchedText,
    required this.isSentenceFallback,
    required this.confidence,
  });
}

class WordLookupResult {
  final String word;
  final String banglaMeaning;
  final String grammaticalIdentity;
  final List<String> extraMeanings;
  final String source;
  final bool cached;

  const WordLookupResult({
    required this.word,
    required this.banglaMeaning,
    required this.grammaticalIdentity,
    this.extraMeanings = const [],
    this.source = 'google_translate',
    this.cached = false,
  });
}

class DifficultWordItem {
  final String word;
  final String meaning;

  const DifficultWordItem({required this.word, required this.meaning});
}

class EasyBanglaExplanation {
  final String selectedText;
  final String simpleMeaning;
  final String detailedExplanation;
  final String example;
  final List<DifficultWordItem> difficultWords;
  final String modelUsed;

  const EasyBanglaExplanation({
    required this.selectedText,
    required this.simpleMeaning,
    required this.detailedExplanation,
    required this.example,
    this.difficultWords = const [],
    this.modelUsed = '',
  });
}

class HistoryEntry {
  final int id;
  final String title;
  final String sourcePreview;
  final String translatedPreview;
  final String sourceText;
  final String translatedText;
  final String documentJson;
  final String modelUsed;
  final String createdAt;

  const HistoryEntry({
    required this.id,
    required this.title,
    required this.sourcePreview,
    required this.translatedPreview,
    required this.sourceText,
    required this.translatedText,
    required this.documentJson,
    required this.modelUsed,
    required this.createdAt,
  });
}

class ReadingSession {
  final int id;
  final String name;
  final String sourceText;
  final String translatedText;
  final String documentJson;
  final String updatedAt;

  const ReadingSession({
    required this.id,
    required this.name,
    required this.sourceText,
    required this.translatedText,
    required this.documentJson,
    required this.updatedAt,
  });
}

class ApiKeyRecord {
  final String keyId;
  final String provider;
  final String label;
  final String maskedKey;
  final String accountId;
  final bool enabled;
  final int requestCount;
  final String status;

  const ApiKeyRecord({
    required this.keyId,
    required this.provider,
    required this.label,
    required this.maskedKey,
    this.accountId = '',
    this.enabled = true,
    this.requestCount = 0,
    this.status = 'ready',
  });
}

class ModelOption {
  final String id;
  final String description;

  const ModelOption(this.id, this.description);
}

const List<ModelOption> kSupportedCloudflareModels = [
  ModelOption(
    '@cf/meta/llama-3.3-70b-instruct-fp8-fast',
    'Llama 3.3 70B FP8 Fast — Best Bangla & alignment',
  ),
  ModelOption(
    '@cf/meta/llama-4-scout-17b-16e-instruct',
    'Llama 4 Scout 17B — Fast multilingual MoE',
  ),
  ModelOption(
    '@cf/meta/llama-3.1-8b-instruct-fast',
    'Llama 3.1 8B Fast — Ultra-fast & low neuron cost',
  ),
  ModelOption(
    '@cf/meta/m2m100-1.2b',
    'M2M100 1.2B — Dedicated translation (~0.7 Neurons)',
  ),
  ModelOption(
    '@cf/google/gemma-3-12b-it',
    'Gemma 3 12B IT — Strong Bangla fluency',
  ),
  ModelOption(
    '@cf/qwen/qwen3-30b-a3b-fp8',
    'Qwen 3 30B A3B — Fast reasoning & multilingual',
  ),
];

const List<ModelOption> kSupportedGeminiModels = [
  ModelOption(
    'gemini-2.5-flash',
    'Gemini 2.5 Flash — Fast, accurate & cost-effective',
  ),
  ModelOption(
    'gemini-2.5-pro',
    'Gemini 2.5 Pro — Deepest literary & nuanced translation',
  ),
  ModelOption(
    'gemini-2.5-flash-lite',
    'Gemini 2.5 Flash-Lite — Ultra-lightweight & rapid',
  ),
  ModelOption(
    'gemini-flash-latest',
    'Gemini Flash Latest — Always tracks newest Flash model',
  ),
  ModelOption(
    'gemini-pro-latest',
    'Gemini Pro Latest — Always tracks newest Pro model',
  ),
  ModelOption(
    'gemini-2.0-flash',
    'Gemini 2.0 Flash — Previous generation fast model',
  ),
];

// ---------------------------------------------------------------------------
// Newspaper Mode Models (The Daily Star)
// ---------------------------------------------------------------------------

class NewspaperHeadline {
  final String headline;
  final String url;
  final String category;
  final String publishedTime;
  final String summary;

  const NewspaperHeadline({
    required this.headline,
    required this.url,
    this.category = '',
    this.publishedTime = '',
    this.summary = '',
  });
}

class ArticleBlock {
  final String kind; // 'paragraph' | 'image'
  final String text;
  final String imageUrl;
  final String caption;

  const ArticleBlock({
    required this.kind,
    this.text = '',
    this.imageUrl = '',
    this.caption = '',
  });
}

class NewspaperArticleEditorPayload {
  final String text;
  final List<String> imageUrls;
  final List<String> imageCaptions;
  final int headlineLength;
  final int? metaStart;
  final int? metaEnd;

  const NewspaperArticleEditorPayload({
    required this.text,
    required this.imageUrls,
    required this.imageCaptions,
    required this.headlineLength,
    this.metaStart,
    this.metaEnd,
  });
}

class NewspaperArticle {
  final String headline;
  final String url;
  final String category;
  final String byline;
  final String publishedAt;
  final List<ArticleBlock> blocks;
  final String scraperUsed;

  const NewspaperArticle({
    required this.headline,
    required this.url,
    this.category = '',
    this.byline = '',
    this.publishedAt = '',
    this.blocks = const [],
    this.scraperUsed = '',
  });

  String plainText() {
    final parts = <String>[];
    if (headline.trim().isNotEmpty) parts.add(headline.trim());
    final meta = [category, publishedAt, byline]
        .map((p) => p.trim())
        .where((p) => p.isNotEmpty)
        .join(' • ');
    if (meta.isNotEmpty) parts.add(meta);
    for (final blk in blocks) {
      if (blk.kind == 'paragraph' && blk.text.trim().isNotEmpty) {
        parts.add(blk.text.trim());
      }
    }
    return parts.join('\n\n');
  }

  NewspaperArticleEditorPayload buildEditorPayload() {
    final buf = StringBuffer();
    final urls = <String>[];
    final captions = <String>[];
    var headlineLen = 0;
    int? metaStart;
    int? metaEnd;
    var first = true;

    void addBreak() {
      if (first) {
        first = false;
      } else {
        buf.write('\n\n');
      }
    }

    final cleanHeadline = headline.trim();
    if (cleanHeadline.isNotEmpty) {
      addBreak();
      buf.write(cleanHeadline);
      headlineLen = cleanHeadline.length;
    }

    final meta = [category, publishedAt, byline]
        .map((p) => p.trim())
        .where((p) => p.isNotEmpty)
        .join(' • ');
    if (meta.isNotEmpty) {
      addBreak();
      metaStart = buf.length;
      buf.write(meta);
      metaEnd = metaStart + meta.length;
    }

    for (final blk in blocks) {
      if (blk.kind == 'image' && blk.imageUrl.trim().isNotEmpty) {
        addBreak();
        buf.write('\uFFFC');
        urls.add(blk.imageUrl.trim());
        captions.add(blk.caption.trim());
      } else if (blk.kind == 'paragraph' && blk.text.trim().isNotEmpty) {
        addBreak();
        buf.write(blk.text.trim());
      }
    }

    return NewspaperArticleEditorPayload(
      text: buf.toString(),
      imageUrls: urls,
      imageCaptions: captions,
      headlineLength: headlineLen,
      metaStart: metaStart,
      metaEnd: metaEnd,
    );
  }
}
