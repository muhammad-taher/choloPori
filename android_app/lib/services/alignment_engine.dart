import '../models/models.dart';
import 'text_segmentation.dart';

const String _kBnPunctStrip =
    ' \t\n\r"\'.,!?;:()[]{}“”‘’—–-।॥\u200b\u200c\u200d\ufeff';

const List<String> _kBnCommonSuffixes = [
  'গুলোর',
  'গুলো',
  'গুল',
  'দেরকে',
  'দের',
  'েরই',
  'তেই',
  'কেউ',
  'য়ের',
  'য়ে',
  'ের',
  'তে',
  'কে',
  'রা',
  'টা',
  'টি',
  'য়',
  'ে',
  'র',
];

const Set<String> _kEnAbbrevs = {
  'mr',
  'mrs',
  'ms',
  'dr',
  'prof',
  'sr',
  'jr',
  'st',
  'vs',
  'etc',
  'fig',
  'inc',
  'ltd',
  'co',
  'corp',
  'dept',
  'est',
  'vol',
  'no',
  'approx',
  'e.g',
  'i.e',
  'u.s',
  'u.k',
  'a.m',
  'p.m',
};

final RegExp _enWordCharRe = RegExp(r"[A-Za-z0-9'\u2019-]");
final RegExp _enPhraseSplitRe =
    RegExp(r'(?<!\d)[,;:.!?](?!\d)|[—–()\[\]]|\s+-\s+');
final RegExp _bnPhraseSplitRe =
    RegExp(r'(?<!\d)[,;:.!?।॥](?!\d)|[—–()\[\]]|\s+-\s+');

String _stripChars(String s, String chars) {
  var start = 0;
  var end = s.length;
  while (start < end && chars.contains(s[start])) {
    start++;
  }
  while (end > start && chars.contains(s[end - 1])) {
    end--;
  }
  return s.substring(start, end);
}

bool _isAlphaNumOrBengali(int rune) {
  if (rune >= 48 && rune <= 57) return true;
  if (rune >= 65 && rune <= 90) return true;
  if (rune >= 97 && rune <= 122) return true;
  if (rune >= 0x0980 && rune <= 0x09FF) return true;
  return false;
}

bool _isEnAlphaNum(String ch) {
  if (ch.isEmpty) return false;
  final c = ch.codeUnitAt(0);
  return (c >= 48 && c <= 57) ||
      (c >= 65 && c <= 90) ||
      (c >= 97 && c <= 122);
}

bool _isEnAlpha(String ch) {
  if (ch.isEmpty) return false;
  final c = ch.codeUnitAt(0);
  return (c >= 65 && c <= 90) || (c >= 97 && c <= 122);
}

String _cleanBnToken(String text) {
  return _stripChars(
    text.replaceAll('\u200b', '').replaceAll('\ufeff', ''),
    _kBnPunctStrip,
  );
}

String _bnStem(String word) {
  final w = _cleanBnToken(word);
  for (final suf in _kBnCommonSuffixes) {
    if (w.length > suf.length + 2 && w.endsWith(suf)) {
      return w.substring(0, w.length - suf.length);
    }
  }
  return w;
}

double scoreBanglaPhraseForMeanings(String bnPhrase, List<String> meanings) {
  if (bnPhrase.isEmpty || meanings.isEmpty) return 0.0;

  final cleanPhrase =
      bnPhrase.replaceAll('\u200b', '').replaceAll('\ufeff', '');
  final bnTokens = cleanPhrase
      .split(RegExp(r'\s+'))
      .map(_cleanBnToken)
      .where((t) => t.isNotEmpty)
      .toList();
  if (bnTokens.isEmpty) return 0.0;
  final bnStems = bnTokens.map(_bnStem).toList();

  var best = 0.0;
  for (var idx = 0; idx < meanings.length; idx++) {
    final rankWeight = idx == 0 ? 1.0 : 0.85;
    final mClean = _cleanBnToken(meanings[idx]);
    if (mClean.isEmpty) continue;

    if (mClean.contains(' ') && cleanPhrase.contains(mClean)) {
      final score = 1.0 * rankWeight;
      if (score > best) best = score;
    }

    for (final sub in mClean.split(RegExp(r'\s+'))) {
      final subClean = _cleanBnToken(sub);
      if (subClean.length < 2) continue;
      final subStem = _bnStem(subClean);

      for (var i = 0; i < bnTokens.length; i++) {
        final tok = bnTokens[i];
        final tokStem = bnStems[i];
        if (subClean == tok) {
          final score = 1.0 * rankWeight;
          if (score > best) best = score;
        } else if (subStem.length >= 2 && subStem == tokStem) {
          final score = 0.92 * rankWeight;
          if (score > best) best = score;
        } else if (subStem.length >= 3 &&
            tokStem.length >= 3 &&
            (tokStem.contains(subStem) || subStem.contains(tokStem))) {
          final score = 0.85 * rankWeight;
          if (score > best) best = score;
        } else if (subStem.length >= 4 && tokStem.length >= 4) {
          var prefixLen = 0;
          final minLen =
              subStem.length < tokStem.length ? subStem.length : tokStem.length;
          for (var j = 0; j < minLen; j++) {
            if (subStem[j] == tokStem[j]) {
              prefixLen++;
            } else {
              break;
            }
          }
          if (prefixLen >= 4 && prefixLen / minLen >= 0.7) {
            final score = 0.78 * rankWeight;
            if (score > best) best = score;
          }
        }
      }
    }
  }
  return best;
}

bool _isAbbreviationDot(String text, int dotIdx) {
  if (dotIdx < 0 || dotIdx >= text.length || text[dotIdx] != '.') return false;
  if ((dotIdx + 1 < text.length && text[dotIdx + 1] == '.') ||
      (dotIdx > 0 && text[dotIdx - 1] == '.')) {
    return false;
  }
  var wordStart = dotIdx - 1;
  while (wordStart >= 0 &&
      (_isEnAlpha(text[wordStart]) || text[wordStart] == '.')) {
    wordStart--;
  }
  final token = text.substring(wordStart + 1, dotIdx).toLowerCase();
  return _kEnAbbrevs.contains(token) ||
      (token.length == 1 && _isEnAlpha(token));
}

List<(int, int)> splitIntoPhrases(String text, {bool isEnglish = true}) {
  if (text.trim().isEmpty) return [];

  final splitter = isEnglish ? _enPhraseSplitRe : _bnPhraseSplitRe;
  final spans = <(int, int)>[];
  var pos = 0;
  final length = text.length;

  for (final match in splitter.allMatches(text)) {
    if (isEnglish &&
        match.group(0) == '.' &&
        _isAbbreviationDot(text, match.start)) {
      continue;
    }
    var segStart = pos;
    var segEnd = match.start;
    while (segStart < segEnd && text[segStart].trim().isEmpty) {
      segStart++;
    }
    while (segEnd > segStart && text[segEnd - 1].trim().isEmpty) {
      segEnd--;
    }
    if (segEnd > segStart) {
      final chunk = text.substring(segStart, segEnd);
      if (chunk.runes.any(_isAlphaNumOrBengali)) {
        spans.add((segStart, segEnd));
      }
    }
    pos = match.end;
  }

  if (pos < length) {
    var segStart = pos;
    var segEnd = length;
    while (segStart < segEnd && text[segStart].trim().isEmpty) {
      segStart++;
    }
    while (segEnd > segStart && text[segEnd - 1].trim().isEmpty) {
      segEnd--;
    }
    if (segEnd > segStart) {
      final chunk = text.substring(segStart, segEnd);
      if (chunk.runes.any(_isAlphaNumOrBengali)) {
        spans.add((segStart, segEnd));
      }
    }
  }

  if (spans.isEmpty) {
    var s = 0;
    var e = length;
    while (s < e && text[s].trim().isEmpty) {
      s++;
    }
    while (e > s && text[e - 1].trim().isEmpty) {
      e--;
    }
    return e > s ? [(s, e)] : [];
  }
  return spans;
}

bool _isWordBoundary(
  String text,
  int start,
  int end, {
  bool isEnglish = true,
}) {
  if (isEnglish) {
    final leftOk = start == 0 || !_isEnAlphaNum(text[start - 1]);
    final rightOk = end == text.length || !_isEnAlphaNum(text[end]);
    return leftOk && rightOk;
  } else {
    final leftOk = start == 0 ||
        text[start - 1].trim().isEmpty ||
        _kBnPunctStrip.contains(text[start - 1]);
    final rightOk = end == text.length ||
        text[end].trim().isEmpty ||
        _kBnPunctStrip.contains(text[end]);
    return leftOk && rightOk;
  }
}

(int, int)? _findSpanWithCursor(
  String haystack,
  String needle,
  List<(int, int)> usedSpans, {
  required bool isEnglish,
}) {
  if (haystack.isEmpty || needle.isEmpty) return null;

  final candidates = [needle.trim()];
  final stripped = _stripChars(needle, _kBnPunctStrip);
  if (stripped.isNotEmpty && !candidates.contains(stripped)) {
    candidates.add(stripped);
  }

  for (final cand in candidates) {
    if (cand.isEmpty) continue;
    final normHaystack = isEnglish ? haystack.toLowerCase() : haystack;
    final normNeedle = isEnglish ? cand.toLowerCase() : cand;

    var startIdx = 0;
    while (true) {
      final idx = normHaystack.indexOf(normNeedle, startIdx);
      if (idx == -1) break;
      final endIdx = idx + cand.length;
      if (_isWordBoundary(haystack, idx, endIdx, isEnglish: isEnglish)) {
        final overlaps = usedSpans.any((u) => idx < u.$2 && endIdx > u.$1);
        if (!overlaps) {
          return (idx, endIdx);
        }
      }
      startIdx = idx + 1;
    }

    // Flexible whitespace match across wrapped words
    final tokens = cand.split(RegExp(r'\s+'));
    if (tokens.length >= 2) {
      final pattern = tokens.map(RegExp.escape).join(r'\s+');
      final reg = RegExp(pattern, caseSensitive: !isEnglish);
      for (final m in reg.allMatches(haystack)) {
        final s = m.start;
        final e = m.end;
        if (!_isWordBoundary(haystack, s, e, isEnglish: isEnglish)) continue;
        final overlaps = usedSpans.any((u) => s < u.$2 && e > u.$1);
        if (!overlaps) return (s, e);
      }
    }
  }
  return null;
}

class SentenceTranslationInput {
  final int id;
  final String bnText;
  final List<AlignmentPair> alignments;

  const SentenceTranslationInput({
    required this.id,
    required this.bnText,
    this.alignments = const [],
  });
}

(int, int)? extractEnglishWordBounds(String text, int charPos) {
  if (text.isEmpty || charPos < 0 || charPos >= text.length) return null;

  var pos = charPos;
  if (!_enWordCharRe.hasMatch(text[pos])) {
    if (pos > 0 && _enWordCharRe.hasMatch(text[pos - 1])) {
      pos--;
    } else {
      return null;
    }
  }

  var start = pos;
  while (start > 0 && _enWordCharRe.hasMatch(text[start - 1])) {
    start--;
  }
  var end = pos + 1;
  while (end < text.length && _enWordCharRe.hasMatch(text[end])) {
    end++;
  }

  while (start < end && "'-–—\u2019".contains(text[start])) {
    start++;
  }
  while (end > start && "'-–—\u2019".contains(text[end - 1])) {
    end--;
  }
  if (end <= start) return null;
  final token = text.substring(start, end);
  if (!token.runes.any(_isAlphaNumOrBengali)) return null;
  return (start, end);
}

TranslationDocument buildAlignedDocument({
  required String sourceText,
  required List<SourceSentence> sourceSentences,
  required List<SentenceTranslationInput> translatedSentences,
  String modelUsed = '',
}) {
  final transById = {for (final item in translatedSentences) item.id: item};
  final bnParts = <String>[];
  final segments = <AlignedSentence>[];
  final warnings = <String>[];
  var bnCursor = 0;

  for (var idx = 0; idx < sourceSentences.length; idx++) {
    final src = sourceSentences[idx];
    final item = transById[src.segmentId] ??
        (idx < translatedSentences.length ? translatedSentences[idx] : null);

    var bnText = '';
    var pairs = <AlignmentPair>[];
    if (item != null && item.bnText.trim().isNotEmpty) {
      bnText = item.bnText.trim();
      pairs = item.alignments;
    } else {
      bnText = src.text;
      warnings.add('Missing translation for sentence ${src.segmentId}; kept source text.');
    }

    final bnStart = bnCursor;
    final bnEnd = bnStart + bnText.length;
    bnParts.add(bnText);
    bnCursor = bnEnd;

    final sep = src.trailingSeparator.isNotEmpty ? src.trailingSeparator : '';
    if (sep.isNotEmpty) {
      bnParts.add(sep);
      bnCursor += sep.length;
    }

    // Build phrase alignments from AI pairs if supplied, else punctuation spans
    final enSpans = splitIntoPhrases(src.text, isEnglish: true);
    final bnSpans = splitIntoPhrases(bnText, isEnglish: false);
    final phrases = <AlignedPhrase>[];

    if (pairs.isNotEmpty) {
      final usedEn = <(int, int)>[];
      final usedBn = <(int, int)>[];
      for (final p in pairs) {
        final enMatch = _findSpanWithCursor(
          src.text,
          p.enPhrase,
          usedEn,
          isEnglish: true,
        );
        final bnMatch =
            _findSpanWithCursor(
              bnText,
              p.bnPhrase,
              usedBn,
              isEnglish: false,
            ) ??
            _findSpanWithCursor(
              bnText,
              p.bnPhrase,
              const [],
              isEnglish: false,
            );
        if (enMatch != null && bnMatch != null) {
          usedEn.add(enMatch);
          usedBn.add(bnMatch);
          phrases.add(
            AlignedPhrase(
              enStart: src.start + enMatch.$1,
              enEnd: src.start + enMatch.$2,
              bnStart: bnStart + bnMatch.$1,
              bnEnd: bnStart + bnMatch.$2,
              enText: src.text.substring(enMatch.$1, enMatch.$2),
              bnText: bnText.substring(bnMatch.$1, bnMatch.$2),
              confidence: 1.0,
            ),
          );
        }
      }
    }

    // Ensure full phrase coverage across every punctuation span even when AI pairs are sparse
    if (enSpans.isNotEmpty && bnSpans.isNotEmpty) {
      for (var i = 0; i < enSpans.length; i++) {
        final (es, ee) = enSpans[i];
        final absEs = src.start + es;
        final absEe = src.start + ee;
        final alreadyCovered = phrases.any(
          (p) => p.enStart < absEe && p.enEnd > absEs,
        );
        if (alreadyCovered) continue;

        final enMid = ((es + ee) / 2.0) /
            (src.text.isEmpty ? 1.0 : src.text.length.toDouble());
        var bestBnIdx = 0;
        var bestDist = 999.0;
        for (var j = 0; j < bnSpans.length; j++) {
          final (bs, be) = bnSpans[j];
          final bnMid =
              ((bs + be) / 2.0) / (bnText.isEmpty ? 1.0 : bnText.length.toDouble());
          final dist = (bnMid - enMid).abs();
          if (dist < bestDist) {
            bestDist = dist;
            bestBnIdx = j;
          }
        }
        final (bs, be) = bnSpans[bestBnIdx];
        phrases.add(
          AlignedPhrase(
            enStart: absEs,
            enEnd: absEe,
            bnStart: bnStart + bs,
            bnEnd: bnStart + be,
            enText: src.text.substring(es, ee),
            bnText: bnText.substring(bs, be),
            confidence: 0.72,
          ),
        );
      }
    }

    segments.add(
      AlignedSentence(
        id: src.segmentId,
        paragraphIndex: src.paragraphIndex,
        enStart: src.start,
        enEnd: src.end,
        bnStart: bnStart,
        bnEnd: bnEnd,
        enText: src.text,
        bnText: bnText,
        phrases: phrases,
        rawPairs: pairs,
      ),
    );
  }

  return TranslationDocument(
    sourceText: sourceText,
    translatedText: bnParts.join(),
    sentences: segments,
    modelUsed: modelUsed,
    alignmentWarnings: warnings,
  );
}

class AlignmentLookupIndex {
  final TranslationDocument? document;
  late final Map<int, List<(int, int)>> _enSpansById;
  late final Map<int, List<(int, int)>> _bnSpansById;

  AlignmentLookupIndex(this.document) {
    final enMap = <int, List<(int, int)>>{};
    final bnMap = <int, List<(int, int)>>{};
    final doc = document;
    if (doc != null) {
      for (final seg in doc.sentences) {
        enMap[seg.id] = splitIntoPhrases(seg.enText, isEnglish: true);
        bnMap[seg.id] = splitIntoPhrases(seg.bnText, isEnglish: false);
      }
    }
    _enSpansById = enMap;
    _bnSpansById = bnMap;
  }

  bool get isReady => document != null && document!.sentences.isNotEmpty;

  AlignedSentence? findSentenceAtEnglishPos(int charPos) {
    final doc = document;
    if (doc == null || doc.sentences.isEmpty) return null;

    var low = 0;
    var high = doc.sentences.length - 1;
    while (low <= high) {
      final mid = (low + high) >> 1;
      final seg = doc.sentences[mid];
      if (charPos < seg.enStart) {
        high = mid - 1;
      } else if (charPos >= seg.enEnd) {
        low = mid + 1;
      } else {
        return seg;
      }
    }
    return null;
  }

  AlignmentLookupMatch? lookupAtEnglishPos(
    String sourceText,
    int charPos, {
    List<String>? wordMeanings,
  }) {
    final bounds = extractEnglishWordBounds(sourceText, charPos);
    if (bounds == null) return null;
    final (wStart, wEnd) = bounds;
    final word = sourceText.substring(wStart, wEnd);

    final seg = findSentenceAtEnglishPos(charPos) ??
        findSentenceAtEnglishPos(wStart);
    if (seg == null) return null;

    final enSpans = _enSpansById[seg.id] ??
        splitIntoPhrases(seg.enText, isEnglish: true);
    final bnSpans = _bnSpansById[seg.id] ??
        splitIntoPhrases(seg.bnText, isEnglish: false);
    final relWordStart = wStart - seg.enStart;
    final relWordEnd = wEnd - seg.enStart;

    (int, int)? targetEnSpan;
    for (final sp in enSpans) {
      if (relWordStart >= sp.$1 && relWordStart < sp.$2) {
        targetEnSpan = sp;
        break;
      }
      if (sp.$1 < relWordEnd && sp.$2 > relWordStart) {
        targetEnSpan = sp;
      }
    }

    // Tier 1: Direct Bangla word meaning match inside punctuation phrases
    if (wordMeanings != null &&
        wordMeanings.isNotEmpty &&
        bnSpans.isNotEmpty &&
        seg.bnText.isNotEmpty) {
      final cleanedMeanings =
          wordMeanings.where((m) => m.trim().isNotEmpty).toList();
      if (cleanedMeanings.isNotEmpty) {
        var bestScore = 0.0;
        var bestSpan = bnSpans.first;
        for (final (bs, be) in bnSpans) {
          final cand = seg.bnText.substring(bs, be);
          final score = scoreBanglaPhraseForMeanings(cand, cleanedMeanings);
          if (score > bestScore) {
            bestScore = score;
            bestSpan = (bs, be);
          }
        }
        if (bestScore >= 0.68) {
          final bsAbs = seg.bnStart + bestSpan.$1;
          final beAbs = seg.bnStart + bestSpan.$2;
          return AlignmentLookupMatch(
            sentenceId: seg.id,
            enWordStart: wStart,
            enWordEnd: wEnd,
            enWord: word,
            bnStart: bsAbs,
            bnEnd: beAbs,
            bnMatchedText: document!.translatedText.substring(bsAbs, beAbs),
            isSentenceFallback: false,
            confidence: bestScore,
          );
        }
      }
    }

    // Tier 2: Stored AI phrase alignments mapped cleanly to Bangla punctuation span
    if (seg.phrases.isNotEmpty && bnSpans.isNotEmpty) {
      final touching = seg.phrases
          .where((p) => p.enStart < wEnd && p.enEnd > wStart)
          .toList();
      if (touching.isNotEmpty) {
        touching.sort((a, b) {
          final cmpConf = b.confidence.compareTo(a.confidence);
          if (cmpConf != 0) return cmpConf;
          return (a.enEnd - a.enStart).compareTo(b.enEnd - b.enStart);
        });
        final best = touching.first;
        if (bnSpans.length == 1) {
          return AlignmentLookupMatch(
            sentenceId: seg.id,
            enWordStart: wStart,
            enWordEnd: wEnd,
            enWord: word,
            bnStart: best.bnStart,
            bnEnd: best.bnEnd,
            bnMatchedText: best.bnText,
            isSentenceFallback: false,
            confidence: best.confidence,
          );
        }
        final relStart = best.bnStart - seg.bnStart;
        final relEnd = best.bnEnd - seg.bnStart;
        final relBnMid = (relStart + relEnd) / 2.0;

        var chosen = bnSpans.first;
        var bestOverlap = -1;
        var bestDist = double.infinity;
        for (final (bs, be) in bnSpans) {
          final overlap =
              (relEnd < be ? relEnd : be) - (relStart > bs ? relStart : bs);
          final dist = (((bs + be) / 2.0) - relBnMid).abs();
          if (overlap > bestOverlap ||
              (overlap == bestOverlap && dist < bestDist)) {
            bestOverlap = overlap;
            bestDist = dist;
            chosen = (bs, be);
          }
        }
        final bsAbs = seg.bnStart + chosen.$1;
        final beAbs = seg.bnStart + chosen.$2;
        return AlignmentLookupMatch(
          sentenceId: seg.id,
          enWordStart: wStart,
          enWordEnd: wEnd,
          enWord: word,
          bnStart: bsAbs,
          bnEnd: beAbs,
          bnMatchedText: document!.translatedText.substring(bsAbs, beAbs),
          isSentenceFallback: false,
          confidence: best.confidence,
        );
      }
    }

    // Tier 3: Proportional position across punctuation-delimited Bangla phrases
    if (bnSpans.isNotEmpty && seg.enText.isNotEmpty) {
      final enSpan = targetEnSpan ?? (0, seg.enText.length);
      final enCenter =
          ((enSpan.$1 + enSpan.$2) / 2.0) / seg.enText.length.toDouble();
      final bnLen = seg.bnText.isEmpty ? 1.0 : seg.bnText.length.toDouble();
      var chosen = bnSpans.first;
      var bestDist = 999.0;
      for (final (bs, be) in bnSpans) {
        final bnCenter = ((bs + be) / 2.0) / bnLen;
        final dist = (bnCenter - enCenter).abs();
        if (dist < bestDist) {
          bestDist = dist;
          chosen = (bs, be);
        }
      }
      final bsAbs = seg.bnStart + chosen.$1;
      final beAbs = seg.bnStart + chosen.$2;
      return AlignmentLookupMatch(
        sentenceId: seg.id,
        enWordStart: wStart,
        enWordEnd: wEnd,
        enWord: word,
        bnStart: bsAbs,
        bnEnd: beAbs,
        bnMatchedText: document!.translatedText.substring(bsAbs, beAbs),
        isSentenceFallback: false,
        confidence: 0.72,
      );
    }

    return AlignmentLookupMatch(
      sentenceId: seg.id,
      enWordStart: wStart,
      enWordEnd: wEnd,
      enWord: word,
      bnStart: seg.bnStart,
      bnEnd: seg.bnEnd,
      bnMatchedText: seg.bnText,
      isSentenceFallback: true,
      confidence: 0.5,
    );
  }
}
