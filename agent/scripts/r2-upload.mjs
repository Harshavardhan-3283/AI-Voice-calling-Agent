#!/usr/bin/env node
/**
 * Zero-Dependency Cloudflare R2 / AWS S3 File Uploader using native Node.js crypto and fetch.
 * Implements AWS Signature Version 4 (SigV4) for S3 PutObject.
 *
 * Usage:
 *   node scripts/r2-upload.mjs <localFilePath> <remoteKey>
 */

import fs from 'fs';
import path from 'path';
import { readR2Config, uploadBufferToR2 } from './r2-client.mjs';

const r2 = readR2Config();
const { accountId, accessKey, secretKey, bucketName } = r2;

const localPath = process.argv[2];
const remoteKey = process.argv[3];

if (!localPath || !remoteKey) {
  console.error('Usage: node scripts/r2-upload.mjs <localFilePath> <remoteKey>');
  process.exit(1);
}

if (!accountId || !accessKey || !secretKey || !bucketName) {
  console.warn('[R2 Uploader] Missing R2 credentials in .env (R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET_NAME)');
  process.exit(0);
}

const resolvedPath = path.resolve(localPath);
if (!fs.existsSync(resolvedPath)) {
  console.error(`[R2 Uploader] File not found: ${resolvedPath}`);
  process.exit(1);
}

async function uploadToR2() {
  const fileBuffer = fs.readFileSync(resolvedPath);
  let contentType = 'application/octet-stream';
  if (resolvedPath.endsWith('.mp3')) contentType = 'audio/mpeg';
  else if (resolvedPath.endsWith('.wav')) contentType = 'audio/wav';
  else if (resolvedPath.endsWith('.sql.gz')) contentType = 'application/gzip';
  else if (resolvedPath.endsWith('.json')) contentType = 'application/json';

  const { cleanKey } = await uploadBufferToR2(r2, fileBuffer, remoteKey, contentType);
  console.log(`[R2 Uploader] Successfully uploaded ${localPath} -> ${bucketName}/${cleanKey} (${fileBuffer.length} bytes)`);
}

uploadToR2().catch((err) => {
  console.error('[R2 Uploader] Error:', err.message);
  process.exit(1);
});
