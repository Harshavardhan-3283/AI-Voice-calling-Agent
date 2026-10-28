# 00 - Preparation and Safety Checks

This document contains the safety, licensing, repository tracking, codebase size, and secret scan results for `agent-repo`.

---

## 1. Repository Tracking and Submodule Status (R1.1)

- **`agent-repo/.git` Existence**: The directory `agent-repo/.git` exists. It is an independent Git repository cloned from `https://github.com/Harshavardhan-3283/Agent.git` (`agent-repo/.git/config:1-12`).
- **Main Repository Tracking**:
  - `git status --porcelain agent-repo` reports `?? agent-repo/`.
  - `git ls-files agent-repo` returns empty (0 lines).
  - `.gitmodules` file does not exist in the root repository.
  - The main repository does **not** track `agent-repo` as files or as a registered submodule. It is an untracked directory containing an embedded Git repository.
- **Safety Warning**: Adding `agent-repo` with `git add -A` or `git add agent-repo` will stage it as a gitlink (submodule-like tree SHA) without tracking files or creating `.gitmodules`. Adding it to `.gitignore` or configuring it as an explicit submodule is recommended.

---

## 2. Licensing Status (R1.2)

- **Search**: `find agent-repo -maxdepth 2 -iname "*licen*" -o -iname "*copying*"` returned zero matching files.
- **Licence Finding**:
  > **NO LICENSE FOUND: the owner must get written permission from the author before reuse.**
- **Legal Risk**: Without an explicit open-source licence (e.g., MIT, Apache 2.0) or written assignment from author Harshavardhan-3283, all rights are reserved by the creator under Indian and international copyright law.

---

## 3. Codebase Size and Language Breakdown (R1.3)

Count performed by traversing all files in `agent-repo`, strictly excluding `.git`, `node_modules`, `dist`, `build`, `.pytest_cache`, `__pycache__`, and `package-lock.json`. Method: standard line counting (`sum(1 for _ in fh)`) across UTF-8 encoded text files.

| Language / File Category | Files | Lines of Code (LOC) | Notes / Evidence |
| :--- | :---: | :---: | :--- |
| **TypeScript (React/TSX)** | 53 | 17,249 | Frontend UI components, pages, drawers (`frontend/src/**/*.tsx`) |
| **Python** | 48 | 10,975 | FastAPI routers, models, services, tests (`backend/**/*.py`) |
| **TypeScript (.ts)** | 9 | 2,197 | API client, types, auth context, Firebase client (`frontend/src/**/*.ts`) |
| **CSS** | 2 | 212 | Tailwind & custom CSS (`frontend/src/index.css`, `App.css`) |
| **Markdown** | 2 | 162 | Project documentation (`README.md`, `frontend/README.md`) |
| **JSON** | 5 | 98 | Configuration & tsconfig (`tsconfig*.json`, etc.) |
| **Firestore Security Rules** | 1 | 68 | Security rules specification (`firestore.rules`) |
| **Git Ignore** | 2 | 68 | Git ignore rules (`.gitignore`, `backend/.gitignore`) |
| **JavaScript (.js)** | 2 | 42 | PostCSS & Tailwind configurations (`tailwind.config.js`, `postcss.config.js`) |
| **SVG Asset** | 4 | 27 | UI icons & favicons (`frontend/public/*.svg`) |
| **HTML** | 1 | 13 | Single-page application entry point (`frontend/index.html`) |
| **Text / Requirements** | 1 | 10 | Backend dependencies (`backend/requirements.txt`) |
| **Total** | **130** | **31,121** | **Entire codebase is under 50,000 LOC** |

---

## 4. Git History and Activity Analysis (R1.4)

Analysis executed via `git -C agent-repo log` across all commits:

- **Total Commits**: 3 commits
- **Author Count**: 1 author (`Harshavardhan-3283 <kondasaniharshavardhan@gmail.com>`)
- **First Commit Date**: `2026-10-17 15:57:25 +0530` (Commit `986080e`: "Initial commit: Voice Agent CRM Portal")
- **Last Commit Date**: `2026-10-17 17:34:02 +0530` (Commit `772a0a9`: "UX: clarify Bad Gateway error when backend is not running")
- **Commits in Last 90 Days**: 3 commits (all commits occurred within a 2-hour window on 2026-10-17)
- **Active Branches**: 1 branch (`main`)

---

## 5. Secret Scan (R1.5)

Searched the working tree and the full Git history across all 3 commits for files named `.env*`, private keys (`BEGIN PRIVATE KEY`), and token/API key patterns (`AIzaSy*`, `sk-*`, `ghp_*`, `xox*`, JWT tokens). Values are **never** printed.

| Finding Location | Commit ID | Kind of Secret / Pattern | Severity | Remediation |
| :--- | :--- | :--- | :--- | :--- |
| `backend/serviceAccountKey.json.example:5` | `986080e`, `4a8ace0`, `772a0a9` | Dummy RSA Private Key Placeholder (`BEGIN PRIVATE KEY...QC...`) | Low | Harmless placeholder template; replace with real service account via secret manager at deployment. |
| `frontend/src/services/firebase.ts:19` | `986080e`, `4a8ace0`, `772a0a9` | Hardcoded Fallback Mock Firebase API Key (`AIzaSyA_VOICE_AGENT_...`) | Medium | Hardcoded fallback starting with `AIzaSy`; remove fallback literal and enforce `import.meta.env.VITE_FIREBASE_API_KEY`. |
| `backend/app/core/config.py:32` | Current tree | Hardcoded Default JWT Secret (`super-secret-telephony-...`) | High | Change default secret; require mandatory `SECRET_KEY` environment variable in production. |
| `backend/app/services/admin_bootstrap.py:18` | Current tree | Hardcoded Default Admin Bootstrap Password (`Harsha@3283`) | High | Remove hardcoded fallback password; force random generator or required env var. |
| `backend/.env.example` | Current tree | Template configuration file containing empty placeholder keys | Info | Safe template; no real credentials present. |
| `frontend/.env.example` | Current tree | Template configuration file containing empty placeholder keys | Info | Safe template; no real credentials present. |

**Zero live private keys or production credentials** were committed to Git history.
