import 'package:flutter/material.dart';
import '../models/models.dart';
import '../services/database_service.dart';
import '../theme/theme_manager.dart';

Future<void> showHistoryAndSessionsSheet({
  required BuildContext context,
  required DatabaseService db,
  required ThemePreset theme,
  required void Function(String source, String translated, String docJson) onLoad,
  int initialTab = 0,
}) async {
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: parseHexColor(theme.chromeSurface),
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(18)),
    ),
    builder: (ctx) => _HistoryAndSessionsContent(
      db: db,
      theme: theme,
      initialTab: initialTab,
      onLoad: (s, t, j) {
        Navigator.of(ctx).pop();
        onLoad(s, t, j);
      },
    ),
  );
}

class _HistoryAndSessionsContent extends StatefulWidget {
  final DatabaseService db;
  final ThemePreset theme;
  final int initialTab;
  final void Function(String source, String translated, String docJson) onLoad;

  const _HistoryAndSessionsContent({
    required this.db,
    required this.theme,
    required this.initialTab,
    required this.onLoad,
  });

  @override
  State<_HistoryAndSessionsContent> createState() =>
      _HistoryAndSessionsContentState();
}

class _HistoryAndSessionsContentState extends State<_HistoryAndSessionsContent>
    with SingleTickerProviderStateMixin {
  late TabController _tabs;
  List<HistoryEntry> _history = [];
  List<ReadingSession> _sessions = [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _tabs = TabController(
      length: 2,
      vsync: this,
      initialIndex: widget.initialTab.clamp(0, 1),
    );
    _reload();
  }

  @override
  void dispose() {
    _tabs.dispose();
    super.dispose();
  }

  Future<void> _reload() async {
    final h = await widget.db.listHistory(limit: 20);
    final s = await widget.db.listSessions();
    if (!mounted) return;
    setState(() {
      _history = h;
      _sessions = s;
      _loading = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final text = parseHexColor(widget.theme.chromeText);
    final muted = parseHexColor(widget.theme.chromeMutedText);
    final border = parseHexColor(widget.theme.chromeBorder);
    final accent = parseHexColor(widget.theme.accentColor);

    return FractionallySizedBox(
      heightFactor: 0.85,
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 12, 4),
            child: Row(
              children: [
                Icon(Icons.history_rounded, color: accent),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'History (Past 20) & Saved Sessions',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w700,
                      color: text,
                    ),
                  ),
                ),
                IconButton(
                  onPressed: () => Navigator.of(context).pop(),
                  icon: Icon(Icons.close, color: muted),
                ),
              ],
            ),
          ),
          TabBar(
            controller: _tabs,
            labelColor: accent,
            unselectedLabelColor: muted,
            indicatorColor: accent,
            tabs: const [
              Tab(text: 'Past 20 History'),
              Tab(text: 'Saved Sessions'),
            ],
          ),
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : TabBarView(
                    controller: _tabs,
                    children: [
                      _history.isEmpty
                          ? Center(
                              child: Text(
                                'No translation history yet.',
                                style: TextStyle(color: muted),
                              ),
                            )
                          : ListView.separated(
                              padding: const EdgeInsets.all(12),
                              itemCount: _history.length,
                              separatorBuilder: (_, __) =>
                                  Divider(color: border, height: 1),
                              itemBuilder: (_, idx) {
                                final item = _history[idx];
                                return ListTile(
                                  contentPadding: const EdgeInsets.symmetric(
                                    horizontal: 8,
                                    vertical: 4,
                                  ),
                                  title: Text(
                                    item.title,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      color: text,
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                  subtitle: Text(
                                    '${item.translatedPreview}\n${item.modelUsed}',
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(color: muted, fontSize: 12),
                                  ),
                                  trailing: IconButton(
                                    icon: Icon(
                                      Icons.delete_outline,
                                      color: muted,
                                      size: 20,
                                    ),
                                    onPressed: () async {
                                      await widget.db.deleteHistory(item.id);
                                      await _reload();
                                    },
                                  ),
                                  onTap: () => widget.onLoad(
                                    item.sourceText,
                                    item.translatedText,
                                    item.documentJson,
                                  ),
                                );
                              },
                            ),
                      _sessions.isEmpty
                          ? Center(
                              child: Text(
                                'No saved reading sessions yet.\nUse 3-dot menu → Save Reading Session.',
                                textAlign: TextAlign.center,
                                style: TextStyle(color: muted),
                              ),
                            )
                          : ListView.separated(
                              padding: const EdgeInsets.all(12),
                              itemCount: _sessions.length,
                              separatorBuilder: (_, __) =>
                                  Divider(color: border, height: 1),
                              itemBuilder: (_, idx) {
                                final sess = _sessions[idx];
                                return ListTile(
                                  title: Text(
                                    sess.name,
                                    style: TextStyle(
                                      color: text,
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                  subtitle: Text(
                                    sess.sourceText,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(color: muted, fontSize: 12),
                                  ),
                                  trailing: IconButton(
                                    icon: Icon(
                                      Icons.delete_outline,
                                      color: muted,
                                      size: 20,
                                    ),
                                    onPressed: () async {
                                      await widget.db.deleteSession(sess.id);
                                      await _reload();
                                    },
                                  ),
                                  onTap: () => widget.onLoad(
                                    sess.sourceText,
                                    sess.translatedText,
                                    sess.documentJson,
                                  ),
                                );
                              },
                            ),
                    ],
                  ),
          ),
        ],
      ),
    );
  }
}
