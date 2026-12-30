#!/usr/bin/env node
/** Standalone static preview server for the adapter-static dist/ output.
 *  Production serving is FastAPI (HYDROINDEX_SERVE_UI=1); this is a local
 *  convenience that mirrors its /sular/{id} → sular.html shell fallback. */
import { createServer } from 'node:http';
import { readFileSync, existsSync, statSync } from 'node:fs';
import { join, extname, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', 'dist');
const port = Number(process.env.PORT || 4174);
function manifestListsTwin(twinId) {
	try {
		const manifest = JSON.parse(readFileSync(join(root, 'twin', 'manifest.json'), 'utf8'));
		return (
			Array.isArray(manifest.lakes) &&
			manifest.lakes.some((entry) => Number(entry?.water_body_id) === Number(twinId))
		);
	} catch {
		return false;
	}
}
const MIME = {
	'.html': 'text/html; charset=utf-8',
	'.js': 'text/javascript',
	'.css': 'text/css',
	'.json': 'application/json',
	'.webp': 'image/webp',
	'.png': 'image/png',
	'.woff2': 'font/woff2',
	'.svg': 'image/svg+xml'
};
createServer((req, res) => {
	try {
		const url = new URL(req.url ?? '/', 'http://127.0.0.1');
		let path = decodeURIComponent(url.pathname);
		if (path === '/') path = '/index.html';
		let file = join(root, path);
		let status = 200;
		if (/^\/ikiz\/?$/.test(path)) {
			// Mirrors FastAPI `/ikiz`: prerendered catalog shell reading static
			// /twin/manifest.json (no per-id prerender, no API dependency).
			const catalog = [join(root, 'ikiz', 'index.html'), join(root, 'ikiz.html')].find(
				(candidate) => existsSync(candidate) && statSync(candidate).isFile()
			);
			if (!catalog) {
				res.writeHead(404).end('not found');
				return;
			}
			file = catalog;
		} else {
			const twinId = /^\/ikiz\/(\d+)\/?$/.exec(path);
			if (twinId && (!existsSync(file) || statSync(file).isDirectory())) {
				// Mirror FastAPI /ikiz/{id}: serve the shell only when the static
				// manifest lists the id and its exported twin bundle exists.
				file = join(root, 'sular.html');
				status =
					manifestListsTwin(twinId[1]) &&
					existsSync(join(root, 'twin', `lake-${twinId[1]}.json`))
						? 200
						: 404;
			} else if (
				(!existsSync(file) || statSync(file).isDirectory()) &&
				/^\/sular\/\d+\/?$/.test(path)
			) {
				file = join(root, 'sular.html');
			} else if (/^\/ikiz\/?/.test(path) && !existsSync(file)) {
				res.writeHead(404).end('not found');
				return;
			}
		}
		if (!file.startsWith(root) || !existsSync(file) || statSync(file).isDirectory()) {
			res.writeHead(404).end('not found');
			return;
		}
		res.writeHead(status, { 'content-type': MIME[extname(file)] ?? 'application/octet-stream' });
		res.end(readFileSync(file));
	} catch (e) {
		res.writeHead(500).end(String(e));
	}
}).listen(port, '127.0.0.1', () => console.log(`web-ui preview http://127.0.0.1:${port}`));
