import { z } from 'zod';
import { apiGet } from '../../lib/api';

const readinessSchema = z.object({
  status: z.enum(['ok', 'degraded']),
  version: z.string(),
  database: z.enum(['ok', 'unreachable']),
});

export type Readiness = z.infer<typeof readinessSchema>;

export async function fetchReadiness(signal?: AbortSignal): Promise<Readiness> {
  return readinessSchema.parse(await apiGet('/health', signal));
}
