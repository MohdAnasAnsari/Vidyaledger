import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './app/App';
import './lib/i18n';
import { installKeyboardHelpers } from './lib/mobile';
import { installServerWake } from './lib/serverWake';
import './index.css';

// Ping the API right away so a sleeping server starts waking before anyone taps "Log in".
installServerWake();
installKeyboardHelpers();

const rootElement = document.getElementById('root');
if (!rootElement) {
  throw new Error('index.html is missing <div id="root">');
}

createRoot(rootElement).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
