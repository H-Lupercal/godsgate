# Literature

## Build a project collection

- **Import RIS / BibTeX / PDF** copies your selection into the active project. Choose one file at a time: the first supported file opens immediately. Use **Merge** for additional `.ris`, `.bib`, or `.bibtex` files in the project, or select a PDF under passage search.
- For public searches, enter keywords and choose Europe PMC, PubMed, or Crossref. For an exact DOI choose **DOI → Crossref**. **Search online** sends the query or DOI (up to 500 characters) to that provider. PubMed also sends the resulting IDs to NCBI for summaries. No account, key, or fee is required; providers may log requests and impose rate limits. Do not enter private information. Searches return up to 15 references. PubMed summaries omit abstracts; try Europe PMC for abstract text.
- **Add** individual results or the entire result set. The draft holds up to 250 records. Matching uses DOI, then PMID, PMCID, or title and year when stronger shared identifiers are unavailable. Existing nonempty fields win. Check for duplicates, especially versions of a paper.
- Name the draft and **Save snapshot** before leaving the page. Each save adds a project JSON file; it does not overwrite earlier snapshots. **Open instead** replaces the draft with a saved collection or citation file. **Merge** combines it with the draft. Removing selected items changes only the draft.
- Select two to eight references and choose **Compare selected** for a side-by-side metadata table. The local filter only changes visibility; hidden selections still count.

## Zotero exchange

In Zotero export a collection as UTF-8 RIS or BibTeX without attachments. In Fieldkit, export the whole draft in either format, then use Zotero’s File → Import. This is file exchange, not sync. Fieldkit treats entries as journal articles and exchanges title, authors, journal, year, DOI and abstract when available. BibTeX also carries PMIDs and PMCIDs as extra fields. Check author formatting and identifiers after transfer. Citation keys are regenerated. Complex LaTeX, macros, attachments, notes, page ranges, volume/issue, and other fields are not preserved. Import up to 4 million characters; text limits include 80 authors and 12,000 abstract characters per item.

## Verify a passage

Use a reference’s **Use PMC…** button or type a PMCID. **Download OA PDF** sends the identifier to NCBI’s PMC Open Data bucket on Amazon S3, free without an account. The app checks the matching version 1 metadata for open access and rejects flagged retractions. It requests only a fixed bucket path, not links inside remote data. Downloads are limited to 24 MiB and saved in this project. Not all articles qualify; version 1 may not be current. Check license and corrections before reuse. Alternatively import a local PDF.

Choose collection abstracts or a project PDF. **Find passages** searches locally for a case-insensitive literal phrase, showing the first match per page or abstract, up to 30 excerpts. PDF search reads the first 100 pages, at most 100,000 characters per page and 4 million total. There is no OCR. PDF reading order, whitespace normalization, line breaks, hyphenation and truncation can affect matches. **Save cited excerpts** records text with source metadata or PDF filename, page number and checksum. Verify the original before quoting; these excerpts are not generated summaries or an assessment of evidence.
