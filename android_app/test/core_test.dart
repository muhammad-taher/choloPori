import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:cholopori/main.dart';
import 'package:cholopori/models/models.dart';
import 'package:cholopori/services/ai_service.dart';
import 'package:cholopori/services/alignment_engine.dart';
import 'package:cholopori/services/database_service.dart';
import 'package:cholopori/services/newspaper_service.dart';
import 'package:cholopori/services/text_segmentation.dart';
import 'package:cholopori/services/voice_service.dart';
import 'package:cholopori/services/word_lookup_service.dart';
import 'package:cholopori/theme/theme_manager.dart';
import 'package:cholopori/widgets/bangla_panel.dart';
import 'package:cholopori/widgets/touchable_english_panel.dart';
import 'package:cholopori/widgets/word_details_panel.dart';

void main() {
  test('text segmentation preserves multi-paragraph offsets', () {
    const src = 'First sentence. Second sentence!\n\nNew paragraph here.';
    final segs = segmentEnglishText(src);
    expect(segs.length, 3);
    expect(segs[0].text, 'First sentence.');
    expect(segs[1].paragraphIndex, 0);
    expect(segs[2].paragraphIndex, 1);
    expect(segs[2].text, 'New paragraph here.');
  });

  test('phrase alignment matches punctuation phrase via Bangla meaning', () {
    const src = 'Although it rained heavily yesterday, the resilient marathon runners completed the race.';
    final doc = buildAlignedDocument(
      sourceText: src,
      sourceSentences: segmentEnglishText(src),
      translatedSentences: const [
        SentenceTranslationInput(
          id: 1,
          bnText: 'গতকাল প্রবল বৃষ্টি হলেও, স্থিতিস্থাপক ম্যারাথন দৌড়বিদেরা দৌড় শেষ করেছেন।',
        ),
      ],
    );
    final index = AlignmentLookupIndex(doc);
    final pos = src.indexOf('rained');
    final match = index.lookupAtEnglishPos(src, pos, wordMeanings: ['বৃষ্টি']);
    expect(match, isNotNull);
    expect(match!.enWord, 'rained');
    expect(match.bnMatchedText, contains('বৃষ্টি'));
    expect(match.bnMatchedText, isNot(contains('দৌড় শেষ করেছেন')));
  });

  test('extractEnglishWordBounds detects touched word', () {
    const src = 'Readers enjoy well-crafted articles.';
    final pos = src.indexOf('crafted');
    final bounds = extractEnglishWordBounds(src, pos);
    expect(bounds, isNotNull);
    expect(src.substring(bounds!.$1, bounds.$2), 'well-crafted');
  });

  test('grammatical identity and voice matcher handle stem & fuzzy matches', () {
    expect(classifyGrammaticalIdentity('newspaper'), 'Compound Noun');
    expect(classifyGrammaticalIdentity('is'), 'Copulative Verb');

    const text = 'The resilient readers enjoy editorials.';
    final m1 = findSpokenWordMatch(text, ['editorial']);
    expect(m1?.word, 'editorials');

    final m2 = findSpokenWordMatch(text, ['resiliant']);
    expect(m2?.word, 'resilient');
  });

  testWidgets('all 3 panels render cleanly in portrait & landscape sizes', (tester) async {
    final settings = AppSettings();
    final theme = kThemePresets[settings.themeName]!;
    final ctrl = TextEditingController(text: 'Every morning readers open the newspaper.');
    int? touchedOffset;

    Widget buildHarness(double w, double h) {
      return MaterialApp(
        home: MediaQuery(
          data: MediaQueryData(size: Size(w, h)),
          child: Scaffold(
            body: SizedBox(
              width: w,
              height: h,
              child: Column(
                children: [
                  Expanded(
                    flex: 4,
                    child: TouchableEnglishPanel(
                      controller: ctrl,
                      style: settings.englishPanel,
                      theme: theme,
                      readMode: true,
                      sourceText: ctrl.text,
                      highlightedStart: 31,
                      highlightedEnd: 40,
                      searchMatches: const [],
                      activeSearchIdx: 0,
                      wordCount: 6,
                      onWordTouched: (off) => touchedOffset = off,
                      onCopy: () {},
                      onUploadImageOcr: () {},
                    ),
                  ),
                  Expanded(
                    flex: 4,
                    child: BanglaPanel(
                      style: settings.banglaPanel,
                      theme: theme,
                      translatedText: 'প্রতিদিন সকালে পাঠকেরা সংবাদপত্র খোলেন।',
                      highlightedStart: 23,
                      highlightedEnd: 32,
                      isSentenceFallback: false,
                      alignmentStatus: 'Aligned',
                      searchMatches: const [],
                      activeSearchIdx: 0,
                      onCopy: () {},
                      onExplainRequested: (_) {},
                    ),
                  ),
                  Expanded(
                    flex: 2,
                    child: WordDetailsPanel(
                      style: settings.detailsPanel,
                      theme: theme,
                      result: const WordLookupResult(
                        word: 'newspaper',
                        banglaMeaning: 'সংবাদপত্র',
                        grammaticalIdentity: 'Compound Noun',
                      ),
                      loadingWord: null,
                      grammarHint: null,
                      onCustomizeStyle: () {},
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }

    await tester.pumpWidget(buildHarness(360, 640));
    expect(find.text('ENGLISH TEXT'), findsNothing);
    expect(find.text('BANGLA TRANSLATION'), findsNothing);
    expect(find.text('WORD DETAILS'), findsNothing);
    expect(find.text('Compound Noun'), findsOneWidget);
    expect(find.textContaining('newspaper'), findsWidgets);

    await tester.pumpWidget(buildHarness(800, 480));
    expect(find.text('ENGLISH TEXT'), findsNothing);
    expect(find.text('Compound Noun'), findsOneWidget);
    expect(touchedOffset, isNull);
    ctrl.dispose();
  });

  testWidgets('BanglaPanel auto-scrolls to reveal highlighted off-screen text', (tester) async {
    final settings = AppSettings();
    final theme = kThemePresets[settings.themeName]!;
    final longBangla =
        '${List.filled(18, 'প্রথম অনুচ্ছেদে নানা ধরনের দীর্ঘ বর্ণনা ও সংবাদ বিশ্লেষণ রয়েছে।').join('\n\n')}\n\nশেষবাক্য এখানে দৃশ্যমান হবে।';
    final hlStart = longBangla.indexOf('শেষবাক্য');
    final hlEnd = longBangla.length;

    Widget buildBangla(int? s, int? e, int nonce) {
      return MaterialApp(
        home: Scaffold(
          body: SizedBox(
            width: 300,
            height: 150,
            child: BanglaPanel(
              style: settings.banglaPanel,
              theme: theme,
              translatedText: longBangla,
              highlightedStart: s,
              highlightedEnd: e,
              highlightNonce: nonce,
              isSentenceFallback: false,
              alignmentStatus: 'Aligned',
              searchMatches: const [],
              activeSearchIdx: 0,
              onCopy: () {},
              onExplainRequested: (_) {},
            ),
          ),
        ),
      );
    }

    await tester.pumpWidget(buildBangla(null, null, 0));
    final scrollCtrl = tester
        .widget<SingleChildScrollView>(find.byType(SingleChildScrollView))
        .controller!;
    expect(scrollCtrl.offset, equals(0.0));

    await tester.pumpWidget(buildBangla(hlStart, hlEnd, 1));
    await tester.pumpAndSettle();

    expect(scrollCtrl.offset, greaterThan(50.0));
  });

  test('Gemini multi-part thoughts and batch-2 ID renumbering align accurately', () {
    final geminiBody = jsonEncode({
      'candidates': [
        {
          'content': {
            'parts': [
              {'thought': true, 'text': 'Let me translate carefully...'},
              {
                'text': jsonEncode({
                  'sentences': [
                    {
                      'id': '1',
                      'bn_text': 'নবম বাক্যটি সুন্দর, এবং এটি স্পষ্ট।',
                      'alignments': [
                        {
                          'en_phrase': 'The ninth sentence is lovely',
                          'bn_phrase': 'নবম বাক্যটি সুন্দর',
                        },
                      ],
                    },
                    {
                      'id': 2,
                      'bn_text': 'দশম বাক্যটি ভালো কাজ করে।',
                      'alignments': [
                        {
                          'en': 'The tenth sentence',
                          'bn': 'দশম বাক্যটি',
                        },
                      ],
                    },
                  ],
                }),
              },
            ],
          },
        },
      ],
    });

    final chunk = [
      const SourceSentence(
        segmentId: 9,
        paragraphIndex: 0,
        sentenceIndex: 0,
        text: 'The ninth sentence is lovely, and it is clear.',
        start: 0,
        end: 46,
        trailingSeparator: ' ',
      ),
      const SourceSentence(
        segmentId: 10,
        paragraphIndex: 0,
        sentenceIndex: 1,
        text: 'The tenth sentence works well.',
        start: 47,
        end: 77,
        trailingSeparator: '',
      ),
    ];

    final raw = UnifiedAiService.extractGeminiText(geminiBody);
    expect(raw, isNot(contains('Let me translate')));
    final parsed = UnifiedAiService.parseSentenceJson(raw, chunk);
    expect(parsed.length, 2);
    expect(parsed[0].id, 9);
    expect(parsed[1].id, 10);

    final fullSrc = '${chunk[0].text} ${chunk[1].text}';
    final doc = buildAlignedDocument(
      sourceText: fullSrc,
      sourceSentences: chunk,
      translatedSentences: parsed,
      modelUsed: 'Gemini (gemini-2.5-flash)',
    );
    final idx = AlignmentLookupIndex(doc);

    // Sparse Gemini alignment + punctuation fallback covers both clauses of sentence 9
    final mClause1 = idx.lookupAtEnglishPos(fullSrc, fullSrc.indexOf('lovely'));
    expect(mClause1, isNotNull);
    expect(mClause1!.bnMatchedText, contains('নবম বাক্যটি সুন্দর'));

    final mClause2 = idx.lookupAtEnglishPos(fullSrc, fullSrc.indexOf('clear'));
    expect(mClause2, isNotNull);
    expect(mClause2!.bnMatchedText, contains('এবং এটি স্পষ্ট'));

    final mSent10 = idx.lookupAtEnglishPos(fullSrc, fullSrc.indexOf('tenth'));
    expect(mSent10, isNotNull);
    expect(mSent10!.bnMatchedText, contains('দশম বাক্যটি'));
  });

  test('WordLookupService.getCachedSync & AppSettings split ratio serialization', () {
    final svc = WordLookupService(DatabaseService());
    final hit = svc.getCachedSync('newspaper');
    expect(hit, isNotNull);
    expect(hit!.banglaMeaning, 'সংবাদপত্র');
    expect(hit.grammaticalIdentity, 'Compound Noun');

    final settings = AppSettings(
      portraitEnRatio: 0.55,
      portraitBnRatio: 0.25,
      wideEnRatio: 0.60,
      wideBnRatio: 0.50,
    );
    final decoded = AppSettings.fromJson(settings.toJson());
    expect(decoded.portraitEnRatio, closeTo(0.55, 0.001));
    expect(decoded.portraitBnRatio, closeTo(0.25, 0.001));
    expect(decoded.wideEnRatio, closeTo(0.60, 0.001));
    expect(decoded.wideBnRatio, closeTo(0.50, 0.001));
  });

  test('Cloudflare OpenAI choices, decoded Map, think blocks, and truncated JSON salvage', () {
    final openAiResp = {
      'result': {
        'choices': [
          {
            'message': {
              'content':
                  '<think>translating carefully</think>\n{"sentences": [{"id": 1, "bn_text": "প্রথম বাক্য।"}, {"id": 2, "bn_text": "দ্বিতীয় বাক্য।"}]}',
            },
          },
        ],
      },
    };
    final extractedOpenAi = UnifiedAiService.extractCloudflareText(openAiResp);
    const twoChunk = [
      SourceSentence(
        segmentId: 1,
        paragraphIndex: 0,
        sentenceIndex: 0,
        text: 'First sentence.',
        start: 0,
        end: 15,
        trailingSeparator: ' ',
      ),
      SourceSentence(
        segmentId: 2,
        paragraphIndex: 0,
        sentenceIndex: 1,
        text: 'Second sentence.',
        start: 16,
        end: 32,
        trailingSeparator: '',
      ),
    ];
    final parsedOpenAi =
        UnifiedAiService.parseSentenceJson(extractedOpenAi, twoChunk);
    expect(parsedOpenAi.length, 2);
    expect(parsedOpenAi[0].bnText, 'প্রথম বাক্য।');
    expect(parsedOpenAi[1].bnText, 'দ্বিতীয় বাক্য।');

    final mapResp = {
      'result': {
        'response': {
          'sentences': [
            {'id': 1, 'bn_text': 'মানচিত্র উত্তর।'},
            {'id': 2, 'bn_text': 'দ্বিতীয় উত্তর।'},
          ],
        },
      },
    };
    final parsedMap = UnifiedAiService.parseSentenceJson(
      UnifiedAiService.extractCloudflareText(mapResp),
      twoChunk,
    );
    expect(parsedMap.length, 2);
    expect(parsedMap[0].bnText, 'মানচিত্র উত্তর।');

    // Truncated JSON + CJK period normalization
    const truncated =
        '{"sentences": [{"id": 1, "bn_text": "সম্পূর্ণ অংশ।"}, {"id": 2, "bn_text": "অসম্পূর্ণ';
    final salvaged = UnifiedAiService.parseSentenceJson(truncated, twoChunk);
    expect(salvaged.length, 1);
    expect(salvaged[0].id, 1);
    expect(salvaged[0].bnText, 'সম্পূর্ণ অংশ।');

    // Numbered plain-text fallback + CJK period -> dari
    const numbered = '1. এটি প্রথম বাক্য。\n2. এটি দ্বিতীয় বাক্য।';
    final fromNumbered = UnifiedAiService.parseSentenceJson(numbered, twoChunk);
    expect(fromNumbered.length, 2);
    expect(fromNumbered[0].bnText, 'এটি প্রথম বাক্য।');
    expect(fromNumbered[1].bnText, 'এটি দ্বিতীয় বাক্য।');
  });

  test('AppSettings newspaper AI provider/model serialization and validation', () {
    final s = AppSettings(
      aiProvider: 'google_translate',
      newspaperAiProvider: 'gemini',
      newspaperAiModel: 'gemini-2.5-flash-lite',
    );
    final json = s.toJson();
    expect(json['newspaperAiProvider'], 'gemini');
    expect(json['newspaperAiModel'], 'gemini-2.5-flash-lite');

    final restored = AppSettings.fromJson(json);
    expect(restored.aiProvider, 'google_translate');
    expect(restored.newspaperAiProvider, 'gemini');
    expect(restored.newspaperAiModel, 'gemini-2.5-flash-lite');

    final fallback = AppSettings.fromJson({
      'newspaperAiProvider': 'unknown_provider',
      'newspaperAiModel': '  custom-model  ',
    });
    expect(fallback.newspaperAiProvider, 'auto');
    expect(fallback.newspaperAiModel, 'custom-model');
  });

  test('segmentEnglishText skips image placeholder paragraphs and preserves offsets', () {
    const src = 'First sentence here.\n\n\uFFFC\n\nSecond sentence follows.';
    final segs = segmentEnglishText(src);
    expect(segs.length, 2);
    expect(segs[0].text, 'First sentence here.');
    expect(segs[1].text, 'Second sentence follows.');
    expect(src.substring(segs[0].start, segs[0].end), segs[0].text);
    expect(src.substring(segs[1].start, segs[1].end), segs[1].text);

    final doc = buildAlignedDocument(
      sourceText: src,
      sourceSentences: segs,
      translatedSentences: const [
        SentenceTranslationInput(id: 1, bnText: 'প্রথম বাক্য এখানে।'),
        SentenceTranslationInput(id: 2, bnText: 'দ্বিতীয় বাক্যটি অনুসরণ করে।'),
      ],
    );
    final idx = AlignmentLookupIndex(doc);
    final hit = idx.lookupAtEnglishPos(src, src.indexOf('follows'));
    expect(hit, isNotNull);
    expect(hit!.bnMatchedText, contains('দ্বিতীয় বাক্যটি'));
  });

  test('Daily Star HTML distiller handles AVIF, list authors, and teaser headings', () {
    const listingHtml = '''
<!DOCTYPE html>
<html><body>
  <nav><a href="/about">About The Daily Star Website Link</a></nav>
  <main>
    <h2><a href="/news/politics/news/parliament-session-begins-4411223">Parliament session begins in Dhaka with reform agenda</a></h2>
    <h3><a href="/sports/cricket/news/tigers-win-series-4411229">Tigers clinch thrilling series win</a></h3>
  </main>
  <footer><a href="/privacy">Privacy Policy Terms and Conditions</a></footer>
</body></html>
''';
    final candidates = distillHeadlineCandidates(listingHtml);
    expect(candidates.length, 2);
    expect(candidates.first.text, contains('Parliament session begins'));
    expect(candidates.first.section, 'Politics');

    const articleHtml = '''
<!DOCTYPE html>
<html>
<head>
  <meta property="og:title" content="Global trade talks resume" />
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "NewsArticle",
    "headline": "Global trade talks resume",
    "author": {"@type": "Person", "name": ["AFP", "Washington"]}
  }
  </script>
</head>
<body>
  <article>
    <h1>Global trade talks resume</h1>
    <a href="/news/bangladesh/news/other-999999"><h2>Related teaser headline</h2></a>
    <img src="/sites/default/files/styles/big_1/public/2026-12/talks.jpg.avif" alt="Delegates" />
    <img src="https://www.thedailystar.net/sites/default/files/en_one_banner.jpeg" alt="Ad Banner" />
    <h2>Background</h2>
    <p>Diplomats from twelve nations gathered in Geneva today to resume stalled negotiations on tariffs.</p>
    <p>Officials said a preliminary framework could be reached before the end of next quarter.</p>
  </article>
</body></html>
''';
    final (meta, blocks) = distillArticleBlocks(
      articleHtml,
      'https://www.thedailystar.net/world/news/global-trade-talks-4411999',
    );
    expect(meta['byline'], 'AFP, Washington');
    expect(blocks.any((b) => b.text == 'Related teaser headline'), isFalse);
    expect(blocks.any((b) => b.text == 'Background'), isTrue);
    expect(blocks.any((b) => b.imageUrl.contains('en_one_banner')), isFalse);
    final imgBlock = blocks.firstWhere((b) => b.kind == 'image');
    expect(imgBlock.imageUrl, endsWith('/talks.jpg'));
  });

  test('DailyStarScraperService honors configureAi none and skips AI cleanly', () async {
    const html = '''
<html><body><main>
  <h2><a href="/news/politics/news/sample-story-4411223">Sample headline for adaptive parser test</a></h2>
</main></body></html>
''';
    final svc = DailyStarScraperService(
      httpGet: (uri, {headers}) async => http.Response(html, 200),
    );
    svc.configureAi('none', '');
    final (headlines, label) = await svc.fetchTodaysHeadlines(
      settings: AppSettings(newspaperAiProvider: 'none'),
      useAi: true,
    );
    expect(label, 'Adaptive Parser');
    expect(headlines.length, 1);
    expect(headlines.first.headline, 'Sample headline for adaptive parser test');
  });

  test('CancelToken cancels UnifiedAiService.translateAndAlign immediately', () async {
    final token = CancelToken();
    token.cancel();
    final svc = UnifiedAiService(DatabaseService());
    await expectLater(
      svc.translateAndAlign(
        englishText: 'Hello world.',
        settings: AppSettings(),
        cancelToken: token,
      ),
      throwsA(isA<TranslationCancelledException>()),
    );
  });

  testWidgets('TouchableEnglishPanel renders inline image placeholder cleanly', (tester) async {
    final settings = AppSettings();
    final theme = kThemePresets[settings.themeName]!;
    const article = NewspaperArticle(
      headline: 'Clean air matters',
      url: 'https://www.thedailystar.net/opinion/news/clean-air-123456',
      category: 'Editorial',
      byline: 'Editorial Desk',
      blocks: [
        ArticleBlock(
          kind: 'image',
          imageUrl: 'https://www.thedailystar.net/photo.jpg',
          caption: 'Morning haze',
        ),
        ArticleBlock(
          kind: 'paragraph',
          text: 'Residents demand stronger air quality enforcement.',
        ),
      ],
    );
    final payload = article.buildEditorPayload();
    final ctrl = TextEditingController(text: payload.text);
    expect(payload.imageUrls.length, 1);
    expect(payload.text, contains('\uFFFC'));

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SizedBox(
            width: 390,
            height: 700,
            child: TouchableEnglishPanel(
              controller: ctrl,
              style: settings.englishPanel,
              theme: theme,
              readMode: true,
              sourceText: payload.text,
              highlightedStart: null,
              highlightedEnd: null,
              searchMatches: const [],
              activeSearchIdx: 0,
              wordCount: 10,
              inlineImageUrls: payload.imageUrls,
              inlineImageCaptions: payload.imageCaptions,
              headlineLength: payload.headlineLength,
              metaStart: payload.metaStart,
              metaEnd: payload.metaEnd,
              onWordTouched: (_) {},
              onCopy: () {},
              onUploadImageOcr: () {},
            ),
          ),
        ),
      ),
    );
    await tester.pump();
    expect(find.byType(RichText), findsWidgets);
    expect(tester.takeException(), isNull);
    ctrl.dispose();
  });

  testWidgets('ReadingScrollBehavior uses silky BouncingScrollPhysics', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        scrollBehavior: const ReadingScrollBehavior(),
        home: const Scaffold(body: SizedBox.shrink()),
      ),
    );
    final ctx = tester.element(find.byType(SizedBox));
    final physics = const ReadingScrollBehavior().getScrollPhysics(ctx);
    expect(physics, isA<BouncingScrollPhysics>());
  });
}
