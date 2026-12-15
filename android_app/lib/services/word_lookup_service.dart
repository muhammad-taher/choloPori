import 'dart:convert';
import 'package:http/http.dart' as http;
import '../models/models.dart';
import 'database_service.dart';

const Map<String, (String, String)> kOfflineCoreDict = {
  'the': ('টি / টা', 'Determiner'),
  'a': ('একটি', 'Determiner'),
  'an': ('একটি', 'Determiner'),
  'this': ('এই', 'Determiner'),
  'that': ('ওই / যে', 'Determiner'),
  'these': ('এগুলো', 'Determiner'),
  'those': ('ওগুলো', 'Determiner'),
  'i': ('আমি', 'Pronoun'),
  'you': ('তুমি / আপনি', 'Pronoun'),
  'he': ('সে', 'Pronoun'),
  'she': ('সে', 'Pronoun'),
  'it': ('এটি', 'Pronoun'),
  'we': ('আমরা', 'Pronoun'),
  'they': ('তারা', 'Pronoun'),
  'my': ('আমার', 'Pronoun'),
  'your': ('তোমার / আপনার', 'Pronoun'),
  'their': ('তাদের', 'Pronoun'),
  'is': ('হয় / আছে', 'Copulative Verb'),
  'am': ('হই / আছি', 'Copulative Verb'),
  'are': ('হয় / আছে', 'Copulative Verb'),
  'was': ('ছিল', 'Copulative Verb'),
  'were': ('ছিল', 'Copulative Verb'),
  'be': ('হওয়া', 'Copulative Verb'),
  'become': ('হয়ে ওঠা', 'Copulative Verb'),
  'seem': ('মনে হওয়া', 'Copulative Verb'),
  'appear': ('প্রতীয়মান হওয়া', 'Copulative Verb'),
  'can': ('পারা', 'Modal Auxiliary Verb'),
  'could': ('পারত', 'Modal Auxiliary Verb'),
  'will': ('করবে / ভবিষ্যৎ', 'Modal Auxiliary Verb'),
  'would': ('করত', 'Modal Auxiliary Verb'),
  'should': ('উচিত', 'Modal Auxiliary Verb'),
  'may': ('পারে / হতে পারে', 'Modal Auxiliary Verb'),
  'might': ('হতে পারে', 'Modal Auxiliary Verb'),
  'must': ('অবশ্যই', 'Modal Auxiliary Verb'),
  'in': ('ভেতরে / মধ্যে', 'Preposition'),
  'on': ('উপরে', 'Preposition'),
  'at': ('তে / প্রতি', 'Preposition'),
  'to': ('দিকে / প্রতি', 'Preposition'),
  'for': ('জন্য', 'Preposition'),
  'from': ('থেকে', 'Preposition'),
  'with': ('সাথে', 'Preposition'),
  'by': ('দ্বারা / পাশে', 'Preposition'),
  'about': ('সম্পর্কে', 'Preposition'),
  'between': ('মধ্যে (দুয়ের)', 'Preposition'),
  'among': ('মধ্যে (বহু)', 'Preposition'),
  'through': ('মধ্য দিয়ে', 'Preposition'),
  'during': ('সময়ে / চলাকালীন', 'Preposition'),
  'before': ('আগে', 'Preposition'),
  'after': ('পরে', 'Preposition'),
  'under': ('নিচে', 'Preposition'),
  'and': ('এবং', 'Conjunction'),
  'but': ('কিন্তু', 'Conjunction'),
  'or': ('অথবা', 'Conjunction'),
  'because': ('কারণ', 'Conjunction'),
  'although': ('যদিও', 'Conjunction'),
  'while': ('যখন / যদিও', 'Conjunction'),
  'if': ('যদি', 'Conjunction'),
  'when': ('যখন', 'Conjunction'),
  'however': ('তবে / যাইহোক', 'Adverb'),
  'therefore': ('অতএব', 'Adverb'),
  'actually': ('আসলে', 'Adverb'),
  'always': ('সবসময়', 'Adverb'),
  'never': ('কখনো না', 'Adverb'),
  'often': ('প্রায়ই', 'Adverb'),
  'quickly': ('দ্রুত', 'Adverb'),
  'read': ('পড়া', 'Verb'),
  'reading': ('পড়া / পাঠ', 'Present Participle / Gerund'),
  'write': ('লেখা', 'Verb'),
  'learn': ('শেখা', 'Verb'),
  'understand': ('বোঝা', 'Verb'),
  'think': ('ভাবা', 'Verb'),
  'know': ('জানা', 'Verb'),
  'make': ('তৈরি করা', 'Verb'),
  'take': ('নেওয়া', 'Verb'),
  'give': ('দেওয়া', 'Verb'),
  'find': ('খুঁজে পাওয়া', 'Verb'),
  'show': ('দেখানো', 'Verb'),
  'keep': ('রাখা', 'Verb'),
  'help': ('সাহায্য করা', 'Verb'),
  'turn': ('ঘোরানো / পরিণত হওয়া', 'Verb'),
  'start': ('শুরু করা', 'Verb'),
  'book': ('বই', 'Noun'),
  'word': ('শব্দ', 'Noun'),
  'words': ('শব্দগুলো', 'Noun'),
  'sentence': ('বাক্য', 'Noun'),
  'meaning': ('অর্থ', 'Noun'),
  'language': ('ভাষা', 'Noun'),
  'story': ('গল্প', 'Noun'),
  'article': ('প্রবন্ধ / নিবন্ধ', 'Noun'),
  'newspaper': ('সংবাদপত্র', 'Compound Noun'),
  'morning': ('সকাল', 'Noun'),
  'life': ('জীবন', 'Noun'),
  'time': ('সময়', 'Noun'),
  'world': ('বিশ্ব / পৃথিবী', 'Noun'),
  'people': ('মানুষ', 'Noun'),
  'knowledge': ('জ্ঞান', 'Noun'),
  'good': ('ভালো', 'Adjective'),
  'new': ('নতুন', 'Adjective'),
  'important': ('গুরুত্বপূর্ণ', 'Adjective'),
  'different': ('ভিন্ন', 'Adjective'),
  'easy': ('সহজ', 'Adjective'),
  'difficult': ('কঠিন', 'Adjective'),
  'resilient': ('স্থিতিস্থাপক / সহনশীল', 'Adjective'),
  'natural': ('স্বাভাবিক / প্রাকৃতিক', 'Adjective'),
  'clear': ('স্পষ্ট', 'Adjective'),
};

const Map<String, String> _kPosTagLabels = {
  'noun': 'Noun',
  'verb': 'Verb',
  'adjective': 'Adjective',
  'adverb': 'Adverb',
  'pronoun': 'Pronoun',
  'preposition': 'Preposition',
  'conjunction': 'Conjunction',
  'determiner': 'Determiner',
  'interjection': 'Interjection',
};

const Set<String> _kCopulativeVerbs = {
  'be',
  'am',
  'is',
  'are',
  'was',
  'were',
  'being',
  'been',
  'become',
  'becomes',
  'became',
  'seem',
  'seems',
  'seemed',
  'appear',
  'appears',
  'remain',
  'remains',
};

const Set<String> _kModalVerbs = {
  'can',
  'could',
  'may',
  'might',
  'must',
  'shall',
  'should',
  'will',
  'would',
  'ought',
};

String classifyGrammaticalIdentity(
  String word, {
  String rawPos = '',
}) {
  final cleaned = word.trim();
  final low = cleaned.toLowerCase();

  final posLow = rawPos.trim().toLowerCase();
  if (_kCopulativeVerbs.contains(low)) return 'Copulative Verb';
  if (_kModalVerbs.contains(low)) return 'Modal Auxiliary Verb';
  if (cleaned.contains('-') && (posLow.isEmpty || posLow == 'noun')) {
    return 'Compound Noun';
  }
  if (kOfflineCoreDict.containsKey(low)) {
    return kOfflineCoreDict[low]!.$2;
  }
  if (_kPosTagLabels.containsKey(posLow)) {
    return _kPosTagLabels[posLow]!;
  }
  if (low.endsWith('ly') && low.length > 4) return 'Adverb';
  if (low.endsWith('ing') && low.length > 5) {
    return 'Present Participle / Gerund';
  }
  if (low.endsWith('ed') && low.length > 4) {
    return 'Past Verb / Participle';
  }
  if (low.endsWith('tion') ||
      low.endsWith('sion') ||
      low.endsWith('ment') ||
      low.endsWith('ness') ||
      low.endsWith('ity') ||
      low.endsWith('ship')) {
    return 'Noun';
  }
  if (low.endsWith('ous') ||
      low.endsWith('ful') ||
      low.endsWith('less') ||
      low.endsWith('able') ||
      low.endsWith('ible') ||
      low.endsWith('ive') ||
      low.endsWith('al')) {
    return 'Adjective';
  }
  return 'Noun / Word';
}

class WordLookupService {
  final DatabaseService db;
  final Map<String, Future<WordLookupResult>> _inflight = {};
  final Map<String, WordLookupResult> _memCache = {};
  DateTime? _googleCooldownUntil;

  WordLookupService(this.db);

  WordLookupResult? getCachedSync(String word) {
    final low = word.trim().toLowerCase();
    if (low.isEmpty) return null;
    final mem = _memCache[low];
    if (mem != null) return mem;
    final offline = kOfflineCoreDict[low];
    if (offline != null) {
      final res = WordLookupResult(
        word: low,
        banglaMeaning: offline.$1,
        grammaticalIdentity: offline.$2,
        source: 'offline_dict',
        cached: true,
      );
      _memCache[low] = res;
      return res;
    }
    return null;
  }

  Future<WordLookupResult?> getCached(String word) async {
    final syncHit = getCachedSync(word);
    if (syncHit != null) return syncHit;
    final low = word.trim().toLowerCase();
    if (low.isEmpty) return null;
    final fromDb = await db.getWordDetails(low);
    if (fromDb != null) {
      _memCache[low] = fromDb;
      return fromDb;
    }
    return null;
  }

  Future<WordLookupResult> lookupWord(String word) async {
    final cleaned = word.trim();
    final low = cleaned.toLowerCase();
    if (low.isEmpty) {
      return const WordLookupResult(
        word: '',
        banglaMeaning: '',
        grammaticalIdentity: '',
      );
    }

    final cached = await getCached(low);
    if (cached != null) return cached;

    final pending = _inflight[low];
    if (pending != null) return pending;

    final future = _fetchAndCache(cleaned, low);
    _inflight[low] = future;
    try {
      return await future;
    } finally {
      _inflight.remove(low);
    }
  }

  Future<WordLookupResult> _fetchAndCache(String cleaned, String low) async {
    WordLookupResult? fetched;
    final now = DateTime.now();

    if (_googleCooldownUntil == null || now.isAfter(_googleCooldownUntil!)) {
      fetched = await _fetchFromGoogle(cleaned, low);
    }
    fetched ??= await _fetchFromMyMemory(cleaned, low);

    if (fetched != null && fetched.banglaMeaning.trim().isNotEmpty) {
      _memCache[low] = fetched;
      await db.saveWordDetails(fetched);
      return fetched;
    }

    return WordLookupResult(
      word: low,
      banglaMeaning: 'Meaning unavailable offline (check internet)',
      grammaticalIdentity: classifyGrammaticalIdentity(cleaned),
      source: 'fallback',
    );
  }

  Future<WordLookupResult?> _fetchFromGoogle(String cleaned, String low) async {
    try {
      final uri = Uri.https('translate.googleapis.com', '/translate_a/single', {
        'client': 'gtx',
        'sl': 'en',
        'tl': 'bn',
        'dt': ['t', 'bd'],
        'q': cleaned,
      });
      final resp =
          await http.get(uri).timeout(const Duration(seconds: 7));
      if (resp.statusCode == 429) {
        _googleCooldownUntil =
            DateTime.now().add(const Duration(seconds: 45));
        return null;
      }
      if (resp.statusCode != 200) return null;

      final data = jsonDecode(resp.body);
      if (data is! List || data.isEmpty) return null;

      var primary = '';
      final segs = data[0];
      if (segs is List) {
        primary = segs
            .whereType<List>()
            .map((s) => s.isNotEmpty ? (s[0]?.toString() ?? '') : '')
            .join()
            .trim();
      }

      var rawPos = '';
      final extras = <String>[];
      if (data.length > 1 && data[1] is List) {
        for (final entry in data[1] as List) {
          if (entry is List && entry.isNotEmpty) {
            if (rawPos.isEmpty) rawPos = entry[0]?.toString() ?? '';
            if (entry.length > 1 && entry[1] is List) {
              for (final syn in entry[1] as List) {
                final s = syn.toString().trim();
                if (s.isNotEmpty && s != primary && !extras.contains(s)) {
                  extras.add(s);
                }
              }
            }
          }
        }
      }

      if (primary.isEmpty) return null;
      return WordLookupResult(
        word: low,
        banglaMeaning: primary,
        grammaticalIdentity: classifyGrammaticalIdentity(
          cleaned,
          rawPos: rawPos,
        ),
        extraMeanings: extras.take(5).toList(),
        source: 'google_translate',
      );
    } catch (_) {
      return null;
    }
  }

  Future<WordLookupResult?> _fetchFromMyMemory(
    String cleaned,
    String low,
  ) async {
    try {
      final uri = Uri.https('api.mymemory.translated.net', '/get', {
        'q': cleaned,
        'langpair': 'en|bn',
      });
      final resp =
          await http.get(uri).timeout(const Duration(seconds: 7));
      if (resp.statusCode != 200) return null;
      final json = jsonDecode(resp.body);
      final translated =
          json['responseData']?['translatedText']?.toString().trim() ?? '';
      if (translated.isEmpty || translated.toLowerCase() == low) return null;
      return WordLookupResult(
        word: low,
        banglaMeaning: translated,
        grammaticalIdentity: classifyGrammaticalIdentity(cleaned),
        source: 'mymemory',
      );
    } catch (_) {
      return null;
    }
  }

  Future<void> prefetchWordsForText(String text) async {
    final matches = RegExp(r"[A-Za-z][A-Za-z'\u2019-]{1,}").allMatches(text);
    final unique = <String>[];
    final seen = <String>{};
    for (final m in matches) {
      final w = m.group(0)!.toLowerCase();
      if (!seen.contains(w) && !kOfflineCoreDict.containsKey(w)) {
        seen.add(w);
        unique.add(w);
      }
      if (unique.length >= 60) break;
    }
    if (unique.isEmpty) return;

    final existing = await db.getWordDetailsBatch(unique);
    for (final entry in existing.entries) {
      _memCache[entry.key] = entry.value;
    }
    final missing = unique.where((w) => !existing.containsKey(w)).toList();
    if (missing.isEmpty) return;

    // Fetch missing words in compact chunks so hovering/tapping is instant
    final toSave = <WordLookupResult>[];
    for (var i = 0; i < missing.length; i += 20) {
      final chunk = missing.sublist(
        i,
        i + 20 > missing.length ? missing.length : i + 20,
      );
      final joined = chunk.join('\n');
      try {
        final uri = Uri.https('translate.googleapis.com', '/translate_a/single', {
          'client': 'gtx',
          'sl': 'en',
          'tl': 'bn',
          'dt': 't',
          'q': joined,
        });
        final resp =
            await http.get(uri).timeout(const Duration(seconds: 8));
        if (resp.statusCode != 200) continue;
        final data = jsonDecode(resp.body);
        if (data is! List || data.isEmpty || data[0] is! List) continue;
        final translatedJoined = (data[0] as List)
            .whereType<List>()
            .map((s) => s.isNotEmpty ? (s[0]?.toString() ?? '') : '')
            .join();
        final lines = translatedJoined.split('\n');
        if (lines.length != chunk.length) continue;
        for (var k = 0; k < chunk.length; k++) {
          final bn = lines[k].trim();
          final en = chunk[k];
          if (bn.isNotEmpty) {
            final res = WordLookupResult(
              word: en,
              banglaMeaning: bn,
              grammaticalIdentity: classifyGrammaticalIdentity(en),
              source: 'google_prefetch',
            );
            _memCache[en] = res;
            toSave.add(res);
          }
        }
      } catch (_) {}
    }
    await db.saveWordDetailsBatch(toSave);
  }
}
