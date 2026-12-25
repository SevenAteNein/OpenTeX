"""Formulas written in ASCIIMath."""

import pytest

from opentex.core.asciimath import from_tex


@pytest.mark.parametrize(
    "tex, said",
    [
        (r"\frac{a+b}{2}=\sqrt{x^2+y_{ij}^{-1}}", "(a + b)/(2) = sqrt(x^2 + y_(i j)^(- 1))"),
        (r"\int_0^{12.5} \sin x\,dx \le \infty", "int_0^(12.5) sin x d x le oo"),
        (r"a/b", "a // b"),
        (r"xx in", "x x i n"),  # letters beside each other are no words of ASCIIMath
        (r"\begin{pmatrix} f(x,y) & 1,2 \\ c & d \end{pmatrix}", '((f (x "," y),1 "," 2),(c,d))'),
        (r"\begin{cases} x & \text{if } x \ge 0 \\ -x & \text{otherwise} \end{cases}", '{(x,"if " x ge 0),(- x,"otherwise"):}'),
        (r"\begin{aligned} a &= b \\ c &= d \end{aligned}", "{:(a,= b),(c,= d):}"),
        (r"\begin{array}{c|c} 1&2\\ \hline 3&4\end{array}", "{:(1,2),(3,4):}"),
        (r"\{(a,b),(c,d)\}", '{ (a, b) "," (c, d)}'),  # no matrix
        (r"\mathrm{kg}\,\mathbf{v}\cdot\vec{w}", '"kg" bb(v) * vec(w)'),
        (r"A\not\in B\not=C", "A !in B != C"),
        (r"\binom{n}{k}", "((n),(k))"),
        (r"\text{for $n>1$}", '"for " n gt 1'),
        (r"\left|x\right| \left\|y\right\| \left.z\right|_0", "abs(x) norm(y) {: z :|_0"),
        (r"{a+b}^2", "{:a + b:}^2"),
        (r"\sup_x \hbar", '"sup"_x ℏ'),
    ],
)
def test_what_there_is_a_word_for(tex, said):
    assert from_tex(tex) == (said, [])


def test_what_there_is_none_for():
    assert from_tex(r"\unheard{x}+1") == (r'"\unheard{x}" + 1', [r"\unheard{x}"])
    assert from_tex(r"\frac{1") == (r'"\frac{1"', [r"\frac{1"])
