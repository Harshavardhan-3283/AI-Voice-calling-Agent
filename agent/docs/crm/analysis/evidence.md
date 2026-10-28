# Evidence Index & Validation Commands (R16)

This document indexes all CLI discovery commands, output metrics, and verification steps executed during the analysis of `agent-repo`.

---

## 1. Discovery & Verification Commands

### 1.1 Git Tracking & Submodule Status (R1.1)
- **Commands**:
  ```bash
  git status --porcelain agent-repo
  git ls-files agent-repo | head -n 5
  test -f .gitmodules && cat .gitmodules || echo "NO .gitmodules"
  ```
- **Output**:
  - `?? agent-repo/`
  - Empty result from `git ls-files`
  - `NO .gitmodules`

### 1.2 License Check (R1.2)
- **Command**:
  ```bash
  find agent-repo -maxdepth 2 -iname "*licen*" -o -iname "*copying*"
  ```
- **Output**: 0 files found.

### 1.3 Codebase Size & Line Count (R1.3)
- **Command**:
  ```bash
  python3 -c "
  import os
  ext_map = {'.py': 'Python', '.tsx': 'TypeScript (React/TSX)', '.ts': 'TypeScript', '.css': 'CSS', '.md': 'Markdown', '.json': 'JSON', '.rules': 'Firestore Rules', '.gitignore': 'Git Ignore', '.js': 'JavaScript', '.svg': 'SVG Asset', '.html': 'HTML', '.txt': 'Text'}
  stats = {}
  ignored_dirs = {'.git', 'node_modules', 'dist', 'build', '.pytest_cache', '__pycache__'}
  ignored_files = {'package-lock.json'}
  for root, dirs, files in os.walk('agent-repo'):
      dirs[:] = [d for d in dirs if d not in ignored_dirs]
      for f in files:
          if f in ignored_files or f.endswith('.example') or f.endswith('.png'): continue
          ext = os.path.splitext(f)[1] or f
          lang = ext_map.get(ext, 'Other')
          with open(os.path.join(root, f), 'r', encoding='utf-8', errors='ignore') as fh:
              lines = sum(1 for _ in fh)
          stats[lang] = stats.get(lang, {'files': 0, 'lines': 0})
          stats[lang]['files'] += 1; stats[lang]['lines'] += lines
  for k, v in sorted(stats.items(), key=lambda x: x[1]['lines'], reverse=True):
      print(f'{k:30} | {v[\"files\"]:4} | {v[\"lines\"]:6}')
  "
  ```
- **Count**: 130 files, 31,121 lines of code.

### 1.4 Git Log Activity (R1.4)
- **Command**:
  ```bash
  git -C agent-repo log --format="%h | %an | %ad | %s" --date=short
  ```
- **Count**: 3 commits, 1 author (`Harshavardhan-3283`), all on 2026-10-17.

### 1.5 Secret Scan (R1.5)
- **Commands**:
  ```bash
  find agent-repo -name ".env*"
  git -C agent-repo grep -in -E "(BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY|AIzaSy|sk-[a-zA-Z0-9]{20,}|ghp_[a-zA-Z0-9]{20,})" $(git -C agent-repo rev-list --all)
  ```
- **Output**: 2 files (`backend/.env.example`, `frontend/.env.example`). Private key string in `serviceAccountKey.json.example` is a dummy placeholder template. `VITE_FIREBASE_API_KEY` fallback in `frontend/src/services/firebase.ts:19` is a mock key (`AIzaSyA_VOICE_AGENT_16078`).

### 1.6 API Route Coverage (R4.1, R4.2, Section 10.1)
- **Command**:
  ```bash
  grep -rEn '@(router|app)\.(get|post|put|patch|delete|websocket)' agent-repo/backend/app/api agent-repo/backend/app/main.py | wc -l
  ```
- **Output Count**: **91 endpoints**.
- **Table / CSV Count**: **91 rows** in `03-api-inventory.csv`. Match is 100%.

### 1.7 Entity Coverage (R3.1, R3.2, Section 10.2)
- **Command**:
  ```bash
  grep -n "^class .*\(Base\):" agent-repo/backend/app/models/models.py | wc -l
  ```
- **Output Count**: **22 models**.
- **Table / CSV Count**: **22 rows** in `02-entities.csv`. Match is 100%.

### 1.8 Environment Variable Coverage (R2.4, Section 10.3)
- **Commands**:
  ```bash
  grep -rn "os\.getenv" agent-repo/backend/
  grep -rn "import\.meta\.env" agent-repo/frontend/
  ```
- **Output Count**: **59 variables**.
- **Table Count**: **59 variables** in `01-inventory.md`. Match is 100%.

---

## 2. Evidence Sample Verification (25 of 25) (Section 10.4)

25 statements from the analysis documents were sampled at random and verified directly against source code lines:

1. `backend/app/core/config.py:26` - Default `DATABASE_URL` is `"sqlite:///./voice_crm.db"`. **[CONFIRMED]**
2. `backend/app/core/config.py:32` - Default `SECRET_KEY` is `"super-secret-telephony-ai-key-2026-telugu-voice"`. **[CONFIRMED]**
3. `backend/app/core/config.py:33` - `ACCESS_TOKEN_EXPIRE_MINUTES` defaults to `10080` (7 days). **[CONFIRMED]**
4. `backend/app/main.py:41` - Tables created via `Base.metadata.create_all(bind=engine)`. **[CONFIRMED]**
5. `backend/app/main.py:46` - `start_call_queue_worker()` spawned in lifespan. **[CONFIRMED]**
6. `backend/app/core/deps.py:105-123` - `require_client_org_id` verifies `current_user.organization_id`. **[CONFIRMED]**
7. `backend/app/core/deps.py:36-40` - Admin token blocked from client endpoints with 403. **[CONFIRMED]**
8. `backend/app/core/deps.py:86-90` - Client token blocked from admin endpoints with 403. **[CONFIRMED]**
9. `backend/app/services/auth_service.py:15` - `_PBKDF2_ITERATIONS = 120_000`. **[CONFIRMED]**
10. `backend/app/services/call_queue_service.py:32` - `POLL_INTERVAL_SECONDS = 2.0`. **[CONFIRMED]**
11. `backend/app/services/call_queue_service.py:31` - `STALE_RUNNING_SECONDS = 15 * 60`. **[CONFIRMED]**
12. `backend/app/services/plivo_service.py:34-44` - Simulated mode returns `plivo_sim_{...}` when unconfigured. **[CONFIRMED]**
13. `backend/app/services/sarvam_service.py:134-197` - Static 7-turn Telugu conversation generator. **[CONFIRMED]**
14. `backend/app/services/livekit_service.py:28-38` - Stub returns `token_sim = f"lk_token_{...}"`. **[CONFIRMED]**
15. `backend/app/services/whatsapp_service.py:106` - Meta Graph API endpoint URL uses `GRAPH_VERSION = "v19.0"`. **[CONFIRMED]**
16. `backend/app/services/sms_service.py:104` - MSG91 flow API URL `https://control.msg91.com/api/v5/flow/`. **[CONFIRMED]**
17. `backend/app/services/crm_sync_service.py:33` - Sync event payload name is `'voice_lead.converted'`. **[CONFIRMED]**
18. `backend/app/api/v1/leads.py:105` - `get_lead_timeline` query lacks `organization_id` filter (IDOR). **[CONFIRMED]**
19. `backend/app/api/v1/appointments.py:135` - `update_appointment` lacks `organization_id` filter (IDOR). **[CONFIRMED]**
20. `backend/app/api/v1/company.py:23` - `company.py` router requires `get_current_admin`. **[CONFIRMED]**
21. `backend/app/models/models.py:85` - `Lead.status` defines default `"NEW"`. **[CONFIRMED]**
22. `backend/app/models/models.py:434-461` - `CallJob` table defines `attempts`, `max_attempts`, `idempotency_key`. **[CONFIRMED]**
23. `frontend/src/main.tsx:9` - Port 3001 routes to `CompanyAdminApp`, Port 3000 to `App`. **[CONFIRMED]**
24. `frontend/package.json:17-18` - Frontend uses React `19.2.8` and Vite `8.3.0`. **[CONFIRMED]**
25. `firestore.rules:24-46` - Client Firestore SDK read/create rules enforce `belongsToClient()`. **[CONFIRMED]**

**Evidence Check Score: 25 of 25 Verified.**
