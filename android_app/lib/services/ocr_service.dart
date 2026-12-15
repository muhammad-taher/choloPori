import 'package:google_mlkit_text_recognition/google_mlkit_text_recognition.dart';
import 'package:image_picker/image_picker.dart';

class OcrException implements Exception {
  final String message;
  const OcrException(this.message);

  @override
  String toString() => message;
}

class OcrService {
  final ImagePicker _picker = ImagePicker();

  Future<String?> pickAndRecognizeText(ImageSource source) async {
    final picked = await _picker.pickImage(source: source, imageQuality: 95);
    if (picked == null) return null;

    final inputImage = InputImage.fromFilePath(picked.path);
    final recognizer = TextRecognizer(script: TextRecognitionScript.latin);
    try {
      final recognized = await recognizer.processImage(inputImage);
      final blocks = List<TextBlock>.from(recognized.blocks);
      if (blocks.isEmpty) {
        final fallback = recognized.text.trim();
        if (fallback.isEmpty) {
          throw const OcrException(
            'No readable English text was detected in the image.',
          );
        }
        return _cleanText(fallback);
      }

      blocks.sort((a, b) {
        final dy = a.boundingBox.top - b.boundingBox.top;
        if (dy.abs() > 12) return dy.compareTo(0);
        return a.boundingBox.left.compareTo(b.boundingBox.left);
      });

      final paragraphs = blocks
          .map((b) => b.lines.map((l) => l.text.trim()).join(' ').trim())
          .where((p) => p.isNotEmpty)
          .toList();

      final joined = _cleanText(paragraphs.join('\n\n'));
      if (joined.isEmpty) {
        throw const OcrException(
          'No readable English text was detected in the image.',
        );
      }
      return joined;
    } finally {
      await recognizer.close();
    }
  }

  String _cleanText(String raw) {
    final lines = raw
        .replaceAll('\r\n', '\n')
        .replaceAll('\r', '\n')
        .split('\n')
        .map((l) => l.trimRight())
        .toList();
    return lines.join('\n').trim().replaceAll(RegExp(r'\n{3,}'), '\n\n');
  }
}
