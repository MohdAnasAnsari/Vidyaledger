import { useNavigate } from 'react-router';

/**
 * Go to the previous screen if we came from inside the app, else to `fallback` (the page
 * was opened from a link, a notification or after a reload, so there's nothing to go back to).
 */
export function useGoBack(fallback: string): () => void {
  const navigate = useNavigate();
  return () => {
    // React Router numbers its history entries; idx > 0 means an in-app page came before.
    const idx = (window.history.state as { idx?: number } | null)?.idx ?? 0;
    if (idx > 0) void navigate(-1);
    else void navigate(fallback, { replace: true });
  };
}
