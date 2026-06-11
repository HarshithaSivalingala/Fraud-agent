# Demo script + submission checklist

A judge watches ~3 minutes and grades whether they saw **the loop close**. The
whole project rides on five beats landing cleanly. The single most important
frame is **the metric recovering in beat 5** — if you nail only one thing, nail
that.

---

## Before you record

- Open the demo full-screen: `web/index.html` (or your hosted URL).
- Have the **agent activity feed** and the **chart** both visible at once.
- Do a dry run so you know the timing: drift hits a few seconds after you press
  **Start**, the recommendation card appears, you click **Approve**, the line
  recovers. Record the second take.
- Two traps to avoid:
  - **Don't fake the drift.** It emerges from a shifted input stream (a
    card-testing burst), not a switch. Say this out loud.
  - **Don't let investigation be a spinner.** Read the hypothesis on screen so
    the judge sees the agent *reasoning*, not waiting.

---

## The 3-minute script

**[0:00–0:25] — The problem (talk over a calm dashboard).**
> "Fraud models quietly decay — concept drift. The catch is a feedback delay:
> you don't learn an approval was fraud until a chargeback weeks later. By then
> the damage is done. Sentinel watches the agent's *own* behavior so it catches
> the problem early, instead of waiting for the chargeback."

Press **Start live stream**. Metric sits flat in the normal band.

**[0:25–0:45] — Beat 1: drift appears.**
> "I'm not flipping a 'drift' switch. The transaction stream shifts — a
> card-testing burst concentrated on one merchant category — and the decision
> agent starts misbehaving on its own."

Point at the decline-rate line beginning to climb and the transaction ticker
filling with small Electronics charges.

**[0:45–1:15] — Beat 2: Arize catches it.**
> "The monitor reads a leading signal through the **Arize MCP** — decline rate
> and confidence — *before any chargeback would exist*. This is where Arize
> earns its keep: observability of the agent's behavior, not the model's
> accuracy weeks later."

Read the **Monitor · Arize** event aloud as it appears.

**[1:15–1:50] — Beat 3: agents investigate (the differentiator).**
> "Now it reasons. Watch the hypothesis form: the declines are concentrated in
> *one* category, the amounts are clustered under five dollars, confidence
> dropped. That's the signature of a card-testing attack — not broad model
> drift. It says so, on screen, with its evidence."

Let the **Investigate · Gemini** block sit on screen long enough to read.

**[1:50–2:15] — Beat 4: recommend.**
> "It doesn't just say 'something's wrong.' It proposes a *specific* change —
> tighten the threshold for this one category and route the segment to review —
> with a predicted effect. And it stops there."

Show the recommendation card with the concrete `0.55 → 0.35` change.

**[2:15–2:50] — Beat 5: human approves → RECOVERY (the closing argument).**
> "Nothing changes without a human. One click."

Click **Approve**. Then **stop talking for a beat** and let the line visibly
come back into the green band and the "Loop closed" banner appear.
> "The agent caught the attack early, diagnosed it, recommended the fix, and a
> human approved it. No chargeback was ever needed. That's the loop closing."

**[2:50–3:00] — Close.**
> "Multi-agent, finance, high-stakes, with a human in control — built on Gemini
> 3, Agent Builder, and the Arize MCP."

---

## "Isn't this just monitoring?" — the one-liner

> "Monitoring tells a human to go look. Sentinel does the looking and takes the
> protective action within guardrails, then asks approval only for the
> consequential change. The action-taking is the difference."

## "A spike could be real fraud, not drift" — the one-liner

> "Right — so it doesn't auto-decide. It detects the anomaly, forms a hypothesis
> about the cause, and hands the human a *diagnosed* decision, weeks earlier
> than a chargeback would."

---

## Submission checklist (the hard requirements)

- [ ] **Live URL** is up and loads (hosted `web/index.html`).
- [ ] **Public GitHub repo**, and **"MIT License" shows in the About panel**.
- [ ] **~3-min demo video** showing all five beats, recovery included.
- [ ] **Devpost form** submitted with the **correct track** selected.
- [ ] README has the live URL and video link filled in.
- [ ] (If going live) Arize + Gemini connections verified
      (`--check-arize --check-gemini`).

## The critical path (do in order, time-box everything else)

1. Prove the Arize MCP connects.
2. Transaction stream with an injectable drift event. ✅ (built)
3. Build the guardian loop. ✅ (built)
4. Build the minimal demo surface. ✅ (built)
5. Record the demo.

> The two things most likely to sink the project: the Arize connection silently
> not working, and running out of time to record a clean demo because the fraud
> model got over-built. Front-load the Arize test; the fraud model is the
> patient, not the product — leave it simple.
