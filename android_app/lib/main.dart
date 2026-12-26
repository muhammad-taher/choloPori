import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'models/models.dart';
import 'screens/home_screen.dart';
import 'services/database_service.dart';
import 'theme/theme_manager.dart';

class ReadingScrollBehavior extends MaterialScrollBehavior {
  const ReadingScrollBehavior();

  @override
  ScrollPhysics getScrollPhysics(BuildContext context) {
    return const BouncingScrollPhysics(
      decelerationRate: ScrollDecelerationRate.normal,
      parent: AlwaysScrollableScrollPhysics(),
    );
  }
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // Align high-frequency Android touch samples with 90Hz/120Hz display VSync
  GestureBinding.instance.resamplingEnabled = true;
  final db = DatabaseService();
  final settings = await db.loadSettings();
  runApp(CholoPoriApp(db: db, initialSettings: settings));
}

class CholoPoriApp extends StatefulWidget {
  final DatabaseService db;
  final AppSettings initialSettings;

  const CholoPoriApp({
    super.key,
    required this.db,
    required this.initialSettings,
  });

  @override
  State<CholoPoriApp> createState() => _CholoPoriAppState();
}

class _CholoPoriAppState extends State<CholoPoriApp> {
  late AppSettings _settings;

  @override
  void initState() {
    super.initState();
    _settings = widget.initialSettings;
  }

  @override
  Widget build(BuildContext context) {
    final preset =
        kThemePresets[_settings.themeName] ?? kThemePresets['Newspaper']!;
    return MaterialApp(
      title: 'CholoPori',
      debugShowCheckedModeBanner: false,
      scrollBehavior: const ReadingScrollBehavior(),
      theme: buildMaterialTheme(preset),
      home: HomeScreen(
        db: widget.db,
        initialSettings: _settings,
        onSettingsUpdated: (updated) {
          setState(() => _settings = updated);
        },
      ),
    );
  }
}
