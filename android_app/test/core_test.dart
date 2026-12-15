import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cholopori/models/models.dart';
import 'package:cholopori/services/alignment_engine.dart';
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
    expect(find.text('ENGLISH TEXT'), findsOneWidget);
    expect(find.text('BANGLA TRANSLATION'), findsOneWidget);
    expect(find.text('WORD DETAILS'), findsOneWidget);
    expect(find.text('Compound Noun'), findsOneWidget);

    await tester.pumpWidget(buildHarness(800, 480));
    expect(find.text('ENGLISH TEXT'), findsOneWidget);
    expect(touchedOffset, isNull);
    ctrl.dispose();
  });
}
