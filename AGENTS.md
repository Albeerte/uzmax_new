# Project workflow requested by the owner

- Preserve unrelated work and private runtime data.
- For each completed user update, run relevant checks, make a separate Git commit, update VERSION/CHANGELOG.md and create a new annotated version tag. Push the commit and that tag to origin. Do not move or replace existing published tags.
- Version format currently follows vYYYY.MM.DD.N, increasing N within that date. Record unverified hardware/provider behavior honestly in the changelog or relevant guide.
- Never commit .env, real API keys, patient records, face images or private probe outputs. Examples use placeholders.
- Do not flash firmware, move robot joints or disable torque as a diagnostic shortcut. Keep physical testing separate from software-only checks unless the user authorizes the actual hardware action.
