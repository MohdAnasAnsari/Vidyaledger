import { execSync } from 'node:child_process';
import path from 'node:path';

/** Seed known E2E accounts into the running docker compose API before the suite. */
export default function globalSetup(): void {
  const command =
    process.env.E2E_SEED_COMMAND ?? 'docker compose exec -T api python scripts/seed_e2e.py';
  execSync(command, {
    cwd: path.resolve(import.meta.dirname, '..', '..'),
    stdio: 'inherit',
  });
}
