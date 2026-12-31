/** Makes ZIP files, which Bun has nothing for. */

import { crc32, deflateRawSync } from "node:zlib";

const VERSION = 20; // 2.0, the first with folders and deflate
const UTF8 = 1 << 11;
const DEFLATE = 8;
// January 1, 1980, the earliest there is, so that the same files always make the same ZIP.
const DATE = 0x21;

/** Files by their names, in one ZIP. Each must be smaller than 4 GB, and so must all of it. */
export function zip(files: ReadonlyMap<string, Uint8Array>): Uint8Array<ArrayBuffer> {
  const parts: Uint8Array[] = [];
  const listing: Uint8Array[] = [];
  let offset = 0;
  for (const [name, bytes] of files) {
    const path = Buffer.from(name);
    const packed = deflateRawSync(bytes);
    // The same in front of each file and in the listing at the end.
    const shared = Buffer.alloc(26);
    shared.writeUInt16LE(VERSION, 0);
    shared.writeUInt16LE(UTF8, 2);
    shared.writeUInt16LE(DEFLATE, 4);
    shared.writeUInt16LE(DATE, 8);
    shared.writeUInt32LE(crc32(bytes), 10);
    shared.writeUInt32LE(packed.length, 14);
    shared.writeUInt32LE(bytes.length, 18);
    shared.writeUInt16LE(path.length, 22);
    parts.push(Buffer.from("PK\x03\x04"), shared, path, packed);
    const rest = Buffer.alloc(14); // no comment or attributes, and then where the file starts
    rest.writeUInt32LE(offset, 10);
    listing.push(Buffer.from("PK\x01\x02"), Buffer.from([VERSION, 0]), shared, rest, path);
    offset += 4 + shared.length + path.length + packed.length;
  }
  const end = Buffer.alloc(18);
  end.writeUInt16LE(files.size, 4);
  end.writeUInt16LE(files.size, 6);
  end.writeUInt32LE(Buffer.concat(listing).length, 8);
  end.writeUInt32LE(offset, 12);
  return new Uint8Array(Buffer.concat([...parts, ...listing, Buffer.from("PK\x05\x06"), end]));
}
