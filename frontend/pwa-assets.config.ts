// Generates the PWA icons in public/ from public/logo.svg:  npm run generate-pwa-assets
// The generated PNG/ICO files are committed so builds never depend on native image tooling.
import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config';

const BRAND = '#4338ca';

export default defineConfig({
  preset: {
    ...minimal2023Preset,
    maskable: { ...minimal2023Preset.maskable, resizeOptions: { background: BRAND } },
    apple: { ...minimal2023Preset.apple, resizeOptions: { background: BRAND } },
  },
  images: ['public/logo.svg'],
});
