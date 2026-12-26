"""Configure generated Android Gradle & Manifest files for CholoPori."""

from __future__ import annotations

import re
from pathlib import Path
import xml.etree.ElementTree as ET

ANDROID_NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID_NS)

PERMISSIONS = [
    ("android.permission.INTERNET", None),
    ("android.permission.RECORD_AUDIO", None),
    ("android.permission.CAMERA", None),
    ("android.permission.READ_MEDIA_IMAGES", None),
    ("android.permission.READ_EXTERNAL_STORAGE", "32"),
]

PROGUARD_RULES = """# Google ML Kit Text Recognition (Latin script bundled; ignore optional scripts)
-keep class com.google.mlkit.** { *; }
-dontwarn com.google.mlkit.**
-dontwarn com.google.mlkit.vision.text.chinese.**
-dontwarn com.google.mlkit.vision.text.devanagari.**
-dontwarn com.google.mlkit.vision.text.japanese.**
-dontwarn com.google.mlkit.vision.text.korean.**

# Flutter engine & plugins
-keep class io.flutter.plugin.** { *; }
-keep class io.flutter.embedding.** { *; }
-keep class com.cholopori.** { *; }

# Flutter deferred components optional Play Core references
-dontwarn com.google.android.play.core.**
-dontwarn javax.annotation.**
-dontwarn com.google.errorprone.**
"""

MAIN_ACTIVITY_TEMPLATE = """package __PACKAGE__

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.core.content.ContextCompat
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    companion object {
        private const val VOICE_METHOD_CHANNEL = "com.cholopori/voice"
        private const val VOICE_EVENT_CHANNEL = "com.cholopori/voice_events"
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private var eventSink: EventChannel.EventSink? = null
    private var speechRecognizer: SpeechRecognizer? = null
    private var isVoiceActive = false
    private var preferOnDevice = true
    private var usingOnDevice = false
    private var sentReadyForSession = false
    private var restartScheduled = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableHighestRefreshRate()
        window.decorView.post { enableHighestRefreshRate() }
    }

    override fun onResume() {
        super.onResume()
        enableHighestRefreshRate()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) {
            enableHighestRefreshRate()
        }
    }

    private fun enableHighestRefreshRate() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return
        try {
            val activeDisplay = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                display
            } else {
                @Suppress("DEPRECATION")
                windowManager.defaultDisplay
            } ?: return

            val currentMode = activeDisplay.mode
            val supported = activeDisplay.supportedModes
            val sameResModes = supported.filter {
                it.physicalWidth == currentMode.physicalWidth &&
                    it.physicalHeight == currentMode.physicalHeight
            }
            val bestMode = (if (sameResModes.isNotEmpty()) sameResModes else supported.toList())
                .maxByOrNull { it.refreshRate } ?: return

            val attrs = window.attributes
            if (attrs.preferredDisplayModeId != bestMode.modeId ||
                attrs.preferredRefreshRate != bestMode.refreshRate
            ) {
                attrs.preferredDisplayModeId = bestMode.modeId
                attrs.preferredRefreshRate = bestMode.refreshRate
                window.attributes = attrs
            }
        } catch (_: Exception) {}
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, VOICE_EVENT_CHANNEL)
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    eventSink = events
                }

                override fun onCancel(arguments: Any?) {
                    eventSink = null
                }
            })

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, VOICE_METHOD_CHANNEL)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "start" -> {
                        val granted = ContextCompat.checkSelfPermission(
                            this,
                            Manifest.permission.RECORD_AUDIO
                        ) == PackageManager.PERMISSION_GRANTED
                        if (!granted) {
                            result.success("needs_permission")
                        } else {
                            startContinuousVoice(result)
                        }
                    }
                    "stop" -> {
                        stopContinuousVoice()
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            }
    }

    private fun emitEvent(type: String, text: String = "") {
        mainHandler.post {
            eventSink?.success(mapOf("type" to type, "text" to text))
        }
    }

    private fun startContinuousVoice(result: MethodChannel.Result) {
        mainHandler.removeCallbacksAndMessages(null)
        restartScheduled = false

        val hasStandard = SpeechRecognizer.isRecognitionAvailable(this)
        val hasOnDevice = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
            SpeechRecognizer.isOnDeviceRecognitionAvailable(this)

        if (!hasStandard && !hasOnDevice) {
            result.error(
                "UNAVAILABLE",
                "Speech recognition service is not available on this device.",
                null
            )
            return
        }

        isVoiceActive = true
        sentReadyForSession = false
        createAndStartRecognizer(recreate = true)
        result.success("started")
    }

    private fun buildRecognizeIntent(): Intent {
        return Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(
                RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                RecognizerIntent.LANGUAGE_MODEL_FREE_FORM
            )
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US")
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            putExtra(
                RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS,
                30000L
            )
            putExtra(
                RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS,
                30000L
            )
            putExtra(
                RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS,
                60000L
            )
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                putExtra(
                    RecognizerIntent.EXTRA_SEGMENTED_SESSION,
                    RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS
                )
            }
        }
    }

    private fun createAndStartRecognizer(recreate: Boolean) {
        if (!isVoiceActive) return

        if (recreate || speechRecognizer == null) {
            destroyRecognizer()
            val canOnDevice = preferOnDevice &&
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
                SpeechRecognizer.isOnDeviceRecognitionAvailable(this)

            speechRecognizer = if (canOnDevice) {
                usingOnDevice = true
                SpeechRecognizer.createOnDeviceSpeechRecognizer(this)
            } else {
                usingOnDevice = false
                SpeechRecognizer.createSpeechRecognizer(this)
            }
            speechRecognizer?.setRecognitionListener(createListener())
        }

        try {
            speechRecognizer?.startListening(buildRecognizeIntent())
        } catch (exc: Exception) {
            emitEvent("status", "Voice reconnecting...")
            scheduleResume(delayMs = 250L, recreate = true)
        }
    }

    private fun scheduleResume(delayMs: Long, recreate: Boolean) {
        if (!isVoiceActive || restartScheduled) return
        restartScheduled = true
        mainHandler.postDelayed({
            restartScheduled = false
            if (isVoiceActive) {
                createAndStartRecognizer(recreate = recreate)
            }
        }, delayMs)
    }

    private fun createListener(): RecognitionListener {
        return object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) {
                if (!isVoiceActive) return
                if (!sentReadyForSession) {
                    sentReadyForSession = true
                    emitEvent("ready")
                }
            }

            override fun onBeginningOfSpeech() {}

            override fun onRmsChanged(rmsdB: Float) {}

            override fun onBufferReceived(buffer: ByteArray?) {}

            override fun onEndOfSpeech() {}

            override fun onError(error: Int) {
                if (!isVoiceActive) return
                if (error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                    isVoiceActive = false
                    destroyRecognizer()
                    emitEvent(
                        "error",
                        "Microphone permission was denied. Allow Microphone access in Android Settings."
                    )
                    return
                }

                if (usingOnDevice && (error == 11 || error == 12 || error == 13 || error == 14)) {
                    preferOnDevice = false
                    scheduleResume(delayMs = 80L, recreate = true)
                    return
                }

                val hardReset = error == SpeechRecognizer.ERROR_CLIENT ||
                    error == SpeechRecognizer.ERROR_AUDIO ||
                    error == 11
                val delay = when (error) {
                    SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> 220L
                    SpeechRecognizer.ERROR_NO_MATCH,
                    SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> 60L
                    else -> 180L
                }
                scheduleResume(delayMs = delay, recreate = hardReset)
            }

            override fun onResults(results: Bundle?) {
                if (!isVoiceActive) return
                val text = results
                    ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    ?.firstOrNull()
                    ?.trim()
                    ?: ""
                if (text.isNotEmpty()) {
                    emitEvent("segment", text)
                }
                scheduleResume(delayMs = 60L, recreate = false)
            }

            override fun onPartialResults(partialResults: Bundle?) {
                if (!isVoiceActive) return
                val text = partialResults
                    ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    ?.firstOrNull()
                    ?.trim()
                    ?: ""
                if (text.isNotEmpty()) {
                    emitEvent("partial", text)
                }
            }

            override fun onSegmentResults(segmentResults: Bundle) {
                if (!isVoiceActive) return
                val text = segmentResults
                    .getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    ?.firstOrNull()
                    ?.trim()
                    ?: ""
                if (text.isNotEmpty()) {
                    emitEvent("segment", text)
                }
            }

            override fun onEndOfSegmentedSession() {
                if (!isVoiceActive) return
                scheduleResume(delayMs = 60L, recreate = false)
            }

            override fun onEvent(eventType: Int, params: Bundle?) {}
        }
    }

    private fun destroyRecognizer() {
        try {
            speechRecognizer?.cancel()
        } catch (_: Exception) {}
        try {
            speechRecognizer?.destroy()
        } catch (_: Exception) {}
        speechRecognizer = null
    }

    private fun stopContinuousVoice() {
        isVoiceActive = false
        restartScheduled = false
        mainHandler.removeCallbacksAndMessages(null)
        try {
            speechRecognizer?.stopListening()
        } catch (_: Exception) {}
        destroyRecognizer()
    }

    override fun onDestroy() {
        stopContinuousVoice()
        super.onDestroy()
    }
}
"""


def patch_manifest(manifest_path: Path) -> None:
    tree = ET.parse(manifest_path)
    root = tree.getroot()

    existing_perms = {
        el.attrib.get(f"{{{ANDROID_NS}}}name")
        for el in root.findall("uses-permission")
    }
    for perm_name, max_sdk in PERMISSIONS:
        if perm_name not in existing_perms:
            el = ET.Element("uses-permission")
            el.set(f"{{{ANDROID_NS}}}name", perm_name)
            if max_sdk is not None:
                el.set(f"{{{ANDROID_NS}}}maxSdkVersion", max_sdk)
            root.insert(0, el)

    app_el = root.find("application")
    if app_el is not None:
        app_el.set(f"{{{ANDROID_NS}}}label", "CholoPori")
        app_el.set(f"{{{ANDROID_NS}}}usesCleartextTraffic", "true")

    # Android 11+ requires <queries> intent for SpeechRecognizer service discovery
    queries = root.find("queries")
    if queries is None:
        queries = ET.SubElement(root, "queries")

    has_speech_intent = False
    for intent in queries.findall("intent"):
        for act in intent.findall("action"):
            if act.attrib.get(f"{{{ANDROID_NS}}}name") == "android.speech.RecognitionService":
                has_speech_intent = True
    if not has_speech_intent:
        intent = ET.SubElement(queries, "intent")
        act = ET.SubElement(intent, "action")
        act.set(f"{{{ANDROID_NS}}}name", "android.speech.RecognitionService")

    ET.indent(tree, space="    ")
    tree.write(manifest_path, encoding="utf-8", xml_declaration=True)


def patch_gradle(app_dir: Path) -> None:
    for rel in ("android/app/build.gradle.kts", "android/app/build.gradle"):
        p = app_dir / rel
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        updated = re.sub(
            r"minSdk\s*=?\s*flutter\.minSdkVersion",
            "minSdk = 21" if rel.endswith(".kts") else "minSdkVersion 21",
            text,
        )
        updated = re.sub(
            r"minSdkVersion\s+flutter\.minSdkVersion",
            "minSdkVersion 21",
            updated,
        )
        updated = re.sub(
            r"compileSdk\s*=\s*flutter\.compileSdkVersion",
            "compileSdk = 35",
            updated,
        )
        updated = re.sub(
            r"compileSdk\s+flutter\.compileSdkVersion",
            "compileSdk 35",
            updated,
        )
        updated = re.sub(
            r"compileSdkVersion\s+flutter\.compileSdkVersion",
            "compileSdkVersion 35",
            updated,
        )
        if "proguard-rules.pro" not in updated:
            if rel.endswith(".kts"):
                proguard_block = (
                    "\n            isMinifyEnabled = true"
                    "\n            isShrinkResources = true"
                    "\n            proguardFiles("
                    '\n                getDefaultProguardFile("proguard-android-optimize.txt"),'
                    '\n                "proguard-rules.pro",'
                    "\n            )"
                )
            else:
                proguard_block = (
                    "\n            minifyEnabled true"
                    "\n            shrinkResources true"
                    "\n            proguardFiles getDefaultProguardFile('proguard-android-optimize.txt'), 'proguard-rules.pro'"
                )
            updated = re.sub(
                r"(buildTypes\s*\{\s*[\s\S]*?release\s*\{)",
                lambda m, block=proguard_block: m.group(1) + block,
                updated,
                count=1,
            )
        p.write_text(updated, encoding="utf-8")


def write_proguard_rules(app_dir: Path) -> None:
    proguard_path = app_dir / "android" / "app" / "proguard-rules.pro"
    if proguard_path.parent.is_dir():
        proguard_path.write_text(PROGUARD_RULES, encoding="utf-8")


def cleanup_template_test(app_dir: Path) -> None:
    widget_test = app_dir / "test" / "widget_test.dart"
    if widget_test.is_file():
        content = widget_test.read_text(encoding="utf-8", errors="ignore")
        if "MyApp" in content:
            widget_test.unlink()


def write_main_activity(app_dir: Path) -> None:
    kotlin_root = app_dir / "android" / "app" / "src" / "main" / "kotlin"
    matches = list(kotlin_root.rglob("MainActivity.kt")) if kotlin_root.is_dir() else []
    if matches:
        target = matches[0]
        existing = target.read_text(encoding="utf-8", errors="ignore")
        pkg_match = re.search(r"^\s*package\s+([^\s;]+)", existing, re.MULTILINE)
        package_name = pkg_match.group(1) if pkg_match else "com.cholopori.cholopori"
    else:
        package_name = "com.cholopori.cholopori"
        target = kotlin_root / "com" / "cholopori" / "cholopori" / "MainActivity.kt"
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        MAIN_ACTIVITY_TEMPLATE.replace("__PACKAGE__", package_name),
        encoding="utf-8",
    )


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    manifest = root / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
    if not manifest.is_file():
        raise FileNotFoundError(f"Missing {manifest}; run 'flutter create --platforms=android .' first.")
    patch_manifest(manifest)
    patch_gradle(root)
    write_proguard_rules(root)
    write_main_activity(root)
    cleanup_template_test(root)
    print("Configured AndroidManifest.xml, MainActivity high refresh rate & continuous voice, ProGuard rules, and Gradle minSdk=21, compileSdk=35 successfully.")


if __name__ == "__main__":
    main()
