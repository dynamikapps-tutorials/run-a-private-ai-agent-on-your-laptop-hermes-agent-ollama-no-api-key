---
name: summarise-notes
description: Summarise a folder of markdown notes into one brief
version: 1.0.0
metadata:
  hermes:
    tags: [notes, summary, productivity]
    category: productivity
    requires_toolsets: [file]
---

# Summarise my notes folder

Read every markdown note in one folder and write a short brief: what happened,
what was decided, what is still open, and who has to do what next.

## When to Use

- The user says "summarise my notes", "what's in my notes folder", "daily
  report from my notes" or names this skill.
- A scheduled job asks for a notes report.

## Procedure

1. Find the folder. Use the path the user gives. If none is given, use
   `./sample-notes`.
2. List the notes with `search_files`: `target="files"`, `pattern="*.md"`,
   `path=<the folder>`. Only `.md` files are notes. Skip everything else.
3. Read each note with `read_file`, one call per file. Do not guess what a
   note says from its file name.
4. Write the brief in exactly this shape:

   ```markdown
   # Notes brief (<today's date>)

   ## Key points
   - one line per important fact, newest note first

   ## Decisions
   - ...

   ## Action items
   - [ ] <who>: <what> (due <date> if the note gives one)

   ## Deadlines coming up
   - <date>: <what>

   ## Open questions / blocked
   - ...
   ```

   Keep it under 250 words. Use only facts that are in the notes. If a
   section has nothing, write `- none`.
5. If the user (or the job) asked for a file, save the brief with `write_file`
   to the path they gave. If they did not, save it to
   `<the folder>/notes-brief.md`. Then reply with the brief itself.

## Pitfalls

- Small local models sometimes "summarise" without reading. Always call
  `read_file` for every note before writing anything.
- Do not copy whole notes into the brief. One line per point.
- Do not invent owners or dates. If a note does not say who, write `me`.

## Verification

- The brief lists every action item that has a `[ ]` checkbox in the notes.
- The file you saved exists: read it back with `read_file`.
