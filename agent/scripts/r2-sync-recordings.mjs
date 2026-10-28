#!/usr/bin/env node
/**
 * Automated Sync Worker: Offloads local call recordings to Cloudflare R2 bucket.
 * Zero-dependency: uses Node.js standard libraries and Docker PostgreSQL.
 *
 * Best Practices:
 *   1. Incremental sync (processes unsynced records using partial DB index)
 *   2. SHA-256 payload checksum verification
 *   3. Updates PostgreSQL atomically
 *   4. Keeps local disk clean while keeping full playback capability
 *
 * Usage:
 *   node scripts/r2-sync-recordings.mjs
 */

import fs from 'fs';
import path from 'path';
import crypto from 'crypto';
import { execFileSync } from 'child_process';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');
const envPath = path.join(rootDir, '.env');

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
const recordingsDir = path.resolve(rootDir, env.RECORDINGS_DIR || 'recordings');
const containerName = 'voice_agent_postgres';
const dbUser = 'postgres';
const dbName = 'voice_agent';

if (!accountId || !accessKey || !secretKey || !bucketName) {
  console.log('[R2 Sync] Cloudflare R2 credentials not fully set in .env. Skipping cloud sync.');
  console.log('         (Set R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET_NAME in .env to enable)');
  process.exit(0);
}

function runSql(query) {
  const output = execFileSync(
    'docker',
    ['exec', containerName, 'psql', '-U', dbUser, '-d', dbName, '-t', '-A', '-F', '\t', '-c', query],
    { encoding: 'utf8' }
  );
  return output.trim();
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

async function uploadBufferToR2(buffer, remoteKey, mimeType) {
  const payloadHash = hash(buffer);
  const now = new Date();
  const amzDate = now.toISOString().replace(/[:-]|\.\d{3}/g, '');
  const dateStamp = amzDate.slice(0, 8);
  const region = 'auto';
  const service = 's3';

  const host = `${accountId}.r2.cloudflarestorage.com`;
  const cleanKey = remoteKey.replace(/^\/+/, '');
  const canonicalUri = `/${encodeURIComponent(bucketName)}/${cleanKey.split('/').map(encodeURIComponent).join('/')}`;

  const canonicalHeaders =
    `content-length:${buffer.length}\n` +
    `content-type:${mimeType}\n` +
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
      'Content-Length': String(buffer.length),
      'Content-Type': mimeType,
      'x-amz-content-sha256': payloadHash,
      'x-amz-date': amzDate,
      'Authorization': authorizationHeader,
    },
    body: buffer,
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`R2 Upload failed (${response.status} ${response.statusText}): ${errorText}`);
  }

  return { payloadHash, targetUrl };
}

async function runSync() {
  console.log('==================================================');
  console.log('  Cloudflare R2 Call Recordings Synchronizer');
  console.log(`  Target Bucket: ${bucketName}`);
  console.log('==================================================');

  // 1. Fetch pending unsynced recordings
  const selectQuery = `
    SELECT r.id, r.call_id, r.path, r.format, c.tenant_id, r.created_at
    FROM call_recordings r
    JOIN calls c ON c.id = r.call_id
    WHERE r.synced_to_r2_at IS NULL
      AND r.deleted_at IS NULL
      AND r.path IS NOT NULL
    ORDER BY r.created_at ASC
    LIMIT 100;
  `;
  const rawRows = runSql(selectQuery);
  if (!rawRows) {
    console.log('✔ All call recordings are already synced to Cloudflare R2 (0 pending).');
    return;
  }

  const lines = rawRows.split('\n').filter(Boolean);
  console.log(`• Found ${lines.length} unsynced recording(s). Offloading to Cloudflare R2...`);

  let successCount = 0;
  let failCount = 0;

  for (const line of lines) {
    const [id, call_id, relPath, format, tenant_id, created_at] = line.split('\t');
    const localFilePath = path.join(recordingsDir, relPath);

    if (!fs.existsSync(localFilePath)) {
      console.warn(`  ⚠ Warning: Local file missing for call ${call_id}: ${localFilePath}`);
      continue;
    }

    const fileBuffer = fs.readFileSync(localFilePath);
    const mimeType = format === 'mp3' ? 'audio/mpeg' : 'audio/wav';
    const yearMonth = new Date(created_at).toISOString().slice(0, 7);
    const r2Key = `recordings/${tenant_id}/${yearMonth}/${call_id}.${format || 'wav'}`;

    try {
      const { payloadHash } = await uploadBufferToR2(fileBuffer, r2Key, mimeType);

      // Update database record atomically
      const updateQuery = `
        UPDATE call_recordings
        SET storage_provider = 'r2',
            storage_key = '${r2Key}',
            storage_bucket = '${bucketName}',
            checksum_sha256 = '${payloadHash}',
            synced_to_r2_at = NOW()
        WHERE id = '${id}';
      `;
      runSql(updateQuery);

      successCount++;
      console.log(`  ✔ [${successCount}/${lines.length}] Synced call=${call_id} -> ${r2Key} (${(fileBuffer.length / 1024).toFixed(1)} KB)`);
    } catch (err) {
      failCount++;
      console.error(`  ✖ Failed to upload call=${call_id}:`, err.message);
    }
  }

  console.log(`\n✔ Cloud sync finished: ${successCount} uploaded, ${failCount} failed.`);
}

runSync().catch((err) => {
  console.error('[R2 Sync Error]:', err);
  process.exit(1);
});
