# Community extensions

Open **Extensions** and try **Bird count notebook** (offline) or **Plant walk** (includes a Kew link). Alternatively, choose **Import JSON…** to read one local file, or paste a manifest and select **Review permissions**. Editing the JSON clears the review. Importing and reviewing do not install anything.

1. Read the content, permissions and exact destinations. dyohelix checks structure, not authorship or scientific accuracy. Never follow instructions to disclose private data or run commands.
2. Select **Install…** and approve the native prompt to enable the extension across all local projects. Cancel is the default. There are no background requests, executable plugins, automatic updates or project reads.
3. Look for enabled links in **Find a tool** or use **Open in browser…** in Extensions. Each visit requires a new confirmation. These are third-party references, not tested integrations. The browser sends normal request information (including IP and possibly cookies); sites can redirect. dyohelix sends no project files or search terms. Account requirements and costs are unknown.
4. Read tutorials here. **Save text to project** creates a `.txt` copy of a preset in the active project with source metadata. It does not run a workflow. Disabling hides tools from discovery and stops opening links and saving presets here. Re-enabling requires approval. Removing an extension leaves saved notes intact.
5. **Export JSON** saves just the manifest, without install state or project metadata. Never include secrets, private notes or paths in a manifest. To update, export a backup, remove the old version, then review and install the replacement. There is no automatic replacement.

## Authoring a manifest

**Export schema** saves the JSON Schema (draft 2020-12) and the exact list of accepted landing pages in `properties.tools.items.properties.url.enum`. The schema describes structure; dyohelix also enforces size, content, permission and uniqueness rules. Start by editing either example in the app.

```json
{
  "schema": 1,
  "id": "tree-journal",
  "name": "Tree journal",
  "version": "1.0.0",
  "permissions": ["external-links"],
  "tools": [
    {
      "name": "Tree names at Kew",
      "use": "Check a name against the plant checklist.",
      "url": "https://powo.science.kew.org/",
      "area": "Botany"
    }
  ],
  "tutorials": [
    {
      "title": "Compare visits",
      "steps": ["Match tree labels.", "Note changes in leaf colour."]
    }
  ],
  "presets": [
    { "title": "Tree visit", "text": "Date:\nTree label:\nLeaf colour:" }
  ]
}
```

- Use UTF-8 JSON up to 64 KiB, including when formatted for export. Include all fields shown, no others. Use unique keys. Provide at least one entry and up to eight entries per content array. For an offline pack, use `"tools": []` and `"permissions": []`. Otherwise the only permission is `external-links`.
- IDs start with a lowercase ASCII letter and contain up to 48 lowercase letters, digits or hyphens. Versions use three numeric components. IDs and tool names must not conflict with installed extensions, even disabled ones. Tool names must also differ from built-ins.
- Use trimmed, single-line labels and steps. Preset text allows line feeds (`\n`) and up to 4,096 characters. Text is displayed literally, not rendered as HTML or Markdown. Links must exactly match the schema, without custom paths or parameters.
- Up to 32 extensions are stored in `extensions.json` in the local app data directory. Invalid storage blocks changes and hides community tools rather than opening unvalidated links. Restore a known-good backup with dyohelix closed if needed.
