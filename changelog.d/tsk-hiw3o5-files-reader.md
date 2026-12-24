### Added
- Documents open inside the native Projects app. Markdown reports show headings, lists, task lists, tables, code,
  quotes and links, with an outline beside the text (a sheet on a phone) that jumps to a section and marks the one
  being read. Text can be selected and copied, long documents scroll with the keyboard, and Escape goes back.
- Text files open as written.
- A file that is over 2 MB or is not text is offered as a download into the Downloads folder.
- `taos-projects --project <id> --file <path>` opens the document directly.

### Security
- Documents are treated as untrusted: no pictures or other resources are loaded, raw HTML is not rendered, only
  web links open and only on a click, and file names are cleaned before anything is saved.
