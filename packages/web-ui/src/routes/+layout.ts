/** SPA-shell production build: every route boots client-side against
 *  same-origin /api/v1 (FastAPI serves dist/; zero Node runtime, #47). */
export const ssr = false;
export const prerender = true;
