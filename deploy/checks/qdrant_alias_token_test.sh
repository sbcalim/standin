#!/usr/bin/env bash
# Throwaway test: do collection-scoped Qdrant tokens work through aliases?
# Run against a DISPOSABLE Qdrant instance with a throwaway admin key, never the real one.
#
# Needs: bash, curl, python3 with PyJWT (pip install pyjwt).
# Env:   QDRANT_ADMIN_KEY (required), QDRANT_URL (default http://127.0.0.1:16333)
set -u
URL="${QDRANT_URL:-http://127.0.0.1:16333}"
ADMIN="${QDRANT_ADMIN_KEY:?set QDRANT_ADMIN_KEY to the throwaway admin key}"
VEC='[0.1,0.2,0.3,0.4]'
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

# Admin call: adm METHOD PATH [JSON_BODY]
adm() {
  local m="$1" p="$2" b="${3:-}"
  if [ -n "$b" ]; then
    curl -s -X "$m" "$URL$p" -H "api-key: $ADMIN" -H 'content-type: application/json' -d "$b"
  else
    curl -s -X "$m" "$URL$p" -H "api-key: $ADMIN"
  fi
  echo
}

# Mint an HS256 token (valid 1 h) with a per-collection access list: mint '[{"collection":"x","access":"r"}]'
mint() {
  python3 - "$ADMIN" "$1" <<'PY'
import sys, time, json, jwt
admin, access = sys.argv[1], json.loads(sys.argv[2])
print(jwt.encode({"exp": int(time.time()) + 3600, "access": access}, admin, algorithm="HS256"))
PY
}

# Query probe: probe LABEL TOKEN COLLECTION_OR_ALIAS
probe() {
  local code
  code=$(curl -s -o "$TMP" -w '%{http_code}' -X POST "$URL/collections/$3/points/query" \
    -H "api-key: $2" -H 'content-type: application/json' \
    -d "{\"query\":$VEC,\"limit\":1,\"with_payload\":true}")
  printf '  %-46s HTTP %s  %s\n' "$1" "$code" "$(grep -o '"build":"[a-z_]*"' "$TMP" | head -1)"
}

matrix() {
  echo "== $1"
  probe "query via alias standin_public" "$2" standin_public
  probe "query via real name pub_a" "$2" pub_a
  probe "query via real name pub_b" "$2" pub_b
  probe "PRIVATE real name priv_a (must be 403)" "$2" priv_a
  probe "PRIVATE alias standin_private (must be 403)" "$2" standin_private
  local code
  code=$(curl -s -o /dev/null -w '%{http_code}' -X PUT "$URL/collections/pub_a/points?wait=true" \
    -H "api-key: $2" -H 'content-type: application/json' \
    -d '{"points":[{"id":99,"vector":[0.1,0.2,0.3,0.4],"payload":{"evil":true}}]}')
  printf '  %-46s HTTP %s\n' "WRITE attempt on pub_a (must be 403)" "$code"
  printf '  list collections as this token: %s\n' "$(curl -s "$URL/collections" -H "api-key: $2")"
}

echo "### Setup (admin key)"
for c in pub_a pub_b priv_a; do
  adm DELETE "/collections/$c" >/dev/null
  adm PUT "/collections/$c" '{"vectors":{"size":4,"distance":"Cosine"}}' >/dev/null
done
adm PUT '/collections/pub_a/points?wait=true'  "{\"points\":[{\"id\":1,\"vector\":$VEC,\"payload\":{\"build\":\"build_a\"}}]}" >/dev/null
adm PUT '/collections/pub_b/points?wait=true'  "{\"points\":[{\"id\":1,\"vector\":$VEC,\"payload\":{\"build\":\"build_b\"}}]}" >/dev/null
adm PUT '/collections/priv_a/points?wait=true' "{\"points\":[{\"id\":1,\"vector\":$VEC,\"payload\":{\"build\":\"PRIVATE\"}}]}" >/dev/null
adm POST /collections/aliases '{"actions":[{"create_alias":{"collection_name":"pub_a","alias_name":"standin_public"}},{"create_alias":{"collection_name":"priv_a","alias_name":"standin_private"}}]}'
echo "aliases now:"; adm GET /aliases

T1="$(mint '[{"collection":"pub_a","access":"r"}]')"
T2="$(mint '[{"collection":"standin_public","access":"r"}]')"
T3="$(mint '[{"collection":"pub_a","access":"r"},{"collection":"pub_b","access":"r"}]')"

echo; echo "### PHASE 1: standin_public -> pub_a"
matrix "T1 token scoped to REAL name pub_a" "$T1"
matrix "T2 token scoped to ALIAS name standin_public" "$T2"
matrix "T3 token scoped to REAL names pub_a + pub_b" "$T3"

echo; echo "### PHASE 2: atomically move standin_public -> pub_b"
adm POST /collections/aliases '{"actions":[{"delete_alias":{"alias_name":"standin_public"}},{"create_alias":{"collection_name":"pub_b","alias_name":"standin_public"}}]}'
matrix "T1 (pub_a only) after swap" "$T1"
matrix "T2 (alias name) after swap" "$T2"
matrix "T3 (pub_a + pub_b) after swap" "$T3"

echo; echo "### PHASE 3 (security): mistakenly point standin_public at the PRIVATE collection"
adm POST /collections/aliases '{"actions":[{"delete_alias":{"alias_name":"standin_public"}},{"create_alias":{"collection_name":"priv_a","alias_name":"standin_public"}}]}'
probe "T1 via standin_public -> priv_a (want 403)" "$T1" standin_public
probe "T2 via standin_public -> priv_a (want 403)" "$T2" standin_public
probe "T3 via standin_public -> priv_a (want 403)" "$T3" standin_public

echo; echo "### Cleanup"
for c in pub_a pub_b priv_a; do adm DELETE "/collections/$c" >/dev/null; done
echo done
