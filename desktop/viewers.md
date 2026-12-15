# File viewer

Choose **View** on a project file, select a file from the viewer menu, or use **Import files** to copy local files into the active project. Previews stay on this device, require no account or paid service, and never edit the source. Import only trusted files. Files must fit the project’s 32 MiB limit. Some previews have lower limits.

## Tables, archives and references

- **CSV, TSV, XLSX**: use a header row; the first worksheet is shown for XLSX. Click a header to sort, click again to reverse, or type to search all previewed columns. **Open in charts** sends the original table to the local chart page, not the filtered rows. Table files are limited to 8 MiB.
- Grids show 40 rows per page, previewing up to 20,000 rows, 100 columns and 500,000 cells. Search and sort apply to this preview. Long cells are shortened; hover for more. Numeric sorting uses JavaScript numbers and may tie very large IDs.
- **BibTeX and RIS**: browse common title, author, year, DOI and type fields. This is a summary, not a citation converter. BibTeX macros, concatenation, LaTeX commands and RIS continuation lines are not resolved. Check **Source text** when fields look incomplete. Limit: 5,000 references.
- **ZIP**: search the directory by name and sort by reported sizes. Entries are never extracted, executed or verified. Single-disk, non-ZIP64 archives only, up to 5,000 entries. Legacy filename encodings can display incorrectly.

## Structured documents and diagrams

Structured text must be UTF-8 and at most 4 MiB. Text previews are shortened around 200,000 characters.

- **JSON** is formatted without rounding numeric tokens. **XML** shows the root, element count and source. DTDs, entity declarations and processing instructions other than the XML declaration are refused. Unknown text formats display as plain text.
- **Newick** (`.nwk`, `.newick`, `.tree`, `.tre`, `.nh`): one tree, up to 1,000 nodes and 80 levels. Branch spacing represents topology, not distance. Labels are shortened; consult the source for full names and lengths.
- **GeoJSON and KML**: view points and outlines in longitude and latitude, north up, without external tiles. KML uses `coordinates` elements only. No altitude, reprojection, antimeridian correction, styles or external overlays. Limit: 50,000 coordinates.

## Images and documents

- **PNG, JPEG, GIF, WebP and TIFF**: enter an optional label and click an image to mark up to 200 pixels. Coordinates are zero-based from the top left of the displayed orientation. **Undo point** removes the last mark. **Save points as JSON** creates a separate project file containing the source SHA-256, dimensions and points. Unsaved marks are lost on navigation; saved JSON does not automatically reload onto the image.
- Raster previews use a single frame, at most 12 megapixels and 16,384 pixels per side. **TIFF** supports the first upright, strip-based image in classic TIFF: unsigned 8/16-bit grayscale or 8-bit RGB/RGBA, chunky samples, raw or Deflate without prediction. 16-bit previews show the high byte, not calibrated intensity. No tiles, LZW, BigTIFF or stacks.
- **PDF**: page through a local static rendering. No active links, forms, scripts or password entry. Complex fonts and graphics may not render faithfully.
- **H5AD, H5, HDF5**: inspect top-level dataset dimensions and the first 20 field names per group (up to 500 root entries). No matrix values are loaded. A sparse matrix is shown as a group, not as a dense shape. This is a structural preview, not AnnData validation.
