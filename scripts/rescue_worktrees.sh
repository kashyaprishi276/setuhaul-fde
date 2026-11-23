#!/usr/bin/env bash
# Rescue unpushed agent work when a Claude usage limit runs out mid-task. No Claude needed.
#
#   scripts/rescue_worktrees.sh            # show what each agent worktree has that isn't on GitHub
#   scripts/rescue_worktrees.sh --push     # commit it and push to wip/<branch> for the next shift
#
# It never touches the agent's own branch on GitHub: rescued work goes to a separate
# `wip/<branch>` branch, because it may not pass the tests yet. The next person merges or
# cherry-picks from there.
set -euo pipefail

push=false
[[ "${1:-}" == "--push" ]] && push=true

repo_root="$(git rev-parse --show-toplevel)"
found=false

while read -r path; do
  [[ "$path" == "$repo_root/.claude/worktrees/"* ]] || continue
  found=true
  branch="$(git -C "$path" rev-parse --abbrev-ref HEAD)"
  changes="$(git -C "$path" status --porcelain | wc -l | tr -d ' ')"
  git -C "$path" fetch -q origin "$branch" 2>/dev/null || true
  ahead="$(git -C "$path" rev-list --count "origin/$branch..HEAD" 2>/dev/null || git -C "$path" rev-list --count HEAD)"
  echo "== $branch  ($path)"
  echo "   uncommitted files: $changes · local commits not on GitHub: $ahead"

  if $push && { [[ "$changes" != "0" ]] || [[ "$ahead" != "0" ]]; }; then
    if [[ "$changes" != "0" ]]; then
      git -C "$path" add -A
      git -C "$path" commit -q -m "WIP rescue: $branch stopped mid-task (usage limit); may not pass tests"
    fi
    git -C "$path" push -q origin "HEAD:refs/heads/wip/$branch"
    echo "   pushed to wip/$branch"
  fi
done < <(git worktree list --porcelain | awk '/^worktree /{print $2}')

$found || echo "No agent worktrees under .claude/worktrees/."
$push || echo "(dry run: add --push to commit and push to wip/<branch>)"
