import { readFileSync } from 'node:fs';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';
import { VitePWA } from 'vite-plugin-pwa';

const BRAND = '#4338ca';

/** Security headers (CSP etc.) live in vercel.json; `vite preview` (E2E) serves the same ones. */
function productionHeaders(): Record<string, string> {
  const config = JSON.parse(readFileSync(new URL('./vercel.json', import.meta.url), 'utf8')) as {
    headers: { source: string; headers: { key: string; value: string }[] }[];
  };
  const all = config.headers.find((h) => h.source === '/(.*)')?.headers ?? [];
  // HSTS on plain-http localhost would only confuse the browser.
  return Object.fromEntries(
    all.filter((h) => h.key !== 'Strict-Transport-Security').map((h) => [h.key, h.value]),
  );
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  // Same-origin /api in every environment: Vite proxies locally, Vercel rewrites in production.
  const apiProxy = {
    '/api': { target: env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000', changeOrigin: true },
  };

  return {
    plugins: [
      react(),
      tailwindcss(),
      VitePWA({
        // Custom service worker (src/sw.ts) so it can show Web Push notifications (D-015).
        strategies: 'injectManifest',
        srcDir: 'src',
        filename: 'sw.ts',
        registerType: 'autoUpdate',
        injectRegister: 'auto',
        includeAssets: ['favicon.ico', 'logo.svg', 'apple-touch-icon-180x180.png'],
        injectManifest: {
          globPatterns: ['**/*.{js,css,html,svg,png,ico}'],
        },
        manifest: {
          id: '/',
          name: 'VidyaLedger',
          short_name: 'VidyaLedger',
          description: 'School fees, attendance and notices',
          lang: 'en',
          start_url: '/',
          scope: '/',
          display: 'standalone',
          background_color: '#ffffff',
          theme_color: BRAND,
          icons: [
            { src: 'pwa-64x64.png', sizes: '64x64', type: 'image/png' },
            { src: 'pwa-192x192.png', sizes: '192x192', type: 'image/png' },
            { src: 'pwa-512x512.png', sizes: '512x512', type: 'image/png' },
            {
              src: 'maskable-icon-512x512.png',
              sizes: '512x512',
              type: 'image/png',
              purpose: 'maskable',
            },
          ],
        },
      }),
    ],
    server: {
      port: 5173,
      strictPort: true,
      proxy: apiProxy,
      // Docker on Windows: file events don't cross the bind mount, so poll.
      watch: env.VITE_USE_POLLING === 'true' ? { usePolling: true, interval: 300 } : undefined,
    },
    preview: {
      port: 4173,
      strictPort: true,
      proxy: apiProxy,
      headers: productionHeaders(),
    },
  };
});
