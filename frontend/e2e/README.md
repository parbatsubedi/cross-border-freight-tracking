# End-to-end tests

Browser tests (Playwright) against the running stack. They log in as the seeded demo admin only to
create their own uniquely named users, devices and shipments (codes `TST-EE-…`), so the demo data is
never modified.

```bash
docker compose up -d && docker compose exec backend python -m scripts.seed_data
cd frontend
npm run test:e2e                # headless Chrome (system install), desktop + phone projects
npx playwright test --ui        # interactive
E2E_BASE_URL=https://localhost:3000 npm run test:e2e   # e.g. against the HTTPS dev server
```

Environment: `E2E_BASE_URL`, `E2E_CHANNEL` (default `chrome`), `E2E_ADMIN_PHONE`, `E2E_OWNER_PHONE`,
`E2E_DEVICE_KEY` (must match the backend's `DEVICE_INGEST_KEY`).
