/** The browser's own bar takes the header's color, which needs the body and stylesheet. */
export function matchThemeColorToHeader(): void {
  document.addEventListener('DOMContentLoaded', () => {
    const header = document.querySelector('header');
    const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    if (header && meta) meta.content = getComputedStyle(header).backgroundColor;
  });
}
