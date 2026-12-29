/**
 * Privacy page client script: theme application only. Downgraded to a blocking
 * <script> ahead of the stylesheet like the error page's -- see
 * src/error/main.ts.
 */
import { applyTheme } from '../shared/apply-theme';

applyTheme();

// The browser's own bar takes the header's color, which needs the body and stylesheet.
document.addEventListener('DOMContentLoaded', () => {
  const header = document.querySelector('header');
  const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
  if (header && meta) meta.content = getComputedStyle(header).backgroundColor;
});
