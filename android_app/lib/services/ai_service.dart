import 'dart:convert';
import 'package:http/http.dart' as http;
import '../models/models.dart';
import 'alignment_engine.dart';
import 'database_service.dart';
import 'text_segmentation.dart';

class AiServiceException implements Exception {
  final String message;
  const AiServiceException(this.message);

  @override
  String toString() => message;
}

class TranslationCancelledException implements Exception {
  final String message;
  const TranslationCancelledException([this.message = 'Translation stopped.']);

  @override
  String toString() => message;
}

class CancelToken {
  bool _cancelled = false;
  final List<void Function()> _listeners = [];

  bool get isCancelled => _cancelled;

  void onCancel(void Function() cb) {
    if (_cancelled) {
      cb();
    } else {
      _listeners.add(cb);
    }
  }

  void cancel() {
    if (_cancelled) return;
    _cancelled = true;
    final snapshot = List<void Function()>.from(_listeners);
    _listeners.clear();
    for (final cb in snapshot) {
      try {
        cb();
      } catch (_) {}
    }
  }
}

class UnifiedAiService {
  final DatabaseService db;
  List<ModelOption> cachedLiveGeminiModels = [];
  List<ModelOption> cachedLiveCloudflareModels = [];

  UnifiedAiService(this.db);

  void _checkCancelled(CancelToken? cancelToken) {
    if (cancelToken?.isCancelled == true) {
      throw const TranslationCancelledException();
    }
  }

  Future<TranslationDocument> translateAndAlign({
    required String englishText,
    required AppSettings settings,
    void Function(int done, int total)? onProgress,
    CancelToken? cancelToken,
  }) async {
    _checkCancelled(cancelToken);
    final sentences = segmentEnglishText(englishText);
    if (sentences.isEmpty) {
      throw const AiServiceException('Please enter some English text first.');
    }

    final client = http.Client();
    cancelToken?.onCancel(client.close);
    try {
      switch (settings.aiProvider) {
        case 'gemini':
          return await _translateWithGemini(
            sourceText: englishText,
            sentences: sentences,
            modelName: settings.geminiModel,
            client: client,
            cancelToken: cancelToken,
            onProgress: onProgress,
          );
        case 'cloudflare':
          return await _translateWithCloudflare(
            sourceText: englishText,
            sentences: sentences,
            accountId: settings.cloudflareAccountId,
            modelName: settings.cloudflareModel,
            client: client,
            cancelToken: cancelToken,
            onProgress: onProgress,
          );
        default:
          return await _translateWithGoogleTranslate(
            sourceText: englishText,
            sentences: sentences,
            client: client,
            cancelToken: cancelToken,
            onProgress: onProgress,
          );
      }
    } on TranslationCancelledException {
      rethrow;
    } catch (_) {
      _checkCancelled(cancelToken);
      rethrow;
    } finally {
      client.close();
    }
  }

  Future<TranslationDocument> _translateWithGoogleTranslate({
    required String sourceText,
    required List<SourceSentence> sentences,
    required http.Client client,
    CancelToken? cancelToken,
    void Function(int done, int total)? onProgress,
  }) async {
    final results = <SentenceTranslationInput>[];
    const batchSize = 8;
    var done = 0;

    for (var i = 0; i < sentences.length; i += batchSize) {
      _checkCancelled(cancelToken);
      final chunk = sentences.sublist(
        i,
        i + batchSize > sentences.length ? sentences.length : i + batchSize,
      );
      List<String>? batchLines;
      if (chunk.length > 1) {
        final joined = chunk
            .map((s) => s.text.replaceAll('\n', ' ').trim())
            .join('\n');
        final translated = await _googleTranslateRaw(
          joined,
          client: client,
          cancelToken: cancelToken,
        );
        _checkCancelled(cancelToken);
        final split = translated.split('\n').map((s) => s.trim()).toList();
        if (split.length == chunk.length && split.every((s) => s.isNotEmpty)) {
          batchLines = split;
        }
      }

      if (batchLines != null) {
        for (var k = 0; k < chunk.length; k++) {
          results.add(
            SentenceTranslationInput(
              id: chunk[k].segmentId,
              bnText: batchLines[k],
            ),
          );
        }
      } else {
        for (final sent in chunk) {
          _checkCancelled(cancelToken);
          final bn = await _googleTranslateRaw(
            sent.text.replaceAll('\n', ' ').trim(),
            client: client,
            cancelToken: cancelToken,
          );
          _checkCancelled(cancelToken);
          results.add(
            SentenceTranslationInput(id: sent.segmentId, bnText: bn),
          );
        }
      }
      done += chunk.length;
      if (cancelToken?.isCancelled != true) {
        onProgress?.call(done, sentences.length);
      }
    }

    _checkCancelled(cancelToken);
    return buildAlignedDocument(
      sourceText: sourceText,
      sourceSentences: sentences,
      translatedSentences: results,
      modelUsed: 'Google Translate (Instant)',
    );
  }

  Future<String> _googleTranslateRaw(
    String text, {
    http.Client? client,
    CancelToken? cancelToken,
  }) async {
    _checkCancelled(cancelToken);
    final uri = Uri.https('translate.googleapis.com', '/translate_a/single', {
      'client': 'gtx',
      'sl': 'en',
      'tl': 'bn',
      'dt': 't',
      'q': text,
    });
    final http.Response resp;
    try {
      resp = await (client != null ? client.get(uri) : http.get(uri))
          .timeout(const Duration(seconds: 12));
    } catch (_) {
      _checkCancelled(cancelToken);
      rethrow;
    }
    _checkCancelled(cancelToken);
    if (resp.statusCode == 429) {
      throw const AiServiceException(
        'Google Translate rate limit reached temporarily. Try again in a moment or switch to Gemini/Cloudflare in Settings.',
      );
    }
    if (resp.statusCode != 200) {
      throw AiServiceException(
        'Google Translate failed (HTTP ${resp.statusCode}).',
      );
    }
    final data = jsonDecode(resp.body);
    if (data is! List || data.isEmpty || data[0] is! List) {
      throw const AiServiceException(
        'Unexpected response from Google Translate.',
      );
    }
    final joined = (data[0] as List)
        .whereType<List>()
        .map((s) => s.isNotEmpty ? (s[0]?.toString() ?? '') : '')
        .join()
        .trim();
    if (joined.isEmpty) {
      throw const AiServiceException('Google Translate returned empty output.');
    }
    return joined;
  }

  Future<TranslationDocument> _translateWithGemini({
    required String sourceText,
    required List<SourceSentence> sentences,
    required String modelName,
    required http.Client client,
    CancelToken? cancelToken,
    void Function(int done, int total)? onProgress,
  }) async {
    final apiKey = await db.getActiveSecret('gemini');
    if (apiKey == null || apiKey.trim().isEmpty) {
      throw const AiServiceException(
        'Please add a Gemini API key in Settings -> AI & Keys first.',
      );
    }

    final results = <SentenceTranslationInput>[];
    const batchSize = 8;
    var done = 0;

    for (var i = 0; i < sentences.length; i += batchSize) {
      _checkCancelled(cancelToken);
      final chunk = sentences.sublist(
        i,
        i + batchSize > sentences.length ? sentences.length : i + batchSize,
      );
      final payloadJson = jsonEncode(
        chunk.map((s) => {'id': s.segmentId, 'text': s.text}).toList(),
      );
      final exampleId = chunk.first.segmentId;
      final prompt = '''
Translate EVERY input English sentence below into natural, standard Bangla (প্রমিত বাংলা) with Bangla dari (।) at sentence ends.
CRITICAL RULES:
1. Preserve the EXACT "id" integer from every input sentence without skipping, merging, or renumbering.
2. Output ONE entry per input sentence in exact input order.
3. Return strict JSON ONLY in this shape:
{"sentences": [{"id": $exampleId, "bn_text": "বাংলা অনুবাদ।"}]}

Input sentences:
$payloadJson
''';

      final uri = Uri.https(
        'generativelanguage.googleapis.com',
        '/v1beta/models/$modelName:generateContent',
        {'key': apiKey},
      );
      final http.Response resp;
      try {
        resp = await client
            .post(
              uri,
              headers: {'Content-Type': 'application/json'},
              body: jsonEncode({
                'contents': [
                  {
                    'parts': [
                      {'text': prompt}
                    ]
                  }
                ],
                'generationConfig': {
                  'temperature': 0.2,
                  'responseMimeType': 'application/json',
                },
              }),
            )
            .timeout(const Duration(seconds: 45));
      } catch (_) {
        _checkCancelled(cancelToken);
        rethrow;
      }
      _checkCancelled(cancelToken);

      if (resp.statusCode != 200) {
        final safeMsg = _extractHttpError(resp.body, resp.statusCode);
        throw AiServiceException('Gemini error: $safeMsg');
      }

      List<SentenceTranslationInput> parsed;
      try {
        parsed = _parseGeminiTranslation(resp.body, chunk);
      } catch (_) {
        parsed = const [];
      }
      await _reconcileBatchOrFallback(
        chunk,
        parsed,
        results,
        client: client,
        cancelToken: cancelToken,
      );
      done += chunk.length;
      if (cancelToken?.isCancelled != true) {
        onProgress?.call(done, sentences.length);
      }
    }

    _checkCancelled(cancelToken);
    return buildAlignedDocument(
      sourceText: sourceText,
      sourceSentences: sentences,
      translatedSentences: results,
      modelUsed: 'Gemini ($modelName)',
    );
  }

  Future<void> _reconcileBatchOrFallback(
    List<SourceSentence> chunk,
    List<SentenceTranslationInput> parsed,
    List<SentenceTranslationInput> outResults, {
    http.Client? client,
    CancelToken? cancelToken,
  }) async {
    final parsedById = {for (final p in parsed) p.id: p};
    for (final sent in chunk) {
      _checkCancelled(cancelToken);
      final found = parsedById[sent.segmentId];
      if (found != null && found.bnText.trim().isNotEmpty) {
        outResults.add(found);
      } else {
        try {
          final fallbackBn = await _googleTranslateRaw(
            sent.text.replaceAll('\n', ' ').trim(),
            client: client,
            cancelToken: cancelToken,
          );
          _checkCancelled(cancelToken);
          outResults.add(
            SentenceTranslationInput(id: sent.segmentId, bnText: fallbackBn),
          );
        } on TranslationCancelledException {
          rethrow;
        } catch (_) {}
      }
    }
  }

  Future<TranslationDocument> _translateWithCloudflare({
    required String sourceText,
    required List<SourceSentence> sentences,
    required String accountId,
    required String modelName,
    required http.Client client,
    CancelToken? cancelToken,
    void Function(int done, int total)? onProgress,
  }) async {
    final token = await db.getActiveSecret('cloudflare');
    if (token == null || token.trim().isEmpty || accountId.trim().isEmpty) {
      throw const AiServiceException(
        'Please configure your Cloudflare Account ID & API Token in Settings -> AI & Keys.',
      );
    }

    final results = <SentenceTranslationInput>[];
    const batchSize = 6;
    var done = 0;

    for (var i = 0; i < sentences.length; i += batchSize) {
      _checkCancelled(cancelToken);
      final chunk = sentences.sublist(
        i,
        i + batchSize > sentences.length ? sentences.length : i + batchSize,
      );

      if (modelName.contains('m2m100')) {
        for (final sent in chunk) {
          _checkCancelled(cancelToken);
          final uri = Uri.https(
            'api.cloudflare.com',
            '/client/v4/accounts/${accountId.trim()}/ai/run/$modelName',
          );
          final http.Response resp;
          try {
            resp = await client
                .post(
                  uri,
                  headers: {
                    'Authorization': 'Bearer $token',
                    'Content-Type': 'application/json',
                  },
                  body: jsonEncode({
                    'text': sent.text,
                    'source_lang': 'english',
                    'target_lang': 'bengali',
                  }),
                )
                .timeout(const Duration(seconds: 30));
          } catch (_) {
            _checkCancelled(cancelToken);
            rethrow;
          }
          _checkCancelled(cancelToken);
          if (resp.statusCode != 200) {
            throw AiServiceException(
              'Cloudflare error: ${_extractHttpError(resp.body, resp.statusCode)}',
            );
          }
          final body = jsonDecode(resp.body);
          final txt =
              body['result']?['translated_text']?.toString().trim() ?? '';
          results.add(
            SentenceTranslationInput(id: sent.segmentId, bnText: txt),
          );
        }
      } else {
        final payloadJson = jsonEncode(
          chunk.map((s) => {'id': s.segmentId, 'text': s.text}).toList(),
        );
        final exampleId = chunk.first.segmentId;
        final prompt = '''
Translate EVERY input English sentence below into natural standard Bangla (প্রমিত বাংলা) with Bangla dari (।).
Keep exact "id" integers from the input without skipping or merging sentences. Return strict JSON ONLY:
{"sentences": [{"id": $exampleId, "bn_text": "বাংলা অনুবাদ।"}]}

Input sentences:
$payloadJson
''';
        final uri = Uri.https(
          'api.cloudflare.com',
          '/client/v4/accounts/${accountId.trim()}/ai/run/$modelName',
        );
        final http.Response resp;
        try {
          resp = await client
              .post(
                uri,
                headers: {
                  'Authorization': 'Bearer $token',
                  'Content-Type': 'application/json',
                },
                body: jsonEncode({
                  'messages': [
                    {
                      'role': 'system',
                      'content':
                          'You are an expert English-to-Bangla translator. Output valid JSON only with no markdown or extra commentary.',
                    },
                    {'role': 'user', 'content': prompt},
                  ],
                  'temperature': 0.2,
                  'max_tokens': 4096,
                }),
              )
              .timeout(const Duration(seconds: 45));
        } catch (_) {
          _checkCancelled(cancelToken);
          rethrow;
        }
        _checkCancelled(cancelToken);

        if (resp.statusCode != 200) {
          throw AiServiceException(
            'Cloudflare error: ${_extractHttpError(resp.body, resp.statusCode)}',
          );
        }
        final body = jsonDecode(resp.body);
        final rawContent = extractCloudflareText(body);
        List<SentenceTranslationInput> parsed;
        try {
          parsed = _parseSentenceJson(rawContent, chunk);
        } catch (_) {
          parsed = const [];
        }
        await _reconcileBatchOrFallback(
          chunk,
          parsed,
          results,
          client: client,
          cancelToken: cancelToken,
        );
      }

      done += chunk.length;
      if (cancelToken?.isCancelled != true) {
        onProgress?.call(done, sentences.length);
      }
    }

    _checkCancelled(cancelToken);
    return buildAlignedDocument(
      sourceText: sourceText,
      sourceSentences: sentences,
      translatedSentences: results,
      modelUsed: 'Cloudflare ($modelName)',
    );
  }

  /// Route a structured JSON prompt to Gemini or Cloudflare without mutating
  /// the active translation provider/model inside [settings].
  Future<(String, String)> completeJson({
    required String systemPrompt,
    required String userPrompt,
    required AppSettings settings,
    double temperature = 0.1,
    int maxTokens = 4096,
    String providerOverride = '',
    String modelOverride = '',
  }) async {
    final prov = providerOverride.trim().toLowerCase();
    final targetProvider =
        (prov.isEmpty || prov == 'auto') ? settings.aiProvider : prov;
    final cleanModel = modelOverride.trim();

    if (targetProvider == 'none') {
      throw const AiServiceException(
        'AI scraping disabled; using adaptive parser.',
      );
    }

    Future<(String, String)> callGemini(String model) async {
      final apiKey = await db.getActiveSecret('gemini');
      if (apiKey == null || apiKey.trim().isEmpty) {
        throw const AiServiceException('No Gemini API key configured.');
      }
      final uri = Uri.https(
        'generativelanguage.googleapis.com',
        '/v1beta/models/$model:generateContent',
        {'key': apiKey.trim()},
      );
      final resp = await http
          .post(
            uri,
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({
              'systemInstruction': {
                'parts': [
                  {'text': systemPrompt}
                ]
              },
              'contents': [
                {
                  'parts': [
                    {'text': userPrompt}
                  ]
                }
              ],
              'generationConfig': {
                'temperature': temperature,
                'maxOutputTokens': maxTokens,
                'responseMimeType': 'application/json',
              },
            }),
          )
          .timeout(const Duration(seconds: 40));
      if (resp.statusCode != 200) {
        throw AiServiceException(
          'Gemini error: ${_extractHttpError(resp.body, resp.statusCode)}',
        );
      }
      final raw = extractGeminiText(resp.body);
      if (raw.trim().isEmpty) {
        throw const AiServiceException('Gemini returned empty JSON output.');
      }
      return (raw, 'Gemini ($model)');
    }

    Future<(String, String)> callCloudflare(String model) async {
      final token = await db.getActiveSecret('cloudflare');
      final accId = settings.cloudflareAccountId.trim();
      if (token == null || token.trim().isEmpty || accId.isEmpty) {
        throw const AiServiceException(
          'Cloudflare Account ID & API Token not configured.',
        );
      }
      final activeModel = model.contains('m2m100')
          ? '@cf/meta/llama-3.3-70b-instruct-fp8-fast'
          : model;
      final uri = Uri.https(
        'api.cloudflare.com',
        '/client/v4/accounts/$accId/ai/run/$activeModel',
      );
      final resp = await http
          .post(
            uri,
            headers: {
              'Authorization': 'Bearer $token',
              'Content-Type': 'application/json',
            },
            body: jsonEncode({
              'messages': [
                {'role': 'system', 'content': systemPrompt},
                {'role': 'user', 'content': userPrompt},
              ],
              'temperature': temperature,
              'max_tokens': maxTokens,
            }),
          )
          .timeout(const Duration(seconds: 45));
      if (resp.statusCode != 200) {
        throw AiServiceException(
          'Cloudflare error: ${_extractHttpError(resp.body, resp.statusCode)}',
        );
      }
      final raw = extractCloudflareText(jsonDecode(resp.body));
      if (raw.trim().isEmpty) {
        throw const AiServiceException('Cloudflare returned empty JSON output.');
      }
      return (raw, 'Cloudflare ($activeModel)');
    }

    if (targetProvider == 'gemini') {
      return callGemini(cleanModel.isNotEmpty ? cleanModel : settings.geminiModel);
    }
    if (targetProvider == 'cloudflare') {
      return callCloudflare(
        cleanModel.isNotEmpty ? cleanModel : settings.cloudflareModel,
      );
    }

    // Auto fallback when Google Translate is the main translator
    final errors = <String>[];
    try {
      return await callGemini(settings.geminiModel);
    } catch (e) {
      errors.add('Gemini: $e');
    }
    try {
      return await callCloudflare(settings.cloudflareModel);
    } catch (e) {
      errors.add('Cloudflare: $e');
    }
    throw AiServiceException('No LLM available for AI scraping. ${errors.join('; ')}');
  }

  static String stripJsonWrappers(String raw) => _extractJsonPayload(raw);

  Future<EasyBanglaExplanation> explainInEasyBangla({
    required String selectedBangla,
    required AppSettings settings,
    String banglaContext = '',
    String englishContext = '',
  }) async {
    final cleanSel = selectedBangla.trim();
    if (cleanSel.isEmpty) {
      throw const AiServiceException('Select or tap Bangla text first.');
    }

    final gemKey = await db.getActiveSecret('gemini');
    final cfToken = await db.getActiveSecret('cloudflare');
    final useGemini =
        settings.aiProvider == 'gemini' && gemKey != null && gemKey.isNotEmpty;
    final useCloudflare =
        !useGemini &&
        cfToken != null &&
        cfToken.isNotEmpty &&
        settings.cloudflareAccountId.trim().isNotEmpty;

    final prompt = '''
তুমি একজন বাংলা ভাষা ও ইংরেজি শেখার সহায়ক শিক্ষক। নিচের নির্বাচিত বাংলা অংশটির খুব সহজ, প্রাঞ্জল ও স্বাভাবিক বাংলায় ব্যাখ্যা দাও।
JSON ছাড়া অন্য কোনো লেখা দেবে না:
{
  "simple_meaning": "খুব সহজ বাংলায় মূল অর্থ",
  "detailed_explanation": "সহজ ভাষায় ২-৩ বাক্যে বিস্তারিত ব্যাখ্যা",
  "example": "একটি ছোট সহজ বাংলা উদাহরণ",
  "difficult_words": [{"word": "কঠিন শব্দ", "meaning": "সহজ অর্থ"}]
}
নির্বাচিত অংশ: "$cleanSel"
বাংলা প্রসঙ্গ: "$banglaContext"
ইংরেজি প্রসঙ্গ: "$englishContext"
''';

    if (useGemini) {
      final uri = Uri.https(
        'generativelanguage.googleapis.com',
        '/v1beta/models/${settings.geminiModel}:generateContent',
        {'key': gemKey},
      );
      final resp = await http
          .post(
            uri,
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({
              'contents': [
                {
                  'parts': [
                    {'text': prompt}
                  ]
                }
              ],
              'generationConfig': {
                'temperature': 0.3,
                'responseMimeType': 'application/json',
              },
            }),
          )
          .timeout(const Duration(seconds: 35));
      if (resp.statusCode == 200) {
        final rawText = extractGeminiText(resp.body);
        return _parseEasyBanglaJson(
          rawText,
          cleanSel,
          'Gemini (${settings.geminiModel})',
        );
      }
    }

    if (useCloudflare) {
      final cfModel = settings.cloudflareModel.contains('m2m100')
          ? '@cf/meta/llama-3.3-70b-instruct-fp8-fast'
          : settings.cloudflareModel;
      final uri = Uri.https(
        'api.cloudflare.com',
        '/client/v4/accounts/${settings.cloudflareAccountId.trim()}/ai/run/$cfModel',
      );
      final resp = await http
          .post(
            uri,
            headers: {
              'Authorization': 'Bearer $cfToken',
              'Content-Type': 'application/json',
            },
            body: jsonEncode({
              'messages': [
                {'role': 'system', 'content': 'Output strict JSON only.'},
                {'role': 'user', 'content': prompt},
              ],
              'temperature': 0.3,
              'max_tokens': 1024,
            }),
          )
          .timeout(const Duration(seconds: 35));
      if (resp.statusCode == 200) {
        final json = jsonDecode(resp.body);
        final rawText = extractCloudflareText(json);
        return _parseEasyBanglaJson(rawText, cleanSel, 'Cloudflare ($cfModel)');
      }
    }

    // Free instant fallback using English context if no cloud key configured
    final enMean = englishContext.trim().isNotEmpty
        ? englishContext.trim()
        : cleanSel;
    return EasyBanglaExplanation(
      selectedText: cleanSel,
      simpleMeaning: cleanSel,
      detailedExplanation:
          'নির্বাচিত অংশটির মূল প্রাসঙ্গিক অর্থ: "$cleanSel"।'
          '${englishContext.trim().isNotEmpty ? '\n\nসংশ্লিষ্ট ইংরেজি বাক্য: "$enMean"' : ''}\n\n(আরও বিস্তারিত ব্যাখ্যার জন্য Settings → AI & Keys-এ ফ্রি Cloudflare অথবা Gemini কী যোগ করুন।)',
      example: cleanSel,
      difficultWords: const [],
      modelUsed: 'Context Preview (No AI Key)',
    );
  }

  Future<List<ModelOption>> fetchAvailableGeminiModels() async {
    final key = await db.getActiveSecret('gemini');
    if (key == null || key.trim().isEmpty) {
      return [];
    }
    final uri = Uri.https(
      'generativelanguage.googleapis.com',
      '/v1beta/models',
      {'key': key.trim(), 'pageSize': '100'},
    );
    final resp = await http.get(uri).timeout(const Duration(seconds: 15));
    if (resp.statusCode != 200) {
      throw AiServiceException(
        'Could not load Gemini models (${_extractHttpError(resp.body, resp.statusCode)}).',
      );
    }
    final data = jsonDecode(resp.body);
    final list = data['models'] as List<dynamic>? ?? const [];
    const skip = ['embedding', 'imagen', 'veo', 'aqa', 'tts', 'robotics'];
    final seen = <String>{};
    final out = <ModelOption>[];
    for (final item in list.whereType<Map<String, dynamic>>()) {
      final rawName = item['name']?.toString().trim() ?? '';
      final id = rawName.startsWith('models/') ? rawName.substring(7) : rawName;
      if (id.isEmpty || seen.contains(id)) continue;
      final methods = (item['supportedGenerationMethods'] as List<dynamic>? ??
              const [])
          .map((e) => e.toString().toLowerCase())
          .toList();
      if (methods.isNotEmpty && !methods.contains('generatecontent')) continue;
      final low = id.toLowerCase();
      if (skip.any(low.contains)) continue;
      seen.add(id);
      final disp = item['displayName']?.toString().trim() ?? '';
      out.add(ModelOption(id, disp.isNotEmpty ? disp : id));
    }
    if (out.isNotEmpty) {
      cachedLiveGeminiModels = out;
    }
    return out;
  }

  Future<List<ModelOption>> fetchAvailableCloudflareModels(
    String accountId,
  ) async {
    final token = await db.getActiveSecret('cloudflare');
    if (token == null || token.trim().isEmpty || accountId.trim().isEmpty) {
      throw const AiServiceException(
        'Enter your Cloudflare Account ID & API Token first.',
      );
    }
    final seen = <String>{};
    final out = <ModelOption>[];
    for (final task in ['Text Generation', 'Translation']) {
      final uri = Uri.https(
        'api.cloudflare.com',
        '/client/v4/accounts/${accountId.trim()}/ai/models/search',
        {'task': task, 'hide_experimental': 'true', 'per_page': '100'},
      );
      final resp = await http.get(
        uri,
        headers: {'Authorization': 'Bearer $token'},
      ).timeout(const Duration(seconds: 20));
      if (resp.statusCode != 200) continue;
      final data = jsonDecode(resp.body);
      final list = data['result'] as List<dynamic>? ?? const [];
      for (final m in list.whereType<Map<String, dynamic>>()) {
        final name = m['name']?.toString().trim() ?? '';
        if (name.isEmpty || seen.contains(name)) continue;
        seen.add(name);
        final desc = (m['description']?.toString() ?? 'Cloudflare model')
            .replaceAll('\n', ' ')
            .trim();
        out.add(
          ModelOption(name, desc.length > 70 ? '${desc.substring(0, 67)}...' : desc),
        );
      }
    }
    out.sort((a, b) => a.id.compareTo(b.id));
    cachedLiveCloudflareModels = out;
    return out;
  }

  static String extractGeminiText(String respBody) {
    final data = jsonDecode(respBody);
    final parts = data['candidates']?[0]?['content']?['parts'];
    if (parts is! List || parts.isEmpty) return '';

    final regularTexts = <String>[];
    final allTexts = <String>[];
    for (final part in parts) {
      if (part is! Map) continue;
      final txt = part['text']?.toString() ?? '';
      if (txt.isEmpty) continue;
      allTexts.add(txt);
      if (part['thought'] != true) {
        regularTexts.add(txt);
      }
    }
    return (regularTexts.isNotEmpty ? regularTexts : allTexts).join('\n');
  }

  List<SentenceTranslationInput> _parseGeminiTranslation(
    String respBody,
    List<SourceSentence> chunk,
  ) {
    final rawText = extractGeminiText(respBody);
    return parseSentenceJson(rawText, chunk);
  }

  List<SentenceTranslationInput> _parseSentenceJson(
    String rawText,
    List<SourceSentence> chunk,
  ) =>
      parseSentenceJson(rawText, chunk);

  static String extractCloudflareText(dynamic decodedBody) {
    if (decodedBody is String) return decodedBody;
    if (decodedBody is! Map) return '';

    dynamic payload = decodedBody['result'] ?? decodedBody;
    if (payload is String) return payload;
    if (payload is Map && payload.containsKey('response')) {
      final r = payload['response'];
      if (r is String && r.trim().isNotEmpty) return r;
      if (r is Map || r is List) return jsonEncode(r);
    }

    final choices = (payload is Map ? payload['choices'] : null) ??
        decodedBody['choices'];
    if (choices is List && choices.isNotEmpty) {
      final first = choices.first;
      if (first is Map) {
        final msgContent = first['message'] is Map
            ? (first['message'] as Map)['content']
            : first['text'];
        if (msgContent is String && msgContent.trim().isNotEmpty) {
          return msgContent;
        }
        if (msgContent is List) {
          final joined = msgContent
              .map((part) =>
                  part is Map ? (part['text']?.toString() ?? '') : part.toString())
              .join('\n')
              .trim();
          if (joined.isNotEmpty) return joined;
        }
        if (msgContent is Map) return jsonEncode(msgContent);
      }
    }

    if (payload is Map) {
      for (final k in const ['translated_text', 'text', 'output_text']) {
        final v = payload[k];
        if (v is String && v.trim().isNotEmpty) return v;
      }
    }
    return '';
  }

  static String _normalizeBnPunct(String text) =>
      text.replaceAll('。', '।').trim();

  static List<SentenceTranslationInput> parseSentenceJson(
    String rawText,
    List<SourceSentence> chunk,
  ) {
    final jsonStr = _extractJsonPayload(rawText);
    final chunkIds = {for (final s in chunk) s.segmentId};

    try {
      final decoded = jsonDecode(jsonStr);
      final List<dynamic> list;
      if (decoded is Map<String, dynamic>) {
        final rawList = decoded['sentences'] ??
            decoded['translations'] ??
            decoded['items'] ??
            decoded['results'] ??
            decoded['data'];
        list = rawList is List ? rawList : const [];
      } else if (decoded is List) {
        list = decoded;
      } else {
        list = const [];
      }

      final assignedIds = <int>{};
      final out = <SentenceTranslationInput>[];

      for (var i = 0; i < list.length; i++) {
        final item = list[i];
        if (item is! Map) continue;
        final itemMap = item.cast<String, dynamic>();

        final rawId = int.tryParse(itemMap['id']?.toString().trim() ?? '');
        int? resolvedId;
        if (rawId != null &&
            chunkIds.contains(rawId) &&
            !assignedIds.contains(rawId)) {
          resolvedId = rawId;
        } else if (i < chunk.length &&
            !assignedIds.contains(chunk[i].segmentId)) {
          resolvedId = chunk[i].segmentId;
        } else {
          for (final s in chunk) {
            if (!assignedIds.contains(s.segmentId)) {
              resolvedId = s.segmentId;
              break;
            }
          }
        }
        if (resolvedId == null) continue;
        assignedIds.add(resolvedId);

        final bn = _normalizeBnPunct(
          (itemMap['bn_text'] ??
                      itemMap['bn'] ??
                      itemMap['bangla'] ??
                      itemMap['translation'] ??
                      itemMap['translated_text'] ??
                      itemMap['target'])
                  ?.toString() ??
              '',
        );
        final rawPairs = (itemMap['alignments'] ??
                itemMap['pairs'] ??
                itemMap['phrase_alignments']) as List<dynamic>? ??
            const [];
        final pairs = rawPairs
            .whereType<Map>()
            .map((m) => AlignmentPair.fromJson(m.cast<String, dynamic>()))
            .where((p) => p.enPhrase.isNotEmpty && p.bnPhrase.isNotEmpty)
            .toList();
        if (bn.isNotEmpty) {
          out.add(
            SentenceTranslationInput(
              id: resolvedId,
              bnText: bn,
              alignments: pairs,
            ),
          );
        }
      }
      if (out.isNotEmpty) return out;
    } catch (_) {}

    // Salvage complete sentence objects from truncated JSON responses (e.g. token limit)
    final salvagedJson = _salvageTruncatedSentenceJson(jsonStr, chunk, chunkIds);
    if (salvagedJson.isNotEmpty) return salvagedJson;

    // Fallback: parse numbered plain-text lines (e.g. "1. ..." / "1) ...") or exact line count
    final cleanedLines = _stripReasoningAndFences(rawText)
        .split('\n')
        .map((l) => l.trim())
        .where((l) => l.isNotEmpty && !l.startsWith('{') && !l.startsWith('['))
        .toList();
    if (cleanedLines.isNotEmpty) {
      final numbered = <SentenceTranslationInput>[];
      final numberedRe = RegExp(r'^\[?(\d+)\]?[.):\-]\s+(.+)$');
      final usedIds = <int>{};
      for (var i = 0; i < cleanedLines.length; i++) {
        final m = numberedRe.firstMatch(cleanedLines[i]);
        if (m == null) continue;
        final rawId = int.tryParse(m.group(1) ?? '');
        int? resolvedId;
        if (rawId != null &&
            chunkIds.contains(rawId) &&
            !usedIds.contains(rawId)) {
          resolvedId = rawId;
        } else if (i < chunk.length && !usedIds.contains(chunk[i].segmentId)) {
          resolvedId = chunk[i].segmentId;
        }
        if (resolvedId == null) continue;
        usedIds.add(resolvedId);
        final txt = _normalizeBnPunct(m.group(2) ?? '');
        if (txt.isNotEmpty) {
          numbered.add(SentenceTranslationInput(id: resolvedId, bnText: txt));
        }
      }
      if (numbered.isNotEmpty) return numbered;

      if (cleanedLines.length == chunk.length &&
          !cleanedLines.any((l) => l.contains('"bn_text"'))) {
        return [
          for (var i = 0; i < chunk.length; i++)
            SentenceTranslationInput(
              id: chunk[i].segmentId,
              bnText: _normalizeBnPunct(cleanedLines[i]),
            ),
        ];
      }
    }

    final cleanFallback = _normalizeBnPunct(_stripReasoningAndFences(rawText));
    if (chunk.length == 1 &&
        cleanFallback.isNotEmpty &&
        !cleanFallback.startsWith('{')) {
      return [
        SentenceTranslationInput(
          id: chunk.first.segmentId,
          bnText: cleanFallback,
        ),
      ];
    }
    throw const AiServiceException(
      'AI response was not structured translation JSON.',
    );
  }

  static List<SentenceTranslationInput> _salvageTruncatedSentenceJson(
    String raw,
    List<SourceSentence> chunk,
    Set<int> chunkIds,
  ) {
    final pat = RegExp(
      r'\{[^{}]*?"id"\s*:\s*"?(\d+)"?[^{}]*?"(?:bn_text|bn|bangla|translation|translated_text|target)"\s*:\s*"((?:\\.|[^"\\])*)"',
      multiLine: true,
    );
    final assignedIds = <int>{};
    final out = <SentenceTranslationInput>[];
    var idx = 0;
    for (final m in pat.allMatches(raw)) {
      final rawId = int.tryParse(m.group(1) ?? '');
      int? resolvedId;
      if (rawId != null &&
          chunkIds.contains(rawId) &&
          !assignedIds.contains(rawId)) {
        resolvedId = rawId;
      } else if (idx < chunk.length &&
          !assignedIds.contains(chunk[idx].segmentId)) {
        resolvedId = chunk[idx].segmentId;
      }
      idx++;
      if (resolvedId == null) continue;
      assignedIds.add(resolvedId);

      var val = m.group(2) ?? '';
      try {
        val = jsonDecode('"$val"').toString();
      } catch (_) {}
      val = _normalizeBnPunct(val);
      if (val.isNotEmpty) {
        out.add(SentenceTranslationInput(id: resolvedId, bnText: val));
      }
    }
    return out;
  }

  static String _stripReasoningAndFences(String raw) {
    var trimmed = raw
        .replaceAll(RegExp(r'<think>[\s\S]*?</think>', caseSensitive: false), '')
        .trim();
    if (trimmed.toLowerCase().startsWith('<think>')) {
      final firstJson = trimmed.indexOf(RegExp(r'[\{\[]'));
      if (firstJson > 0) {
        trimmed = trimmed.substring(firstJson).trim();
      }
    }
    final fenceRe = RegExp(r'```(?:json)?\s*([\s\S]*?)```', caseSensitive: false);
    final fenceMatch = fenceRe.firstMatch(trimmed);
    if (fenceMatch != null) {
      trimmed = (fenceMatch.group(1) ?? '').trim();
    } else if (trimmed.startsWith('```')) {
      trimmed = trimmed
          .replaceFirst(RegExp(r'^```[a-zA-Z]*\s*'), '')
          .replaceFirst(RegExp(r'```\s*$'), '')
          .trim();
    }
    return trimmed;
  }

  EasyBanglaExplanation _parseEasyBanglaJson(
    String rawText,
    String selectedBangla,
    String modelUsed,
  ) {
    final jsonStr = _extractJsonObject(rawText);
    try {
      final map = jsonDecode(jsonStr);
      if (map is Map<String, dynamic>) {
        final words = (map['difficult_words'] as List<dynamic>? ?? const [])
            .whereType<Map<String, dynamic>>()
            .map(
              (w) => DifficultWordItem(
                word: w['word']?.toString().trim() ?? '',
                meaning: w['meaning']?.toString().trim() ?? '',
              ),
            )
            .where((w) => w.word.isNotEmpty && w.meaning.isNotEmpty)
            .toList();
        return EasyBanglaExplanation(
          selectedText: selectedBangla,
          simpleMeaning: map['simple_meaning']?.toString().trim() ?? selectedBangla,
          detailedExplanation:
              map['detailed_explanation']?.toString().trim() ?? '',
          example: map['example']?.toString().trim() ?? '',
          difficultWords: words,
          modelUsed: modelUsed,
        );
      }
    } catch (_) {}
    return EasyBanglaExplanation(
      selectedText: selectedBangla,
      simpleMeaning: selectedBangla,
      detailedExplanation: rawText.trim(),
      example: '',
      modelUsed: modelUsed,
    );
  }

  static String _extractJsonPayload(String raw) {
    final trimmed = _stripReasoningAndFences(raw);
    final firstObj = trimmed.indexOf('{');
    final firstArr = trimmed.indexOf('[');
    if (firstArr >= 0 && (firstObj < 0 || firstArr < firstObj)) {
      final lastArr = trimmed.lastIndexOf(']');
      if (lastArr > firstArr) {
        return trimmed.substring(firstArr, lastArr + 1);
      }
      return trimmed.substring(firstArr);
    }
    final lastObj = trimmed.lastIndexOf('}');
    if (firstObj >= 0 && lastObj > firstObj) {
      return trimmed.substring(firstObj, lastObj + 1);
    }
    if (firstObj >= 0) {
      return trimmed.substring(firstObj);
    }
    return trimmed;
  }

  String _extractJsonObject(String raw) => _extractJsonPayload(raw);

  String _extractHttpError(String body, int code) {
    try {
      final decoded = jsonDecode(body);
      final msg = decoded['error']?['message']?.toString() ??
          decoded['errors']?[0]?['message']?.toString();
      if (msg != null && msg.isNotEmpty) return '$msg (HTTP $code)';
    } catch (_) {}
    return 'HTTP $code';
  }
}
