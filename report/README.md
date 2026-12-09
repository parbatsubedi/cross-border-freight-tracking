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
| `figures/` | TU logo and application screenshots |
| `data/` | CSV data behind the charts (drawn with pgfplots) |

## Regenerating the result data
All numbers and charts come from a seeded, reproducible script:
```bash
docker compose exec backend python -m scripts.evaluate     # writes backend/ml_models/evaluation/
cp backend/ml_models/evaluation/*.csv report/data/
```

## Compile locally (optional)
```bash
cd report && latexmk -pdf main.tex
# or without a TeX installation:
docker run --rm -v "$PWD":/work -w /work texlive/texlive:latest latexmk -pdf main.tex
```
