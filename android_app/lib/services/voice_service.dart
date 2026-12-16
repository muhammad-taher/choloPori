import 'dart:async';
import 'dart:io' show Platform;
import 'dart:math' as math;
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart';
import 'package:speech_to_text/speech_to_text.dart';

final RegExp _voiceTokenRe = RegExp(r"[A-Za-z0-9]+(?:['\u2019-][A-Za-z0-9]+)*");

String _stemEn(String word) {
  var low = word.trim().toLowerCase();
  if (low.length <= 3) return low;
  if ((low.endsWith("'s") || low.endsWith('\u2019s')) && low.length > 3) {
    low = low.substring(0, low.length - 2);
  }
  if (low.endsWith('ies') && low.length > 4) {
    return '${low.substring(0, low.length - 3)}y';
  }
  if (low.endsWith('es') && low.length > 4) {
    return low.substring(0, low.length - 2);
  }
  if (low.endsWith('s') && !low.endsWith('ss') && low.length > 3) {
    return low.substring(0, low.length - 1);
  }
  if (low.endsWith('ing') && low.length > 5) {
    return low.substring(0, low.length - 3);
  }
  if (low.endsWith('ed') && low.length > 4) {
    return low.substring(0, low.length - 2);
  }
  if (low.endsWith('ly') && low.length > 4) {
    return low.substring(0, low.length - 2);
  }
  return low;
}

int _levenshtein(String a, String b) {
  if (a == b) return 0;
  if (a.isEmpty) return b.length;
  if (b.isEmpty) return a.length;
  var prev = List<int>.generate(b.length + 1, (i) => i);
  for (var i = 0; i < a.length; i++) {
    final curr = List<int>.filled(b.length + 1, 0);
    curr[0] = i + 1;
    for (var j = 0; j < b.length; j++) {
      final cost = a[i] == b[j] ? 0 : 1;
      curr[j + 1] = math.min(
        curr[j] + 1,
        math.min(prev[j + 1] + 1, prev[j] + cost),
      );
    }
    prev = curr;
  }
  return prev.last;
}

class SpokenWordMatch {
  final int start;
  final int end;
  final String word;

  const SpokenWordMatch({
    required this.start,
    required this.end,
    required this.word,
  });
}

SpokenWordMatch? findSpokenWordMatch(
  String sourceText,
  List<String> spokenWords, {
  int? anchorPos,
}) {
  if (sourceText.isEmpty || spokenWords.isEmpty) return null;

  final tokens = <(int, int, String, String)>[];
  for (final m in _voiceTokenRe.allMatches(sourceText)) {
    final raw = m.group(0)!;
    final clean = raw.toLowerCase().replaceAll(RegExp(r"^['\u2019-]+|['\u2019-]+$"), '');
    if (clean.isEmpty) continue;
    tokens.add((m.start, m.end, raw, clean));
  }
  if (tokens.isEmpty) return null;

  final spokenClean = <String>[];
  for (final w in spokenWords) {
    for (final m in _voiceTokenRe.allMatches(w)) {
      final c = m.group(0)!.toLowerCase().replaceAll(RegExp(r"^['\u2019-]+|['\u2019-]+$"), '');
      if (c.isNotEmpty) spokenClean.add(c);
    }
  }
  if (spokenClean.isEmpty) return null;

  final candidates = <String>[];
  if (spokenClean.length >= 2) {
    for (var i = spokenClean.length - 1; i >= 1; i--) {
      candidates.add('${spokenClean[i - 1]}-${spokenClean[i]}');
    }
  }
  for (final w in spokenClean.reversed) {
    if (!candidates.contains(w)) candidates.add(w);
  }

  SpokenWordMatch? pickBest(List<(int, int, String, String)> hits) {
    if (hits.isEmpty) return null;
    if (hits.length == 1 || anchorPos == null) {
      final h = hits.first;
      return SpokenWordMatch(start: h.$1, end: h.$2, word: h.$3);
    }
    hits.sort((a, b) {
      final distA = (a.$1 - anchorPos).abs() + (a.$1 < anchorPos ? 120 : 0);
      final distB = (b.$1 - anchorPos).abs() + (b.$1 < anchorPos ? 120 : 0);
      return distA.compareTo(distB);
    });
    final best = hits.first;
    return SpokenWordMatch(start: best.$1, end: best.$2, word: best.$3);
  }

  // Exact match
  for (final cand in candidates) {
    final hits = tokens.where((t) => t.$4 == cand).toList();
    if (hits.isNotEmpty) return pickBest(hits);
  }

  // Stem / inflection match
  for (final cand in candidates) {
    final stem = _stemEn(cand);
    if (stem.length < 3) continue;
    final hits = tokens.where((t) => _stemEn(t.$4) == stem).toList();
    if (hits.isNotEmpty) return pickBest(hits);
  }

  // Fuzzy Levenshtein match for ASR variations
  for (final cand in candidates) {
    if (cand.length < 5) continue;
    var bestScore = 0.0;
    final hits = <(int, int, String, String)>[];
    for (final t in tokens) {
      if ((t.$4.length - cand.length).abs() > 2) continue;
      final maxLen = math.max(t.$4.length, cand.length);
      final sim = 1.0 - (_levenshtein(cand, t.$4) / maxLen);
      if (sim >= 0.78) {
        if (sim > bestScore + 0.01) {
          bestScore = sim;
          hits
            ..clear()
            ..add(t);
        } else if ((sim - bestScore).abs() <= 0.01) {
          hits.add(t);
        }
      }
    }
    if (hits.isNotEmpty) return pickBest(hits);
  }

  return null;
}

class VoiceService {
  static const MethodChannel _nativeChannel = MethodChannel('com.cholopori/voice');
  static const EventChannel _nativeEvents =
      EventChannel('com.cholopori/voice_events');

  final SpeechToText _speech = SpeechToText();
  bool _initialized = false;
  bool _active = false;
  int _generation = 0;
  int _lastWordCount = 0;
  String _lastTailWord = '';
  Timer? _restartTimer;
  StreamSubscription<dynamic>? _nativeSub;

  void Function()? _onReadyCb;
  void Function(List<String> words, String fullTranscript)? _onWordsCb;
  void Function(String status)? _onStatusCb;
  void Function(String error)? _onErrorCb;

  bool get isListening => _active;

  bool get _useNativeAndroid => !kIsWeb && Platform.isAndroid;

  void _emitTranscriptDelta(
    String rawText,
    void Function(List<String> words, String fullTranscript) onWords,
  ) {
    final text = rawText.trim();
    if (text.isEmpty) return;
    final tokens =
        text.split(RegExp(r'\s+')).where((t) => t.isNotEmpty).toList();
    final delta = <String>[];
    if (tokens.length > _lastWordCount) {
      delta.addAll(tokens.sublist(_lastWordCount));
    } else if (tokens.length == _lastWordCount &&
        tokens.isNotEmpty &&
        tokens.last != _lastTailWord) {
      delta.add(tokens.last);
    }
    _lastWordCount = tokens.length;
    if (tokens.isNotEmpty) _lastTailWord = tokens.last;

    if (delta.isNotEmpty) {
      onWords(delta, text);
    }
  }

  Future<void> start({
    required void Function() onReady,
    required void Function(List<String> words, String fullTranscript) onWords,
    required void Function(String status) onStatus,
    required void Function(String error) onError,
  }) async {
    _active = true;
    _generation++;
    _onReadyCb = onReady;
    _onWordsCb = onWords;
    _onStatusCb = onStatus;
    _onErrorCb = onError;
    final myGen = _generation;

    if (_useNativeAndroid) {
      await _startNativeAndroid(
        myGen: myGen,
        onReady: onReady,
        onWords: onWords,
        onStatus: onStatus,
        onError: onError,
      );
      return;
    }

    if (!_initialized) {
      final ok = await _speech.initialize(
        onStatus: (status) {
          if (!_active) return;
          if (status == 'done' || status == 'notListening') {
            final cbWords = _onWordsCb;
            final cbStatus = _onStatusCb;
            final cbError = _onErrorCb;
            if (cbWords == null || cbStatus == null || cbError == null) return;
            _scheduleRestart(
              myGen: _generation,
              onWords: cbWords,
              onStatus: cbStatus,
              onError: cbError,
            );
          }
        },
        onError: (err) {
          if (!_active) return;
          final msg = err.errorMsg.toLowerCase();
          if (msg.contains('permission') || msg.contains('denied')) {
            _active = false;
            _onErrorCb?.call(
              'Microphone permission was denied. Allow Microphone access in Android Settings.',
            );
            return;
          }
          final cbWords = _onWordsCb;
          final cbStatus = _onStatusCb;
          final cbError = _onErrorCb;
          if (cbWords == null || cbStatus == null || cbError == null) return;
          _scheduleRestart(
            myGen: _generation,
            onWords: cbWords,
            onStatus: cbStatus,
            onError: cbError,
            delayMs: 300,
          );
        },
      );
      if (!ok) {
        _active = false;
        onError(
          'Speech recognition is unavailable on this device or microphone permission was denied.',
        );
        return;
      }
      _initialized = true;
    }

    if (!_active || myGen != _generation) return;
    onReady();
    await _beginListenPass(myGen: myGen, onWords: onWords, onStatus: onStatus);
  }

  Future<void> _startNativeAndroid({
    required int myGen,
    required void Function() onReady,
    required void Function(List<String> words, String fullTranscript) onWords,
    required void Function(String status) onStatus,
    required void Function(String error) onError,
  }) async {
    await _nativeSub?.cancel();
    _nativeSub = null;
    _lastWordCount = 0;
    _lastTailWord = '';

    _nativeSub = _nativeEvents.receiveBroadcastStream().listen(
      (event) {
        if (!_active || myGen != _generation || event is! Map) return;
        final type = event['type']?.toString() ?? '';
        final text = event['text']?.toString() ?? '';
        switch (type) {
          case 'ready':
            _onReadyCb?.call();
            break;
          case 'partial':
            _emitTranscriptDelta(text, onWords);
            break;
          case 'segment':
            _emitTranscriptDelta(text, onWords);
            _lastWordCount = 0;
            _lastTailWord = '';
            break;
          case 'status':
            if (text.isNotEmpty) onStatus(text);
            break;
          case 'error':
            _active = false;
            onError(
              text.isNotEmpty
                  ? text
                  : 'Speech recognition error on this device.',
            );
            break;
        }
      },
      onError: (_) {
        if (!_active || myGen != _generation) return;
        _active = false;
        onError('Native speech stream failed.');
      },
    );

    try {
      var res = await _nativeChannel.invokeMethod<String>('start');
      if (!_active || myGen != _generation) return;

      if (res == 'needs_permission') {
        // Trigger standard Android runtime RECORD_AUDIO prompt safely
        final ok = await _speech.initialize();
        try {
          await _speech.stop();
        } catch (_) {}
        if (!_active || myGen != _generation) return;
        if (!ok) {
          _active = false;
          onError(
            'Microphone permission was denied. Allow Microphone access in Android Settings.',
          );
          return;
        }
        _initialized = true;
        res = await _nativeChannel.invokeMethod<String>('start');
        if (!_active || myGen != _generation) return;
        if (res != 'started') {
          _active = false;
          onError(
            'Microphone permission is required for continuous Voice Mode.',
          );
          return;
        }
      }
    } on PlatformException catch (exc) {
      if (!_active || myGen != _generation) return;
      _active = false;
      onError(
        exc.message ??
            'Speech recognition is unavailable on this device.',
      );
    }
  }

  Future<void> _beginListenPass({
    required int myGen,
    required void Function(List<String> words, String fullTranscript) onWords,
    required void Function(String status) onStatus,
  }) async {
    if (!_active || myGen != _generation) return;
    _lastWordCount = 0;
    _lastTailWord = '';

    await _speech.listen(
      onResult: (result) {
        if (!_active || myGen != _generation) return;
        _emitTranscriptDelta(result.recognizedWords, onWords);
        if (result.finalResult && _active && myGen == _generation) {
          _scheduleRestart(
            myGen: myGen,
            onWords: onWords,
            onStatus: onStatus,
            onError: (_) {},
            delayMs: 120,
          );
        }
      },
      listenFor: const Duration(seconds: 55),
      pauseFor: const Duration(seconds: 10),
      listenOptions: SpeechListenOptions(
        partialResults: true,
        cancelOnError: false,
        listenMode: ListenMode.dictation,
      ),
    );
  }

  void _scheduleRestart({
    required int myGen,
    required void Function(List<String> words, String fullTranscript) onWords,
    required void Function(String status) onStatus,
    required void Function(String error) onError,
    int delayMs = 150,
  }) {
    _restartTimer?.cancel();
    _restartTimer = Timer(Duration(milliseconds: delayMs), () async {
      if (!_active || myGen != _generation) return;
      if (!_speech.isListening) {
        try {
          await _beginListenPass(
            myGen: myGen,
            onWords: onWords,
            onStatus: onStatus,
          );
        } catch (exc) {
          onStatus('Voice reconnecting...');
        }
      }
    });
  }

  Future<void> stop() async {
    _active = false;
    _generation++;
    _restartTimer?.cancel();
    _restartTimer = null;
    await _nativeSub?.cancel();
    _nativeSub = null;
    if (_useNativeAndroid) {
      try {
        await _nativeChannel.invokeMethod<void>('stop');
      } catch (_) {}
      return;
    }
    try {
      await _speech.stop();
    } catch (_) {}
  }
}
