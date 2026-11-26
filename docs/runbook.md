# Runbook: integration, real-model checks, deployment, demo day

Step-by-step for whoever is on shift. Each step ends with a check. Do them in order.

## 1. Integrate Track A and Track B (Thu)

```sh
git fetch --all && git checkout main && git pull
git checkout -b integrate
git merge --no-ff origin/track-a-capacity   # merge A first: B's fakes stand in for A's code
git merge --no-ff origin/track-b-conversation
```

**Expected conflicts, and how to resolve them**
- `docs/decision-register.md`: each track edited different decisions (A: 3–7, 13, D3/D4/D9–D11;
  B: 1, 2, 9, 10–12, D1/D7/D8). Keep both sides' text.
- `Makefile`: A wired `integrity`, B wired `scenarios`/`demo`. Keep both.
- `requirements.txt` / README library table: B adds `pyyaml`. Keep it.
- Anything in `contracts.py` or `001_capacity.sql` is a red flag: both are frozen. Read both
  tracks' final reports before choosing a side.

**Then**
1. In Track B's tests, keep the fakes in the *unit* tests (they test B's logic alone). But the
   end-to-end scenario tests must now **run, not skip**. Remove the "Track A not merged" skip.
2. `make test && make lint && make integrity && make scenarios`.
3. Fix whatever breaks at the seam. It's usually a return-value assumption: check B's final report
   for "assumptions about repo/domain/capacity".
4. Add the two measures that need the domain to `src/setuhaul/evaluation/metrics.py`:
   - **options later found infeasible:** for every booking the service confirmed (appointments
     with `booking_source = 'DRIVER_CHAT'`), re-run `feasibility.evaluate_options` at its
     confirm time. The count of non-FEASIBLE must be 0.
   - **priority-policy violations:** a scarce reefer/heavy slot booked by a truck that had a
     FEASIBLE standard option at that moment. Must be 0.
5. Write `eval/results/metrics.json` from the scenario run (`metrics.report` on the scenario DB).
6. Merge `integrate` into `main` with `--ff-only` and push. Update STATUS.md (deliverables 3, 4
   and 5), and fill the ⏳ cells in `docs/client-readout.md`.

**Check:** all green; `eval/results/{integrity,metrics,baseline}.json` committed.

## 2. Real-model checks (needs `ANTHROPIC_API_KEY` in `.env`; costs money)

```sh
make test-llm                                          # a few real calls through AnthropicLLM
PYTHONPATH=src .venv/bin/python -m setuhaul.evaluation.extraction   # 36 calls → eval/results/multilingual.json
make demo                                              # scenarios against the real model, transcripts recorded
```

**Check:**
- No reply-check failures in the demo transcripts.
- Extraction accuracy is reported per language. If a field is weak (e.g. Hindi time words), fix
  the extraction prompt, then re-run **once**. Don't tune against the test set forever.
- Commit `eval/results/multilingual.json` and the demo transcripts.

Rough cost: about 3 calls per driver message on `claude-opus-5-5`; the whole step is a few dollars.

## 3. Deploy (Fly.io, decision D16)

```sh
brew install flyctl && fly auth login          # once, in a browser
fly apps create setuhaul-fde-demo              # once
fly secrets set ANTHROPIC_API_KEY=<OpenRouter key> SETUHAUL_DEMO_PASSCODE=<passcode> -a setuhaul-fde-demo
fly deploy --ha=false                          # ONE machine: never scale above 1
fly status && curl https://setuhaul-fde-demo.fly.dev/healthz
```
Then run the smoke tests in step 4 below on `https://setuhaul-fde-demo.fly.dev`.

**Deploying from another laptop (Rishi):** Aakash gives you a deploy token for this app only
(`fly tokens create deploy -a setuhaul-fde-demo --expiry 168h`, sent privately, never committed).
`brew install flyctl`, then `export FLY_API_TOKEN='FlyV1 …'`, then `fly status -a setuhaul-fde-demo`
(expect 1 machine `started`). To deploy: `git pull && make test && make lint && fly deploy --ha=false`.
Logs: `fly logs -a setuhaul-fde-demo`. Revoke after the demo: `fly tokens list` / `fly tokens revoke <id>`.

### Alternative: Render

1. Render dashboard → **New → Blueprint** → connect `kashyaprishi276/setuhaul-fde` → it reads
   `render.yaml`.
2. Set the secrets when asked: `ANTHROPIC_API_KEY` = **the OpenRouter key** (`sk-or-…`, decision
   D13; `render.yaml` already sets `ANTHROPIC_BASE_URL`, `SETUHAUL_LLM_PROVIDER=openrouter` and the
   model id), and `SETUHAUL_DEMO_PASSCODE` (pick something to share with the mentors). Don't set
   `ANTHROPIC_AUTH_TOKEN`.
   Before deploying, the image can be checked locally (done 2026-11-24 with OrbStack):
   `docker build -t setuhaul-demo:local . && docker run -p 18000:10000 -e PORT=10000
   -e SETUHAUL_DEMO_PASSCODE=x --env-file .env setuhaul-demo:local`.
3. Deploy, then open `https://<service>.onrender.com/healthz` → `{"ok": true, "now": "2026-08-04T10:15…"}`.
4. Smoke test:
   - **Two-tab race:** open `/docks` plus two Driver tabs side by side, `/driver?driver=DRV006`
     (SHP1006) and `/driver?driver=DRV013` (SHP1013). Use the assistant's "Reaching Jaipur by …"
     quick reply in both (it is built from the clock), pick the same slot in both and say YES.
     Docks shows **one** booking, and the other driver gets a reason and new options.
     (Stage was removed in round 4, D24; `/chat` and `/board` redirect to `/driver` and `/docks`.)
   - **L6 escalation:** "Reset demo", then as DRV015 (SHP1015): *"Evening traffic. ETA 6:30. Can
     the reefer unload tonight?"*. You get an urgent hand-off on the board's escalation panel.
     The demo clock starts at 10:15, so the evening case is clearest in the recorded scenario run.
5. Note the URL in STATUS.md. Share the passcode with the team out of band. Don't commit it, even
   to the private repo.

**Check:** both smoke tests pass on the live URL. Record a screen capture of the two-tab race as a
backup for the presentation.

## 4. Demo day (Sat)

- Warm the service (open `/healthz`) 10 minutes before. Press "Reset demo" on `/docks`.
  Projector: two `/driver` tabs side by side (DRV006 and DRV013) for the race; `/docks` in a third.
- Order: problem (audit top 4) → architecture (code decides, the LLM words) → **live two-tab race**
  → integrity numbers → scenario metrics vs baseline → scheduler comparison → multilingual
  accuracy → readout asks (U-questions) → roadmap.
- Backup: the recorded race, `eval/results/*.json`, the scenario transcripts.
