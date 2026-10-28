# Production Database & Cloudflare R2 Storage Guide

## Architecture Overview

This platform follows a **Hybrid High-Performance Architecture**:
1. **Docker PostgreSQL (Port 5434)**:
   - Stores all structured & relational data: dialogue turns, transcripts, leads, call metadata, business profiles.
   - Operates on `localhost` memory/loopback with **< 1ms response latency** during active voice calls.
2. **Cloudflare R2 Object Storage**:
   - Stores all raw audio media (`.mp3` / `.wav` call recordings).
   - Offloads storage burden from the local drive.
   - **$0 egress fees** when streaming audio playback in the CRM.
   - Up to 10 GB storage free forever.

```
 ┌──────────────────────┐         Live Call Turns (<1ms)        ┌────────────────────────────┐
 │  Audio Stream Server │ ────────────────────────────────────> │  Docker PostgreSQL (5434)  │
 └──────────────────────┘                                       └────────────────────────────┘
            │                                                                  ▲
            │ Post-Call MP3 Offload                                            │
            ▼                                                                  │
 ┌──────────────────────┐               Sync Confirmation & Checksum           │
 │    Cloudflare R2     │ ─────────────────────────────────────────────────────┘
 │  (voice-recordings)  │
 └──────────────────────┘
            ▲
            │ Presigned / Direct Stream
 ┌──────────────────────┐
 │  CRM Admin Frontend  │
 └──────────────────────┘
```

---

## Database Best Practices Scripts

All scripts are located in the `scripts/` directory:

| Script | Purpose | Best Practice Features |
|---|---|---|
| [`scripts/db-backup.sh`](file:///Users/gagangreeshma/Developer/VOICE_AGENT/scripts/db-backup.sh) | Creates compressed atomic database dumps. | • Gzip compression (`.sql.gz`)<br>• SHA-256 integrity checksums<br>• Automatic retention (keeps last 14 backups)<br>• Optional auto-upload to Cloudflare R2 |
| [`scripts/db-restore.sh`](file:///Users/gagangreeshma/Developer/VOICE_AGENT/scripts/db-restore.sh) | Restores database from a selected backup. | • Pre-flight SHA-256 verification<br>• Safety confirmation prompt<br>• Automatic schema migration sync<br>• Table count verification check |
| [`scripts/db-maintenance.sh`](file:///Users/gagangreeshma/Developer/VOICE_AGENT/scripts/db-maintenance.sh) | Optimizes performance & audits health. | • `VACUUM ANALYZE`<br>• Buffer Cache Hit Ratio audit (target > 99%)<br>• Top 10 largest tables breakdown<br>• Connection pool monitor |
| [`scripts/r2-sync-recordings.mjs`](file:///Users/gagangreeshma/Developer/VOICE_AGENT/scripts/r2-sync-recordings.mjs) | Syncs local recordings to Cloudflare R2. | • Incremental sync (uses partial index)<br>• SHA-256 integrity checksums<br>• Atomic PostgreSQL updates<br>• Zero external dependencies |
| [`scripts/r2-upload.mjs`](file:///Users/gagangreeshma/Developer/VOICE_AGENT/scripts/r2-upload.mjs) | Generic CLI uploader for Cloudflare R2. | • Native Node.js AWS SigV4 implementation<br>• Can upload any file or backup |

---

## 1. How to Backup the Database

To create a new compressed, checksummed backup:
```bash
./scripts/db-backup.sh
```

Output:
```text
==================================================
  PostgreSQL Backup: voice_agent (2026-10-25_222055)
==================================================
• Generating atomic compressed dump...
✔ Backup created: /Users/gagangreeshma/Developer/VOICE_AGENT/backups/db/voice_agent_2026-10-25_222055.sql.gz (80K)
• Generating checksum...
✔ Checksum saved: /Users/gagangreeshma/Developer/VOICE_AGENT/backups/db/voice_agent_2026-10-25_222055.sql.gz.sha256
• Pruning older backups (keeping last 14 copies)...
==================================================
  Backup completed successfully!
==================================================
```

---

## 2. How to Restore the Database

### Interactive Mode:
```bash
./scripts/db-restore.sh
```
Presents a numbered menu of all available backups in `backups/db/` to choose from.

### Non-Interactive / Quick Mode:
```bash
# Restore latest backup automatically:
./scripts/db-restore.sh --latest --yes

# Restore a specific backup file:
./scripts/db-restore.sh backups/db/voice_agent_2026-10-25_222055.sql.gz --yes
```

---

## 3. How to Run Database Maintenance

Run the maintenance diagnostic anytime to clean dead tuples and optimize query planner stats:
```bash
./scripts/db-maintenance.sh
```

---

## 4. Configuring Cloudflare R2

Add these four variables to your root `.env` file:

```bash
# Cloudflare R2 Cloud Storage
R2_ACCOUNT_ID=your_cloudflare_account_id
R2_ACCESS_KEY_ID=your_r2_access_key_id
R2_SECRET_ACCESS_KEY=your_r2_secret_access_key
R2_BUCKET_NAME=voice-agent-recordings
```

Once configured:
- Run `./scripts/r2-sync-recordings.mjs` to offload unsynced recordings to Cloudflare.
- Run `./scripts/db-backup.sh` to automatically copy your database dumps into Cloudflare R2 offsite storage.

---

## 5. Automated Scheduling (Cron)

To run daily backups and hourly R2 syncing automatically on your server, add these lines to your crontab (`crontab -e`):

```cron
# Every night at 2:00 AM: Backup database and rotate old dumps
0 2 * * * cd /path/to/VOICE_AGENT && ./scripts/db-backup.sh >> logs/cron-backup.log 2>&1

# Every Sunday at 3:00 AM: Run database vacuum & performance optimization
0 3 * * 0 cd /path/to/VOICE_AGENT && ./scripts/db-maintenance.sh >> logs/cron-maintenance.log 2>&1

# Every hour: Sync any newly completed call recordings to Cloudflare R2
0 * * * * cd /path/to/VOICE_AGENT && node scripts/r2-sync-recordings.mjs >> logs/cron-r2-sync.log 2>&1
```
