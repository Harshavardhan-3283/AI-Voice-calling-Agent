/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * PLACEHOLDER. A migration with this name was applied to the local voice_agent and voice_agent_test
 * databases on 2026-10-20 (table demo_requests), but its file is not in this repository and nothing
 * here uses that table. node-pg-migrate checks that applied migrations and files match in order, so
 * without this file no later migration can run. It does nothing; replace it with the original file
 * if one exists.
 *
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = () => {};

export const down = () => {};
