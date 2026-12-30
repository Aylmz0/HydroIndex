import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import test from 'node:test';
import { deflateSync } from 'node:zlib';
import { inflateZlib } from './inflate.ts';

test('round-trips stored, fixed and dynamic deflate streams', () => {
	for (const size of [0, 1, 2, 17, 255, 1024, 65537]) {
		for (const level of [0, 1, 6, 9]) {
			const source =
				size === 0
					? Buffer.alloc(0)
					: Buffer.from(Array.from({ length: size }, (_, i) => (i * 31 + 7) & 0xff));
			const compressed = deflateSync(source, { level });
			const inflated = inflateZlib(compressed, size);
			assert.deepEqual(Buffer.from(inflated), source, `size=${size} level=${level}`);
		}
	}
	const random = randomBytes(4096);
	assert.deepEqual(Buffer.from(inflateZlib(deflateSync(random))), random);
});

test('fails fast on corrupt header, truncated payload, checksum and output limit', () => {
	const source = Buffer.from('hydroindex twin grid payload '.repeat(10));
	const compressed = deflateSync(source);
	const badHeader = Buffer.from(compressed);
	badHeader[0] = 0x09;
	assert.throws(() => inflateZlib(badHeader), /unsupported compression method/);
	const badChecksum = Buffer.from(compressed);
	badChecksum[badChecksum.length - 1] ^= 0xff;
	assert.throws(() => inflateZlib(badChecksum), /Adler-32/);
	assert.throws(() => inflateZlib(compressed.subarray(0, compressed.length - 2)), /end of stream|trailer/);
	assert.throws(() => inflateZlib(compressed, 4), /exceeds 4 bytes/);
	assert.throws(() => inflateZlib(Uint8Array.from([0x78])), /too short/);
});
