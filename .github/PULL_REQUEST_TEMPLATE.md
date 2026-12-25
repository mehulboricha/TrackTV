## Summary
<!-- Briefly describe what this PR changes and why. -->

## Checklist
- [ ] Preserves single-container Raspberry Pi 4 (`linux/arm64`) architecture & `<= 175-day` TMDB cache cap
- [ ] No secrets, `.env`, `data/`, or private keys committed
- [ ] Backend tests pass (`pytest -v backend/tests`)
- [ ] Frontend type-check & build pass (`cd frontend && npx tsc --noEmit && npm run build`)
- [ ] Updated `AGENTS.md` / `CHANGELOG.md` if applicable
