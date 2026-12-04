/**
 * The line break a text is written with, where it is not CodeMirror's own.
 *
 * CodeMirror splits a document on any line break and hands it back joined
 * with `\n`, so a file written on Windows came back changed in every line
 * after one keystroke: an edit typed and taken back still differed from what
 * was read, and saving it rewrote the whole file. Told the text's own break,
 * `state.sliceDoc()` gives the text back as it found it; `doc.toString()`
 * joins with `\n` whatever it is told. A file of mixed breaks keeps the first
 * `\r\n` it has, and its lone `\n`s are then characters of their lines.
 */
export function lineBreakOf(text: string): "\r\n" | undefined {
  return text.includes("\r\n") ? "\r\n" : undefined
}
