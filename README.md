# kanarion_data

Game database of Kanarion Online (source of truth). Rules for contributors and agents: `AGENTS.md` / `CLAUDE.md` (content hash, validation scripts, changelog).

###### Release pipeline: `draft/<description>` -> `rc/X.Y.Z` -> `release/X.Y.Z`

Several developers (and their agents) ship Kanarion. The same rules hold in the backend (`kanarion_back`), data (`kanarion_data`), client (`Mmobile_godot`) and `kanarion-protocole` repos, and on the production server (`/home/kanarion/prod-tools/RELEASE_PIPELINE.md`). One version number covers the whole game.

**See where things stand first** (read-only, run it before creating any branch):

```bash
tools/release_state.sh    # in kanarion_back; latest release/* per repo, waiting rc/*, drafts, what players get, next free number
```

| Stage | Branch | Meaning |
|---|---|---|
| 1. Work | `draft/<short-description>` | Work in progress, no version number (e.g. `draft/loot-rework`). Never deployed. |
| 2. Queued | `rc/X.Y.Z` | Version number **reserved**, rebased on the previous version, tested, waiting its turn. |
| 3. Deploying / deployed | `release/X.Y.Z` | Going to production now, or already live. |

**1. Work.** `git fetch origin --prune && git switch -c draft/<short-description> origin/main` (this repo: `origin/master`). Push it whenever you like so others see it.

**2. Queue it (reserve the number).** When the work is ready:
- `git fetch origin --prune`, then run `tools/release_state.sh`: the next free number counts every `release/*` AND `rc/*` of the four repos.
- Rebase the draft on the LATEST version, even one still deploying: `git rebase origin/release/<latest>` (or `origin/main` if it already has it). Rebuild, run the tests.
- `git switch -c rc/X.Y.Z && git push -u origin rc/X.Y.Z` in every repo the version changes. The push is the reservation: if it is refused, the number is taken; use the next one.
- Add the version's changelog entry (data repo, `_meta/changelog.json`) on `rc/X.Y.Z`.

**3. Deploy, one version at a time, in number order.** Only when the previous version has LANDED (its `release/*` is on `main` / `master`, the server deploy is done, players get it: `tools/release_state.sh` shows no `WAIT` and no `DEPLOYING` line):
- `git fetch origin --prune && git rebase origin/main` (this repo: `origin/master`) on `rc/X.Y.Z`, rebuild, run the tests again.
- `git switch -c release/X.Y.Z && git push -u origin release/X.Y.Z` (same commits as the rc), fast-forward `main` / `master` to it, deploy (server: `deploy2.sh`; client: web and Android packs).
- Then delete `rc/X.Y.Z` and the drafts it contains: `git push origin --delete rc/X.Y.Z draft/<...>`.

**Rules**
- Never deploy from `draft/*` or `rc/*`. A `release/*` exists only for a version that is deployed or being deployed: the latest `release/*` is read as the version in production.
- Never push unrelated work to `main` / `master` while a version is landing; queue it as an `rc/*` instead.
- Never force-push or reuse a `rc/*` or `release/*` branch. A server-only fix of a version already out takes `.1` (`0.23.40.1`).
- Two rcs waiting: the lower number deploys first; the higher one rebases on it after it lands.
- An rc that will not ship anymore: delete it and say so; its number is not reused (the next rc takes the following one).

**Chain runner.** Step 3 is automated by `tools/release_chain.sh` in kanarion_back (`--dry-run`, `--once`, `--wait`; README there, "Release chain runner"): it releases the waiting `rc/*` one after another, in number order, each once the previous one has landed (rebase, tests, client web and Android packs, `deploy2.sh` when the backend changed, checks), and stops for a human on any conflict, failing test or failed check. Run only on its owner's go.

# e.g. draft/loot-rework, draft/mobile-quests, draft/fix-dargo-skip
```

A draft is never deployed. Push it whenever you like (`git push -u origin draft/<short-description>`) so others can see it.

**2. When it is about to be deployed: pull, rebase, re-test.**

```bash
git fetch origin --prune
git rebase origin/master        # resolve conflicts, keep the other developers' work; regenerate content_hash
# rebuild and run the tests on the rebased result
```

**3. Find the next version number, across all the repos.** It is the highest `release/*` in any of the four repos, plus one (`0.23.42` -> `0.23.43`; a server-only fix of a version already out takes `.1`: `0.23.40.1`).

```bash
for r in kanarion_back kanarion_data Mmobile_godot protocol; do   # adjust to your local clone paths
  git -C ../$r fetch -q origin --prune
  git -C ../$r branch -r --list 'origin/release/*' --sort=-version:refname | head -1
done
```

**4. Claim the number by pushing `release/X.Y.Z` right away, in every repo that changes.** The push is the lock: if a colleague already pushed that number, git refuses (the branch exists). Then take the next number and push again. Never reuse or force-push a `release/*` branch.

```bash
git switch -c release/X.Y.Z
git push -u origin release/X.Y.Z    # refused = number already taken: use the next one
```

**5. Deploy, then clean up.** Fast-forward `master` to `release/X.Y.Z`, deploy, then delete the draft (`git push origin --delete draft/<short-description>`).

Rules:
- `release/X.Y.Z` exists only for a version that is deployed (or being deployed right now): the latest `release/*` is read as the version in production.
- Never deploy from a `draft/*` branch, and never push a `release/*` that is not going to production.
- One version number for the whole game: the backend, data, client and protocol branches of a version share it.
