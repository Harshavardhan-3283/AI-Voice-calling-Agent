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
import crypto from 'crypto';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const envPath = path.resolve(__dirname, '../.env');

function loadEnv(filePath) {
  const env = {};
  if (!fs.existsSync(filePath)) return env;
  const content = fs.readFileSync(filePath, 'utf8');
  for (const line of content.split('\n')) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const eq = trimmed.indexOf('=');
    if (eq === -1) continue;
    const key = trimmed.slice(0, eq).trim();
    let val = trimmed.slice(eq + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    env[key] = val;
  }
  return env;
}

const env = { ...loadEnv(envPath), ...process.env };

const accountId = (env.R2_ACCOUNT_ID || '').trim();
const accessKey = (env.R2_ACCESS_KEY_ID || '').trim();
const secretKey = (env.R2_SECRET_ACCESS_KEY || '').trim();
const bucketName = (env.R2_BUCKET_NAME || '').trim();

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

function hmac(key, string) {
  return crypto.createHmac('sha256', key).update(string).digest();
}

function hash(string) {
  return crypto.createHash('sha256').update(string).digest('hex');
}

function getSignatureKey(key, dateStamp, regionName, serviceName) {
  const kDate = hmac('AWS4' + key, dateStamp);
  const kRegion = hmac(kDate, regionName);
  const kService = hmac(kRegion, serviceName);
  const kSigning = hmac(kService, 'aws4_request');
  return kSigning;
}

async function uploadToR2() {
  const fileBuffer = fs.readFileSync(resolvedPath);
  const payloadHash = hash(fileBuffer);
  const now = new Date();
  const amzDate = now.toISOString().replace(/[:-]|\.\d{3}/g, '');
  const dateStamp = amzDate.slice(0, 8);
  const region = 'auto';
  const service = 's3';

  const host = `${accountId}.r2.cloudflarestorage.com`;
  const cleanKey = remoteKey.replace(/^\/+/, '');
  const canonicalUri = `/${encodeURIComponent(bucketName)}/${cleanKey.split('/').map(encodeURIComponent).join('/')}`;

  let contentType = 'application/octet-stream';
  if (resolvedPath.endsWith('.mp3')) contentType = 'audio/mpeg';
  else if (resolvedPath.endsWith('.wav')) contentType = 'audio/wav';
  else if (resolvedPath.endsWith('.sql.gz')) contentType = 'application/gzip';
  else if (resolvedPath.endsWith('.json')) contentType = 'application/json';

  const canonicalHeaders =
    `content-length:${fileBuffer.length}\n` +
    `content-type:${contentType}\n` +
    `host:${host}\n` +
    `x-amz-content-sha256:${payloadHash}\n` +
    `x-amz-date:${amzDate}\n`;

  const signedHeaders = 'content-length;content-type;host;x-amz-content-sha256;x-amz-date';
  const canonicalRequest = `PUT\n${canonicalUri}\n\n${canonicalHeaders}\n${signedHeaders}\n${payloadHash}`;

  const algorithm = 'AWS4-HMAC-SHA256';
  const credentialScope = `${dateStamp}/${region}/${service}/aws4_request`;
  const stringToSign = `${algorithm}\n${amzDate}\n${credentialScope}\n${hash(canonicalRequest)}`;

  const signingKey = getSignatureKey(secretKey, dateStamp, region, service);
  const signature = crypto.createHmac('sha256', signingKey).update(stringToSign).digest('hex');

  const authorizationHeader = `${algorithm} Credential=${accessKey}/${credentialScope}, SignedHeaders=${signedHeaders}, Signature=${signature}`;

  const targetUrl = `https://${host}${canonicalUri}`;
  const response = await fetch(targetUrl, {
    method: 'PUT',
    headers: {
      'Host': host,
      'Content-Length': String(fileBuffer.length),
      'Content-Type': contentType,
      'x-amz-content-sha256': payloadHash,
      'x-amz-date': amzDate,
      'Authorization': authorizationHeader,
    },
    body: fileBuffer,
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`R2 Upload failed with status ${response.status} ${response.statusText}: ${errorText}`);
  }

  console.log(`[R2 Uploader] Successfully uploaded ${localPath} -> ${bucketName}/${cleanKey} (${fileBuffer.length} bytes)`);
}

uploadToR2().catch((err) => {
  console.error('[R2 Uploader] Error:', err.message);
  process.exit(1);
});
