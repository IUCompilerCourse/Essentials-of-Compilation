# Essentials of Compilation

This is the LaTeX sources for two books, one about compiling a subset
of Racket to x86-64 assembly code and the other about compiling a
subset of Python, also to x86-64.

**Generating the book**

To generate the book (`build/book.pdf`), run the `make` command (assuming
you have a full install of TeX Live).

**Checking the listings of compiler output**

Each listing that shows the output of a compiler is preceded in
`book.tex` by a comment that says how to produce it, for example

```
% listing: racket lambda x86 tests/lambda_test_9.rkt convert-to-closures --layout
% listing: python reg x86 tests/var/eg28.py lower_calls --unparen --dedent=2
% listing: racket var riscv '(+ 52 (- 10))' select-instructions
```

The fields are the edition (`racket` for course-compiler, `python` for
python-compiler), the compiler (a name that run-tests accepts), the
architecture, the program (a test of the compiler, or the text of the
program in quotes), and the pass, followed by run-tests options such as
`-o` and options that select the part of the output shown and lay it
out, such as `--blocks=block.8,block.9` and `--dedent=2`. A listing that
both editions share has one such line per edition.
`python3 scripts/check-listings.py -h` lists all the options.

`make check-listings` runs every annotated program through the compilers
(after `raco make` of course-compiler) and prints a diff for each
listing that differs from their output. It
expects checkouts of course-compiler and python-compiler next to this
repository, each with its support code next to it, as their run-tests
do; `--racket-compiler DIR` and `--python-compiler DIR` (or the
variables `RACKET_COMPILER` and `PYTHON_COMPILER`) name others. With
`--only PATTERN` it checks only the listings whose annotation matches,
and with `--update` it replaces the stale listings in `book.tex` (except
those marked `--tokens`, which are laid out by hand).

The workflow `.github/workflows/check-listings.yml` runs the check on
every push. Because course-compiler and python-compiler are private, it
needs the repository secret `COMPILERS_TOKEN`: a token that can read
both of them.

**Related resources**

* [IU Compiler Course Webpage](https://iucompilercourse.github.io/IU-P423-P523-E313-E513-Fall-2020/)
* [Student Support Code (Racket Version)](https://github.com/IUCompilerCourse/public-student-support-code)
* [Student Support Code (Python Version)](https://github.com/IUCompilerCourse/python-student-support-code)

If you are an instructor, you may also request access to the reference
implementation of the compiler and the full test suite.

* [Instructor Solution (Racket Version)](https://github.com/IUCompilerCourse/course-compiler)
* [Instructor Solution (Python Version)](https://github.com/IUCompilerCourse/python-compiler)

**Universities that have used this book**

1. California Institute of Technology
2. California Polytechnic State University, San Luis Obispo
3. IIIT Hyderabad
4. Portland State University
5. Rose Hulman Institute of Technology
6. University of Basel
7. University of Colorado Boulder (older version of the book)
8. University of Freiburg
9. University of Massachusetts Lowell
10. University of Vermont
11. Wisconsin Lutheran College
12. University of Tuebingen
13. Worcester Polytechnic Institute
14. University of Massachusetts Amherst

Instructors, please let me know if you plan to use this book in your course!
