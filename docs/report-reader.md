# Read reports in the browser

To add a report, put its project-relative HTML, Markdown or PDF path under `links` in `overview.json`. Its card opens a read-only page. The reader renders Markdown headings, lists, tables, quotes and code blocks without changing the source file. `/files/<path>` downloads the original.

The reader follows explicit HTML, Markdown and CSS references to existing project files. Each dependency receives a scoped URL tied to its full path, so two files sharing a basename remain distinct. Links to another listed report use that report's own scope. Refreshing a report picks up edited references.

The existing direct-loopback checks apply before reading. Report scopes allow GET and HEAD; project-external files, symbolic links, discussion attachments and private attachments stay outside the scope. Report scripts and network requests are disabled. This reader serves the existing local, single-user installation; external hosting uses its own reviewed authentication and deployment design.

Example:

```json
{"links": [{"title": "Cache comparison", "path": "reports/cache.html"}]}
```

Place a linked table or figure inside the project and reference its relative path from the report. Use the report kit for new result pages and keep operational logs in a companion file.
