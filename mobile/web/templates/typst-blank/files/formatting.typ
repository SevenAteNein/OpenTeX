// Page, fonts, and headings of main.typ, which loads this file at its beginning.
#let formatted(body) = {
  set page(paper: "a4", margin: 2.5cm, numbering: "1")
  set text(size: 11pt, lang: "en")
  set par(justify: true)
  set heading(numbering: "1.1")
  set math.equation(numbering: "(1)")
  body
}
