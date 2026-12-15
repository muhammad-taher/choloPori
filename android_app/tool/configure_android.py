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

# Flutter deferred components optional Play Core references
-dontwarn com.google.android.play.core.**
-dontwarn javax.annotation.**
-dontwarn com.google.errorprone.**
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


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    manifest = root / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
    if not manifest.is_file():
        raise FileNotFoundError(f"Missing {manifest}; run 'flutter create --platforms=android .' first.")
    patch_manifest(manifest)
    patch_gradle(root)
    write_proguard_rules(root)
    cleanup_template_test(root)
    print("Configured AndroidManifest.xml, ProGuard rules, and Gradle minSdk=21, compileSdk=35 successfully.")


if __name__ == "__main__":
    main()
