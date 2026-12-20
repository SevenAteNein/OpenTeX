from opentex.core import synctex

SAMPLE = """SyncTeX Version:1
Input:1:/home/u/proj/./main.tex
Input:2:/home/u/proj/./intro.tex
Output:pdf
Magnification:1000
Unit:1
X Offset:0
Y Offset:0
Content:
!100
{1
[1,10:4736286,4736286:26214400,39321600,0
(1,12:4736286,6000000:26214400,655360,196608
x1,12:4736286,6000000
g1,12:9000000,6000000
)
(2,3:4736286,9000000:26214400,655360,196608
k2,3:5000000,9000000:1000
)
]
}1
Postamble:
Count:5
Post scriptum:
"""


def test_parse_and_units():
    d = synctex.parse_synctex(SAMPLE)
    assert d.inputs[1].endswith("main.tex")
    boxes = d.pages[1]
    assert [b.kind for b in boxes] == ["vbox", "hbox", "hbox"]
    h = boxes[1]
    assert abs(h.x - 4736286 / synctex.SP_PER_BP) < 1e-6
    assert h.parent == 0 and h.line == 12


def test_forward_and_inverse():
    d = synctex.parse_synctex(SAMPLE)
    fw = synctex.forward(d, "intro.tex", 3)
    assert len(fw) == 1 and fw[0].page == 1 and fw[0].line == 3
    near = synctex.forward(d, "main.tex", 13)  # nearest line with content
    assert near and near[0].line == 12
    b = fw[0]
    f, line = synctex.inverse(d, 1, b.x + 10, b.y + b.height / 2)
    assert f.endswith("intro.tex") and line == 3


def test_gzip_bytes_roundtrip():
    import gzip

    d = synctex.parse_synctex(gzip.compress(SAMPLE.encode()))
    assert 1 in d.pages
