/**
 * Phone keyboard helpers, so fields are never hidden behind the on-screen keyboard.
 *
 * - index.html asks Android Chrome to shrink the page when the keyboard opens
 *   (`interactive-widget=resizes-content`), so bottom sheets sit above the keyboard.
 * - iPhone Safari ignores that, so we measure the keyboard with visualViewport and expose
 *   it as the CSS variable --kb-inset (bottom sheets lift themselves by that much).
 * - The focused field is scrolled to the middle of what is still visible.
 * - `kb-open` on <html> while typing hides the bottom tab bar (index.css), which would
 *   otherwise sit on top of the keyboard and eat half the remaining space.
 */

const KEYBOARD_TYPES = new Set(['text', 'tel', 'email', 'number', 'password', 'search', 'url']);

function isKeyboardField(el: Element | EventTarget | null): el is HTMLElement {
  if (el instanceof HTMLTextAreaElement) return !el.readOnly;
  if (el instanceof HTMLInputElement) return KEYBOARD_TYPES.has(el.type) && !el.readOnly;
  return el instanceof HTMLElement && el.isContentEditable;
}

function reveal(el: HTMLElement, block: ScrollLogicalPosition): void {
  if (document.activeElement === el) el.scrollIntoView({ block, behavior: 'smooth' });
}

export function installKeyboardHelpers(): void {
  if (!window.matchMedia('(pointer: coarse)').matches) return;
  const root = document.documentElement;
  let timer: ReturnType<typeof setTimeout> | undefined;

  document.addEventListener('focusin', (event) => {
    const el = event.target;
    if (!isKeyboardField(el)) return;
    root.classList.add('kb-open');
    clearTimeout(timer);
    // The keyboard animates in for ~300 ms; scroll once the visible area has shrunk.
    timer = setTimeout(() => reveal(el, 'center'), 350);
  });

  document.addEventListener('focusout', () => {
    // Focus often moves straight to the next field; only drop the class if nothing took it.
    setTimeout(() => {
      if (!isKeyboardField(document.activeElement)) root.classList.remove('kb-open');
    }, 120);
  });

  const viewport = window.visualViewport;
  if (!viewport) return;
  const onResize = () => {
    const inset = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop);
    root.style.setProperty('--kb-inset', `${String(Math.round(inset))}px`);
    const active = document.activeElement;
    if (isKeyboardField(active)) reveal(active, 'nearest');
  };
  viewport.addEventListener('resize', onResize);
  viewport.addEventListener('scroll', onResize);
  onResize();
}
