# Changelog

## 0.32.0

- **Very large documents.** OpenTeX stays quick with sources of many megabytes, projects of thousands of files, PDFs of thousands of pages, and thousands of comments, mistakes, and hits. Colors, the outline, and the counts of a long document are worked out beside the window, so you can go on writing.
- **The PDF takes a fraction of the memory.** OpenTeX drew every page each time a PDF was opened or compiled, and kept them all: 1.1 GB for 300 pages, and not enough memory for 5,000. It now draws the pages in view and lets go of the others.
- No text makes OpenTeX stand still any more, however strange: braces and formulas that are never closed, a picture written out as text in a single line, or thousands of brackets within brackets.
- **Stop stops.** With latexmk, *Stop* and the time limit left TeX itself running, so a document that calls itself without an end went on for ever. Now everything that belongs to it ends at once. Whatever writes half a million lines is stopped by itself, and OpenTeX says why. Long output no longer holds up the window.
- *Replace all* in tens of thousands of places takes a second instead of a minute. Comments keep to their words when the first or last of them is replaced.
- Line numbers make way for the text in a very narrow window. With large letters, there was no room left for a single one, and OpenTeX stood still.
- Comments on a passage stay when it is put in bold, in brackets, or in a macro of yours, and when it is replaced. They were lost.
- A bracket typed over a selection goes around it also if it was selected from right to left, or if a letter follows. It replaced the selection.
- When a file changes outside of OpenTeX, a comment stays with its own word, and not with the same word close by.
- *Stop* also works in the moment when the next program of a compile is just being started, and a project can be closed while a compile does not end yet. That could take OpenTeX along.
- A window closed at the moment when its work in the background was done could take OpenTeX along.
- After a compile, the new PDF takes the place of the old one without holding up the window, also with thousands of pages.
- Opening a project no longer waits for the log of the last time, and a raw log of any length is shown at once.
- Co-working: a text of more than 10 MB can be replaced as a whole. It jumped back to what it was.
- Copying, cutting, and deleting a long text no longer takes up to a minute, and the Asset wizard opens at once in long Typst documents.
- *Parse a file* takes PDFs with only a few letters as well.
- A file that cannot be read says so, instead of opening as nothing.
- Translating and *Parse a file* are quicker with long documents.
- Tablets: files of more than 5 MB are counted as well, and a document may have any number of sections and labels.

## 0.31.0

- **A welcome, and a guided walkthrough.** On the very first start, OpenTeX asks how much you want to be told, and then shows you around: everything gets dark but what matters, and a popover points at it. There is one for whoever is new to TeX, and a shorter one for whoever is not. It runs in a small practice project, so your own documents are not touched, and it is in the Help menu, too. Whoever only updates is not asked. Tablets have it as well: under the nine dots, and at the bottom of the start page.
- *Help → Co-working* says what is now true of renamed and deleted files, and of sessions that go on.

## 0.30.0

- **Parse a file reads scans.** OpenTeX recognizes the text in them on your computer, in 42 languages, among them German in Fraktur. English and German come with the app; others are fetched once. Pages on their side or on their head are turned.
- **Co-working goes on.** The same invitation leads into the same copy of a project, also on another day, and the changes of both sides are put together. Whoever shares can close OpenTeX, open the project again, and choose *Continue the last session*: the others come back by themselves. *Stop co-working* still ends an invitation for good.
- The ready-made apps bring Pandoc along, so *Parse a file*, exports, and translations work without installing anything. An own Pandoc wins.
- Tablets come back by themselves as well, when they wake up or are online again.
- *Help → Report a problem…*: with what helps to find a mistake, and nothing about who reports it. You read and change all of it first, and nothing is sent by itself. On tablets, it is under the nine dots.

## 0.29.2

- **Co-working: a lost connection is no loss.** Go on writing: OpenTeX comes back by itself, into the same copy of the project, and puts your changes together with those of the others. So far on computers; tablets join again as before.
- Co-working: a file that somebody renames or deletes is renamed or deleted for everybody, while they work in it. The main document, the engine, and the format follow the host. What others delete goes to your trash, and on tablets a version is saved first.
- *Parse a file* reads scans that went through a program for OCR: paragraphs, headings, lists, and tables instead of one block of code.
- PDFs from Word and LibreOffice: bullets, checkboxes, and tables with lines around their cells, also where cells were merged. Pages that lie on their side are turned.
- A table or figure between two halves of a paragraph is no longer lost, and OpenTeX says which pages may have lost much of their text.
- Word files: captions belong to their table or figure, highlighted text compiles, and files with a wrong ending are recognized.
- Cyrillic, Greek, Chinese, Japanese, Arabic, and other scripts are printed with a font that has them.
- Damaged files and those with a password get a clear answer.

## 0.29.1

- **Documents that are not in UTF-8 are safe.** Opening and saving an older document in Latin-1, Windows-1252, Mac Roman, and the like replaced its umlauts and accents for good. OpenTeX now reads what `inputenc` says, and every file keeps its encoding, its line endings, and its byte order mark, on tablets too. If you type a letter that the old encoding does not have, the file becomes UTF-8, and OpenTeX tells you.
- If a disk is full while a file is being saved, what was in the file is put back.
- Choosing another document format and answering the question that follows crashed OpenTeX.
- The topics in the Help menu did not open.
- The Asset wizard and the search let go of a file whose tab is closed. A formula that you are still writing can go into another file.
- Words at the right edge of the project options were cut off.
- Checkboxes can be seen on dark backgrounds.
- Settings, the command palette, and the AI assistant leave the source its room: in a smaller window only one of them is open at a time, and the sidebar makes way until you close it.
- Renaming the document leaves the path below it in view. OK and Cancel have no stray icons on Linux. The list of plugins breaks its lines.
- On Linux without a compositor, popovers and menus no longer sit in a black box.
- Tablets: previews of slides are shown whole, the share menu opens at its button, and “Join live session” stays on one line.

## 0.29.0

- *Parse a file*: a PDF, a Word file, or another document becomes a LaTeX project. Formulas are compared with the original, and forms stay forms.
- The Asset wizard has *Forms & fields*: what PDF viewers fill in, and lines and boxes for a pen. On tablets, too.
- On Linux and Windows, *New Project*, the formula editor, and the Asset wizard are a part of the window, where a desktop cannot put them elsewhere or give them a title bar. The taskbar says *OpenTeX (Project)*.
- A double click on the title changes the project's name. A new project takes the title from its source, and the first time you save, OpenTeX asks for a name if there is none yet.
- Files that are renamed or moved outside of OpenTeX stay open at their new place, and so does a whole project.
- Select several passages with Ctrl (⌘ on Macs), and a macro goes around each. Macros are in the editor's context menu.
- *Find* counts, lets what it has found jump up for a moment, and shows it in the PDF as well. *All* says how many were replaced.
- Text in the PDF can be selected, copied, and highlighted or commented on for everyone who co-works.
- Five memoranda among the templates: of the US Senate and House, of the Texas Senate and House, and of a university.
- The Mac app shows TeX, BibTeX, and Typst files in Quick Look.
- The MCP server explains itself to programs that have no client for it, can write whole files and choose the engine if you allow changes, and says so if you don't.
- Shadows under popovers, a turning circle in the tab of a file that is not saved yet, and a list of commands in OpenTeX's own design.

## 0.28.0

- The *Asset wizard*, beside the formula editor: figures, tables, and *Fleurons & dingbats* of a LaTeX or Typst document, where they are, and new ones. What you change there stands in the source at once.
- Figures: width, crop, rotation, position, text around them, side by side with one caption for all or one for each, label, and a description for screen readers.
- Tables: cells to write into or to paste from a spreadsheet, rows, columns, merged cells, alignment, lines, and tables within tables.
- 440 ornaments to choose from, and large first letters.
- Tablets have the Asset wizard, too.

## 0.27.0

- OpenTeX for tablets is also a web page, which a computer of yours serves: no Mac and no signature needed. It keeps projects, works without a connection, and renews itself when it is opened.
- For NixOS there is a module that serves the page to the devices of your tailnet. *mobile/README.md* says how.

## 0.26.2

- While OpenTeX sets up TeX, a line below says why, and that compiling has to wait until it is done.
- *CATEGORIES* is centered above its column in *New Project*. On tablets too.
- *Cover letters and declarative statements* is a category of its own, and no longer below *Grants*.
- Two versions of a project from the same millisecond no longer replace each other, for instance when one is restored right after it was saved.

## 0.26.1

- OpenTeX opens on Intel Macs. It crashed there when its window was about to appear.

## 0.26.0

- Intel Macs co-work with anyone, anywhere, like all others. The prebuilt app has everything in it, and runs from macOS 12.
- When the host ends a session, guests on Windows no longer take it for a broken connection now and then.

## 0.25.0

- Ten new templates. *Grants → Grant applications* has the National Science Foundation, the National Institutes of Health, the Centers for Disease Control and Prevention, the National Endowment for the Humanities, the Wenner-Gren Foundation, the Max Planck Society, the Deutsche Forschungsgemeinschaft, and the European Research Council, each after its own guide.
- Where a funder limits the pages of a part, TeX warns when it is longer.
- *Grants → Cover letters and declarative statements* has a statement of purpose for a PhD program, and the cover letter, which was in *Letters*. In its place there is a formal letter.

## 0.24.0

- The outline has two tabs: *CONTENTS*, and *TO-DOs* with what is after `#TODO` or `#TO-DO` in the source, below the grayed titles of its sections. A double click, or a click on the page and line, goes there.
- A click on a to-do opens a box to comment on it. What is said there is an ordinary comment, and also in *Comments and chat*.
- A line that begins with `#TODO`, without a `%`, no longer stops TeX.
- Pressing Shift, or another key that types nothing, at the end of a line no longer moves the cursor to the next line.

## 0.23.0

- *Settings → Appearance → Accent colour* replaces the purple with any other colour. They are in bins of OKLCH: scroll, or press the chevrons, for lighter and darker ones.
- OpenTeX's icon while it runs, and the picture that tablets show at the start, take on a gradient that goes with the accent.
- On tablets, a file that only reads the files of a branch is recognized as its *BRANCH CONFIG* also when there are notes beside their names.

## 0.22.1

- While a co-working connection is being built, the accent's colour runs from the smallest bar to the biggest and back. With animations minimized, all three bars have it. On tablets too.

## 0.22.0

- The Files column draws folders with a symbol and in italics. A closed one ends in a bar, which turns into an arrow as it opens, and what is in it hangs from its symbol.
- Documents that are spread over folders are recognized. New capsules say which folders are branches, which files are their leaves, and which ones set a branch up. Others stand for aliases and macros, folders of pictures or fonts, makefiles, and microtype's settings for a font.
- `.slnc` files, and working files of TeX whose source is not there, are listed with the generated files. Cleaning up leaves the latter alone.
- While co-working, three bars over the corner of the symbol say how good the connection is, and an X that it failed. The tooltip has the ping. Everybody has the same bars beside their name. Older versions of OpenTeX can take part, but show and tell no ping.
- All of this on tablets too.

## 0.21.1

- Once the AI assistant is active, its symbol is at the bottom right of every error, warning, and note in the Issues. A click opens the assistant and begins a conversation about that entry. *Settings → AI* activates it, and so does the first answer that it gives.
- Conversations with the assistant are kept in the project, in `chatbot-dialogue.md`, unless you turn that off. They are not shared in co-working sessions.
- *Clear* works while an answer is still on its way, and a second question meanwhile is no longer dropped without a word.
- In the settings, every font has its name in itself, and all of them are chosen from the same kind of list.
- On tablets, the number of the change is in *About OpenTeX* only.

## 0.21.0

- An MCP server, off until you open it in *Settings → AI*: AI programs on this computer can read, search, and compile the open project, and see its problems. Changing files needs a permission of its own; it happens in the editor, can be undone, and shows in the provenance. The settings show the address, and who is connected.
- The letters of the output and the raw log grow and shrink: with two fingers, with Ctrl and the wheel, or with `Ctrl+=` and `Ctrl+-` while the cursor is in them.
- An information symbol beside “Use live compilation when available” explains how live and automatic compilation differ, and when live is possible.
- Number fields have two chevrons in OpenTeX's style in place of the system's buttons.
- In the Files column, tooltips stand to the right and point at what they explain.
- The field for a relay shows an example address. What an empty one means is in the text below it.
- The version comes with the number of the change it is, such as 0.21.0 (136), in *About OpenTeX* and on tablets. `opentex --version` prints the version alone, as updates rely on it.
- The README says how to keep a single copy with Nix, and how to go back to any older version.

## 0.20.7

- OpenTeX finds the main document of a folder whose files cannot be downloaded or read yet, by their names. Before, it took it to be `main.tex`, kept that, and then failed with `I can't find file 'main.tex'`. Projects where this has happened mend themselves when they are opened.
- The main document is found as well when its `\documentclass` is in another file, and when other files name it with `% !TEX root`. When there is none, OpenTeX says so rather than starting TeX.
- Files that could not be downloaded from the cloud are tried again every minute, and open by themselves once they are there.
- What another program has built beside the sources (`.aux`, `.log`, `.synctex.gz`, the PDF, and so on) is listed with the generated files.
- `!TEX program = lualatex` at the beginning of a document counts without the `%` too, and TeX no longer prints that line. More spellings are understood, such as `lualatexmk` and `lualatex --shell-escape`. On tablets too, where the document's wish now wins over the project's setting.
- The light at the bottom slowly blinks yellow while compiling, as on tablets, unless animations are minimized. After ten seconds, the status says “Still compiling…”. On tablets too.
- The output and the raw log have line numbers.

## 0.20.6

- Folders in OneDrive, iCloud Drive, Dropbox, and the like open at once, even when their files are only online. OpenTeX downloads what it needs in the background, tries again when the drive is slow, and fills in the outline, the counts, and the PDF as the files arrive. Before, one file that did not come in time kept the whole project from opening.
- A file that could not be downloaded is named, and is never shown as empty. Comments and history that are only online are not taken for lost.
- Autosaves leave out files that are only online, rather than downloading all of them.

## 0.20.5

- When a project cannot be opened, OpenTeX always says why. Before, some errors, such as those of a drive on the network, went by without a word, as if nothing had been chosen. Other unexpected errors are named in the status line as well, and written to `errors.log` beside the settings. Nothing is sent anywhere.
- LuaLaTeX no longer ends with `cannot find file ''` when another project has the same font in a folder of another name: OpenTeX has it look for the font again, and compiles once more.
- The AI assistant has the same heading, background, and margins as the command palette and the settings.
- The button for the output has as much room on its right as on its left, and so have the entries of the outline.

## 0.20.4

- OpenTeX no longer crashes now and then while it quits. Everything had been saved by then, but macOS reported that it quit unexpectedly.
- On macOS with Nix, restarting OpenTeX after an update in the terminal opens the app from *Applications* again, not one that belongs to the terminal.

## 0.20.3

- When OpenTeX may not read a folder, it says so, and *Open System Settings* leads to where macOS keeps that choice. When a folder or its drive is read-only, OpenTeX offers to open a copy among your projects. Before, nothing happened. The project that is open stays open.
- macOS says what for when it asks whether OpenTeX may use a drive or folder.

## 0.20.2

- On macOS with nix-darwin, OpenTeX opens again from *Applications*. Since 0.19.0, it quit at once there.

## 0.20.1

- On tablets, *Find and replace* has the app's own look, and is dark in dark mode. Found places and selected text are readable there as well: they were light on light.
- In light mode, the smallest of the turning gears is light instead of black, and the gray one is darker.
- On tablets, the empty PDF view says that a PDF will appear as soon as you make your first compilation.

## 0.20.0

- Eight new templates under *Legal* in the *New Project* window. *Petitions*: to a United States district court, and to a court of appeals. *Parliamentary*: bills for the United States Senate and House of Representatives, the Texas Senate and House of Representatives, the Bundestag, and the Bundesrat. They follow the papers that these courts and parliaments publish, down to the line numbers. On tablets too.

## 0.19.0

- A right click on a file in the sidebar opens its menu beside it, pointing at the file. *Duplicate* is new there, and *Delete…* moves the file to the trash. On tablets, hold a finger on the file.
- A click on the folder at the top of the files shows the project in Finder, Explorer, or the file manager. On iPads, in the Files app.
- The AI assistant slides in and out like the sidebar and the command palette, and all three take the same time: a little less than the latter two did before.
- *Show in file manager* selects the file itself in Finder and Explorer.
- On tablets, the three gears turn while the first PDF is being made.
- On tablets, too, a soft shadow at the top and bottom of the source and the PDF shows that there is more above or below. *Settings* → *Shadows* turns it off.
- On tablets, a line between the source and the PDF.
- Installed by Nix on a Mac, OpenTeX is a program of its own to macOS, no longer Python: crash reports have its name and version (they said `???`).
- Fixed: on tablets, some of the check boxes in *Settings* were smaller than the others, and files that are no text could not be renamed or deleted.

## 0.18.7

- A soft shadow at the top and bottom of the source, the PDF, and TeXmacs' page shows that there is more above or below. *Settings* → *Appearance* → *Shadows* turns it off.
- The words of TeXmacs documents are counted, in the bottom bar as well as by *Word count of the current file*. On tablets too.
- Fixed: on Retina and other dense screens, parts of the window were seen twice while a sidebar slid in or out, and the PDF jumped into place at the end.
- The settings of the editor are now under *Settings* → *Appearance*, below the fonts, and *Auto-save after typing* is with the other autosaves under *General*.

## 0.18.6

- *Minimize animations* has moved to *Settings* → *Appearance*.

## 0.18.5

- The cursor in the icon of *Follow the cursor in the PDF* is as high as the icons beside it.

## 0.18.4

- The toolbar for TeXmacs documents is in two parts, with a line between them and one before *Refresh!*. The font and the buttons stay in the middle of one, the menus in the middle of the other, however wide the window is. In a very wide window, the buttons are in one row.
- The compiler's output slides in and out at the bottom, and the line beside its button is in the middle between the button and the warnings.
- Fixed: in documents translated from LaTeX to TeXmacs, the title, authors, and date were too far to the left where the document sets its own margins. Translate it again to correct one that you have already.
- Fixed: with a TeXmacs document open, the window could not be made narrow.

## 0.18.3

- *Follow the cursor in the PDF* has a new icon: binoculars, looking at the cursor.
- On tablets, titles, menus, and the counts at the bottom are in Alegreya Sans too.

## 0.18.2

- OpenTeX now brings a font for its titles and menus along: Alegreya Sans, by Juan Pablo del Peral and Huerta Tipográfica. It is used where ABC Arizona Flare is not installed, in place of the system's font. As before, *Settings* → *Appearance* has every other font.

## 0.18.1

- With a TeXmacs document open, the bottom bar says when it compiles.
- The pages in the template gallery and among the projects turn away from the pointer, no longer towards it.
- Fixed: a submenu of TeXmacs did not open when TeXmacs was slow to answer.

## 0.18.0

- In TeXmacs documents, text can be selected with the mouse: drag over it, in either direction and over several lines, double-click a word, or click with <kbd>Shift</kbd> held. What TeXmacs has selected is always highlighted, so *Bold*, *Italic*, and the rest show what they are for.
- A new toolbar for TeXmacs documents: the font's full name and size on the left; bold, italic, underline, strikethrough, section, formula, and both kinds of lists in two rows; then the menus. *Refresh!* takes the place of *Compile!*: it updates the references, contents, and bibliography, and makes the PDF.
- *Citations*, a new menu there, lists the sources of the project's `.bib` files, and inserts the bibliography.
- TeXmacs' *Edit* menu has moved into that of the window, which now has *Undo*, *Redo*, *Cut*, *Copy*, *Paste*, and *Select all* for every kind of document. *Copy to* and *Paste from*, for LaTeX, HTML, and other formats, use the system's clipboard.
- The menus of the TeXmacs toolbar look like the other popovers, and one click goes from one to the next.
- *Create* no longer lists the format that a template is in already.
- With a TeXmacs document open, the page glides to its new size as a sidebar comes or goes, and stays at the same place in the text.
- Fixed: a square outline behind the rounded lists of dropdowns, and square corners behind menus.

On tablets:

- In *New Project*, the chevron beside *Create* points up, and its menu opens right above it.
- The bar at the bottom takes up less room above the edge of the screen.

## 0.17.0

- Comments in TeXmacs documents. Select a passage on the page and press <kbd>Ctrl+Alt+M</kbd>, or choose *Comment…* with a right-click; without a selection, the comment is about the paragraph. The passage is highlighted on the page and keeps its comment while you write, also when undo brings it back. As with all other files, nothing of it is written into the document.
- The chevron beside *Create* in the *New Project* window creates the project in another format, as a TeXmacs, Typst, or LaTeX project. The template is translated right away, and the original stays beside it. TeXmacs and Pandoc have to be there for theirs; tablets have Typst and LaTeX.
- In the formula editor, a gray chevron shows on which side there are more tabs, and takes you there.
- The scroll bar of the pieces is a pill in a capsule, in the colours of the buttons beside it.

On tablets:

- *New Project* is like the desktop app's: the categories on the left, a search, the first pages of the templates, and the project's name below. A second tap on a template creates the project.
- Fixed: with many projects, the rows on the start page could cover each other.

## 0.16.3

- The outline reads like a table of contents: gray dots lead from each title to its page in the PDF and its line in the source, as in *2 (ln. 97)*. The page is there once the project has been compiled.
- In the formula editor, the scroll bar of the pieces and of the saved formulas is always visible when there is more to see, on tablets too.

On tablets:

- The line numbers around the cursor stand out, in LaTeX and in Typst, as on the desktop.
- The sidebar's pages slide in from the side, and so does the background of the chosen tab and of the chosen view.

## 0.16.2

In the formula editor (Σ), on the desktop and on tablets:

- The new *Logic* tab: connectives, quantifiers, proofs, and forms of argument; modal, temporal, epistemic, intuitionistic, linear, and relevance logic; and many-valued and fuzzy logic, with the functions of Łukasiewicz, Gödel, and Goguen. The search knows all of them by name.
- *Archive* saves a formula for later and lists those you saved, with their code, date, and time. A click puts one into the formula at the cursor, as TeX or Typst, whichever the document needs.
- A piece whose empty box is further inside takes the cursor there.

On tablets, the formula editor points at its button, and asks at the bottom where the formula is going to go.

## 0.16.1

On tablets:

- Changing between the source, the PDF, and both no longer jolts: the page has its new size at once, keeps its place, and moves there smoothly on iPadOS 18 and later.
- The Files sidebar's entries are closer together.
- With an attached keyboard, an iPad no longer gives up a black strip at the bottom of the screen.

## 0.16.0

The formula editor (Σ) writes Typst too, on the desktop and on tablets:

- It takes up the formula at the cursor in a Typst document, or begins a new one, in the text or on a line of its own.
- The pieces, the symbols, and the search are the same as for TeX, and say what they are called in Typst.
- A Typst name, such as `alpha`, becomes its symbol with the space after it.
- TeX that you paste becomes Typst.
- Code, functions of your own, and all else that it does not know stay as you wrote them.

On tablets:

- The Files sidebar looks as on the desktop: folders open and close, labels say what a file is for, and the PDF is listed below.
- The status light blinks while a document is compiled.

*About OpenTeX* says more of what OpenTeX is.

## 0.15.0

Typst documents and their PDFs belong together, as LaTeX documents and theirs do:

- **Linked scrolling** — the PDF follows a Typst source as you scroll, and the source follows the PDF.
- **From the source to the PDF and back** — jump to the cursor's place, double-click the PDF, or let the PDF show where the cursors are.
- **On tablets** too: *Follow cursor*, and a double tap on the PDF.

It works with files that a document includes, with columns, and with text in the brackets of a function. OpenTeX asks Typst
for the places in a copy of the document, while the PDF is made from the document as it is.

Also:

- On tablets, *Follow cursor* highlights all that the line of the source has printed, in LaTeX documents too.
- On tablets, the formula editor's button (Σ) is beside undo and redo.
- The Files sidebar has a new look: the files hang from the project's folder, and their labels align at the right.
- The gears in the provenance window could turn forever when an answer came very quickly.

## 0.14.0

Tablets get what makes writing quicker:

- **Completion** of commands, environments, labels, citations, and file names.
- **The formula editor** (Σ), as on the desktop: tap the pieces together, or write the TeX.
- **Macros**, those of the desktop's menu and your own, with shortcuts for a keyboard.
- **Automatic compilation** when you pause. *Settings* can turn it off, and it stops by itself when a document takes very long.
- **From the PDF to the source** with a double tap.
- When TeX makes no PDF, the list of issues says why more often.

The formula editor, everywhere:

- It opens at its button, and *Click here to detach as a floating window* turns it into a window that you can move.
- A search finds pieces and symbols by name, such as “infinity”, or by their TeX.
- *Sums* has infinity, by itself and as the upper limit of a sum.
- It asks where the formula is going to go.

## 0.13.0

Tablets do much more by themselves, without the internet and without a computer:

- **Typst** — start, write, and compile Typst documents. Only the packages that a document imports are fetched from the internet.
- **Export as…** — Word, PowerPoint, EPUB, HTML, OpenDocument, XML, YAML, DocBook, TEI, and the formulas as MathML or ASCIIMath. It is under the
  share button, and gives what the desktop app gives, as it is the same code.
- **Document format** in the project options translates between LaTeX and Typst, with drawings, authors, and citations. The original stays as it is.
- **R code** in documents runs by knitr, once you allow it for that project. It never runs while co-working, and *Stop* ends it.
- Checkboxes in the settings and options can be changed again.

On the desktop:

- Numbered formulas are written in ASCIIMath with newer versions of Pandoc, too.
- Exported Word and PowerPoint files no longer contain the paths of pictures on your computer.
- Typst documents that import other files of theirs can be translated.

## 0.12.2

- The window no longer grows when a project is closed while the settings or commands are open beside it.

## 0.12.1

- A new version is offered only once it has been built and tested on every system. OpenTeX looks again by itself until then.
- The roadmap begins with what the desktop app has and the tablet apps do not.

## 0.12.0

- TikZ drawings come along when a project changes its format. ConTeXt and Plain TeX get the code; Typst and TeXmacs get a
  picture, with the code beside it in the folder `drawings`, from where it returns on the way back to TeX.
- So do the authors' addresses, e-mails, ORCID iDs, and notes, from and to the commands of each journal's class.
- *Export as…* makes pictures of TikZ drawings, too. Posters, which came out empty, have their text, and slides of PPTX their pictures.
- Long titles are broken into lines in Plain TeX, and set with enough room between the lines in ConTeXt.
- A new test passes a document with drawings and authors through all 42 pairs of formats in a row and compares it after every step.

## 0.11.2

- `opentex-full` lacked TeX packages that 14 of the 33 templates need, among them `cleveref`, `pgfplots`, and `tikzposter`.
  All templates compile with it now.
- *Export as…* has the same margin on the right as on the left.

## 0.11.1

- *Export as…* has a third column, *Formulaic translations*, for MathML and ASCIIMath, with a note that they hold formulas only.
- Oxford commas in all lists, in English and in German.

## 0.11.0

- Three more formats: ConTeXt, AMS-LaTeX, and REVTeX. *New Project* has an article in ConTeXt.
- Every format can be translated into every other, Plain TeX and ConTeXt included, and much more comes along than before:
  labels, references and numbered formulas, how lists count, quantities, theorems, captions, authors, abstracts, the language,
  citations with their pages, and files that the document reads. What does not is named instead of only counted.
  A new test passes one document through all 42 pairs of formats in a row and compares it after every step.
- Bibliographies, and the numbers that cite them, show in the PDFs of TeXmacs documents.
- Two more distributions: e-TeX, and Omega in its present form, Aleph, for documents in Plain TeX.
- *Export as…* has HTML, XHTML, XML (JATS), YAML, MathML, OpenDocument in a single file, DocBook, TEI, and ASCIIMath of
  the formulas. ConTeXt and Plain TeX documents can be exported, too.
- *Export as…* has two columns: the document's formats, and archives of the project, now also TAR, TAR.GZ, TAR.BZ2, and TAR.XZ.
- Embedded Python with SymPy, SageMath, Scribble and Racket, Maple, and Wolfram Mathematica run if you permit them in the project options.
- The Σ button beside redo opens a formula editor in the manner of MathType: build a formula and see its TeX, or the reverse.
- A *Macros* menu with bold, italic (both were in *Edit*), underline, and strikethrough, and with macros of your own.
- `opentex export` takes a `--format`.
- Tablets have *About OpenTeX* under the nine dots.
- The roadmap names what 22 other editors and MathType have for TeX and Typst that OpenTeX lacks.

## 0.10.13

- *New Project* has *Journal-specified templates*, indented under *Academic*: IEEE, Nature, Elsevier, ACM, APS, AIP, ACS, AAS,
  MNRAS, Oxford University Press, ASME, AMS, Annals of Mathematics, JMLR, Quantum, Springer's Lecture Notes, and APA.
  They use the classes that TeX Live has of these journals and publishers. Nobody can put other templates into this category.
  Tablets have those for IEEE and AMS, whose classes their TeX carries.

## 0.10.12

- In *Files*, small capsules say what a file is to the document: *ROOT*, *OUTPUT*, *FORMAT*, *BIB'GRAPHY*, and *PKG. SOURCE*
  (a package or class of the project's own). The compiled PDF is listed even where it is kept in the `.tmp` folder.
- The export button opens a popover like the others, *Export as…*.
- Every sidebar has its name in the middle at its top.
- *Issues* says that nothing went wrong also when a project is opened again, and when TeX only found lines a little too full or empty.
- *Manually check for new updates* is in the middle, with its answer below.
- Co-working over the internet could, very rarely, end the app while data arrived.
- `opentex://` is set in the typewriter font where the invitation is explained.
- Dropdown lists show all their entries at once instead of scrolling.
- A sidebar that slides open or shut is no longer seen twice on its way.

## 0.10.11

- *Join live session* is a button on the desktop's project page, too, to the left of *Import .zip*.
  Where four buttons have no room beside each other, they stand two and two, so the window still fits half a screen.

## 0.10.10

- Tablets start with the sheet and the logo at once, without a white page before them; it only sweeps out.

## 0.10.9

- The sheet at the start on tablets sweeps in and out along a straight diagonal with a sharp edge.

## 0.10.8

- The start on tablets is a sheet that folds like silk, in place of lava: it sweeps in behind the logo and folds back.
  It moves as [ShaderGradient](https://github.com/ruucm/shadergradient) (MIT) does.

## 0.10.7

- On tablets, the app starts with lava in the colours of OpenTeX: it rises behind the white logo, flows while the app loads,
  and sinks back to uncover it. Whoever has the system reduce motion gets a still picture that fades.

## 0.10.6

- An invitation to co-work is accepted without the `opentex://` at its start, too, and the field says so.
- *Join somebody* is now *Join a live co-working session*, and buttons no longer end in an ellipsis.

## 0.10.5

- Export: a button beside the project options, *File → Export as*, and `opentex export -o thesis.docx`. The document as PDF or
  as SVG pictures of its pages, and with Pandoc as EPUB, ODT, DOCX, or PPTX. These four keep text, headings, tables, formulas,
  pictures, and citations, but not the look; what did not come along is named. In PPTX, every beamer frame is a slide.
- A double click on a zoomed PDF, or a double tap with two fingers on a Mac's trackpad, fits it to the window's width again.
  If it isn't zoomed, a double click leads to the source as before.
- *Import .zip…* is as wide as *Open Folder…* and *New Project*. *Fit width* no longer depends on the scroll bar being there.
- On macOS, OpenTeX no longer tries to open its own start script (*Cannot open … .opentex-wrapped*).
- On tablets:
  - Pinch the PDF to zoom it, and tap it twice to go back. A shadow at the edges shows that there is more beyond them.
  - The four buttons of the main page are equally wide.
  - The TeX engine is chosen in *Project options*, behind the button with the grid, and no longer in the toolbar.

## 0.10.4

- Pinch on a touchpad to zoom: the PDF, the source, and TeXmacs documents. In the PDF and in TeXmacs documents, the place
  under the pointer stays where it is. Ctrl and the mouse wheel now zoom the source, too (⌘ on a Mac).
- *Open Folder…* and *New Project* are equally wide.

## 0.10.3

- The projects folder, *OpenTeX Projects*, has an icon of its own in Finder, Explorer, and the file managers of Linux. A folder
  that you chose yourself, or one that has an icon already, stays as it is, and OpenTeX sets it only once.
- In the project options, the information icons are to the right of the boxes.
- *Automatic compilation is active* is underlined when you point at it, and no longer stays highlighted after a click.
- On tablets:
  - The sidebar has the desktop app's five tabs: files, outline, issues, co-working, and comments and chat.
  - Co-working, with the desktop app and between tablets. Share a project from the co-working tab, or join somebody there or
    from *Join…* on the main page. Everybody sees the others' carets, comments, and messages. Keep the app in front while
    you do: a tablet pauses what is in the background.
  - Comments on passages, in the same files as the desktop app's.
  - Messages about compiling and the rest are at the bottom of the page, with the project's lines, words, and size and the
    numbers of errors and warnings. The buttons at the top left are closer together, and *Settings* is spaced evenly.
  - A folder that is opened finds its main document by itself. The app's own folder is refused, since it holds all projects.
  - Where *New Project* does not fit beside the other buttons, it goes below *Open Folder…*, on the right.

## 0.10.2

- *Open with* OpenTeX: a .tex file opens in its project, or its folder becomes one. A file that lies loose in Downloads,
  Documents, the home folder, or on the desktop can be copied into a new project instead. The Windows app now appears in
  Explorer's *Open with*, and on macOS a file reaches OpenTeX when it is running already, too.
- *TeX failed to launch…* is easier to read, with commands in the source font, and the status bar leads to it.
- The status bar says *Ready to compile when you are!*
- On tablets:
  - Nine dots beside *Compile* open what the desktop app has in its toolbar: follow the cursor in the PDF, versions,
    project options, commands, and settings. The AI assistant is only in the desktop app so far.
  - Undo and redo are in the toolbar, and *Share* is to the right of *Compile*.
  - The main page opens folders, says where the projects are, and tells when there is a new version. For this it asks
    GitHub when it starts; *Settings* can turn that off.
  - *Open with* OpenTeX works for .tex files.

## 0.10.1

- When TeX is installed but does not start, the problems say so, with the likely cause and what to do. Until now they
  were empty, or showed those of an earlier compile. The same goes for Typst and TeXmacs.
- On tablets, *TeX did not start* explains what that means and how to go on. It also appears where a part of TeX cannot be
  loaded, which left the app at *Starting TeX…* for ever.

## 0.10.0

- Import an Overleaf template by its address, from the chevron beside *Import custom template*. Overleaf shows the public only
  a template's main file and PDF; where more belongs to it, OpenTeX says what is missing and takes the .zip instead.
- Hovering over an imported package's name shows what it is and does, from CTAN. The descriptions of 3738 packages come with
  OpenTeX, so nothing is looked up online. A right click opens the package's page.
- *Settings → Appearance* has fonts for the titles, the interface, its secondary texts, and source text.
- The engine chosen for a template of your own is explained beside it, with a link. In the project popover, a small “i”
  does the same for the document format, the TeX distribution, and the citation engine. The popover has one column.
- *Books & Theses* are now *Theses* and *Books*. Templates of your own that were in it are in *Books*.
- The provenance information is a box with rounded corners, evenly spaced, and a line marks where it scrolls.
- The cogs have six, five, and four spokes, and gray and white have changed places. The issues tab has the sidebar's colour.
  *No projects yet* is in the middle of its page. The About window thanks TexIt last.
- Builds for Windows 7 and 8 (`packaging/legacy`), not yet tried on a real Windows 7.
- Previews for iPad and Android tablets (`mobile`), with TeX Live inside.

## 0.9.0

- Live compilation, if you choose it: while you type, a single run of TeX (or Typst) shows the result, and a whole compile
  follows when references, the contents, or the bibliography need one. It is for documents that take 1.5 seconds or less;
  others compile at a pause.
- Where compiling goes by itself, a status with a coloured dot takes the place of the *Compile!* button. A click compiles,
  stops, or shows the problems. The choice is now in the popover under the sliders button, too.
- Undo and redo buttons in the toolbar. Held down, they list the changes, to jump to any of them.
- The cogs of the first compile are smaller, and white takes the place of blue.
- Compiling a document in which nothing has changed no longer says that no PDF was produced.
- The settings say that compiling saves, and the line below their tabs has as much room above as below. The titles and
  boxes in the project popover are smaller, and its choices evenly spaced.

## 0.8.0

- Templates of your own: import a folder in the *New Project* window, or save the open project as one from the *File*
  menu, with a name, a preferred engine, a description, and categories. They are kept in `templates/custom` beside the
  settings. A right click chooses the categories of any template, and removes one of yours.
- The *New Project* window has *Built-in templates* and *Custom templates* below *All templates*, and within a category
  it can show only the one or the other. It has no title bar on macOS, and says what the box for the name is for.
- Autosaves: copies of the open project's sources, every 15 minutes, in a folder of their own; three are kept. The folder,
  the interval, and the number are in *Settings → General*, which now has the sections *Functionality*, *File storage*
  and *Updates*.
- After an update in a terminal, OpenTeX offers to restart. It saves all open documents before it closes, and the new
  version opens the same project. `opentex relaunch` does the same.
- *Send OpenTeX feedback…* in the *Help* menu has an icon.

## 0.7.15

- The label of a bracket in the provenance takes two or three lines where one would be longer than the list is high.

## 0.7.14

- On Windows, a change made at the very moment a project was first shared could be passed on by *Sync*, and changes made
  at the same moment could be listed in the wrong order.

## 0.7.13

- The brackets in the provenance say “from … to …”.

## 0.7.12

- While somebody is connected, *Provenance* has a *Sync* button. Everybody then has the same list, with what each of them
  did since the project was first shared. What was deleted before that stays with the host.
- A bracket marks what the others did between two of your sessions, and says from when to when. Its label stays in view
  while you scroll.
- Everybody needs this version to sync. With older ones, co-working goes on as before.

## 0.7.11

- Fixed: the provenance could list things done at the same moment in the wrong order, mostly on Windows.

## 0.7.10

- *Version history and provenance* is a popover. Its second page lists who wrote, added, renamed, or deleted what, and
  shows each entry's changes in the source or, side by side, as compiled. It begins with this version, and stays on
  your computer.
- The PDF can show where the cursor is all the time (<kbd>Ctrl+Alt+K</kbd>, or the button in the toolbar). While you
  co-work, it shows everybody's place in the colour that they have in the source; pointing at one tells you the name.
  <kbd>Ctrl+Alt+J</kbd> still jumps there once.
- The settings and the command palette open in a column at the right edge. On macOS, *Settings…* in the menu bar still
  opens a window.
- Three cogs turn, with an estimate of how far it is, while a project without a PDF compiles for the first time.
- Going back to the projects and hiding the sidebar slide. *Settings → General → Minimize animations* turns movement off.
- The Help menu leads to feedback, the GitHub repository, and Weblate, and *About OpenTeX* says how to contribute. On
  macOS, the entry that sent feedback on OpenTeX to Apple is gone.
- Fixed: the list of projects was not refreshed when you went back to it with the button.

## 0.7.9

- The commands that update OpenTeX in your own Nix configuration work whichever shell you use, and find programs that
  only your shell's settings know. So does the search for pipx.

## 0.7.8

- OpenTeX looks for a newer version when it starts, and says so at the bottom right of the main screen. *Update now*
  runs what fits the way that it was installed: Nix, pipx, pip, or a new download for the prebuilt apps. If it is part of
  your own Nix configuration, it shows the commands and can run them in a terminal, where you type your password.
- *Settings → General* turns that off, looks at once, and lets OpenTeX install updates after its window has closed.
- `opentex update` does the same in a terminal; `opentex update --check` only looks.
- Fixed: the Nix package did not build with the PySide of NixOS 26.05, because of a test.

## 0.7.7

- The interface speaks German, too: *Settings → General → Language*. It follows the system's language at first. Other
  languages need one file each; the README says how to begin one.
- Tooltips are bubbles that point at what they are about.
- *View* makes the source larger and smaller, besides the PDF.
- The marker of the source/PDF switch glides, as the one of the sidebar does, and the sidebar no longer flashes dark
  when you change its page.
- The boxes in the project options are aligned, the settings have a line below their tabs, *About OpenTeX* shows the
  logo, and the outline and the Settings button have a little more room.
- Fixed: <kbd>Ctrl+Alt+M</kbd> was meant for two things and did neither. It comments; the compiler's output is
  <kbd>Ctrl+Alt+O</kbd>.

## 0.7.6

- OpenTeX brings a TeX to those who have none: TinyTeX, a small TeX Live. The prebuilt apps contain it and set it up on
  their first start; everywhere else it is one click, or `opentex install-tex`. It needs no administrator. A TeX that is
  installed already comes first.
- With TinyTeX, packages and fonts that a document needs are fetched from CTAN by themselves (*Settings → Compiler*).
- The README has the commands to install OpenTeX on each system, tried on fresh Linux, FreeBSD, and Windows machines.
- Fixed: `opentex doctor` stopped with an error in some Windows consoles.
- Fixed: on a Mac, the app from `nix run` stayed in *Applications* beside the one from nix-darwin, at its old version.

## 0.7.5

- The project's name and path in the title row are a little smaller, and in the middle of it.

## 0.7.4

- On macOS and Windows, the system's own title bar is gone: the window's buttons are in OpenTeX's title row, on
  Windows together with the menus (with Qt 6.9 or newer). 0.7.2 had put macOS' bar over that row instead.
- On macOS, OpenTeX puts an app into *Applications* on its first start when it was started as a command (`nix run`,
  pip, pipx), and keeps it at the version that ran last. The Nix package has an app of its own, which nix-darwin and
  home-manager link. `OPENTEX_NO_DESKTOP_ENTRY=1` turns this off, `opentex install-desktop-entry` does it by hand.
- Linked scrolling is smooth: the other side glides along while you scroll, where it used to jump once you stopped.
- *Compile!* and the messages in the sidebar are a little smaller, the chain link is no longer cut off, and the line
  between source and PDF no longer shows behind the layout buttons.

## 0.7.3

- The Nix package brings GNU TeXmacs, so TeXmacs documents need no installation of their own. A TeXmacs on your PATH
  still comes first; `opentex.override { withTexmacs = false; }` leaves it out.
- On macOS, the TeXmacs that OpenTeX runs in the background no longer shows in the Dock.

## 0.7.2

- Changing tabs, views, and layouts is animated, briefly: the highlight slides, and pages lead over into each other.
  *Settings → Appearance → Motion* turns it off, and so does *Reduce motion* on macOS.
- On macOS, the window's close, minimise, and zoom buttons are part of OpenTeX's title row (with Qt 6.9 or newer), and
  the Dock shows OpenTeX's name instead of Python's.
- *Compile!* is narrower, without its icon, and in the middle of its row.
- The file tree no longer tints the branch beside the chosen file.

## 0.7.1

- Fixed: with Nix on a Mac that has MacTeX, OpenTeX did not build. Its tests used that TeX without the Perl it needs.

## 0.7.0 — TeXmacs in the toolbar

- TeXmacs' buttons and menus moved from a bar of their own into the toolbar, in the middle of the space left of
  *Compile!*. In a narrow window its menus become one, and the buttons make way.
- **Fonts**: the toolbar shows the font, style, and size at the caret. A click opens a chooser with all the fonts TeXmacs
  knows, for the selection, for what is typed next, or for the whole document. *Format → Font* and *Document → Font*
  open it, too.
- Fixed: **undo** in TeXmacs documents took back everything since the document was opened, at once. It now goes one step
  at a time, and redo likewise.
- Fixed: until a TeXmacs document was saved for the first time, the caret and clicks could be off from the page shown.
- Fixed: keys pressed right after one another could act on a selection that was already gone.
- Search, replace, and spell checking in TeXmacs' menus did nothing without a word. They now say that they need TeXmacs
  itself.

## 0.6.0 — Typst and GNU TeXmacs

- **Typst** as a document format: highlighting, outline, errors with file and line. The popover's TeX distribution folds
  away for it. Pandoc translates between LaTeX and Typst.
- **GNU TeXmacs** as a document format, written on the page itself: the layout switch and the PDF pane make way for
  TeXmacs' own page, with its keys, formulas, and menus. OpenTeX runs the TeXmacs on your computer without a window.
- Changing the format never overwrites a document. The translation is a new file; going back to an original whose
  translation was not edited needs no translation.
- **Help** has pages on TeX and LaTeX, GNU TeXmacs, Typst, and troubleshooting co-working.
- In the popover, the document format now comes first.
- Fixed: closing a project right after typing could crash OpenTeX.
- The Nix package brings Typst and Pandoc (`withTypst = false` leaves them out). TeXmacs is not included.

## 0.5.0 — co-working from anywhere, comments, and chat

- **Co-working with anyone, anywhere**: *Start co-working* gives an invitation that works across the internet, without
  opening a port. It uses iroh: encrypted from end to end, directly between the machines where possible, else through a
  relay that cannot read along (your own, if you enter one in Settings). Sharing within a network or Tailscale remains.
- **Comments**: the speech bubble in the sidebar. Comments stay with their passage while the text changes, can be
  answered and resolved, are shared while co-working, or are only for you. They never end up in the PDF.
- **Chat** while co-working. A dot on the speech bubble says that something is new.
- To join somebody "from anywhere", both sides need 0.5.0.

## 0.4.0 — the drawn interface, and co-working

- **Interface** redrawn after a mockup: a title row with the project's folder and who is in the session; a toolbar with
  *Compile!*; the layout switch on the divider (source, both, both scrolling together, PDF); files as a drawn tree with
  the open file lit and generated files below a wave; line numbers that fade away from the caret; the project's lines,
  words, and size in the bottom bar. ABC Arizona Flare and Monocraft are used if they are installed (OpenTeX ships
  neither); Settings has both fonts.
- **Co-working**: share a project from the Co-working column and edit it together, live, with everybody's caret shown.
  Machines connect directly, preferably over Tailscale. See the README for what is and is not protected.
- **Project popover** under the sliders button: engine (pdfTeX, XeTeX, LuaTeX, Tectonic), LaTeX or plain TeX, citation
  engine, and four switches: hide build files in `.tmp`, shell escape, R code (knitr), and your own bash scripts.
- Shell escape, R code, and scripts are now permitted per folder in *your* settings. A project file can no longer switch
  shell escape on; projects that used it need the permission again.
- Build files moved from `.opentex/build` to `.tmp` (existing ones move along), or beside the sources if you prefer.
- Fixed: saving replaced no-break spaces with ordinary ones.
- Needs PySide6 6.8 or newer. `scripts/interface_svg.py` is gone; it drew the old interface.

## 0.3.1

- After a compile without errors, warnings, or bad boxes, the Issues column says so in its middle.
- `scripts/interface_svg.py` draws the workspace as an editable, layered SVG mockup.

## 0.3.0

- Linked scrolling: the link button in the toolbar (or Project → Link PDF and source scrolling,
  <kbd>Ctrl+Alt+L</kbd>) makes the PDF follow the source as you scroll, and the source follow the PDF, through
  SyncTeX. Scrolling the PDF into an `\input` or `\include`d file opens that file. The setting is remembered; after a
  typeset the PDF lines up with the editor again.

## 0.2.1

- New app icon and text logo.
- Linux and BSD: docks and task bars show OpenTeX by name with its icon (the window's app ID is now `opentex`,
  matching `opentex.desktop`), and a docked OpenTeX starts normally. Installed with pip or pipx, OpenTeX adds its
  launcher to `~/.local/share/applications` on first start; `opentex install-desktop-entry` does it on request.
- Windows and macOS builds carry the app icon.
- The roadmap lists every Texifier feature OpenTeX does not have yet.

## 0.2.0 — a Mac-like redesign

- New interface in the spirit of macOS / SwiftUI and Texifier: unified toolbar with a Typeset button (engine menu on
  its arrow) and an editor / both / PDF layout switch; a sidebar with Files, Outline, and Issues; a typeset bar with the
  compile status, error and warning counts, and the log; a PDF toolbar; OpenTeX's own monochrome icon set; the OpenTeX
  text logo on the start screen and in the template gallery. Dark by default.
- Colours: Desktop (Noctalia's live palette through a template OpenTeX ships, otherwise the system's mode and accent),
  two built-in palettes, and Noctalia's 125 community palettes, downloaded on request. Light, dark, or follow the system.
- Template gallery and project grid show page previews with rounded corners that tilt towards the pointer.
- Every template comes with a preview of its compiled first page (`scripts/build_previews.py` makes them).
- Templates keep their preamble in `formatting.tex`; `main.tex` keeps `\documentclass`, the document's details, and
  the document. All 15 still compile to the same text.
- Fixed: the Settings dialog could not be closed from code (a checkbox hid its `close` method).

## 0.1.0 — first preview

- Desktop app (PySide6) for Linux, macOS, and Windows: project dashboard, template gallery, LaTeX editor,
  PDF viewer with two-way SyncTeX, problems panel with errors linked to the source.
- Compiles with the TeX already installed: latexmk, Tectonic, or pdfLaTeX / XeLaTeX / LuaLaTeX with BibTeX or Biber.
- 15 templates, Overleaf-compatible `.zip` import and export, saved versions with diffs and restore.
- Completion for 900 commands, 100 environments, 190 packages, labels, citations, and files; snippets; symbol palette.
- Optional AI assistant (local models through Ollama, any OpenAI-compatible endpoint, or Anthropic).
- Plugins (built-in: word count, symbol palette), command palette, light and dark themes.
- `opentex` command line: `new`, `templates`, `compile`, `import`, `export`, `doctor`.
- Nix flake (`opentex`, `opentex-full` with TeX Live), PyInstaller builds in GitHub Actions.
