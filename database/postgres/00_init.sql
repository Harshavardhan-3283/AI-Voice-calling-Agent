-- ==============================================================================
-- 00_init.sql
-- Voice Agent Platform (PostgreSQL) - Initial Environment & Extension Setup
-- ==============================================================================

-- 1. Ensure required cryptographic and UUID generation extensions exist
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 2. Standardize session settings
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SET check_function_bodies = false;
SET client_min_messages = warning;
SET row_security = off;

-- 3. Verify UTC timezone for accurate telephony logs and timestamps
SET timezone = 'UTC';
