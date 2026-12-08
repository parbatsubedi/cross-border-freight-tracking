---
name: git-workflow
description: Commit and push work to the GitHub repository with one commit per feature and no AI-tool attribution or tooling files.
---

# Git workflow

Remote: `git@github.com:parbatsubedi/cross-border-freight-tracking.git` (branch `main`).

1. Run `docker compose exec backend pytest -q` — must pass.
2. `git status` and review `git diff`. Stage files explicitly (`git add <paths>`), never `git add -A` blindly.
3. Make sure nothing forbidden is staged:
   - no `.claude/`, `CLAUDE.md`, `CLAUDE.local.md` or other assistant/tool state;
   - no `.env`, credentials, `backend/ml_models/*.json|*.joblib`, `docs/*.pdf`.
   `AGENTS.md` and `skills/` are allowed and should be updated when conventions change.
4. One commit per feature. Subject: imperative, ≤ 72 chars (e.g. `Add WebSocket live tracking`).
   Body: bullet list of what changed and why.
5. **No AI attribution** in commit messages or PR descriptions: no `Co-Authored-By` lines for AI tools,
   no "Generated with ..." footers, no mention of AI vendors or assistants.
6. `git push origin main` (or a feature branch + PR if the owner asks for reviews).
