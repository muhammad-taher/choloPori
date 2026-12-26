class SourceSentence {
  final int segmentId;
  final int paragraphIndex;
  final int sentenceIndex;
  final String text;
  final int start;
  final int end;
  final String trailingSeparator;

  const SourceSentence({
    required this.segmentId,
    required this.paragraphIndex,
    required this.sentenceIndex,
    required this.text,
    required this.start,
    required this.end,
    required this.trailingSeparator,
  });
}

const Set<String> _kAbbreviations = {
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

final RegExp _lineBreakRe = RegExp(r'\r?\n([ \t]*\r?\n)*');

bool _isDigit(String ch) {
  if (ch.isEmpty) return false;
  final code = ch.codeUnitAt(0);
  return code >= 48 && code <= 57;
}

bool _isAlpha(String ch) {
  if (ch.isEmpty) return false;
  final code = ch.codeUnitAt(0);
  return (code >= 65 && code <= 90) || (code >= 97 && code <= 122);
}

bool _isLower(String ch) {
  if (ch.isEmpty) return false;
  final code = ch.codeUnitAt(0);
  return code >= 97 && code <= 122;
}

bool _isSpace(String ch) =>
    ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r';

bool _isWrappedLineContinuation(
  String sourceText,
  int paraStart,
  RegExpMatch match,
) {
  final sep = match.group(0) ?? '';
  if ('\n'.allMatches(sep).length != 1) return false;

  var prevIdx = match.start - 1;
  while (prevIdx >= paraStart &&
      (sourceText[prevIdx] == ' ' ||
          sourceText[prevIdx] == '\t' ||
          sourceText[prevIdx] == '\r')) {
    prevIdx--;
  }
  if (prevIdx < paraStart) return false;
  final prevCh = sourceText[prevIdx];
  if ('.!?:"\'”’)]}'.contains(prevCh)) return false;

  var nextIdx = match.end;
  while (nextIdx < sourceText.length &&
      (sourceText[nextIdx] == ' ' ||
          sourceText[nextIdx] == '\t' ||
          sourceText[nextIdx] == '\r')) {
    nextIdx++;
  }
  if (nextIdx >= sourceText.length || sourceText[nextIdx] == '\n') {
    return false;
  }
  final nextCh = sourceText[nextIdx];

  if (_isLower(nextCh) || ',;-–—'.contains(prevCh)) {
    return true;
  }

  final lineBefore = sourceText.substring(paraStart, match.start).trimRight();
  if (lineBefore.length >= 25) {
    final parts = lineBefore.split(RegExp(r'\s+'));
    final lastWord = parts.isNotEmpty ? parts.last : '';
    if (lastWord.isNotEmpty && _isLower(lastWord[0])) {
      return true;
    }
  }
  return false;
}

RegExpMatch? _findParagraphBreak(String sourceText, int pos) {
  var searchFrom = pos;
  while (searchFrom < sourceText.length) {
    final match = _lineBreakRe.firstMatch(sourceText.substring(searchFrom));
    if (match == null) return null;
    final absStart = searchFrom + match.start;
    final absEnd = searchFrom + match.end;
    final absMatch =
        _lineBreakRe.allMatches(sourceText, searchFrom).firstOrNull;
    if (absMatch == null) return null;
    if (_isWrappedLineContinuation(sourceText, pos, absMatch)) {
      searchFrom = absEnd;
      continue;
    }
    if (absStart >= pos) return absMatch;
    searchFrom = absEnd;
  }
  return null;
}

bool _isSentenceBoundary(String text, int punctIdx, int paragraphEnd) {
  final ch = text[punctIdx];
  if (ch != '.' && ch != '!' && ch != '?') return false;

  if (ch == '.' && punctIdx + 1 < paragraphEnd && text[punctIdx + 1] == '.') {
    return false;
  }

  if (ch == '.' &&
      punctIdx > 0 &&
      punctIdx + 1 < paragraphEnd &&
      _isDigit(text[punctIdx - 1]) &&
      _isDigit(text[punctIdx + 1])) {
    return false;
  }

  if (ch == '.') {
    var wordStart = punctIdx - 1;
    while (wordStart >= 0 &&
        (_isAlpha(text[wordStart]) || text[wordStart] == '.')) {
      wordStart--;
    }
    final token = text.substring(wordStart + 1, punctIdx).toLowerCase();
    if (_kAbbreviations.contains(token) ||
        (token.length == 1 && _isAlpha(token))) {
      var lookahead = punctIdx + 1;
      while (lookahead < paragraphEnd &&
          (text[lookahead] == ' ' || text[lookahead] == '\t')) {
        lookahead++;
      }
      if (lookahead < paragraphEnd &&
          (_isLower(text[lookahead]) || _isDigit(text[lookahead]))) {
        return false;
      }
      if (token == 'mr' ||
          token == 'mrs' ||
          token == 'ms' ||
          token == 'dr' ||
          token == 'prof' ||
          token == 'st') {
        return false;
      }
    }
  }

  var nextPos = punctIdx + 1;
  while (nextPos < paragraphEnd && '"\'”’)]}*'.contains(text[nextPos])) {
    nextPos++;
  }
  if (nextPos >= paragraphEnd) return true;
  if (_isSpace(text[nextPos])) return true;
  return false;
}

List<(int, int)> _splitParagraphSentences(
  String text,
  int paraStart,
  int paraEnd,
) {
  final spans = <(int, int)>[];
  var cursor = paraStart;
  while (cursor < paraEnd && _isSpace(text[cursor])) {
    cursor++;
  }
  if (cursor >= paraEnd) return spans;

  var idx = cursor;
  while (idx < paraEnd) {
    if ('.!?'.contains(text[idx]) &&
        _isSentenceBoundary(text, idx, paraEnd)) {
      var endIdx = idx + 1;
      while (endIdx < paraEnd && '"\'”’)]}'.contains(text[endIdx])) {
        endIdx++;
      }
      if (endIdx > cursor) {
        spans.add((cursor, endIdx));
      }
      cursor = endIdx;
      while (cursor < paraEnd && _isSpace(text[cursor])) {
        cursor++;
      }
      idx = cursor;
      continue;
    }
    idx++;
  }

  if (cursor < paraEnd) {
    var trimmedEnd = paraEnd;
    while (trimmedEnd > cursor && _isSpace(text[trimmedEnd - 1])) {
      trimmedEnd--;
    }
    if (trimmedEnd > cursor) {
      spans.add((cursor, trimmedEnd));
    }
  }
  return spans;
}

List<SourceSentence> segmentEnglishText(String sourceText) {
  if (sourceText.trim().isEmpty) return [];

  final paragraphs = <(int, int, String)>[];
  var pos = 0;
  final totalLen = sourceText.length;

  while (pos < totalLen) {
    final match = _findParagraphBreak(sourceText, pos);
    if (match == null) {
      paragraphs.add((pos, totalLen, ''));
      break;
    }
    paragraphs.add((pos, match.start, match.group(0) ?? ''));
    pos = match.end;
  }

  final sentences = <SourceSentence>[];
  var segId = 1;
  var paraIdx = 0;

  for (final (pStart, pEnd, trailingSep) in paragraphs) {
    final rawChunk = sourceText.substring(pStart, pEnd);
    if (rawChunk.replaceAll('\uFFFC', '').trim().isEmpty) {
      if (sentences.isNotEmpty && trailingSep.isNotEmpty) {
        final last = sentences.last;
        final combined = '${last.trailingSeparator}$trailingSep';
        final cleanSep = '\n'.allMatches(combined).length >= 2 ? '\n\n' : combined;
        sentences[sentences.length - 1] = SourceSentence(
          segmentId: last.segmentId,
          paragraphIndex: last.paragraphIndex,
          sentenceIndex: last.sentenceIndex,
          text: last.text,
          start: last.start,
          end: last.end,
          trailingSeparator: cleanSep,
        );
      }
      continue;
    }

    final sentSpans = _splitParagraphSentences(sourceText, pStart, pEnd);
    for (var sIdx = 0; sIdx < sentSpans.length; sIdx++) {
      final (sStart, sEnd) = sentSpans[sIdx];
      final rawText = sourceText.substring(sStart, sEnd);
      if (rawText.replaceAll('\uFFFC', '').trim().isEmpty) continue;
      final isLastInPara = sIdx == sentSpans.length - 1;
      sentences.add(
        SourceSentence(
          segmentId: segId++,
          paragraphIndex: paraIdx,
          sentenceIndex: sIdx,
          text: rawText,
          start: sStart,
          end: sEnd,
          trailingSeparator: isLastInPara ? trailingSep : ' ',
        ),
      );
    }
    paraIdx++;
  }
  return sentences;
}
