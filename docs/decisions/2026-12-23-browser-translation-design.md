# Translation in the browser

## The problem

Reading a foreign text inside DataPlayer meant leaving it — copying out to
some translation service, with the text. The application already reads
text aloud and takes dictation in the browser (D138), and Chrome now ships
on-device translation and language detection beside them. The question was
how to offer translation without sending the text anywhere, and what, if
anything, to keep.

## What was weighed

**A hosted translation service** (Google, Microsoft, DeepL, a model
provider) would work in every browser and cover every pair, at the price
of the text leaving the device, an API key this installation does not
have, and a bill per character. Rejected for now, and deliberately
without scaffolding: the seam is one TypeScript interface
(`TranslationEngine`), and a second implementation joins there when a
real need names one — building settings for providers nobody has chosen
would be speculation dressed as architecture.

**Chrome's Translator and Language Detector APIs** translate on the
device, free, in the languages Chrome forms pairs for. Their costs are
odd but bounded: availability hides which pairs exist until one is
created, a first use downloads a language pack (and creating one without
a user gesture is refused), detection of short text is a guess with a
confidence attached, and calls have an input quota. Each oddity has a
shape in the implementation: availability is asked and its refusal said;
downloads are local operations in Activity (D181) with a Download press
in the window where a gesture is required; detection below 0.5
confidence is named but not used; over-quota text is halved at
boundaries until it fits. Elsewhere there is simply no translation, and
the window says so rather than falling back to a service nobody chose.

**Keeping translations** was the alternative to keeping source texts.
Rejected: a stored translation is stale the moment the target language
changes, and restoring an entry is more honest as "put this text back
and translate it again into what you want now". The history therefore
stores source text, its language and its date, fifty per person — the
copy history's bound and rationale (D460) — and a selection's translation
stores nothing at all, because it was never the person's text to keep.

**One window or two.** A selection deserves a small window that answers
where it stands; writing text of one's own deserves room, a swap, and a
history. Two windows share one session abstraction and one engine;
separating them keeps "keeps nothing" true of the first by construction
rather than by a flag both must remember.

## What it settled

D556 in `docs/architecture/translation.md`: the browser engine behind
`TranslationEngine`, detection under a confidence floor, measured
chunking, downloads in Activity with a gesture fallback, debounced runs
with stale results dropped, selections read from each surface in its own
terms, fifty source texts per account in the general window only, and
starting languages in Preferences (automatic source; interface language
as target by default) that windows override only for themselves.
