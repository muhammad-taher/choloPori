# Project: Cross-Platform English Reading Companion

Act as a senior Python desktop application developer and UI/UX designer. I want you to build a polished, modern, highly customizable **English Reading Companion** for improving English reading and vocabulary skills.

The application must work on **Windows, macOS, and Linux**. Python is my preferred programming language. Use **PySide6 (Qt for Python)** or another suitable cross-platform desktop framework.

Do not just provide a conceptual design or a sample interface. Build a complete, functional application with a clean architecture, working features, proper error handling, and clear installation instructions.

## 1. Main Application Interface

The application should have a modern, elegant, distraction-free reading interface with two main sections displayed side by side.

**Left Section — English Text**
- A large text editor where I can paste or type English paragraphs, articles, stories, or other reading materials.
- Preserve paragraphs, line breaks, punctuation, and formatting as much as possible.
- Make the text comfortable to read for extended periods.

**Right Section — Bangla Translation**
- Display the complete Bangla translation of the English text.
- Keep the translation organized according to the original paragraphs and sentences.
- Preserve the relationship between the English text and its Bangla translation.
- The translation should be natural, accurate, context-aware, and easy to understand.

There should be a clearly visible **Translate** button. When clicked, the application should translate the entire English text and display the result in the right section.

Also consider an optional auto-translation setting.

## 2. Highly Customizable Reading Experience

This is one of the most important requirements.

I want the application to provide a premium reading experience similar to reading a professionally designed newspaper or digital publication, such as The Daily Star.

### Font customization
- Use beautiful, professional, highly readable English fonts.
- Provide a font selector so I can choose from the fonts installed on my computer.
- Include attractive serif and sans-serif reading fonts.
- Allow users to import or add custom fonts.
- Provide controls for font size, font weight, line spacing, letter spacing, and text alignment.
- Provide independent font settings for the English and Bangla sections.

The default English typography should resemble the elegant editorial typography used in high-quality newspapers and publications. Do not use copyrighted fonts without permission.

### Theme and background customization
- Provide multiple built-in themes, such as Light, Dark, Sepia, Newspaper, Warm Paper, and Midnight.
- Allow me to change the background color and text color.
- Support custom background images or textures.
- Allow independent customization of the English and Bangla sections.
- Provide controls for transparency, margins, padding, and reading width.
- Include a comfortable reading layout with minimal visual distractions.

All customization settings should be saved and restored when I reopen the application.

## 3. Read Mode — Synchronized Word Highlighting

This is the application's most important feature.

Add a button named **Read Mode**.

When I activate Read Mode:

1. I should be able to move my mouse cursor over any English word in the left section.
2. The word under the cursor should automatically become bold and visually highlighted.
3. At the same time, its corresponding Bangla meaning or translated phrase in the right section should also be highlighted.
4. When I move the cursor to another English word, the previous highlighting should disappear and the new corresponding word or phrase should be highlighted.
5. The highlighting should happen instantly without requiring me to click the word.
6. The highlighting should be visually attractive but not distracting.

### Important translation-alignment requirement

Do not simply highlight random Bangla words based on their position.

English and Bangla do not always have a one-to-one word relationship. Sometimes an English word is translated using an entire Bangla phrase.

Therefore:
- Maintain word-level or phrase-level alignment between the original English text and its Bangla translation.
- Use sentence-level translation segments with source and target text offsets or another reliable alignment mechanism.
- When hovering over an English word, identify its corresponding Bangla word or phrase.
- If an exact word-level match is unavailable, highlight the corresponding Bangla phrase or sentence as a fallback.
- Make sure the alignment remains correct across multiple paragraphs and sentences.

The highlighting system must be context-aware and should not depend on matching words by their positions alone.

Provide an option to enable or disable Read Mode at any time.

## 4. Easy Bangla Explanation Feature

Sometimes a direct Bangla translation is still difficult for me to understand.

I need another feature that explains selected Bangla text in much simpler Bangla.

### How it should work

1. I select any Bangla word, phrase, or complete sentence in the right section.
2. A small action button or context-menu option appears, named **Explain in Easy Bangla**.
3. When I click it, a clean popup window appears.
4. The popup explains the selected text in very simple, natural Bangla.
5. The explanation should be suitable for someone who is learning English and may not understand complicated Bangla vocabulary.

The explanation should include:
- সহজ বাংলা অর্থ
- সহজ ভাষায় বিস্তারিত ব্যাখ্যা
- প্রয়োজনে একটি ছোট উদাহরণ
- কঠিন শব্দ থাকলে সেগুলোর সহজ অর্থ

The explanation should be based on the selected text and its surrounding context, not just a generic dictionary definition.

Use the Gemini API for this feature.

## 5. Gemini API Integration

Use Google's official Gemini API through its currently supported Python SDK.

I have access to multiple Gemini API keys.

Implement a secure API key management system with the following requirements:

- Provide a Settings section where I can add, remove, and manage my API keys.
- Allow multiple user-owned API keys to be configured.
- Support round-robin selection across configured keys when permitted by Google's API terms and quotas.
- Track the status of each key, including whether it is working or unavailable.
- Handle invalid keys, authentication errors, network failures, and quota errors gracefully.
- Respect API rate limits, quota restrictions, and retry instructions. Do not rotate keys to bypass provider-imposed limits.
- Display understandable error messages instead of crashing the application.
- Make the API integration modular so the Gemini model can be changed easily.

**Security requirements:**
- Never hardcode API keys in the source code.
- Never expose API keys in application logs, error messages, or source control.
- Store credentials securely using an appropriate operating-system credential store or a protected local configuration mechanism.
- Include a `.gitignore` file to prevent credentials and configuration secrets from being committed.

I will enter my API keys through the application's Settings page or a secure configuration file.

Do not require an API key for basic reading, editing, font customization, or theme customization.

## 6. Translation Quality and Structured Data

Translation and synchronized highlighting must work together.

Design the translation system so that Gemini returns structured translation data rather than just a plain paragraph.

For example, the internal translation structure should support:

- Original English sentences
- Corresponding Bangla translations
- Paragraph and sentence ordering
- English source-text character offsets
- Bangla target-text character offsets
- Source-word or source-phrase to target-phrase alignment

Validate the returned data before displaying it. Handle malformed or incomplete AI responses gracefully.

The user should still be able to read the complete translation even if some word-level alignment information is unavailable.

## 7. Additional Features

Please consider implementing these useful features:

- Clear both text sections.
- Copy English text and Bangla translation.
- Import text from `.txt` files.
- Export translated content.
- Save and reopen reading sessions.
- Search for a word or phrase in either section.
- Adjust the width of the English and Bangla panels.
- Full-screen reading mode.
- Keyboard shortcuts for common actions.
- A settings page for all customization options.
- A loading indicator while translation or explanation is being generated.
- A history section for previously translated texts, preferably with an option to delete saved history.
- A responsive layout that works well on different screen sizes.

## 8. UI/UX Design Expectations

I want the application to look like a professionally developed desktop product, not a basic Python Tkinter project.

Design preferences:
- Modern, minimal, premium-looking interface.
- Beautiful typography and appropriate whitespace.
- Smooth and subtle interactions.
- Well-organized toolbar and settings panel.
- Comfortable reading layout.
- Consistent design across Windows, macOS, and Linux.
- Proper handling of long articles and large amounts of text.

Do not overcrowd the interface with buttons or unnecessary features. Prioritize the reading experience.

## 9. Technology and Architecture

Preferred technology:
- Python
- PySide6 for the desktop interface
- Gemini API for translation and explanation
- SQLite for local storage, reading history, and application settings
- A modular translation and text-alignment engine

Keep the code organized into separate modules, such as:
- Main application and UI
- English text editor
- Bangla translation viewer
- Translation service
- Text alignment and highlighting engine
- Easy Bangla explanation service
- Theme and font manager
- API key manager
- Local database and settings

Use appropriate error handling, type hints, and clear comments.

The application should not depend on a server running on my computer or an internet connection for basic reading and customization. Internet access should only be required for AI-powered translation and explanation.

## 10. Development and Delivery Requirements

Please follow these development steps:

1. Plan the application architecture.
2. Build the complete user interface.
3. Implement the English and Bangla text sections.
4. Implement Gemini-powered translation.
5. Implement reliable English-to-Bangla word/phrase alignment.
6. Implement synchronized Read Mode highlighting.
7. Implement Easy Bangla Explanation.
8. Implement font, theme, and background customization.
9. Implement local storage and application settings.
10. Test all major features and fix errors.
11. Make sure the application works on Windows, macOS, and Linux.

Provide the following deliverables:

- Complete source code.
- Organized project folder structure.
- `requirements.txt` or an appropriate dependency configuration.
- `.env.example` if environment variables are required.
- `.gitignore`.
- A detailed README with installation and usage instructions.
- Instructions for running the application on macOS and Windows.
- Instructions for packaging it into standalone desktop applications, such as `.app` for macOS and `.exe` for Windows.
- Sample text for testing translation and synchronized highlighting.

### Important final instructions

- Build a fully working application, not just a UI prototype.
- Do not leave major features as placeholders.
- Do not simulate translation or highlighting with hardcoded examples.
- Prioritize translation accuracy and synchronized word highlighting.
- Keep the code maintainable so I can add more features later.
- Test the application before declaring it complete.
- When making technical decisions, choose reliable and maintainable solutions and explain important decisions briefly.

The ultimate goal is to create a beautiful, customizable English reading environment where I can read an English article on the left, understand its Bangla translation on the right, follow individual words through synchronized highlighting, and get simple Bangla explanations whenever I need them.