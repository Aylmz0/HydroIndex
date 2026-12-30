/**
 * Small pure RFC 1950/1951 zlib inflater for PNG grid payloads.
 *
 * The platform `DecompressionStream` path triggers Firefox's
 * "execution of microtasks on this page was reordered" warning during page
 * load, so grid decoding uses this bounded, synchronous implementation
 * instead. It validates headers, Huffman tables, back-references, output
 * bounds and the Adler-32 trailer, and fails fast with descriptive errors.
 */

const MAX_BITS = 15;
const LENGTH_BASE = [
	3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115,
	131, 163, 195, 227, 258
];
const LENGTH_EXTRA = [
	0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0
];
const DIST_BASE = [
	1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025,
	1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577
];
const DIST_EXTRA = [
	0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12,
	12, 13, 13
];
const CODE_LENGTH_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

interface HuffmanTable {
	maxBits: number;
	counts: Uint16Array;
	symbols: Uint16Array;
}

function buildHuffman(lengths: Uint8Array, label: string, allowEmpty = false): HuffmanTable {
	let maxBits = 0;
	const counts = new Uint16Array(MAX_BITS + 1);
	for (let i = 0; i < lengths.length; i += 1) {
		const len = lengths[i];
		if (len > MAX_BITS) throw new Error(`inflate: ${label} code length ${len} exceeds ${MAX_BITS}`);
		if (len > 0) {
			counts[len] += 1;
			if (len > maxBits) maxBits = len;
		}
	}
	if (maxBits === 0) {
		if (allowEmpty) return { maxBits: 0, counts, symbols: new Uint16Array(0) };
		throw new Error(`inflate: ${label} code table is empty`);
	}
	let left = 1;
	for (let len = 1; len <= MAX_BITS; len += 1) {
		left <<= 1;
		left -= counts[len];
		if (left < 0) throw new Error(`inflate: ${label} Huffman table is oversubscribed`);
	}
	const offsets = new Uint16Array(MAX_BITS + 1);
	for (let len = 1; len < MAX_BITS; len += 1) offsets[len + 1] = offsets[len] + counts[len];
	const symbols = new Uint16Array(counts.reduce((sum, n) => sum + n, 0));
	const next = offsets.slice();
	for (let symbol = 0; symbol < lengths.length; symbol += 1) {
		const len = lengths[symbol];
		if (len === 0) continue;
		symbols[next[len]++] = symbol;
	}
	return { maxBits, counts, symbols };
}

class BitReader {
	private pos = 0;
	private bitBuf = 0;
	private bitCount = 0;
	private readonly data: Uint8Array;

	constructor(data: Uint8Array) {
		this.data = data;
	}

	readBit(): number {
		if (this.bitCount === 0) {
			if (this.pos >= this.data.length) throw new Error('inflate: unexpected end of stream');
			this.bitBuf = this.data[this.pos++];
			this.bitCount = 8;
		}
		const bit = this.bitBuf & 1;
		this.bitBuf >>>= 1;
		this.bitCount -= 1;
		return bit;
	}

	readBits(count: number): number {
		let value = 0;
		for (let i = 0; i < count; i += 1) value |= this.readBit() << i;
		return value;
	}

	alignToByte(): void {
		this.bitBuf = 0;
		this.bitCount = 0;
	}

	readByteAligned(): number {
		if (this.pos >= this.data.length) throw new Error('inflate: unexpected end of stream');
		return this.data[this.pos++];
	}

	readUint16(): number {
		const low = this.readByteAligned();
		const high = this.readByteAligned();
		return low | (high << 8);
	}

	decode(table: HuffmanTable, label: string): number {
		if (table.maxBits === 0) throw new Error(`inflate: invalid ${label} Huffman code`);
		let code = 0;
		let first = 0;
		let index = 0;
		for (let len = 1; len <= table.maxBits; len += 1) {
			code |= this.readBit();
			const count = table.counts[len];
			if (code - count < first) return table.symbols[index + (code - first)];
			index += count;
			first += count;
			first <<= 1;
			code <<= 1;
		}
		throw new Error(`inflate: invalid ${label} Huffman code`);
	}

	trailerStart(): number {
		// Bits are loaded one byte at a time, so after the final block `pos`
		// already points at the first byte past any partial padding byte.
		return this.pos;
	}
}

function adler32(data: Uint8Array): number {
	let a = 1;
	let b = 0;
	const MOD = 65521;
	for (let i = 0; i < data.length; i += 1) {
		a += data[i];
		if (a >= MOD) a -= MOD;
		b += a;
		if (b >= MOD) b -= MOD;
	}
	return ((b << 16) | a) >>> 0;
}

function fixedTables(): { lit: HuffmanTable; dist: HuffmanTable } {
	const litLengths = new Uint8Array(288);
	litLengths.fill(8, 0, 144);
	litLengths.fill(9, 144, 256);
	litLengths.fill(7, 256, 280);
	litLengths.fill(8, 280, 288);
	const distLengths = new Uint8Array(32);
	distLengths.fill(5);
	return {
		lit: buildHuffman(litLengths, 'fixed literal'),
		dist: buildHuffman(distLengths, 'fixed distance')
	};
}

const FIXED = fixedTables();

function readDynamicTables(reader: BitReader): { lit: HuffmanTable; dist: HuffmanTable } {
	const hlit = reader.readBits(5) + 257;
	const hdist = reader.readBits(5) + 1;
	const hclen = reader.readBits(4) + 4;
	if (hlit > 286 || hdist > 30) throw new Error('inflate: invalid dynamic table sizes');
	const codeLengths = new Uint8Array(19);
	for (let i = 0; i < hclen; i += 1) {
		codeLengths[CODE_LENGTH_ORDER[i]] = reader.readBits(3);
	}
	const codeTable = buildHuffman(codeLengths, 'code length');
	const combined = new Uint8Array(hlit + hdist);
	let index = 0;
	while (index < combined.length) {
		const symbol = reader.decode(codeTable, 'code length');
		if (symbol < 16) {
			combined[index++] = symbol;
		} else if (symbol === 16) {
			if (index === 0) throw new Error('inflate: repeat code with no previous length');
			const repeat = reader.readBits(2) + 3;
			if (index + repeat > combined.length) throw new Error('inflate: code length repeat overflow');
			combined.fill(combined[index - 1], index, index + repeat);
			index += repeat;
		} else if (symbol === 17) {
			const repeat = reader.readBits(3) + 3;
			if (index + repeat > combined.length) throw new Error('inflate: zero repeat overflow');
			index += repeat;
		} else if (symbol === 18) {
			const repeat = reader.readBits(7) + 11;
			if (index + repeat > combined.length) throw new Error('inflate: long zero repeat overflow');
			index += repeat;
		} else {
			throw new Error(`inflate: invalid code length symbol ${symbol}`);
		}
	}
	const litLengths = combined.subarray(0, hlit);
	const distLengths = combined.subarray(hlit, hlit + hdist);
	if (litLengths[256] === 0) throw new Error('inflate: missing end-of-block symbol');
	return {
		lit: buildHuffman(litLengths, 'dynamic literal'),
		dist: buildHuffman(distLengths, 'dynamic distance', true)
	};
}

/**
 * Inflate a zlib (RFC 1950) stream into a new byte array.
 *
 * @param compressed Complete zlib payload (2-byte header, deflate blocks, 4-byte Adler-32).
 * @param maxOutputBytes Optional hard output cap; exceeding it throws.
 */
export function inflateZlib(compressed: Uint8Array, maxOutputBytes?: number): Uint8Array {
	if (compressed.length < 6) throw new Error('inflate: zlib stream is too short');
	const cmf = compressed[0];
	const flg = compressed[1];
	if ((cmf & 0x0f) !== 8) throw new Error(`inflate: unsupported compression method ${cmf & 0x0f}`);
	if (cmf >> 4 > 7) throw new Error('inflate: window size exceeds 32 KiB');
	if (((cmf << 8) | flg) % 31 !== 0) throw new Error('inflate: invalid zlib header checksum');
	if (flg & 0x20) throw new Error('inflate: preset dictionary is not supported');
	const limit = maxOutputBytes ?? 256 * 1024 * 1024;
	if (!Number.isInteger(limit) || limit < 0) throw new RangeError('inflate: invalid output limit');
	const reader = new BitReader(compressed.subarray(2));
	let output = new Uint8Array(Math.min(Math.max(limit, 0), Math.max(64, compressed.length * 4)));
	let outLength = 0;

	const ensure = (extra: number): void => {
		const needed = outLength + extra;
		if (needed > limit) throw new Error(`inflate: output exceeds ${limit} bytes`);
		if (needed <= output.length) return;
		let nextSize = output.length || 64;
		while (nextSize < needed) nextSize = Math.min(limit, nextSize * 2);
		const grown = new Uint8Array(nextSize);
		grown.set(output.subarray(0, outLength));
		output = grown;
	};

	let finalBlock = false;
	while (!finalBlock) {
		finalBlock = reader.readBit() === 1;
		const type = reader.readBits(2);
		if (type === 0) {
			reader.alignToByte();
			const len = reader.readUint16();
			const nlen = reader.readUint16();
			if ((len ^ 0xffff) !== nlen) throw new Error('inflate: stored block length mismatch');
			ensure(len);
			for (let i = 0; i < len; i += 1) output[outLength++] = reader.readByteAligned();
		} else if (type === 1 || type === 2) {
			const tables = type === 1 ? FIXED : readDynamicTables(reader);
			for (;;) {
				const symbol = reader.decode(tables.lit, 'literal');
				if (symbol < 256) {
					ensure(1);
					output[outLength++] = symbol;
				} else if (symbol === 256) {
					break;
				} else if (symbol <= 285) {
					const lenIndex = symbol - 257;
					const length = LENGTH_BASE[lenIndex] + reader.readBits(LENGTH_EXTRA[lenIndex]);
					const distSymbol = reader.decode(tables.dist, 'distance');
					if (distSymbol > 29) throw new Error('inflate: reserved distance symbol');
					const distance = DIST_BASE[distSymbol] + reader.readBits(DIST_EXTRA[distSymbol]);
					if (distance > outLength) throw new Error('inflate: back-reference before output start');
					ensure(length);
					for (let i = 0; i < length; i += 1) {
						output[outLength] = output[outLength - distance];
						outLength += 1;
					}
				} else {
					throw new Error(`inflate: reserved literal/length symbol ${symbol}`);
				}
			}
		} else {
			throw new Error('inflate: reserved block type');
		}
	}
	// BitReader walks the deflate payload starting after the 2-byte zlib header.
	const trailerStart = reader.trailerStart() + 2;
	if (trailerStart + 4 !== compressed.length) {
		throw new Error('inflate: malformed Adler-32 trailer position');
	}
	const expected =
		((compressed[trailerStart] << 24) |
			(compressed[trailerStart + 1] << 16) |
			(compressed[trailerStart + 2] << 8) |
			compressed[trailerStart + 3]) >>>
		0;
	if (adler32(output.subarray(0, outLength)) !== expected) {
		throw new Error('inflate: Adler-32 checksum mismatch');
	}
	return output.slice(0, outLength);
}
