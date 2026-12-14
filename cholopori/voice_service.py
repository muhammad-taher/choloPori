"""Continuous Voice Mode speech recognition and visible-word matching for CholoPori."""

from __future__ import annotations

import collections
import difflib
import hashlib
import importlib.util
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable

from cholopori.config import get_app_data_dir, get_bundled_helper_path

_EN_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:['\u2019-][A-Za-z0-9]+)*")
DEFAULT_WHISPER_MODEL = os.environ.get("CHOLOPORI_WHISPER_MODEL", "base.en")

_WHISPER_HALLUCINATIONS: set[str] = {
    "thank you",
    "thanks for watching",
    "thank you for watching",
    "thank you so much",
    "subscribe",
    "bye",
    "you",
    "okay",
    "subtitles by",
}


def _extract_whisper_words(text: str) -> list[str]:
    """Extract spoken English tokens from Whisper output while dropping silence hallucinations."""
    normalized = " ".join(text.strip().lower().strip(".,!?;:\"'`~()[]{}").split())
    if not normalized:
        return []
    if normalized in _WHISPER_HALLUCINATIONS or normalized.startswith(
        ("thanks for watching", "thank you for watching", "subtitles by")
    ):
        return []
    return _EN_TOKEN_RE.findall(text)


class VoiceServiceError(Exception):
    """User-friendly error raised by VoiceRecognitionService."""


def _stem_en(word: str) -> str:
    """Lightweight English stemmer for matching spoken singular/plural/inflected forms."""
    low = word.strip().lower()
    if len(low) <= 3:
        return low
    if low.endswith(("'s", "\u2019s")) and len(low) > 3:
        low = low[:-2]
    if low.endswith("ies") and len(low) > 4:
        return low[:-3] + "y"
    if low.endswith("ied") and len(low) > 4:
        return low[:-3] + "y"
    if low.endswith("es") and len(low) > 4:
        return low[:-2]
    if low.endswith("s") and not low.endswith("ss") and len(low) > 4:
        return low[:-1]
    if low.endswith("ed") and len(low) > 4:
        return low[:-2]
    if low.endswith("ing") and len(low) > 5:
        return low[:-3]
    return low


def extract_visible_hints(
    source_text: str,
    visible_range: tuple[int, int],
    max_hints: int = 250,
) -> list[str]:
    """Extract unique English words from the currently visible window for ASR boosting."""
    if not source_text:
        return []
    vis_start = max(0, visible_range[0])
    vis_end = min(len(source_text), visible_range[1])
    if vis_end <= vis_start:
        return []

    hints: list[str] = []
    seen: set[str] = set()
    for match in _EN_TOKEN_RE.finditer(source_text, vis_start, vis_end):
        raw = match.group(0)
        low = raw.lower()
        if len(low) < 2 or low in seen:
            continue
        seen.add(low)
        hints.append(raw)
        if len(hints) >= max_hints:
            break
    return hints


def find_spoken_word_match(
    source_text: str,
    visible_range: tuple[int, int],
    spoken_words: list[str],
    *,
    anchor_pos: int | None = None,
) -> tuple[int, int, str] | None:
    """
    Match the most recently spoken English word(s) against words currently visible
    in `source_text[vis_start:vis_end]`.

    Returns `(abs_start, abs_end, matched_raw_word)` or `None`.
    """
    if not source_text or not spoken_words:
        return None

    vis_start = max(0, visible_range[0])
    vis_end = min(len(source_text), visible_range[1])
    if vis_end <= vis_start:
        return None

    # Tokenize visible words: (abs_start, abs_end, raw, low, no_hyphen_low, stem)
    visible_tokens: list[tuple[int, int, str, str, str, str]] = []
    for m in _EN_TOKEN_RE.finditer(source_text, vis_start, vis_end):
        raw = m.group(0)
        low = raw.lower()
        no_hyph = low.replace("-", "").replace("'", "").replace("\u2019", "")
        visible_tokens.append((m.start(), m.end(), raw, low, no_hyph, _stem_en(low)))

    if not visible_tokens:
        return None

    # Clean spoken tokens and preserve chronological order
    cleaned_spoken: list[str] = []
    for tok in spoken_words:
        for sub in _EN_TOKEN_RE.findall(str(tok)):
            cleaned_spoken.append(sub.lower())

    if not cleaned_spoken:
        return None

    # Build candidate spoken strings from most recent backward, including adjacent
    # 2-word combinations (e.g., ["well", "crafted"] -> "well-crafted")
    candidates: list[str] = []
    for idx in range(len(cleaned_spoken) - 1, -1, -1):
        w = cleaned_spoken[idx]
        if idx > 0:
            prev_w = cleaned_spoken[idx - 1]
            if len(prev_w) >= 2 and len(w) >= 2:
                candidates.append(f"{prev_w}-{w}")
        candidates.append(w)

    def _pick_best_occurrence(
        matches: list[tuple[int, int, str, str, str, str]],
    ) -> tuple[int, int, str]:
        if anchor_pos is None or len(matches) == 1:
            chosen = matches[0]
            return chosen[0], chosen[1], chosen[2]

        def rank(tok: tuple[int, int, str, str, str, str]) -> tuple[int, int]:
            # Prefer matches at or ahead of anchor_pos, then closest distance
            s = tok[0]
            ahead_penalty = 0 if s >= anchor_pos else 1
            return (ahead_penalty, abs(s - anchor_pos))

        chosen = min(matches, key=rank)
        return chosen[0], chosen[1], chosen[2]

    for cand in candidates:
        cand_no_hyph = cand.replace("-", "").replace("'", "").replace("\u2019", "")
        if not cand_no_hyph:
            continue

        # Tier 1: Exact case-insensitive or hyphen-stripped match
        exact_hits = [
            t for t in visible_tokens if t[3] == cand or t[4] == cand_no_hyph
        ]
        if exact_hits:
            return _pick_best_occurrence(exact_hits)

        # Skip 1-char noise tokens for stem and fuzzy tiers
        if len(cand_no_hyph) < 4:
            continue

        # Tier 2: Stem / inflection match (e.g. "editorial" <-> "editorials")
        cand_stem = _stem_en(cand)
        if len(cand_stem) >= 4:
            stem_hits = [t for t in visible_tokens if t[5] == cand_stem]
            if stem_hits:
                return _pick_best_occurrence(stem_hits)

        # Tier 3: Fuzzy ASR match for minor speech-to-text spelling variations
        fuzzy_hits: list[tuple[float, tuple[int, int, str, str, str, str]]] = []
        for t in visible_tokens:
            if len(t[4]) < 4 or t[4][0] != cand_no_hyph[0]:
                continue
            ratio = difflib.SequenceMatcher(None, cand_no_hyph, t[4]).ratio()
            if ratio >= 0.82:
                fuzzy_hits.append((ratio, t))
        if fuzzy_hits:
            best_ratio = max(r for r, _ in fuzzy_hits)
            top_matches = [t for r, t in fuzzy_hits if abs(r - best_ratio) < 0.01]
            return _pick_best_occurrence(top_matches)

    return None


_VOICE_INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleIdentifier</key>
    <string>com.cholopori.voicehelper</string>
    <key>CFBundleName</key>
    <string>CholoPoriVoice</string>
    <key>NSMicrophoneUsageDescription</key>
    <string>CholoPori uses the microphone in Voice Mode to detect spoken English words in your reading panel.</string>
    <key>NSSpeechRecognitionUsageDescription</key>
    <string>CholoPori uses Speech Recognition in Voice Mode to match English words you read aloud.</string>
</dict>
</plist>
"""

_VOICE_SWIFT_SOURCE = r"""
import AVFoundation
import Foundation
import Speech

func emitJSON(_ payload: [String: Any]) {
    if let data = try? JSONSerialization.data(withJSONObject: payload, options: []),
       let text = String(data: data, encoding: .utf8) {
        print(text)
        fflush(stdout)
    }
}

func emitError(_ msg: String) {
    emitJSON(["type": "error", "message": msg])
}

var hintWords: [String] = []
let args = CommandLine.arguments
if let idx = args.firstIndex(of: "--hints"), idx + 1 < args.count {
    let hintPath = args[idx + 1]
    if let content = try? String(contentsOfFile: hintPath, encoding: .utf8) {
        hintWords = content.split(separator: "\n").map { String($0) }.filter { !$0.isEmpty }
    }
}

guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US")) else {
    emitError("English (en-US) speech recognizer is unavailable on this Mac.")
    exit(1)
}

final class ContinuousVoiceListener {
    let recognizer: SFSpeechRecognizer
    let hints: [String]
    let audioEngine = AVAudioEngine()
    let requestLock = NSLock()
    var currentRequest: SFSpeechAudioBufferRecognitionRequest?
    var currentTask: SFSpeechRecognitionTask?
    var recycleTimer: Timer?
    var restartWorkItem: DispatchWorkItem?
    var configObserver: NSObjectProtocol?
    var taskID: UInt64 = 0
    var recoverableRetryCount = 0
    var immediateFailureCount = 0
    var useOnDevice: Bool
    var taskStartTime: CFAbsoluteTime = 0
    var taskReceivedSpeech = false
    var isReconfiguringAudio = false
    var lastSegmentCount = 0
    var lastTailWord = ""
    var stopping = false

    init(recognizer: SFSpeechRecognizer, hints: [String]) {
        self.recognizer = recognizer
        self.hints = hints
        self.useOnDevice = recognizer.supportsOnDeviceRecognition
    }

    func installAudioTapAndStartEngine(emitStartupErrors: Bool) -> Bool {
        if !emitStartupErrors && isReconfiguringAudio {
            return false
        }
        isReconfiguringAudio = true
        defer { isReconfiguringAudio = false }

        if audioEngine.isRunning {
            audioEngine.stop()
        }
        let inputNode = audioEngine.inputNode
        inputNode.removeTap(onBus: 0)
        if !emitStartupErrors {
            audioEngine.reset()
        }

        let format = audioEngine.inputNode.outputFormat(forBus: 0)
        if format.sampleRate == 0 || format.channelCount == 0 {
            if emitStartupErrors {
                emitError("No active microphone input device was found.")
                exit(5)
            }
            return false
        }

        audioEngine.inputNode.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
            guard let self = self else { return }
            self.requestLock.lock()
            let req = self.currentRequest
            self.requestLock.unlock()
            req?.append(buffer)
        }

        audioEngine.prepare()
        do {
            try audioEngine.start()
            return true
        } catch {
            if emitStartupErrors {
                emitError("Could not start microphone audio engine: \(error.localizedDescription)")
                exit(6)
            }
            return false
        }
    }

    func isRecoverableSpeechError(_ err: NSError) -> Bool {
        let recoverableCodes: Set<Int> = [203, 209, 216, 301, 1101, 1107, 1110]
        if recoverableCodes.contains(err.code) {
            return true
        }
        let recoverableDomains: Set<String> = [
            "kAFAssistantErrorDomain",
            "kLSRErrorDomain",
            "SFSpeechErrorDomain"
        ]
        if recoverableDomains.contains(err.domain) {
            return true
        }
        let desc = err.localizedDescription.lowercased()
        return desc.contains("cancel")
            || desc.contains("no speech")
            || desc.contains("retry")
            || desc.contains("interrupted")
            || desc.contains("timed out")
            || desc.contains("timeout")
    }

    func scheduleRestart(delay: TimeInterval) {
        if stopping { return }
        restartWorkItem?.cancel()
        let work = DispatchWorkItem { [weak self] in
            guard let self = self, !self.stopping else { return }
            self.beginRecognitionTask()
        }
        restartWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    func start() {
        let sem = DispatchSemaphore(value: 0)
        var speechGranted = false
        var micGranted = false

        SFSpeechRecognizer.requestAuthorization { status in
            speechGranted = (status == .authorized)
            sem.signal()
        }
        sem.wait()

        if !speechGranted {
            emitError("Speech Recognition permission was denied. Enable it in System Settings -> Privacy & Security -> Speech Recognition.")
            exit(2)
        }

        AVCaptureDevice.requestAccess(for: .audio) { granted in
            micGranted = granted
            sem.signal()
        }
        sem.wait()

        if !micGranted {
            emitError("Microphone permission was denied. Enable it in System Settings -> Privacy & Security -> Microphone.")
            exit(3)
        }

        if !recognizer.isAvailable {
            emitError("Speech recognizer is currently unavailable. Check your microphone or macOS Dictation settings.")
            exit(4)
        }

        _ = installAudioTapAndStartEngine(emitStartupErrors: true)

        configObserver = NotificationCenter.default.addObserver(
            forName: .AVAudioEngineConfigurationChange,
            object: audioEngine,
            queue: .main
        ) { [weak self] _ in
            guard let self = self, !self.stopping else { return }
            if self.installAudioTapAndStartEngine(emitStartupErrors: false) {
                self.scheduleRestart(delay: 0.25)
            } else {
                self.scheduleRestart(delay: 0.75)
            }
        }

        emitJSON(["type": "ready", "on_device": useOnDevice])
        beginRecognitionTask()
    }

    func beginRecognitionTask() {
        if stopping { return }

        if !audioEngine.isRunning {
            _ = installAudioTapAndStartEngine(emitStartupErrors: false)
        }

        recycleTimer?.invalidate()
        recycleTimer = nil
        restartWorkItem?.cancel()
        restartWorkItem = nil

        taskID &+= 1
        let myTaskID = taskID
        taskStartTime = CFAbsoluteTimeGetCurrent()
        taskReceivedSpeech = false

        requestLock.lock()
        let oldRequest = currentRequest
        currentRequest = nil
        requestLock.unlock()
        oldRequest?.endAudio()

        let oldTask = currentTask
        currentTask = nil
        oldTask?.cancel()

        lastSegmentCount = 0
        lastTailWord = ""

        let req = SFSpeechAudioBufferRecognitionRequest()
        req.shouldReportPartialResults = true
        req.requiresOnDeviceRecognition = useOnDevice
        if !hints.isEmpty {
            req.contextualStrings = Array(hints.prefix(250))
        }

        requestLock.lock()
        currentRequest = req
        requestLock.unlock()

        currentTask = recognizer.recognitionTask(with: req) { [weak self] result, error in
            DispatchQueue.main.async {
                guard let self = self, !self.stopping, myTaskID == self.taskID else { return }

                if let res = result {
                    let segments = res.bestTranscription.segments.map { $0.substring }
                    if !segments.isEmpty {
                        self.taskReceivedSpeech = true
                        self.immediateFailureCount = 0
                        self.recoverableRetryCount = 0
                        var delta: [String] = []
                        if segments.count > self.lastSegmentCount {
                            delta = Array(segments[self.lastSegmentCount..<segments.count])
                        } else if segments.count == self.lastSegmentCount, let last = segments.last, last != self.lastTailWord {
                            delta = [last]
                        }
                        self.lastSegmentCount = segments.count
                        self.lastTailWord = segments.last ?? ""

                        if !delta.isEmpty {
                            emitJSON([
                                "type": "words",
                                "words": delta,
                                "transcript": res.bestTranscription.formattedString
                            ])
                        }
                    }
                    if res.isFinal {
                        self.scheduleRestart(delay: 0.05)
                        return
                    }
                }

                if let err = error as NSError? {
                    let elapsed = CFAbsoluteTimeGetCurrent() - self.taskStartTime
                    if !self.taskReceivedSpeech && elapsed < 2.0 {
                        if self.useOnDevice {
                            self.useOnDevice = false
                            self.immediateFailureCount = 0
                            emitJSON(["type": "ready", "on_device": false])
                            self.scheduleRestart(delay: 0.2)
                        } else {
                            self.immediateFailureCount += 1
                            if self.immediateFailureCount >= 3 {
                                emitError("Speech recognition failed (\(err.domain) #\(err.code)): \(err.localizedDescription)")
                                self.stop()
                                exit(7)
                            } else {
                                self.scheduleRestart(delay: 0.35)
                            }
                        }
                    } else {
                        self.immediateFailureCount = 0
                        if self.isRecoverableSpeechError(err) {
                            self.recoverableRetryCount += 1
                            let delay = min(2.0, 0.25 * Double(self.recoverableRetryCount))
                            self.scheduleRestart(delay: delay)
                        } else {
                            emitError("Speech recognition error: \(err.localizedDescription)")
                            self.stop()
                            exit(7)
                        }
                    }
                }
            }
        }

        // Apple Speech enforces ~60s limit per recognition task; recycle at 45s seamlessly
        recycleTimer = Timer.scheduledTimer(withTimeInterval: 45.0, repeats: false) { [weak self] _ in
            guard let self = self, !self.stopping else { return }
            self.recoverableRetryCount = 0
            self.beginRecognitionTask()
        }
    }

    func stop() {
        stopping = true
        taskID &+= 1
        recycleTimer?.invalidate()
        recycleTimer = nil
        restartWorkItem?.cancel()
        restartWorkItem = nil

        if let observer = configObserver {
            NotificationCenter.default.removeObserver(observer)
            configObserver = nil
        }

        requestLock.lock()
        let oldRequest = currentRequest
        currentRequest = nil
        requestLock.unlock()
        oldRequest?.endAudio()

        currentTask?.cancel()
        currentTask = nil

        if audioEngine.isRunning {
            audioEngine.stop()
        }
        audioEngine.inputNode.removeTap(onBus: 0)
    }
}

let listener = ContinuousVoiceListener(recognizer: recognizer, hints: hintWords)

signal(SIGTERM, SIG_IGN)
signal(SIGINT, SIG_IGN)
let termSource = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
termSource.setEventHandler {
    listener.stop()
    exit(0)
}
termSource.resume()

let intSource = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
intSource.setEventHandler {
    listener.stop()
    exit(0)
}
intSource.resume()

DispatchQueue.global(qos: .userInitiated).async {
    DispatchQueue.main.async {
        listener.start()
    }
}

RunLoop.main.run()
"""

_WINDOWS_VOICE_PS_SCRIPT = r"""
param(
    [string]$HintsFile = ""
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

function Emit-VoiceJson([hashtable]$Obj) {
    $json = $Obj | ConvertTo-Json -Compress
    [Console]::Out.WriteLine($json)
    [Console]::Out.Flush()
}

try {
    Add-Type -AssemblyName System.Speech
} catch {
    Emit-VoiceJson @{ type = "error"; message = "Windows Speech Recognition (.NET System.Speech) is unavailable." }
    exit 2
}

$engine = $null
try {
    $recognizers = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
    $chosen = $recognizers | Where-Object { $_.Culture.Name -eq "en-US" } | Select-Object -First 1
    if (-not $chosen) {
        $chosen = $recognizers | Where-Object { $_.Culture.TwoLetterISOLanguageName -eq "en" } | Select-Object -First 1
    }
    if (-not $chosen) {
        $chosen = $recognizers | Select-Object -First 1
    }
    if ($chosen) {
        $engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($chosen)
    } else {
        $engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine
    }
} catch {
    Emit-VoiceJson @{ type = "error"; message = ("Could not initialize English speech recognizer: " + $_.Exception.Message) }
    exit 3
}

$loadedHints = $false
if ($HintsFile -and (Test-Path -LiteralPath $HintsFile)) {
    try {
        $rawWords = @(Get-Content -LiteralPath $HintsFile -Encoding UTF8 |
            ForEach-Object { $_.Trim() } |
            Where-Object { $_ -ne "" } |
            Select-Object -First 250)
        if ($rawWords.Count -gt 0) {
            $choices = New-Object System.Speech.Recognition.Choices
            foreach ($w in $rawWords) {
                $choices.Add($w)
            }
            $gb = New-Object System.Speech.Recognition.GrammarBuilder($choices)
            if ($engine.RecognizerInfo -and $engine.RecognizerInfo.Culture) {
                $gb.Culture = $engine.RecognizerInfo.Culture
            }
            $hintGrammar = New-Object System.Speech.Recognition.Grammar($gb)
            $hintGrammar.Weight = 0.85
            $engine.LoadGrammar($hintGrammar)
            $loadedHints = $true
        }
    } catch {
        # Continue cleanly with DictationGrammar fallback
    }
}

try {
    $dictGrammar = New-Object System.Speech.Recognition.DictationGrammar
    $dictGrammar.Weight = if ($loadedHints) { 0.45 } else { 1.0 }
    $engine.LoadGrammar($dictGrammar)
} catch {
    if (-not $loadedHints) {
        Emit-VoiceJson @{ type = "error"; message = ("Could not load speech grammar: " + $_.Exception.Message) }
        exit 4
    }
}

try {
    $engine.InitialSilenceTimeout = [TimeSpan]::Zero
    $engine.BabbleTimeout = [TimeSpan]::Zero
    $engine.SetInputToDefaultAudioDevice()
} catch {
    Emit-VoiceJson @{ type = "error"; message = ("No active Windows microphone input device was found: " + $_.Exception.Message) }
    exit 5
}

$hypSub = Register-ObjectEvent -InputObject $engine -EventName "SpeechHypothesized" -SourceIdentifier "CholoPoriSpeechHyp"
$recSub = Register-ObjectEvent -InputObject $engine -EventName "SpeechRecognized" -SourceIdentifier "CholoPoriSpeechRec"

try {
    $engine.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
    Emit-VoiceJson @{ type = "ready"; on_device = $true }

    $lastCount = 0
    $lastTail = ""

    while ($true) {
        $evt = Wait-Event -Timeout 1
        if (-not $evt) { continue }
        $src = $evt.SourceIdentifier
        $text = ""
        try {
            if ($evt.SourceEventArgs -and $evt.SourceEventArgs.Result) {
                $text = [string]$evt.SourceEventArgs.Result.Text
            }
        } finally {
            Remove-Event -EventIdentifier $evt.EventIdentifier -ErrorAction SilentlyContinue
        }

        if ($src -ne "CholoPoriSpeechHyp" -and $src -ne "CholoPoriSpeechRec") {
            continue
        }

        $trimmed = $text.Trim()
        if ($trimmed -ne "") {
            $tokens = @($trimmed -split "\s+" | Where-Object { $_ -ne "" })
            if ($tokens.Count -gt 0) {
                $delta = @()
                if ($tokens.Count -gt $lastCount) {
                    $delta = @($tokens[$lastCount..($tokens.Count - 1)])
                } elseif ($tokens.Count -eq $lastCount -and $tokens[-1] -ne $lastTail) {
                    $delta = @($tokens[-1])
                }
                $lastCount = $tokens.Count
                $lastTail = $tokens[-1]
                if ($delta.Count -gt 0) {
                    Emit-VoiceJson @{
                        type = "words"
                        words = @($delta)
                        transcript = $trimmed
                    }
                }
            }
        }

        if ($src -eq "CholoPoriSpeechRec") {
            $lastCount = 0
            $lastTail = ""
        }
    }
} catch {
    Emit-VoiceJson @{ type = "error"; message = ("Windows Speech error: " + $_.Exception.Message) }
    exit 6
} finally {
    Unregister-Event -SourceIdentifier "CholoPoriSpeechHyp" -ErrorAction SilentlyContinue
    Unregister-Event -SourceIdentifier "CholoPoriSpeechRec" -ErrorAction SilentlyContinue
    if ($engine) {
        try { $engine.RecognizeAsyncCancel() } catch {}
        try { $engine.Dispose() } catch {}
    }
}
"""


def _build_windows_voice_command(script_path: Path, hints_file: Path | None) -> list[str]:
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        raise VoiceServiceError("PowerShell is unavailable for Voice Mode on Windows.")
    cmd = [
        ps,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
    ]
    if hints_file is not None:
        cmd.extend(["-HintsFile", str(hints_file)])
    return cmd


def _subprocess_window_kwargs() -> dict[str, int]:
    if sys.platform.startswith("win") and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


StreamRunnerFn = Callable[
    [
        threading.Event,
        list[str],
        Callable[[bool], None],
        Callable[[list[str]], None],
        Callable[[str], None],
    ],
    None,
]


def _resample_audio_16k(audio: Any, src_rate: int) -> Any:
    """Resample 1D float32 audio from `src_rate` Hz to 16000 Hz using NumPy interpolation."""
    import numpy as np

    arr = np.asarray(audio, dtype=np.float32)
    if src_rate <= 0 or src_rate == 16000 or arr.size <= 1:
        return arr
    target_len = max(1, int(round(arr.size * 16000.0 / float(src_rate))))
    x_old = np.linspace(0.0, 1.0, num=arr.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
    return np.interp(x_new, x_old, arr).astype(np.float32)


def _normalize_speech_audio(audio: Any) -> Any:
    """Boost quiet microphone recordings to a clean Whisper amplitude range."""
    import numpy as np

    arr = np.asarray(audio, dtype=np.float32)
    if arr.size == 0:
        return arr
    peak = float(np.max(np.abs(arr)))
    if 0.0015 <= peak < 0.5:
        gain = min(0.75 / peak, 20.0)
        arr = np.clip(arr * gain, -1.0, 1.0).astype(np.float32)
    return arr


class VoiceRecognitionService:
    """
    Continuous English speech-to-word service using macOS Apple Speech framework,
    local Whisper (`faster-whisper` + `sounddevice`) on Windows/Linux, or Windows Speech fallback.
    """

    def __init__(
        self,
        stream_runner: StreamRunnerFn | None = None,
        cache_dir: Path | None = None,
        whisper_model_name: str = DEFAULT_WHISPER_MODEL,
        whisper_cache_dir: Path | None = None,
    ) -> None:
        self._stream_runner = stream_runner
        self._cache_dir = cache_dir or (get_app_data_dir() / "voice_bin")
        self._compile_lock = threading.Lock()
        self._whisper_model_name = (whisper_model_name or DEFAULT_WHISPER_MODEL).strip()
        self._whisper_cache_dir = whisper_cache_dir or (get_app_data_dir() / "whisper_models")
        self._whisper_model: Any | None = None
        self._whisper_lock = threading.Lock()

    def _whisper_available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
            import numpy  # noqa: F401
            import sounddevice  # noqa: F401

            return True
        except Exception:
            return False

    def _load_whisper_model(self, on_status: Callable[[str], None] | None) -> Any:
        with self._whisper_lock:
            if self._whisper_model is not None:
                return self._whisper_model

            self._whisper_cache_dir.mkdir(parents=True, exist_ok=True)
            if on_status is not None:
                on_status(
                    f"Loading local Whisper ({self._whisper_model_name}) — first run downloads ~145 MB..."
                )
            from faster_whisper import WhisperModel

            model = WhisperModel(
                self._whisper_model_name,
                device="cpu",
                compute_type="int8",
                download_root=str(self._whisper_cache_dir),
            )
            self._whisper_model = model
            return model

    def _run_whisper_session(
        self,
        stop_event: threading.Event,
        contextual_words: list[str],
        on_ready: Callable[[bool], None],
        on_words: Callable[[list[str]], None],
        on_error: Callable[[str], None],
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        try:
            model = self._load_whisper_model(on_status)
        except Exception as exc:
            if not stop_event.is_set():
                on_error(f"Could not load local Whisper model: {exc}")
            return

        if stop_event.is_set():
            return

        try:
            import numpy as np
            import sounddevice as sd
        except Exception as exc:
            if not stop_event.is_set():
                on_error(f"Microphone audio capture failed to initialize: {exc}")
            return

        mic_name = "default mic"
        capture_rate = 16000
        try:
            dev_info = sd.query_devices(kind="input")
            if isinstance(dev_info, dict):
                mic_name = str(dev_info.get("name") or mic_name).strip()
                native_sr = int(float(dev_info.get("default_samplerate") or 16000))
                if native_sr > 0:
                    capture_rate = native_sr
        except Exception:
            pass

        audio_queue: queue.Queue[Any] = queue.Queue(maxsize=240)
        initial_prompt = " ".join(contextual_words[:120]).strip() or None

        def _audio_callback(indata: Any, _frames: int, _time_info: Any, _status: Any) -> None:
            if stop_event.is_set():
                return
            try:
                audio_queue.put_nowait(indata[:, 0].copy())
            except queue.Full:
                pass

        def _open_stream(rate: int):
            blocksize = max(1600, int(rate * 0.1))
            return sd.InputStream(
                samplerate=rate,
                channels=1,
                dtype="float32",
                blocksize=blocksize,
                callback=_audio_callback,
            )

        try:
            try:
                stream = _open_stream(capture_rate)
            except Exception:
                capture_rate = 16000
                stream = _open_stream(capture_rate)

            with stream:
                on_ready(True)
                if on_status is not None:
                    on_status(
                        f"Whisper ({self._whisper_model_name}) listening on '{mic_name}' — speak any word on the left."
                    )

                pre_roll: collections.deque[Any] = collections.deque(maxlen=3)
                speech_chunks: list[Any] = []
                in_speech = False
                silent_blocks = 0
                noise_floor = 0.002
                calibration_samples: list[float] = []
                max_rms_seen = 0.0
                blocks_seen = 0
                warned_silent = False

                def _flush_and_transcribe() -> None:
                    nonlocal speech_chunks, in_speech, silent_blocks
                    if not speech_chunks:
                        return
                    raw_audio = np.concatenate(speech_chunks).astype(np.float32, copy=False)
                    speech_chunks = []
                    in_speech = False
                    silent_blocks = 0
                    if stop_event.is_set():
                        return

                    audio_16k = _resample_audio_16k(raw_audio, capture_rate)
                    if audio_16k.size < 2400:
                        return
                    audio_16k = _normalize_speech_audio(audio_16k)

                    if on_status is not None:
                        on_status("Whisper: transcribing...")
                    segments, _ = model.transcribe(
                        audio_16k,
                        language="en",
                        beam_size=1,
                        best_of=1,
                        temperature=0.0,
                        condition_on_previous_text=False,
                        vad_filter=False,
                        initial_prompt=initial_prompt,
                    )
                    text = " ".join(getattr(seg, "text", "") for seg in segments).strip()
                    words = _extract_whisper_words(text)
                    if words and not stop_event.is_set():
                        on_words(words)
                    elif on_status is not None and not stop_event.is_set():
                        on_status(
                            f"Whisper listening on '{mic_name}' — speak clearly..."
                        )

                while not stop_event.is_set():
                    try:
                        block = audio_queue.get(timeout=0.15)
                    except queue.Empty:
                        if in_speech:
                            silent_blocks += 1
                            if silent_blocks >= 4:
                                _flush_and_transcribe()
                        continue

                    blocks_seen += 1
                    rms = float(np.sqrt(np.mean(block * block)))
                    if rms > max_rms_seen:
                        max_rms_seen = rms

                    if not warned_silent and blocks_seen >= 60 and max_rms_seen < 0.0002:
                        warned_silent = True
                        if on_status is not None:
                            on_status(
                                f"Whisper listening on '{mic_name}' — mic signal is silent (check Windows mic volume/mute)"
                            )

                    if len(calibration_samples) < 4:
                        calibration_samples.append(rms)
                        noise_floor = max(
                            0.0004,
                            min(
                                0.015,
                                sum(calibration_samples) / len(calibration_samples),
                            ),
                        )

                    threshold = max(noise_floor * 1.9, 0.0028)

                    if rms >= threshold:
                        if not in_speech:
                            in_speech = True
                            speech_chunks.extend(pre_roll)
                            pre_roll.clear()
                        speech_chunks.append(block)
                        silent_blocks = 0
                        if len(speech_chunks) >= 26:
                            _flush_and_transcribe()
                    else:
                        if in_speech:
                            speech_chunks.append(block)
                            silent_blocks += 1
                            if silent_blocks >= 4 or len(speech_chunks) >= 26:
                                _flush_and_transcribe()
                        else:
                            noise_floor = max(
                                0.0004,
                                min(0.015, (0.92 * noise_floor) + (0.08 * rms)),
                            )
                            pre_roll.append(block)
        except Exception as exc:
            if not stop_event.is_set():
                on_error(
                    f"Voice Mode microphone error: {exc}. "
                    "Check Windows Settings -> Privacy & security -> Microphone and confirm an active mic is connected."
                )

    def _find_swiftc(self) -> str | None:
        if sys.platform != "darwin":
            return None
        return shutil.which("swiftc") or ("/usr/bin/swiftc" if Path("/usr/bin/swiftc").exists() else None)

    def _ensure_voice_binary(self) -> Path:
        """Return pre-bundled macOS Apple Speech helper or compile it once via `swiftc`."""
        bundled = get_bundled_helper_path("cholopori_voice_listener")
        if bundled is not None:
            return bundled

        swiftc = self._find_swiftc()
        if not swiftc:
            raise VoiceServiceError(
                "Swift compiler is unavailable for Voice Mode on this system."
            )

        payload_hash = hashlib.sha256(
            (_VOICE_SWIFT_SOURCE + _VOICE_INFO_PLIST).encode("utf-8")
        ).hexdigest()[:12]
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        binary_path = self._cache_dir / f"cholopori_voice_listener_{payload_hash}"

        with self._compile_lock:
            if binary_path.exists() and os.access(binary_path, os.X_OK):
                return binary_path

            swift_file = self._cache_dir / f"cholopori_voice_listener_{payload_hash}.swift"
            plist_file = self._cache_dir / f"cholopori_voice_listener_{payload_hash}_Info.plist"
            tmp_bin = self._cache_dir / f"cholopori_voice_listener_{payload_hash}.tmp"

            swift_file.write_text(_VOICE_SWIFT_SOURCE, encoding="utf-8")
            plist_file.write_text(_VOICE_INFO_PLIST, encoding="utf-8")

            try:
                proc = subprocess.run(
                    [
                        swiftc,
                        "-O",
                        "-framework",
                        "Speech",
                        "-framework",
                        "AVFoundation",
                        "-framework",
                        "Foundation",
                        "-Xlinker",
                        "-sectcreate",
                        "-Xlinker",
                        "__TEXT",
                        "-Xlinker",
                        "__info_plist",
                        "-Xlinker",
                        str(plist_file),
                        str(swift_file),
                        "-o",
                        str(tmp_bin),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise VoiceServiceError(f"Failed to prepare Voice Mode helper: {exc}") from exc

            if proc.returncode != 0 or not tmp_bin.exists():
                detail = (proc.stderr or proc.stdout or "").strip()[:260]
                raise VoiceServiceError(
                    f"Could not compile macOS Voice Mode helper: {detail}"
                )

            tmp_bin.replace(binary_path)
            return binary_path

    def export_voice_helper_binary(self, output_path: Path) -> Path:
        """Compile (if needed) and copy the macOS Voice helper to `output_path` for bundling."""
        binary = self._ensure_voice_binary()
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        if binary.resolve() != out.resolve():
            shutil.copy2(binary, out)
        out.chmod(0o755)
        return out

    def run_session(
        self,
        stop_event: threading.Event,
        contextual_words: list[str],
        on_ready: Callable[[bool], None],
        on_words: Callable[[list[str]], None],
        on_error: Callable[[str], None],
        *,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        """Run a continuous listening session until `stop_event` is set or an error occurs."""
        if self._stream_runner is not None:
            self._stream_runner(stop_event, contextual_words, on_ready, on_words, on_error)
            return

        if sys.platform.startswith("win") and self._whisper_available():
            self._run_whisper_session(
                stop_event=stop_event,
                contextual_words=contextual_words,
                on_ready=on_ready,
                on_words=on_words,
                on_error=on_error,
                on_status=on_status,
            )
            return

        if not sys.platform == "darwin" and not sys.platform.startswith("win"):
            if self._whisper_available():
                self._run_whisper_session(
                    stop_event=stop_event,
                    contextual_words=contextual_words,
                    on_ready=on_ready,
                    on_words=on_words,
                    on_error=on_error,
                    on_status=on_status,
                )
            else:
                on_error(
                    "Voice Mode requires faster-whisper + sounddevice on Linux (or macOS Apple Speech)."
                )
            return

        hints_file: Path | None = None
        win_script_file: Path | None = None
        if contextual_words:
            fd, raw_path = tempfile.mkstemp(prefix="cholopori_hints_", suffix=".txt")
            os.close(fd)
            hints_file = Path(raw_path)
            hints_file.write_text("\n".join(contextual_words), encoding="utf-8")

        try:
            if sys.platform == "darwin":
                binary = self._ensure_voice_binary()
                cmd = [str(binary)]
                if hints_file is not None:
                    cmd.extend(["--hints", str(hints_file)])
            elif sys.platform.startswith("win"):
                fd, raw_ps = tempfile.mkstemp(prefix="cholopori_win_voice_", suffix=".ps1")
                os.close(fd)
                win_script_file = Path(raw_ps)
                win_script_file.write_text(_WINDOWS_VOICE_PS_SCRIPT, encoding="utf-8")
                cmd = _build_windows_voice_command(win_script_file, hints_file)
            else:
                raise VoiceServiceError(
                    "Voice Mode currently supports macOS (Apple Speech) and Windows (System.Speech)."
                )
        except VoiceServiceError as exc:
            if hints_file is not None:
                hints_file.unlink(missing_ok=True)
            if win_script_file is not None:
                win_script_file.unlink(missing_ok=True)
            on_error(str(exc))
            return

        proc: subprocess.Popen[str] | None = None
        reported_error = False

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **_subprocess_window_kwargs(),
            )

            # Background monitor terminates subprocess immediately when stop_event fires
            def _watch_stop() -> None:
                stop_event.wait()
                if proc is not None and proc.poll() is None:
                    try:
                        proc.terminate()
                        proc.wait(timeout=1.5)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass

            watcher = threading.Thread(target=_watch_stop, daemon=True)
            watcher.start()

            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if stop_event.is_set():
                    break
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue

                etype = event.get("type")
                if etype == "ready":
                    on_ready(bool(event.get("on_device", False)))
                elif etype == "words":
                    words = event.get("words")
                    if isinstance(words, str) and words.strip():
                        words = [words]
                    if isinstance(words, list) and words:
                        on_words([str(w) for w in words if str(w).strip()])
                elif etype == "error":
                    reported_error = True
                    on_error(str(event.get("message") or "Voice Mode failed."))
                    break

            rc = proc.wait(timeout=2.0)
            if not stop_event.is_set() and not reported_error and rc != 0:
                stderr_txt = (proc.stderr.read() if proc.stderr else "").strip()[:220]
                on_error(stderr_txt or f"Voice Mode stopped unexpectedly (code {rc}).")
        except Exception as exc:
            if not stop_event.is_set() and not reported_error:
                on_error(f"Voice Mode error: {exc}")
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            for tmp_file in (hints_file, win_script_file):
                if tmp_file is not None:
                    try:
                        tmp_file.unlink(missing_ok=True)
                    except OSError:
                        pass
