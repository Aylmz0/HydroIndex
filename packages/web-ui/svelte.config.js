import adapter from '@sveltejs/adapter-static';

/**
 * Production static build (issue #47): SvelteKit + adapter-static emits
 * dist/ (the former panorama-proto build/ renamed to the production
 * dist/ FastAPI already serves when HYDROINDEX_SERVE_UI=1 entire).
 * Absolute asset paths (paths.relative=false) so the SPA fallback shell
 * (dist/sular.html) works at any /sular/{id} depth under FastAPI.
 * /sular/[id] is client-rendered per id from /api/v1; / and /harita are
 * prerendered shells that boot the MapLibre atlas client-side.
 *
 * @type {import('@sveltejs/kit').Config}
 */
const config = {
	kit: {
		adapter: adapter({ pages: 'dist', assets: 'dist', fallback: 'sular.html', strict: false }),
		paths: { relative: false },
		prerender: {
			// /assets/favicon.svg is served by the FastAPI panel static mount
			// (packages/web/src/hydroindex_web/static/favicon.svg), not by dist.
			handleHttpError: ({ path, message }) => {
				if (path === '/assets/favicon.svg') return;
				throw new Error(message);
			}
		}
	}
};

export default config;
