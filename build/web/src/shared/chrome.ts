/** The page header, substituted into each shell as __GW_HEADER__ before __GW_TITLE__. */
export const HEADER = `<header>
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="2"
    stroke-linecap="round"
    stroke-linejoin="round"
    width="22"
    height="22"
    aria-hidden="true"
  >
    <circle cx="12" cy="4" r="2" />
    <circle cx="5" cy="20" r="2" />
    <circle cx="19" cy="20" r="2" />
    <path d="M12 6v6M12 12H5v6M12 12h7v6" />
  </svg>
  <span class="title">__GW_TITLE__</span>
</header>`;
