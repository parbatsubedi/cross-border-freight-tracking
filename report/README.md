# Seminar report (LaTeX, Overleaf-ready)

Seminar report on this platform, in the Bhaktapur Multiple Campus / TU IoST seminar format.

## Open it in Overleaf
1. Zip this `report/` folder (or use `seminar-report-overleaf.zip` if you were given one).
2. Overleaf → **New Project → Upload Project** → choose the zip.
3. Menu → *Compiler*: **pdfLaTeX**; *Main document*: `main.tex`. Press **Recompile**.

## Before submitting
Edit the macros at the top of `main.tex`: `\RollNo`, `\HodName`, and check the title,
department, degree, semester and supervisor. Nothing else needs editing for these details.

## Layout
| Path | Content |
|---|---|
| `main.tex` | preamble, page layout, order of the parts |
| `frontmatter/` | title page, supervisor's recommendation, letter of approval, acknowledgement, abstract, abbreviations |
| `chapters/` | 1 Introduction, 2 Previous works / methodology / implementation / results, 3 Conclusion |
| `references.tex` | numbered references |
| `figures/` | TU logo, application screenshots, and the diagrams/charts as ready-made PDFs |
| `figures/src/` | TikZ/pgfplots sources of those PDFs (not compiled by Overleaf) |
| `data/` | CSV data behind the charts |

## Figures
Diagrams and charts are pre-rendered to `figures/*.pdf`, so the report compiles in a few seconds
and stays within Overleaf's free-plan compile time. To change one, edit `figures/src/<name>.tex`
and rebuild it from the `report/` folder:
```bash
pdflatex -output-directory=figures/build figures/src/<name>.tex && cp figures/build/<name>.pdf figures/
# without a TeX installation:
docker run --rm -v "$PWD":/work -w /work texlive/texlive:latest sh -c \
  'pdflatex -output-directory=figures/build figures/src/<name>.tex && cp figures/build/<name>.pdf figures/'
```
On Overleaf you can do the same: set *Main document* to `figures/src/<name>.tex`, recompile, download
the PDF, upload it as `figures/<name>.pdf`, and set the main document back to `main.tex`.

## Regenerating the result data
All numbers and charts come from a seeded, reproducible script:
```bash
docker compose exec backend python -m scripts.evaluate     # writes backend/ml_models/evaluation/
cp backend/ml_models/evaluation/*.csv report/data/
```
Then rebuild the chart PDFs (see *Figures*).

## Compile locally (optional)
```bash
cd report && latexmk -pdf main.tex
# or without a TeX installation:
docker run --rm -v "$PWD":/work -w /work texlive/texlive:latest latexmk -pdf main.tex
```
