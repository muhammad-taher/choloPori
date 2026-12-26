import 'dart:convert';
import 'package:http/http.dart' as http;
import '../models/models.dart';
import 'ai_service.dart';

const String kDailyStarBaseUrl = 'https://www.thedailystar.net';
const String kDailyStarTodaysUrl = 'https://www.thedailystar.net/todays-news';
const String kDailyStarRssUrl = 'https://www.thedailystar.net/frontpage/rss.xml';

const Map<String, String> _kDefaultHeaders = {
  'User-Agent':
      'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
  'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
  'Accept-Language': 'en-US,en;q=0.9',
};

const List<String> _kJunkImgMarkers = [
  'banner',
  'logo',
  'branding',
  'google_news',
  'preferred_source',
  'facebook.com/tr',
  'doubleclick',
  'googlesyndication',
  'small_80x80',
  'small_100',
  'thumbnail',
  'avatar',
  'icon',
  'sprite',
  'pixel',
  '1x1',
  'en_one_',
  'en_two_',
  'en_three_',
  'en_four_',
  'en_five_',
  'en_six_',
  'en_photo_',
  'ad-',
  'ads/',
  'advert',
  'promo',
  'thedailystarcentre',
];

const List<String> _kBoilerplateMarkers = [
  'document.addeventlistener',
  'window.datalayer',
  'const sharetoggle',
  'queryselector(',
  'function()',
  'follow us on google news',
  'add us as a preferred source',
  'subscribe to our newsletter',
  'get the daily star',
  'all rights reserved',
  'copyright ©',
  'print this article',
  'share this article',
  'comments are moderated',
  'stay updated with',
  'join our whatsapp',
];

const Map<String, String> _kUrlCategoryMap = {
  'politics': 'Politics',
  'bangladesh': 'Bangladesh',
  'crime-justice': 'Crime & Justice',
  'world': 'World',
  'business': 'Business',
  'sports': 'Sports',
  'opinion': 'Opinion',
  'editorial': 'Editorial',
  'arts-entertainment': 'Entertainment',
  'entertainment': 'Entertainment',
  'tech-startup': 'Tech & Startup',
  'life-living': 'Life & Living',
  'youth': 'Youth',
  'campus': 'Campus',
  'environment': 'Environment',
  'health': 'Health',
  'star-multimedia': 'Multimedia',
};

const String _kHeadlinesAiSystem =
    'You are an adaptive news-page parser. Given a numbered list of links scraped '
    'from a newspaper website (The Daily Star), identify EVERY genuine news/opinion/feature '
    'article and ignore navigation links, ads, promos, login/subscription links, and video widgets. '
    'Return strict JSON ONLY with no extra text.';

const String _kArticleAiSystem =
    'You are an adaptive news-article parser. Given a numbered list of HTML blocks '
    '(H=heading, P=paragraph, IMG=image) extracted from a newspaper page, select ONLY the '
    'genuine article body paragraphs and genuine news photographs belonging to this story. '
    'Exclude advertisements, banners, related-story teasers, share prompts, navigation, '
    'scripts, and footers. Return strict JSON ONLY with no extra text.';

final RegExp _kArticleUrlIdRe = RegExp(r'-\d{5,}/?$');
final RegExp _kWsRe = RegExp(r'\s+');
final RegExp _kNamedEntityRe = RegExp(r'&([a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);');

class NewspaperScraperException implements Exception {
  final String message;
  const NewspaperScraperException(this.message);

  @override
  String toString() => message;
}

class HeadlineCandidate {
  final int id;
  final String url;
  final String text;
  final bool inHeading;
  final String section;

  const HeadlineCandidate({
    required this.id,
    required this.url,
    required this.text,
    required this.inHeading,
    required this.section,
  });
}

class ArticleCandidateBlock {
  final int id;
  final String kind; // 'heading' | 'paragraph' | 'image'
  final String text;
  final String imageUrl;
  final String caption;
  final bool inArticle;
  final bool inMain;

  const ArticleCandidateBlock({
    required this.id,
    required this.kind,
    this.text = '',
    this.imageUrl = '',
    this.caption = '',
    this.inArticle = false,
    this.inMain = false,
  });
}

typedef NewspaperHttpGetFn = Future<http.Response> Function(
  Uri uri, {
  Map<String, String>? headers,
});

String decodeHtmlEntities(String input) {
  if (!input.contains('&')) return input;
  const named = <String, String>{
    'amp': '&',
    'lt': '<',
    'gt': '>',
    'quot': '"',
    'apos': "'",
    'nbsp': ' ',
    'ndash': '–',
    'mdash': '—',
    'lsquo': '‘',
    'rsquo': '’',
    'ldquo': '“',
    'rdquo': '”',
    'hellip': '…',
    'copy': '©',
    'middot': '·',
    'bull': '•',
  };
  return input.replaceAllMapped(_kNamedEntityRe, (match) {
    final entity = match.group(1) ?? '';
    if (entity.startsWith('#x') || entity.startsWith('#X')) {
      final code = int.tryParse(entity.substring(2), radix: 16);
      if (code != null && code > 0 && code <= 0x10FFFF) {
        return String.fromCharCode(code);
      }
      return match.group(0) ?? '';
    }
    if (entity.startsWith('#')) {
      final code = int.tryParse(entity.substring(1));
      if (code != null && code > 0 && code <= 0x10FFFF) {
        return String.fromCharCode(code);
      }
      return match.group(0) ?? '';
    }
    return named[entity.toLowerCase()] ?? (match.group(0) ?? '');
  });
}

String cleanNewsText(String raw) {
  return decodeHtmlEntities(raw).replaceAll(_kWsRe, ' ').trim();
}

String _stripTags(String html) {
  return html.replaceAll(RegExp(r'<[^>]*>', multiLine: true), ' ');
}

String _stripIgnoredElements(String html, List<String> tags) {
  var out = html;
  for (final tag in tags) {
    out = out.replaceAll(
      RegExp('<$tag\\b[^>]*>[\\s\\S]*?</$tag>', caseSensitive: false),
      ' ',
    );
  }
  // Remove HTML comments
  out = out.replaceAll(RegExp(r'<!--[\s\S]*?-->'), ' ');
  return out;
}

String _canonicalUrl(String rawUrl, String baseUrl) {
  final trimmed = decodeHtmlEntities(rawUrl).trim();
  if (trimmed.isEmpty ||
      trimmed.startsWith('#') ||
      trimmed.startsWith('javascript:') ||
      trimmed.startsWith('mailto:')) {
    return '';
  }
  final base = Uri.tryParse(baseUrl);
  if (base == null) return '';
  final resolved = base.resolve(trimmed);
  if (resolved.scheme != 'http' && resolved.scheme != 'https') return '';
  if (resolved.host.isEmpty) return '';
  return resolved.replace(fragment: '', query: '').toString().replaceAll(RegExp(r'\?$'), '');
}

String inferCategoryFromUrl(String url) {
  final uri = Uri.tryParse(url);
  if (uri == null) return 'Top News';
  for (final seg in uri.pathSegments) {
    final mapped = _kUrlCategoryMap[seg.toLowerCase()];
    if (mapped != null) return mapped;
  }
  return 'Top News';
}

bool isJunkImageUrl(String url, {bool allowSocialShare = false}) {
  final low = url.trim().toLowerCase();
  if (low.isEmpty) return true;
  if (low.startsWith('data:') || low.endsWith('.svg') || low.contains('.svg?')) {
    return true;
  }
  if (!allowSocialShare && low.contains('social_share')) return true;
  return _kJunkImgMarkers.any(low.contains);
}

bool isBoilerplateText(String text) {
  final low = text.toLowerCase();
  if (_kBoilerplateMarkers.any(low.contains)) return true;
  if (text.length < 25 &&
      const {'share', 'print', 'email', 'read more', 'tags', 'more'}
          .contains(low)) {
    return true;
  }
  return false;
}

/// Resolve an article image URL, stripping `.avif` from `.jpg.avif` / `.png.avif` /
/// `.webp.avif` so Android's `Image.network` receives a universally supported image.
String resolveImageUrl(String rawUrl, {String baseUrl = kDailyStarBaseUrl}) {
  final trimmed = decodeHtmlEntities(rawUrl).trim();
  if (trimmed.isEmpty) return '';
  final base = Uri.tryParse(baseUrl);
  if (base == null) return '';
  final resolved = base.resolve(trimmed);
  if (resolved.scheme != 'http' && resolved.scheme != 'https') return '';
  final path = resolved.path;
  final pathLow = path.toLowerCase();
  for (final ext in const [
    '.jpg.avif',
    '.jpeg.avif',
    '.png.avif',
    '.webp.avif',
  ]) {
    if (pathLow.endsWith(ext)) {
      return resolved.replace(path: path.substring(0, path.length - 5)).toString();
    }
  }
  return resolved.toString();
}

String flattenJsonLdNames(dynamic val) {
  final parts = <String>[];
  void collect(dynamic item) {
    if (item is String) {
      final cleaned = cleanNewsText(item);
      if (cleaned.isNotEmpty && !parts.contains(cleaned)) {
        parts.add(cleaned);
      }
    } else if (item is List) {
      for (final sub in item) {
        collect(sub);
      }
    } else if (item is Map && item.containsKey('name')) {
      collect(item['name']);
    }
  }

  collect(val);
  return parts.join(', ');
}

String _attrValue(String attrStr, String name) {
  final re = RegExp(
    '\\b$name\\s*=\\s*(?:"([^"]*)"|\'([^\']*)\'|([^\\s"\'=<>`]+))',
    caseSensitive: false,
  );
  final m = re.firstMatch(attrStr);
  if (m == null) return '';
  return decodeHtmlEntities(m.group(1) ?? m.group(2) ?? m.group(3) ?? '').trim();
}

String _pickSrcsetUrl(String srcset) {
  var bestUrl = '';
  var bestScore = -1.0;
  for (final part in srcset.split(',')) {
    final tokens = part.trim().split(_kWsRe);
    if (tokens.isEmpty || tokens.first.isEmpty) continue;
    var score = 1.0;
    if (tokens.length >= 2) {
      final desc = tokens[1].toLowerCase();
      if (desc.endsWith('w')) {
        score = double.tryParse(desc.substring(0, desc.length - 1)) ?? score;
      } else if (desc.endsWith('x')) {
        score = (double.tryParse(desc.substring(0, desc.length - 1)) ?? 1.0) * 100.0;
      }
    }
    if (score >= bestScore) {
      bestScore = score;
      bestUrl = tokens.first;
    }
  }
  return bestUrl;
}

List<Map<String, dynamic>> _extractJsonLdObjects(String html) {
  final objects = <Map<String, dynamic>>[];
  final scriptRe = RegExp(
    r'''<script\b[^>]*type\s*=\s*["']application/ld\+json["'][^>]*>([\s\S]*?)</script>''',
    caseSensitive: false,
  );
  for (final m in scriptRe.allMatches(html)) {
    final raw = (m.group(1) ?? '').trim();
    if (raw.isEmpty) continue;
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        final graph = decoded['@graph'];
        if (graph is List) {
          for (final item in graph) {
            if (item is Map<String, dynamic>) objects.add(item);
          }
        } else {
          objects.add(decoded);
        }
      } else if (decoded is List) {
        for (final item in decoded) {
          if (item is Map<String, dynamic>) objects.add(item);
        }
      }
    } catch (_) {}
  }
  return objects;
}

List<HeadlineCandidate> distillHeadlineCandidates(
  String html, {
  String baseUrl = kDailyStarBaseUrl,
}) {
  final cleaned = _stripIgnoredElements(
    html,
    const ['script', 'style', 'noscript', 'svg', 'iframe', 'form', 'nav', 'footer'],
  );

  final tagRe = RegExp(r'<(/?)([a-zA-Z0-9]+)\b([^>]*)>', multiLine: true);
  final byUrl = <String, ({String url, String text, bool inHeading, String section})>{};

  var headingDepth = 0;
  var inAnchor = false;
  var anchorHref = '';
  var anchorTitle = '';
  var anchorInHeading = false;
  var anchorContentStart = 0;

  for (final m in tagRe.allMatches(cleaned)) {
    final isClose = m.group(1) == '/';
    final tag = (m.group(2) ?? '').toLowerCase();
    final attrs = m.group(3) ?? '';

    if (tag == 'h1' || tag == 'h2' || tag == 'h3' || tag == 'h4') {
      if (isClose) {
        if (headingDepth > 0) headingDepth--;
      } else {
        headingDepth++;
      }
      continue;
    }

    if (tag == 'a') {
      if (!isClose) {
        final href = _attrValue(attrs, 'href');
        if (href.isNotEmpty) {
          inAnchor = true;
          anchorHref = href;
          anchorTitle = _attrValue(attrs, 'title');
          anchorInHeading = headingDepth > 0;
          anchorContentStart = m.end;
        }
      } else if (inAnchor) {
        final inner = cleaned.substring(anchorContentStart, m.start);
        final rawText = cleanNewsText(_stripTags(inner));
        final text = rawText.length >= anchorTitle.length ? rawText : anchorTitle;
        final url = _canonicalUrl(anchorHref, baseUrl);
        final hasHeadingInside = RegExp(r'<h[1-4]\b', caseSensitive: false).hasMatch(inner);
        final uri = Uri.tryParse(url);
        if (url.isNotEmpty &&
            uri != null &&
            uri.host.toLowerCase().contains('thedailystar.net') &&
            text.length >= 16) {
          final isHeadingLink = anchorInHeading || hasHeadingInside;
          final existing = byUrl[url];
          if (existing == null ||
              (isHeadingLink && !existing.inHeading) ||
              (isHeadingLink == existing.inHeading && text.length > existing.text.length)) {
            byUrl[url] = (
              url: url,
              text: text,
              inHeading: isHeadingLink,
              section: inferCategoryFromUrl(url),
            );
          }
        }
        inAnchor = false;
        anchorHref = '';
        anchorTitle = '';
        anchorInHeading = false;
      }
    }
  }

  final items = byUrl.values.toList();
  items.sort((a, b) {
    final aHasId = _kArticleUrlIdRe.hasMatch(Uri.tryParse(a.url)?.path ?? '') ? 0 : 1;
    final bHasId = _kArticleUrlIdRe.hasMatch(Uri.tryParse(b.url)?.path ?? '') ? 0 : 1;
    if (aHasId != bHasId) return aHasId.compareTo(bHasId);
    final aHead = a.inHeading ? 0 : 1;
    final bHead = b.inHeading ? 0 : 1;
    return aHead.compareTo(bHead);
  });

  final results = <HeadlineCandidate>[];
  for (var i = 0; i < items.length; i++) {
    final c = items[i];
    results.add(
      HeadlineCandidate(
        id: i + 1,
        url: c.url,
        text: c.text,
        inHeading: c.inHeading,
        section: c.section,
      ),
    );
  }
  return results;
}

(Map<String, String>, List<ArticleCandidateBlock>) distillArticleBlocks(
  String html,
  String baseUrl,
) {
  final metaMap = <String, String>{};
  final metaTagRe = RegExp(r'<meta\b([^>]*)>', caseSensitive: false);
  for (final m in metaTagRe.allMatches(html)) {
    final attrs = m.group(1) ?? '';
    final prop = (_attrValue(attrs, 'property').isNotEmpty
            ? _attrValue(attrs, 'property')
            : _attrValue(attrs, 'name'))
        .toLowerCase();
    final content = _attrValue(attrs, 'content');
    if (prop.isNotEmpty && content.isNotEmpty && !metaMap.containsKey(prop)) {
      metaMap[prop] = content;
    }
  }

  final meta = <String, String>{
    'headline': cleanNewsText(metaMap['og:title'] ?? ''),
    'description': cleanNewsText(metaMap['og:description'] ?? ''),
    'og_image': (metaMap['og:image'] ?? '').trim(),
    'byline': cleanNewsText(metaMap['author'] ?? ''),
    'published_at': cleanNewsText(metaMap['article:published_time'] ?? ''),
    'category': inferCategoryFromUrl(baseUrl),
  };

  for (final obj in _extractJsonLdObjects(html)) {
    final otype = (obj['@type']?.toString() ?? '').toLowerCase();
    if (!otype.contains('article')) continue;
    if (meta['headline']!.isEmpty && obj['headline'] != null) {
      meta['headline'] = cleanNewsText(obj['headline'].toString());
    }
    if (meta['published_at']!.isEmpty && obj['datePublished'] != null) {
      meta['published_at'] = cleanNewsText(obj['datePublished'].toString());
    }
    if (obj['articleSection'] != null) {
      final sec = obj['articleSection'];
      if (sec is List && sec.isNotEmpty) {
        meta['category'] = cleanNewsText(sec.first.toString());
      } else if (sec is String && sec.trim().isNotEmpty) {
        meta['category'] = cleanNewsText(sec);
      }
    }
    if (meta['byline']!.isEmpty && obj['author'] != null) {
      final flattened = flattenJsonLdNames(obj['author']);
      if (flattened.isNotEmpty) meta['byline'] = flattened;
    }
    if (meta['og_image']!.isEmpty && obj['image'] != null) {
      final img = obj['image'];
      if (img is String) {
        meta['og_image'] = img.trim();
      } else if (img is Map && img['url'] != null) {
        meta['og_image'] = img['url'].toString().trim();
      } else if (img is List && img.isNotEmpty) {
        final first = img.first;
        if (first is String) {
          meta['og_image'] = first.trim();
        } else if (first is Map && first['url'] != null) {
          meta['og_image'] = first['url'].toString().trim();
        }
      }
    }
  }

  final cleaned = _stripIgnoredElements(
    html,
    const ['script', 'style', 'noscript', 'svg', 'iframe', 'form', 'nav', 'footer'],
  );

  final tagRe = RegExp(r'<(/?)([a-zA-Z0-9]+)\b([^>]*)>', multiLine: true);
  final rawBlocks = <ArticleCandidateBlock>[];
  final seenImgUrls = <String>{};

  var articleDepth = 0;
  var mainDepth = 0;
  var anchorDepth = 0;
  String? inBlockTag;
  var blockStart = 0;
  var blockInArticle = false;
  var blockInMain = false;
  var blockInAnchor = false;

  for (final m in tagRe.allMatches(cleaned)) {
    final isClose = m.group(1) == '/';
    final tag = (m.group(2) ?? '').toLowerCase();
    final attrs = m.group(3) ?? '';

    if (tag == 'article') {
      if (isClose) {
        if (articleDepth > 0) articleDepth--;
      } else {
        articleDepth++;
      }
      continue;
    }
    if (tag == 'main') {
      if (isClose) {
        if (mainDepth > 0) mainDepth--;
      } else {
        mainDepth++;
      }
      continue;
    }
    if (tag == 'a') {
      if (isClose) {
        if (anchorDepth > 0) anchorDepth--;
      } else {
        anchorDepth++;
      }
      continue;
    }

    if (tag == 'img' && !isClose) {
      var rawSrc = _attrValue(attrs, 'data-src');
      if (rawSrc.isEmpty) rawSrc = _attrValue(attrs, 'src');
      if (rawSrc.isEmpty) {
        final srcset = _attrValue(attrs, 'data-srcset').isNotEmpty
            ? _attrValue(attrs, 'data-srcset')
            : _attrValue(attrs, 'srcset');
        rawSrc = _pickSrcsetUrl(srcset);
      }
      if (rawSrc.isNotEmpty) {
        final resolved = resolveImageUrl(rawSrc, baseUrl: baseUrl);
        if (resolved.isNotEmpty &&
            !isJunkImageUrl(resolved) &&
            !seenImgUrls.contains(resolved)) {
          seenImgUrls.add(resolved);
          var alt = cleanNewsText(_attrValue(attrs, 'alt'));
          final altLow = alt.toLowerCase();
          if (altLow.endsWith('.jpg') ||
              altLow.endsWith('.jpeg') ||
              altLow.endsWith('.png') ||
              altLow.endsWith('.webp') ||
              altLow.endsWith('.avif')) {
            alt = '';
          }
          rawBlocks.add(
            ArticleCandidateBlock(
              id: 0,
              kind: 'image',
              imageUrl: resolved,
              caption: alt,
              inArticle: articleDepth > 0,
              inMain: mainDepth > 0,
            ),
          );
        }
      }
      continue;
    }

    if (tag == 'h1' ||
        tag == 'h2' ||
        tag == 'h3' ||
        tag == 'p' ||
        tag == 'figcaption') {
      if (!isClose) {
        if (inBlockTag == null) {
          inBlockTag = tag;
          blockStart = m.end;
          blockInArticle = articleDepth > 0;
          blockInMain = mainDepth > 0;
          blockInAnchor = anchorDepth > 0;
        }
      } else if (inBlockTag == tag) {
        final inner = cleaned.substring(blockStart, m.start);
        final text = cleanNewsText(_stripTags(inner));
        if (text.isNotEmpty && !isBoilerplateText(text)) {
          if (tag == 'figcaption' &&
              rawBlocks.isNotEmpty &&
              rawBlocks.last.kind == 'image') {
            final prev = rawBlocks.last;
            if (prev.caption.isEmpty) {
              rawBlocks[rawBlocks.length - 1] = ArticleCandidateBlock(
                id: prev.id,
                kind: 'image',
                imageUrl: prev.imageUrl,
                caption: text,
                inArticle: prev.inArticle,
                inMain: prev.inMain,
              );
            }
          } else if (tag == 'h1' || tag == 'h2' || tag == 'h3') {
            // Skip linked teaser headings (<a><h2>Related story</h2></a>) inside <article>
            if (!blockInAnchor) {
              rawBlocks.add(
                ArticleCandidateBlock(
                  id: 0,
                  kind: 'heading',
                  text: text,
                  inArticle: blockInArticle,
                  inMain: blockInMain,
                ),
              );
            }
          } else if (tag == 'p' && text.length >= 18) {
            rawBlocks.add(
              ArticleCandidateBlock(
                id: 0,
                kind: 'paragraph',
                text: text,
                inArticle: blockInArticle,
                inMain: blockInMain,
              ),
            );
          }
        }
        inBlockTag = null;
        blockInAnchor = false;
      }
    }
  }

  final articleBlocks = rawBlocks.where((b) => b.inArticle).toList();
  final List<ArticleCandidateBlock> chosen;
  if (articleBlocks.where((b) => b.kind == 'paragraph').length >= 2) {
    chosen = articleBlocks;
  } else {
    final mainBlocks = rawBlocks.where((b) => b.inMain).toList();
    if (mainBlocks.where((b) => b.kind == 'paragraph').length >= 2) {
      chosen = mainBlocks;
    } else {
      chosen = rawBlocks;
    }
  }

  final numbered = <ArticleCandidateBlock>[];
  for (var i = 0; i < chosen.length; i++) {
    final b = chosen[i];
    numbered.add(
      ArticleCandidateBlock(
        id: i + 1,
        kind: b.kind,
        text: b.text,
        imageUrl: b.imageUrl,
        caption: b.caption,
        inArticle: b.inArticle,
        inMain: b.inMain,
      ),
    );
  }
  return (meta, numbered);
}

class DailyStarScraperService {
  final UnifiedAiService? aiService;
  final NewspaperHttpGetFn _httpGet;
  String _aiProvider = 'auto';
  String _aiModel = '';

  DailyStarScraperService({
    this.aiService,
    NewspaperHttpGetFn? httpGet,
    String aiProvider = 'auto',
    String aiModel = '',
  }) : _httpGet = httpGet ??
            ((uri, {headers}) => http
                .get(uri, headers: headers ?? _kDefaultHeaders)
                .timeout(const Duration(seconds: 18))) {
    configureAi(aiProvider, aiModel);
  }

  String get aiProvider => _aiProvider;
  String get aiModel => _aiModel;

  void configureAi(String provider, String model) {
    final norm = provider.trim().toLowerCase();
    _aiProvider =
        const {'auto', 'gemini', 'cloudflare', 'none'}.contains(norm)
            ? norm
            : 'auto';
    _aiModel = model.trim();
  }

  Future<(List<NewspaperHeadline>, String)> fetchTodaysHeadlines({
    required AppSettings settings,
    bool useAi = true,
  }) async {
    var candidates = <HeadlineCandidate>[];
    final errors = <String>[];

    for (final pageUrl in const [kDailyStarTodaysUrl, kDailyStarBaseUrl]) {
      try {
        final resp = await _httpGet(
          Uri.parse(pageUrl),
          headers: _kDefaultHeaders,
        );
        if (resp.statusCode == 200 && resp.body.isNotEmpty) {
          final found = distillHeadlineCandidates(resp.body, baseUrl: pageUrl);
          if (found.isNotEmpty) {
            candidates = found;
            break;
          }
        } else {
          errors.add('$pageUrl: HTTP ${resp.statusCode}');
        }
      } catch (exc) {
        errors.add('$pageUrl: $exc');
      }
    }

    if (candidates.isEmpty) {
      final rss = await _fetchRssFallback();
      if (rss.isNotEmpty) {
        return (rss, 'RSS Fallback');
      }
      throw NewspaperScraperException(
        'Could not fetch today\'s news from The Daily Star (${errors.join('; ')}).',
      );
    }

    final effectiveUseAi = useAi && _aiProvider != 'none';
    if (effectiveUseAi && aiService != null) {
      final aiResult = await _selectHeadlinesWithAi(
        candidates.take(160).toList(),
        settings,
      );
      if (aiResult != null) return aiResult;
    }

    return (_selectHeadlinesHeuristic(candidates), 'Adaptive Parser');
  }

  Future<List<NewspaperHeadline>> _fetchRssFallback() async {
    try {
      final resp = await _httpGet(
        Uri.parse(kDailyStarRssUrl),
        headers: _kDefaultHeaders,
      );
      if (resp.statusCode != 200 || resp.body.isEmpty) return [];
      final itemRe = RegExp(r'<item\b[^>]*>([\s\S]*?)</item>', caseSensitive: false);
      String tagText(String block, String tag) {
        final m = RegExp(
          '<$tag\\b[^>]*>(?:<!\\[CDATA\\[([\\s\\S]*?)\\]\\]>|([\\s\\S]*?))</$tag>',
          caseSensitive: false,
        ).firstMatch(block);
        return cleanNewsText(_stripTags(m?.group(1) ?? m?.group(2) ?? ''));
      }

      final out = <NewspaperHeadline>[];
      for (final m in itemRe.allMatches(resp.body)) {
        final block = m.group(1) ?? '';
        final title = tagText(block, 'title');
        final link = _canonicalUrl(tagText(block, 'link'), kDailyStarBaseUrl);
        final desc = tagText(block, 'description');
        final pub = tagText(block, 'pubDate');
        if (title.isNotEmpty && link.isNotEmpty) {
          out.add(
            NewspaperHeadline(
              headline: title,
              url: link,
              category: inferCategoryFromUrl(link),
              publishedTime: pub,
              summary: desc.length > 180 ? '${desc.substring(0, 177)}...' : desc,
            ),
          );
        }
      }
      return out;
    } catch (_) {
      return [];
    }
  }

  Future<(List<NewspaperHeadline>, String)?> _selectHeadlinesWithAi(
    List<HeadlineCandidate> candidates,
    AppSettings settings,
  ) async {
    final lines = candidates.map((c) => '[${c.id}] ${c.text} | ${c.url}').join('\n');
    final prompt =
        'Select EVERY genuine news article from this numbered list of links scraped '
        'from The Daily Star today. Exclude menus, ads, promos, login/about links.\n'
        'Return strict JSON in this exact shape:\n'
        '{"articles": [{"id": 1, "category": "Politics", "summary": ""}]}\n\n'
        'Candidates:\n$lines';

    try {
      final (raw, modelLabel) = await aiService!.completeJson(
        systemPrompt: _kHeadlinesAiSystem,
        userPrompt: prompt,
        settings: settings,
        temperature: 0.0,
        maxTokens: 4096,
        providerOverride: _aiProvider,
        modelOverride: _aiModel,
      );
      final cleaned = UnifiedAiService.stripJsonWrappers(raw);
      final decoded = jsonDecode(cleaned);
      final rawList = decoded is Map
          ? (decoded['articles'] as List<dynamic>? ?? const [])
          : (decoded is List ? decoded : const []);
      if (rawList.isEmpty) return null;

      final byId = {for (final c in candidates) c.id: c};
      final seenUrls = <String>{};
      final headlines = <NewspaperHeadline>[];
      for (final entry in rawList) {
        if (entry is! Map) continue;
        final cid = int.tryParse(entry['id']?.toString().trim() ?? '');
        if (cid == null) continue;
        final cand = byId[cid];
        if (cand == null || seenUrls.contains(cand.url)) continue;
        seenUrls.add(cand.url);
        final cat = cleanNewsText(entry['category']?.toString() ?? cand.section);
        final summary = cleanNewsText(entry['summary']?.toString() ?? '');
        headlines.add(
          NewspaperHeadline(
            headline: cand.text,
            url: cand.url,
            category: cat.isNotEmpty ? cat : cand.section,
            summary: summary.length > 200 ? '${summary.substring(0, 197)}...' : summary,
          ),
        );
      }
      if (headlines.isNotEmpty) {
        return (headlines, 'AI Scraper ($modelLabel)');
      }
    } catch (_) {
      return null;
    }
    return null;
  }

  List<NewspaperHeadline> _selectHeadlinesHeuristic(
    List<HeadlineCandidate> candidates,
  ) {
    final seenUrls = <String>{};
    final out = <NewspaperHeadline>[];
    for (final c in candidates) {
      if (seenUrls.contains(c.url)) continue;
      final path = Uri.tryParse(c.url)?.path ?? '';
      if (!(_kArticleUrlIdRe.hasMatch(path) || (c.inHeading && c.text.length >= 24))) {
        continue;
      }
      if (c.text.length < 18) continue;
      seenUrls.add(c.url);
      out.add(
        NewspaperHeadline(
          headline: c.text,
          url: c.url,
          category: c.section,
        ),
      );
    }
    return out;
  }

  Future<NewspaperArticle> fetchArticle({
    required NewspaperHeadline headline,
    required AppSettings settings,
    bool useAi = true,
    int maxImages = 6,
  }) async {
    final http.Response resp;
    try {
      resp = await _httpGet(
        Uri.parse(headline.url),
        headers: _kDefaultHeaders,
      );
    } catch (exc) {
      throw NewspaperScraperException(
        'Failed to download article from The Daily Star: $exc',
      );
    }
    if (resp.statusCode != 200 || resp.body.isEmpty) {
      throw NewspaperScraperException(
        'The Daily Star returned HTTP ${resp.statusCode} for this article.',
      );
    }

    final (meta, rawBlocks) = distillArticleBlocks(resp.body, headline.url);
    if (rawBlocks.isEmpty) {
      throw const NewspaperScraperException(
        'Could not extract readable text from this article page.',
      );
    }

    NewspaperArticle? article;
    final effectiveUseAi = useAi && _aiProvider != 'none';
    if (effectiveUseAi && aiService != null) {
      article = await _extractArticleWithAi(
        headline,
        meta,
        rawBlocks,
        settings,
      );
    }
    article ??= _extractArticleHeuristic(headline, meta, rawBlocks);

    // Ensure lead photo from og:image is included when no inline image passed filtering
    final hasImage =
        article.blocks.any((b) => b.kind == 'image' && b.imageUrl.isNotEmpty);
    if (!hasImage && (meta['og_image'] ?? '').isNotEmpty) {
      final ogImg = resolveImageUrl(meta['og_image']!, baseUrl: headline.url);
      if (ogImg.isNotEmpty && !isJunkImageUrl(ogImg, allowSocialShare: true)) {
        final updatedBlocks = [
          ArticleBlock(kind: 'image', imageUrl: ogImg),
          ...article.blocks,
        ];
        article = NewspaperArticle(
          headline: article.headline,
          url: article.url,
          category: article.category,
          byline: article.byline,
          publishedAt: article.publishedAt,
          blocks: updatedBlocks,
          scraperUsed: article.scraperUsed,
        );
      }
    }

    // Cap inline images per article so scrolling stays crisp on phones
    var keptImgs = 0;
    final cappedBlocks = <ArticleBlock>[];
    for (final blk in article.blocks) {
      if (blk.kind == 'image') {
        if (keptImgs >= maxImages) continue;
        keptImgs++;
      }
      cappedBlocks.add(blk);
    }

    return NewspaperArticle(
      headline: article.headline,
      url: article.url,
      category: article.category,
      byline: article.byline,
      publishedAt: article.publishedAt,
      blocks: cappedBlocks,
      scraperUsed: article.scraperUsed,
    );
  }

  Future<NewspaperArticle?> _extractArticleWithAi(
    NewspaperHeadline fallback,
    Map<String, String> meta,
    List<ArticleCandidateBlock> rawBlocks,
    AppSettings settings,
  ) async {
    final compactLines = rawBlocks.take(140).map((blk) {
      if (blk.kind == 'image') {
        return '[B${blk.id}] IMG: ${blk.imageUrl} | caption: ${blk.caption}';
      }
      final tag = blk.kind == 'heading' ? 'H' : 'P';
      final txt = blk.text.length > 350 ? blk.text.substring(0, 350) : blk.text;
      return '[B${blk.id}] $tag: $txt';
    }).join('\n');

    final titleHint = (meta['headline'] ?? '').isNotEmpty
        ? meta['headline']!
        : fallback.headline;
    final prompt =
        'Article URL: ${fallback.url}\n'
        'Page headline hint: $titleHint\n\n'
        'Select ONLY the block IDs belonging to the actual article body paragraphs '
        'and genuine article photos (in reading order). Exclude ads, banners, '
        'related articles, menus, author bios, and footers.\n'
        'Return strict JSON in this exact shape:\n'
        '{"headline": "...", "category": "...", "byline": "...", '
        '"published_at": "...", "selected_block_ids": [2, 3, 5]}\n\n'
        'Blocks:\n$compactLines';

    try {
      final (raw, modelLabel) = await aiService!.completeJson(
        systemPrompt: _kArticleAiSystem,
        userPrompt: prompt,
        settings: settings,
        temperature: 0.0,
        maxTokens: 2048,
        providerOverride: _aiProvider,
        modelOverride: _aiModel,
      );
      final cleaned = UnifiedAiService.stripJsonWrappers(raw);
      final data = jsonDecode(cleaned);
      if (data is! Map) return null;
      final rawIds = data['selected_block_ids'];
      if (rawIds is! List || rawIds.isEmpty) return null;

      final byId = {for (final b in rawBlocks) b.id: b};
      final title = cleanNewsText(
        data['headline']?.toString() ?? meta['headline'] ?? fallback.headline,
      );
      final selected = <ArticleBlock>[];
      final seenIds = <int>{};
      for (final item in rawIds) {
        final s = item.toString().trim().toUpperCase().replaceFirst(RegExp(r'^B'), '');
        final bid = int.tryParse(s);
        if (bid == null || seenIds.contains(bid)) continue;
        seenIds.add(bid);
        final blk = byId[bid];
        if (blk == null) continue;
        if (blk.kind == 'image') {
          selected.add(
            ArticleBlock(
              kind: 'image',
              imageUrl: blk.imageUrl,
              caption: blk.caption,
            ),
          );
        } else if (blk.text != title) {
          selected.add(ArticleBlock(kind: 'paragraph', text: blk.text));
        }
      }
      if (!selected.any((b) => b.kind == 'paragraph')) return null;

      return NewspaperArticle(
        headline: title.isNotEmpty ? title : fallback.headline,
        url: fallback.url,
        category: cleanNewsText(
          data['category']?.toString() ?? meta['category'] ?? fallback.category,
        ),
        byline: cleanNewsText(data['byline']?.toString() ?? meta['byline'] ?? ''),
        publishedAt: cleanNewsText(
          data['published_at']?.toString() ?? meta['published_at'] ?? '',
        ),
        blocks: selected,
        scraperUsed: 'AI Scraper ($modelLabel)',
      );
    } catch (_) {
      return null;
    }
  }

  NewspaperArticle _extractArticleHeuristic(
    NewspaperHeadline fallback,
    Map<String, String> meta,
    List<ArticleCandidateBlock> rawBlocks,
  ) {
    var title = (meta['headline'] ?? '').isNotEmpty
        ? meta['headline']!
        : fallback.headline;
    if (title.isEmpty) {
      final firstH = rawBlocks.where((b) => b.kind == 'heading').firstOrNull;
      if (firstH != null) title = firstH.text;
    }
    final selected = <ArticleBlock>[];
    for (final blk in rawBlocks) {
      if (blk.kind == 'image') {
        selected.add(
          ArticleBlock(
            kind: 'image',
            imageUrl: blk.imageUrl,
            caption: blk.caption,
          ),
        );
      } else if (blk.kind == 'paragraph' && blk.text != title) {
        selected.add(ArticleBlock(kind: 'paragraph', text: blk.text));
      }
    }
    return NewspaperArticle(
      headline: title,
      url: fallback.url,
      category: (meta['category'] ?? '').isNotEmpty
          ? meta['category']!
          : fallback.category,
      byline: meta['byline'] ?? '',
      publishedAt: meta['published_at'] ?? '',
      blocks: selected,
      scraperUsed: 'Adaptive Parser',
    );
  }
}
