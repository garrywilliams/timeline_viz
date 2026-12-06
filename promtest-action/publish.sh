#!/usr/bin/env bash
# Push the rendered images to the images branch and post or update the sticky
# pull request comment. Called by action.yml; reads its settings from the
# environment (see the step's env block).
set -euo pipefail

MARKER="<!-- timelineviz:promtest-diagrams -->"

summary() { cat "$REPORT" >> "$GITHUB_STEP_SUMMARY"; }

if [ "$FORK" = "true" ]; then
  # A fork's token cannot push or comment: the images go up as an artifact.
  echo "::notice::Pull request from a fork: images are attached to the run as an artifact, not posted."
  {
    echo "> Pull request from a fork: download the images from this run's **promtest-diagrams** artifact."
    echo
    sed 's/!\[\([^]]*\)\]([^)]*)/[\1] (in the artifact)/' "$REPORT"
  } >> "$GITHUB_STEP_SUMMARY"
  exit 0
fi

existing_comment() {
  gh api --paginate "repos/$REPO/issues/$PR_NUMBER/comments" \
    --jq ".[] | select(.body | startswith(\"$MARKER\")) | .id" | head -n 1
}

if [ "$FILES" = "0" ]; then
  echo "No promtool test files changed."
  summary
  # A comment from an earlier push may now be out of date: say so.
  if [ "$COMMENT" = "true" ] && id=$(existing_comment) && [ -n "$id" ]; then
    gh api --method PATCH "repos/$REPO/issues/comments/$id" -F body=@"$REPORT" >/dev/null
  fi
  exit 0
fi

# Push the images to the branch, creating it as an orphan the first time.
work="$RUNNER_TEMP/tlv-images-branch"
rm -rf "$work"
git init --quiet "$work"
cd "$work"
git config user.name "github-actions[bot]"
git config user.email "41898333+github-actions[bot]@users.noreply.github.com"
host="${SERVER_URL#https://}"
git remote add origin "https://x-access-token:${TOKEN}@${host}/${REPO}.git"
for attempt in 1 2 3 4 5; do
  if git fetch --quiet --depth=1 origin "$BRANCH" 2>/dev/null; then
    git checkout --quiet -B "$BRANCH" FETCH_HEAD
  else
    git checkout --quiet --orphan "$BRANCH"
    git rm -rfq . 2>/dev/null || true
    printf '# Promtest diagrams\n\nImages drawn by timelineviz for pull request comments. Safe to delete.\n' > README.md
    git add README.md
  fi
  mkdir -p "$DIR"
  cp "$OUT"/*.png "$OUT"/*.svg "$DIR"/ 2>/dev/null || true
  git add "$DIR"
  git commit --quiet -m "Promtest diagrams for #$PR_NUMBER ($DIR)" || { echo "Images already pushed."; break; }
  if git push --quiet origin "HEAD:$BRANCH"; then
    echo "Pushed images to $BRANCH/$DIR"
    break
  fi
  echo "Push rejected (attempt $attempt), retrying"
  git reset --quiet --hard
  sleep $((attempt * 2))
  if [ "$attempt" = 5 ]; then
    echo "::error::Could not push images to $BRANCH"
    exit 1
  fi
done
cd - >/dev/null

summary

if [ "$COMMENT" = "true" ]; then
  id=$(existing_comment || true)
  if [ -n "$id" ]; then
    gh api --method PATCH "repos/$REPO/issues/comments/$id" -F body=@"$REPORT" >/dev/null
    echo "Updated comment $id"
  else
    gh api --method POST "repos/$REPO/issues/$PR_NUMBER/comments" -F body=@"$REPORT" >/dev/null
    echo "Posted a comment"
  fi
fi
