/** How much of the table is written: what is on screen, or everything. */
export type DownloadScope = "page" | "all"

/**
 * Where it goes.
 *
 * The two used to happen together — the browser got the file and a copy stayed
 * in personal storage — so a person who wanted one of them got the other as
 * litter. They are a choice now, and each button says which it is (D28).
 */
export type DownloadDestination = "browser" | "files"

/** What the file is: text any spreadsheet opens, or typed columns (D547). */
export type DownloadFormat = "csv" | "parquet"

/** The extension a file of a format is given where the server named none. */
export const FORMAT_EXTENSIONS: Record<DownloadFormat, string> = {
  csv: ".csv",
  parquet: ".parquet",
}

export {
  filenameFromDisposition,
  saveBrowserDownload,
  saveNativeDownload,
} from "@/shared/download"
