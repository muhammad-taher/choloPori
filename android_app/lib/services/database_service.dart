import 'dart:convert';
import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart';
import '../models/models.dart';

class DatabaseService {
  Database? _db;

  Future<Database> get db async {
    if (_db != null) return _db!;
    final dbDir = await getDatabasesPath();
    final path = p.join(dbDir, 'cholopori.db');
    _db = await openDatabase(
      path,
      version: 1,
      onCreate: (database, version) async {
        await database.execute('''
          CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            settings_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
          )
        ''');
        await database.execute('''
          CREATE TABLE IF NOT EXISTS translation_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            source_preview TEXT NOT NULL,
            translated_preview TEXT NOT NULL,
            source_text TEXT NOT NULL,
            translated_text TEXT NOT NULL,
            document_json TEXT NOT NULL,
            model_used TEXT NOT NULL,
            created_at TEXT NOT NULL
          )
        ''');
        await database.execute('''
          CREATE TABLE IF NOT EXISTS reading_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            source_text TEXT NOT NULL,
            translated_text TEXT NOT NULL,
            document_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
          )
        ''');
        await database.execute('''
          CREATE TABLE IF NOT EXISTS word_details_cache (
            word TEXT PRIMARY KEY,
            bangla_meaning TEXT NOT NULL,
            grammatical_identity TEXT NOT NULL,
            extra_meanings_json TEXT NOT NULL,
            source TEXT NOT NULL,
            updated_at TEXT NOT NULL
          )
        ''');
        await database.execute('''
          CREATE TABLE IF NOT EXISTS api_keys (
            key_id TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            label TEXT NOT NULL,
            masked_key TEXT NOT NULL,
            account_id TEXT NOT NULL,
            secret_value TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            request_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ready',
            created_at TEXT NOT NULL
          )
        ''');
        await database.execute('''
          CREATE TABLE IF NOT EXISTS app_meta (
            meta_key TEXT PRIMARY KEY,
            meta_value TEXT NOT NULL
          )
        ''');
      },
    );
    return _db!;
  }

  Future<AppSettings> loadSettings() async {
    final database = await db;
    final rows =
        await database.query('settings', where: 'id = ?', whereArgs: [1]);
    if (rows.isEmpty) return AppSettings();
    final raw = rows.first['settings_json'] as String? ?? '{}';
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        return AppSettings.fromJson(decoded);
      }
    } catch (_) {}
    return AppSettings();
  }

  Future<void> saveSettings(AppSettings settings) async {
    final database = await db;
    final now = DateTime.now().toUtc().toIso8601String();
    await database.insert(
      'settings',
      {
        'id': 1,
        'settings_json': jsonEncode(settings.toJson()),
        'updated_at': now,
      },
      conflictAlgorithm: ConflictAlgorithm.replace,
    );
  }

  Future<void> addHistory(TranslationDocument doc) async {
    final database = await db;
    final cleanSrc = doc.sourceText.replaceAll('\uFFFC', ' ').trim();
    if (cleanSrc.isEmpty) return;
    final firstLine = cleanSrc
        .split('\n')
        .firstWhere((l) => l.trim().isNotEmpty, orElse: () => cleanSrc);
    final title =
        firstLine.length > 52 ? '${firstLine.substring(0, 49)}...' : firstLine;
    final srcPrev =
        cleanSrc.length > 100 ? '${cleanSrc.substring(0, 97)}...' : cleanSrc;
    final bnTrim = doc.translatedText.trim();
    final bnPrev =
        bnTrim.length > 100 ? '${bnTrim.substring(0, 97)}...' : bnTrim;

    await database.insert('translation_history', {
      'title': title,
      'source_preview': srcPrev,
      'translated_preview': bnPrev,
      'source_text': doc.sourceText,
      'translated_text': doc.translatedText,
      'document_json': doc.toJsonString(),
      'model_used': doc.modelUsed,
      'created_at': doc.createdAt,
    });
  }

  Future<List<HistoryEntry>> listHistory({int limit = 20}) async {
    final database = await db;
    final rows = await database.query(
      'translation_history',
      orderBy: 'id DESC',
      limit: limit,
    );
    return rows
        .map(
          (r) => HistoryEntry(
            id: (r['id'] as num).toInt(),
            title: r['title']?.toString() ?? '',
            sourcePreview: r['source_preview']?.toString() ?? '',
            translatedPreview: r['translated_preview']?.toString() ?? '',
            sourceText: r['source_text']?.toString() ?? '',
            translatedText: r['translated_text']?.toString() ?? '',
            documentJson: r['document_json']?.toString() ?? '',
            modelUsed: r['model_used']?.toString() ?? '',
            createdAt: r['created_at']?.toString() ?? '',
          ),
        )
        .toList();
  }

  Future<void> deleteHistory(int id) async {
    final database = await db;
    await database
        .delete('translation_history', where: 'id = ?', whereArgs: [id]);
  }

  Future<void> saveSession(
    String name,
    String sourceText,
    String translatedText,
    String documentJson,
  ) async {
    final database = await db;
    await database.insert('reading_sessions', {
      'name': name.trim().isEmpty ? 'Reading Session' : name.trim(),
      'source_text': sourceText,
      'translated_text': translatedText,
      'document_json': documentJson,
      'updated_at': DateTime.now().toUtc().toIso8601String(),
    });
  }

  Future<List<ReadingSession>> listSessions() async {
    final database = await db;
    final rows = await database.query('reading_sessions', orderBy: 'id DESC');
    return rows
        .map(
          (r) => ReadingSession(
            id: (r['id'] as num).toInt(),
            name: r['name']?.toString() ?? '',
            sourceText: r['source_text']?.toString() ?? '',
            translatedText: r['translated_text']?.toString() ?? '',
            documentJson: r['document_json']?.toString() ?? '',
            updatedAt: r['updated_at']?.toString() ?? '',
          ),
        )
        .toList();
  }

  Future<void> deleteSession(int id) async {
    final database = await db;
    await database
        .delete('reading_sessions', where: 'id = ?', whereArgs: [id]);
  }

  Future<WordLookupResult?> getWordDetails(String word) async {
    final normalized = word.trim().toLowerCase();
    if (normalized.isEmpty) return null;
    final database = await db;
    final rows = await database.query(
      'word_details_cache',
      where: 'word = ?',
      whereArgs: [normalized],
      limit: 1,
    );
    if (rows.isEmpty) return null;
    final r = rows.first;
    final extras = <String>[];
    try {
      final raw = jsonDecode(r['extra_meanings_json']?.toString() ?? '[]');
      if (raw is List) {
        extras.addAll(raw.map((e) => e.toString()));
      }
    } catch (_) {}
    return WordLookupResult(
      word: normalized,
      banglaMeaning: r['bangla_meaning']?.toString() ?? '',
      grammaticalIdentity: r['grammatical_identity']?.toString() ?? 'Word',
      extraMeanings: extras,
      source: r['source']?.toString() ?? 'cache',
      cached: true,
    );
  }

  Future<Map<String, WordLookupResult>> getWordDetailsBatch(
    List<String> words,
  ) async {
    final cleaned = words
        .map((w) => w.trim().toLowerCase())
        .where((w) => w.isNotEmpty)
        .toSet()
        .toList();
    if (cleaned.isEmpty) return {};

    final database = await db;
    final placeholders = List.filled(cleaned.length, '?').join(',');
    final rows = await database.rawQuery(
      'SELECT * FROM word_details_cache WHERE word IN ($placeholders)',
      cleaned,
    );
    final result = <String, WordLookupResult>{};
    for (final r in rows) {
      final w = r['word']?.toString() ?? '';
      if (w.isEmpty) continue;
      final extras = <String>[];
      try {
        final raw = jsonDecode(r['extra_meanings_json']?.toString() ?? '[]');
        if (raw is List) extras.addAll(raw.map((e) => e.toString()));
      } catch (_) {}
      result[w] = WordLookupResult(
        word: w,
        banglaMeaning: r['bangla_meaning']?.toString() ?? '',
        grammaticalIdentity: r['grammatical_identity']?.toString() ?? 'Word',
        extraMeanings: extras,
        source: r['source']?.toString() ?? 'cache',
        cached: true,
      );
    }
    return result;
  }

  Future<void> saveWordDetails(WordLookupResult item) async {
    final database = await db;
    await database.insert(
      'word_details_cache',
      {
        'word': item.word.trim().toLowerCase(),
        'bangla_meaning': item.banglaMeaning,
        'grammatical_identity': item.grammaticalIdentity,
        'extra_meanings_json': jsonEncode(item.extraMeanings),
        'source': item.source,
        'updated_at': DateTime.now().toUtc().toIso8601String(),
      },
      conflictAlgorithm: ConflictAlgorithm.replace,
    );
  }

  Future<void> saveWordDetailsBatch(List<WordLookupResult> items) async {
    if (items.isEmpty) return;
    final database = await db;
    final batch = database.batch();
    final now = DateTime.now().toUtc().toIso8601String();
    for (final item in items) {
      batch.insert(
        'word_details_cache',
        {
          'word': item.word.trim().toLowerCase(),
          'bangla_meaning': item.banglaMeaning,
          'grammatical_identity': item.grammaticalIdentity,
          'extra_meanings_json': jsonEncode(item.extraMeanings),
          'source': item.source,
          'updated_at': now,
        },
        conflictAlgorithm: ConflictAlgorithm.replace,
      );
    }
    await batch.commit(noResult: true);
  }

  Future<void> addApiKey({
    required String provider,
    required String label,
    required String secret,
    String accountId = '',
  }) async {
    final trimmed = secret.trim();
    if (trimmed.length < 8) {
      throw ArgumentError('API key / token looks too short.');
    }
    final masked = trimmed.length > 10
        ? '${trimmed.substring(0, 6)}...${trimmed.substring(trimmed.length - 4)}'
        : '****';
    final keyId =
        '${provider}_${DateTime.now().microsecondsSinceEpoch}';
    final database = await db;
    await database.insert('api_keys', {
      'key_id': keyId,
      'provider': provider,
      'label': label.trim().isEmpty ? provider.toUpperCase() : label.trim(),
      'masked_key': masked,
      'account_id': accountId.trim(),
      'secret_value': trimmed,
      'enabled': 1,
      'request_count': 0,
      'status': 'ready',
      'created_at': DateTime.now().toUtc().toIso8601String(),
    });
  }

  Future<List<ApiKeyRecord>> listApiKeys({String? provider}) async {
    final database = await db;
    final rows = await database.query(
      'api_keys',
      where: provider == null ? null : 'provider = ?',
      whereArgs: provider == null ? null : [provider],
      orderBy: 'created_at DESC',
    );
    return rows
        .map(
          (r) => ApiKeyRecord(
            keyId: r['key_id']?.toString() ?? '',
            provider: r['provider']?.toString() ?? '',
            label: r['label']?.toString() ?? '',
            maskedKey: r['masked_key']?.toString() ?? '',
            accountId: r['account_id']?.toString() ?? '',
            enabled: (r['enabled'] as num?)?.toInt() == 1,
            requestCount: (r['request_count'] as num?)?.toInt() ?? 0,
            status: r['status']?.toString() ?? 'ready',
          ),
        )
        .toList();
  }

  Future<String?> getActiveSecret(String provider) async {
    final database = await db;
    final rows = await database.query(
      'api_keys',
      where: 'provider = ? AND enabled = 1',
      whereArgs: [provider],
      orderBy: 'request_count ASC',
      limit: 1,
    );
    if (rows.isEmpty) return null;
    final keyId = rows.first['key_id']?.toString() ?? '';
    if (keyId.isNotEmpty) {
      await database.rawUpdate(
        'UPDATE api_keys SET request_count = request_count + 1 WHERE key_id = ?',
        [keyId],
      );
    }
    return rows.first['secret_value']?.toString();
  }

  Future<void> toggleApiKey(String keyId, bool enabled) async {
    final database = await db;
    await database.update(
      'api_keys',
      {'enabled': enabled ? 1 : 0},
      where: 'key_id = ?',
      whereArgs: [keyId],
    );
  }

  Future<void> removeApiKey(String keyId) async {
    final database = await db;
    await database.delete('api_keys', where: 'key_id = ?', whereArgs: [keyId]);
  }

  Future<void> setMeta(String key, String value) async {
    final database = await db;
    await database.insert(
      'app_meta',
      {'meta_key': key, 'meta_value': value},
      conflictAlgorithm: ConflictAlgorithm.replace,
    );
  }

  Future<String?> getMeta(String key) async {
    final database = await db;
    final rows = await database.query(
      'app_meta',
      where: 'meta_key = ?',
      whereArgs: [key],
      limit: 1,
    );
    if (rows.isEmpty) return null;
    return rows.first['meta_value']?.toString();
  }
}
