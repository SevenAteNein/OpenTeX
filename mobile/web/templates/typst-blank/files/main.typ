// OpenTeX: Blank Typst document
// The look of the document is in formatting.typ. To learn Typst: https://typst.app/docs/tutorial/
#import "formatting.typ": formatted
#show: formatted

#align(center)[
  #text(1.5em, weight: "bold")[Untitled]

  Your Name

  #datetime.today().display("[day padding:none] [month repr:long] [year]")
]

= Introduction
Start writing here.
