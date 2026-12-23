$if(highlighting-definitions)$
$highlighting-definitions$
$endif$
#let horizontalrule = line(start: (25%,0%), end: (75%,0%))
#set page(numbering: "1")
#set par(justify: true)
#set heading(numbering: "1.1")
#set math.equation(numbering: "(1)")

$if(title)$
#align(center)[#text(1.5em, weight: "bold")[$title$]]
$endif$
$for(author)$
#align(center)[$author$]
$endfor$
$if(date)$
#align(center)[$date$]
$endif$
$if(abstract)$
#align(center)[*Abstract*]
#pad(x: 2em)[$abstract$]
$endif$

$body$

$if(bibliography)$
#bibliography(($for(bibliography)$"$bibliography$", $endfor$))
$endif$
