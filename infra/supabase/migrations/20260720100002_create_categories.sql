-- Phase 1: categories
-- Fixed, enumerable taxonomy used for metadata obfuscation. Users select from
-- this list only; freeform user-defined category names are intentionally
-- disallowed (mitigates intra-user prompt injection via category names, see PRD section 4.5).

create table if not exists categories (
  id uuid primary key default gen_random_uuid(),
  label text not null unique,
  description text
);

comment on table categories is 'Fixed obfuscated category taxonomy. Do not allow arbitrary user-defined labels here, see PRD section 4.5 on intra-user prompt injection.';

insert into categories (label, description) values
  ('Tier 1 Financial App', 'Primary banking or financial institution accounts'),
  ('Tier 2 Financial App', 'Secondary or lesser-used financial accounts'),
  ('Streaming Service', 'Video or music streaming platforms'),
  ('Social Media', 'Social networking and messaging platforms'),
  ('Email Provider', 'Personal or work email accounts'),
  ('Cloud Storage', 'File storage and backup services'),
  ('E-commerce', 'Online shopping and marketplace accounts'),
  ('Developer Tooling', 'Code hosting, CI/CD, and infrastructure accounts'),
  ('Government Service', 'Government or civic online services'),
  ('Education Platform', 'Academic or learning platform accounts'),
  ('Utility Service', 'Bills, telecom, and utility provider accounts'),
  ('Gaming Platform', 'Game stores and gaming accounts'),
  ('Health Service', 'Health, insurance, or medical portal accounts'),
  ('Miscellaneous', 'Anything not covered by the categories above')
on conflict (label) do nothing;