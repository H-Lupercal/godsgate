# Workflows

Open **Workflows**, select the demo input and press **Run workflow**. The built-in example uses illustrative records, not verified observations. Four rows become three distinct IDs and then two valid map points. Click a card to preview its output, **Save CSV** into the project, or **Export CSV** to a file. Map coordinates are decimal degrees named `latitude` and `longitude`. The map step keeps all other fields; review location sensitivity and other identifying data before sharing.

## Edit and run

1. Choose a project CSV, TSV, flat JSON array or first XLSX sheet. **Import file** copies into the project. Use a header row with unique column names.
2. Select an input or result card and **+ Add after selected**. Add multiple children to create branches. To change a connection, select the receiving card, choose **Connect from**, then **Connect**. Removing a card reconnects its children to its parent. One table feeds the tree; there are no joins, loops, scripts or arbitrary requests.
3. Set column names exactly. **Contains text** ignores case; **Keep first** and **Count by value** group exact values, including blanks. Counts are in `count` (`total` when grouping `count`). **Map coordinates** excludes blanks, malformed numbers and points beyond ±90 latitude or ±180 longitude. It does not project, geocode or validate location accuracy.
4. **Run workflow** starts over. Failures block their descendants, not unrelated branches. Inspect the previous card to check spelling or data. Correct settings, then **Retry unfinished** to reuse successful, unchanged steps. Retry is per step; a partially completed lookup step can repeat earlier requests after new approval. Previews show up to 20 rows and 150 characters per cell. CSV actions use all output rows. Empty results stop that branch.
5. **Save template** creates project JSON. Use **Templates → Load JSON** to restore one, or **Export JSON** to share a copy. Import a `.flow.json` file and select it under Templates, or paste JSON and press **Load pasted JSON**. Review the graph and select the right input before running. Names, columns and filter text are shared; input bindings, rows, approvals and cached results are not. Save before navigating away or loading another recipe. Unsaved edits and previews are session-only.

## Optional online steps

Each GBIF or iNaturalist step asks before sending the displayed distinct trimmed terms to `api.gbif.org` or `api.inaturalist.org`. Send only public taxon names. No account, API key or payment is required by Fieldkit; provider limits apply. One query per nonblank name, up to five distinct names per step, 128 characters each. Connector use enters local history. No file is uploaded. Closing the view prevents further requests, not one already sent.

GBIF adds `gbif_` match fields. iNaturalist adds the **first** candidate’s `inat_name`, `inat_rank`, `inat_common` and `inat_id`; an empty candidate list leaves blanks. These suggestions are not verified identifications. Existing output columns are protected from overwrite.

## Example prompt for an AI assistant

> Return only Fieldkit workflow JSON, version 1. My columns are id, name, lat and lon. Keep the first record per id and make a map-ready table. Use the following schema. Do not include file references, data, approval flags or code.

```json
{
  "version": 1,
  "name": "Survey sites",
  "nodes": [
    { "id": "in", "type": "table" },
    { "id": "records", "type": "unique", "from": "in", "column": "id" },
    {
      "id": "pins",
      "type": "map",
      "from": "records",
      "lat": "lat",
      "lon": "lon"
    }
  ]
}
```

Use **Templates → AI example** to see the example in the editor. Agent chat can now propose a template using the `workflow` action. Approval saves it and opens the editor without running it. Select your input or use the labeled demo before running. Give an external assistant only non-sensitive column names. Review its output before running.

Use one `table` node. Every other node needs `id`, `type`, and `from` pointing to its input ID. `unique`, `count`, `gbif` and `inat` also require `column`; `filter` requires `column` and `value`; `map` requires `lat` and `lon`. No extra fields. IDs begin with an ASCII letter and contain at most 32 letters, digits, underscores or hyphens. Text settings are limited to 128 characters.

Limits: 24 nodes, 65,536 template characters, 20,000 rows, 128 columns, 250,000 cells and 8 million characters including repeated keys per table, 1.5 million cached cells per run. Use smaller subsets if necessary.
