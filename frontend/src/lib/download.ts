import { api, type Query } from './api';

/** Fetch a file with the session token and hand it to the browser as a download. */
export async function downloadFile(path: string, filename: string, params?: Query): Promise<void> {
  const blob = await api.get<Blob>(path, params);
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}
