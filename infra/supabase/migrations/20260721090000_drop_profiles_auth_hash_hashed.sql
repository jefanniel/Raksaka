-- Patch: profiles.auth_hash_hashed is now redundant.
--
-- Context: registration/login is delegated to Supabase Auth (GoTrue), with
-- the client-derived Auth Hash sent as the "password" value. GoTrue bcrypts
-- it internally and stores the result in auth.users.encrypted_password.
-- Keeping a second copy in profiles.auth_hash_hashed would be dead data,
-- nothing writes to it and nothing should ever read from it for verification.
--
-- profiles now only needs to carry KDF reconstruction material
-- (kdf_salt, kdf_params), not any password-adjacent value.

alter table profiles drop column if exists auth_hash_hashed;
