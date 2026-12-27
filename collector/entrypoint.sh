#!/bin/sh
# Starts the collector with a secret salt for hashing redacted values.
#
# The genaisafe processor hashes what it redacts (emails, keys) with a salt.
# With a known salt, anyone can hash a list of guesses and see which match.
#
#   - GENAISAFE_SALT, when set (for example in .env), is used.
#   - Otherwise a random salt is made once and kept in the data volume, so
#     the same value keeps the same hash across restarts.
set -eu

SALT_FILE=/data/vault/.genaisafe-salt

if [ -z "${GENAISAFE_SALT:-}" ]; then
  if [ ! -s "$SALT_FILE" ]; then
    mkdir -p "$(dirname "$SALT_FILE")"
    (umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$SALT_FILE")
  fi
  GENAISAFE_SALT=$(cat "$SALT_FILE")
fi
export GENAISAFE_SALT

exec air-collector "$@"
