# Translation

Translating text with the models the browser itself carries, and the one
history that keeps: a person's source texts in the general translator,
never a selection's. Read this before touching the translate button, either
translator window, the browser engine, Preferences' translation languages
or the history routes.

Decisions here: D556.

## What exists today

```
backend/app/users/translations.py        the history table, its fifty, list/record/delete
backend/app/users/translation_routes.py  /translations: list, one whole, record, delete
backend/app/users/preferences.py         translation_source / translation_target on the account
frontend/src/features/translate/
├── engine.ts      Chrome's Translator and Language Detector behind one interface, and the chunking
├── session.ts     one translation run again on change: detection, download, stale results
├── languages.ts   the offered languages, choices, resolution, RTL
├── selection.ts   a selection read from an editor, a field, or rendered text
├── history.ts     a row's preview and when a translation joins the history (pure)
├── api.ts         the history as server state
├── defaults.ts    a window's starting languages, from the account's preferences
├── preferences.ts the same choices as Preferences offers them
├── windows.ts     the two windows' open state, drawn once at the root
├── TranslateButton.vue            beside listen/dictate wherever text stands
├── SelectionTranslateWindow.vue   the compact window for a selection
├── TranslatorWindow.vue           the general window, with its history
└── TranslatorCommand.vue          the rail button beside the copy history
```

## D556. The browser translates; the server only remembers source texts

- **One engine, behind a seam.** Chrome's Translator and Language Detector
  APIs translate and detect on the device: text never leaves the page, and
  no translation service is asked. `engine.ts` is the only module that names
  Chrome's globals, behind `TranslationEngine`, so a hosted engine would be
  a new implementation of that interface and no window would know. No
  integration or setting for a future engine exists until one is needed.
  Chrome forms the pairs it forms: its availability answers for a pair are
  treated as the truth (a download still to come reads `downloadable` until
  a translator for the pair exists), and an absent API, an `unavailable`
  pair or a `NotSupportedError` is said in the window, never waited out.
- **Detection is a suggestion under a floor.** An automatic source is
  detected first; below a confidence of 0.5 the guess is named but not
  used, and the window asks for the source language by hand — as it does
  where there is no detector at all. A detected language the list does not
  offer still translates, where Chrome has the pair; it simply has no
  choice of its own in the list.
- **Long text is measured, then cut.** A translator states an input quota;
  a text over it is halved at a boundary until every piece fits, and where
  no quota is stated it is chunked at sentence boundaries. Pieces are
  translated in order and joined back whole.
- **Downloads stand in Activity.** Creating a translator or a detector can
  download a language pack: its progress is a local operation (D181) —
  the pair or the detector in its name, the fraction beside it — started
  by the session that asked, ended there, and recorded in Recent without
  a card. Where Chrome refuses without a user gesture
  (`NotAllowedError`), the window offers Download instead, and the press
  retries the run inside the gesture; a download that succeeds continues
  into the translation it was for. Transient working and downloading
  states are drawn nowhere in the windows: a line appearing and vanishing
  on every run resized the panels under the person's text, and whether a
  text was just kept in the history is not shown at all — only states
  that need the person (a download press, an untold language, a failure)
  get a banner, in the window footer's row beside Close, so the panels
  above do not resize when one appears. A failure is worded
  by the stage it failed at — detection, the pair, the download, the
  translation itself — never as a bare "try again".
- **Stale results are dropped, typing is debounced.** Each run takes a
  sequence number; anything finishing behind a newer text or language is
  discarded, and an unchanged text in unchanged languages is not run
  again. The general window waits 450 ms after typing; the selection
  window's text is fixed, so only its languages move the run.
- **A selection is read where it stands.** `CodeEditor.selectedText`
  asks CodeMirror's state; a field is read by its selection offsets;
  rendered text by the document selection inside its surface. The button
  beside listen and dictate snapshots the selection at the press — the
  freshest the surface still holds, else the last it saw, since the press
  moves the keyboard — so the window opens on what was selected and the
  document behind it is never written. Its enabled state follows the
  selection the editor itself reports on the change, not only the
  document's selection event, whose order against the editor's own sync
  is not the button's to rely on. The compact window keeps nothing:
  no history entry is made for a selection, in either window's history.
  CodeMirror's selection-match marks are drawn uncoloured in this
  application's editors: selecting part of a word lit every other
  occurrence of it, which read as the selection spreading where it did
  not go. Search still marks what it finds.
- **The general window keeps fifty source texts.** On the account, like
  the copy history (D460) and for the same reason: the text was already on
  the person's screen, and it follows them to any browser. Only the source
  text is stored, with the language it was translated from and when; no
  translation is stored, because restoring re-translates into the target
  then current. One session of typing is one entry: recording with its id
  updates it in place, clearing the field ends it, and the same text from
  the same source is never kept twice. Recording is quiet. The list shows
  only the start of the text, about five words: the stored language and
  date are for restoring, not shown. An entry is deleted with its button, all of
  them after a confirmation, as the copy history's are. In both windows a
  panel's text takes the room its panel has and scrolls inside it: the
  commands under the text stay pinned at the foot whatever the text, and
  a panel keeps a minimum height — below it the window scrolls rather
  than letting text and commands climb over each other. In the general
  window the swap press stands between the two language choices, on
  their line, and a vertical line continues under it between the texts;
  both windows end with the same Close command. The selection window's
  two halves are equal whatever the
  texts, parted by one dividing line over the target choice; its fields
  carry no line of their own.
- **Preferences hold the starting languages, windows do not write them.**
  They stand in Preferences' own Translation section, beside General.
  `translation_source` defaults to automatic and `translation_target` to
  the interface's language — a choice, so changing the interface language
  later moves the target with it — or to the browser's language, or to one
  concrete language. Both are account preferences (D224). A language
  chosen inside a window lasts for that window's translation and is lost
  on reopening, which starts from the preferences again.
- **The offered languages are this feature's list.** It is every language
  Chrome's on-device Translator supports — the interface's eight (D224)
  first, then the rest of Chrome's — and is not `LANGUAGES` itself: a
  language joins translation without becoming an interface language, and
  every offered language is named in the interface's language from
  `Intl` — unlike the interface picker, whose names are their own — so
  no interface translation is owed for a new one.
  Chrome publishes no way to enumerate its pairs (every pair reads
  downloadable until one is created), so the list is curated in
  `languages.ts` and mirrored in the backend's `Literal` preferences; a
  code in one place only is offered and then refused. `zh-Hant` is a pair
  of its own, so script survives normalization for Chinese alone. Arabic
  text is set right to left in its panels; code surfaces keep their own
  direction (D281).
- **Speech reuses the reader, in the languages in play.** The original is
  read in its source language and the translation in its target, through
  `useReadAloud` with the language named; a second press stops, and
  closing a window stops what it started, as every reader does. The
  general window's source can also be dictated into (D138), beside its
  listen button: words go where the caret stands, in the source language
  in play — chosen or detected, the browser's while still automatic —
  and closing stops the listener as it stops the reader. The selection
  window's original stays the fixed text it snapshots. Copying a
  translation goes through `copyText` with the `translation` source
  (D460), so it is kept in the copy history as what it is.

Known deviations:

- **Only Chrome translates.** In any other browser both windows say so
  plainly and stop; there is no fallback engine yet, by the decision above.
- **A language pack downloads in the browser that asked first.** Another
  browser or device asks again; the server keeps no packs, only texts.
- **Availability does not name a pair.** Chrome reports every pair
  downloadable until a translator is created for it, so an unsupported
  pair can still be offered a Download press before Chrome refuses it.
- **The history keeps source texts only.** A target language is never
  stored with an entry, so what an entry once translated into is not
  recoverable — restoring always translates into the target then current.

Spec: [Translation in the browser](../decisions/2026-12-23-browser-translation-design.md)
