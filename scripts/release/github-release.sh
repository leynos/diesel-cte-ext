#!/usr/bin/env bash
# Create the GitHub release for a tag and attach the published crates.
#
# The release stays a draft until its assets are attached, and running this
# again completes a draft or leaves a public release alone, so a failed run can
# be repeated.

set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "usage: github-release.sh <tag> <candidate-directory>" >&2
    exit 2
fi
tag=$1
candidate=$2

# SemVer marks a pre-release with a hyphen after the version core.
prerelease=()
if [[ $tag == *-* ]]; then
    prerelease=(--prerelease)
fi

# A failed tag lookup can look like absence. Require every page, including
# drafts visible to the release writer, before deciding whether to create.
pages=$(gh api 'repos/{owner}/{repo}/releases?per_page=100' --paginate --slurp)
state=$(jq -er --arg tag "$tag" '
    if type == "array" and length > 0 and all(.[]; type == "array")
        and all(.[][]; (.tag_name | type) == "string" and (.draft | type) == "boolean")
    then [.[][] | select(.tag_name == $tag) | .draft]
    else error("Unexpected release state") end
    | if . == [] then "absent"
      elif . == [false] then "public"
      elif . == [true] then "draft"
      else error("Unexpected release state") end
' <<< "$pages")
if [[ $state == public ]]; then
    echo "github release: $tag is already public"
    exit 0
fi
if [[ $state == absent ]]; then
    notes=(--generate-notes)
    if [[ -f "docs/releases/$tag.md" ]]; then
        notes=(--notes-file "docs/releases/$tag.md")
    fi
    gh release create "$tag" --draft --verify-tag "${notes[@]}" \
        --title "$tag" "${prerelease[@]}"
fi

(
    cd "$candidate"
    sha256sum -- *.crate >SHA256SUMS
)
gh release upload "$tag" --clobber "$candidate"/*.crate "$candidate/SHA256SUMS" "$candidate/candidate.json"
gh release edit "$tag" --draft=false
echo "github release: $tag is public"
