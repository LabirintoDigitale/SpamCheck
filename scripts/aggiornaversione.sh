#!/usr/bin/env bash
# Release di SpamCheck, lanciata a mano invece del workflow GitHub.
# Incrementa la patch dell'ultimo tag v*, aggiorna manifest.json, committa, tagga,
# pubblica commit e tag su main e crea la release su GitHub con note automatiche.
# Se il tag esiste già si ferma. Con DRY_RUN=1 mostra cosa farebbe senza pubblicare.
set -euo pipefail
cd "$(dirname "$0")/.."
DRY_RUN="${DRY_RUN:-0}"

if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "Ci sono modifiche non committate: committa o annulla prima di fare la release." >&2
  exit 1
fi

git checkout -q main
git pull -q --ff-only origin main
git fetch -q --tags origin

LAST=$(git tag -l 'v*' --sort=-v:refname | head -n1)
if [ -z "$LAST" ]; then
  NEW="v0.1.0"
else
  IFS='.' read -r MA MI PA <<< "${LAST#v}"
  NEW="v${MA}.${MI}.$((PA + 1))"
fi
echo "Versione: ${LAST:-nessuna} -> $NEW"

if git rev-parse -q --verify "refs/tags/$NEW" >/dev/null; then
  echo "Il tag $NEW esiste già: release già fatta, non faccio nulla."
  exit 0
fi

MANIFEST="custom_components/spamcheck/manifest.json"
sed -i -E "s/\"version\": \"[^\"]*\"/\"version\": \"${NEW#v}\"/" "$MANIFEST"

git add "$MANIFEST"
if git diff --cached --quiet; then
  echo "manifest.json è già alla versione ${NEW#v}: non creo un commit."
else
  if [ "$DRY_RUN" = 1 ]; then echo "[dry-run] commit chore: release ${NEW} [skip ci]"; else
    git -c user.name="SpamCheck release" -c user.email="release@localhost" commit -q -m "chore: release ${NEW} [skip ci]"
  fi
fi

if [ "$DRY_RUN" = 1 ]; then
  echo "[dry-run] tag $NEW, push su main e del tag, gh release create $NEW"
  git reset -q -- "$MANIFEST"; git checkout -q -- "$MANIFEST"
  exit 0
fi

git tag "$NEW"
git push -q origin HEAD:main
git push -q origin "$NEW"
gh release create "$NEW" --title "$NEW" --generate-notes
echo "Release $NEW pubblicata."
