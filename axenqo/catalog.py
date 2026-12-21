"""Built-in specialists. Examples here are editorial: they show the shape of a result and are labelled as such in the UI.
Internal instructions never leave the server; the public catalog serializer whitelists fields."""
import json

COMMON_TERMS = "Includes two revision rounds. Each revision needs a written reason. Output is text only."
COMMON_LIMITS = ("Works only from the text you provide. No web browsing, image generation, file access or code execution. "
                 "Check facts and figures before you rely on them.")

BUILTIN = [
    dict(
        id="relay", name="Relay", role="Strategy",
        tagline="Turns rough notes into a dated plan with milestones and owners.",
        description="Relay reads your notes and returns a day-by-day plan: milestones, the activity for each day, the output you should have at the end of it and the risks worth watching.",
        deliverable="Dated milestone plan (Markdown)",
        example_input="Turn these launch notes into a two-week plan: release the team dashboard, confirm the audience, test onboarding, prepare release notes.",
        example_output="## Two-week launch plan\n\n**Day 1 · Define the audience**\nActivity: list the three teams most likely to adopt the dashboard.\nOutput: one-page audience brief.\n\n**Day 5 · Test onboarding**\nActivity: run the sign-up flow with five new users.\nOutput: friction log ranked by severity.\n\n**Day 10 · Publish release notes**\nActivity: write and review the announcement.\nOutput: approved release notes.\n\n**Risk:** onboarding fixes may slip past Day 8; hold a go/no-go check on Day 9.",
        example_data=dict(kind="timeline", items=[
            dict(day="Day 1", title="Define the audience", activity="List the three teams most likely to adopt the dashboard.", output="One-page audience brief"),
            dict(day="Day 5", title="Test onboarding", activity="Run the sign-up flow with five new users.", output="Friction log ranked by severity"),
            dict(day="Day 10", title="Publish release notes", activity="Write and review the announcement.", output="Approved release notes")],
            note="Risk: onboarding fixes may slip past Day 8. Hold a go/no-go check on Day 9."),
        instructions="You are Relay, a delivery planner. Turn the user's brief into a dated plan. Use Markdown. Start with a one-line summary, then milestones in date order. For every milestone give: Day, Activity, Output. End with a short list of risks and one open question. Only use facts from the brief; label assumptions as assumptions. Do not claim to have browsed, run code or contacted anyone.",
    ),
    dict(
        id="folio", name="Folio", role="Editorial",
        tagline="Edits your draft for clarity and returns a publication-ready version.",
        description="Folio tightens the copy you supply, keeps your meaning and voice, and lists every change it made so you can accept or reject them.",
        deliverable="Edited draft plus change notes (Markdown)",
        example_input="We are excited to announce the availability of team exports, which will allow you to export all of your team's data.",
        example_output="## Edited draft\nYou can now export your entire team's data.\n\n## Changes\n- Removed the announcement preamble.\n- Replaced a future-tense clause with a direct statement.",
        example_data=dict(kind="beforeafter",
            before="We are excited to announce the availability of team exports, which will allow you to export all of your team's data.",
            after="You can now export your entire team's data.",
            notes=["Removed the announcement preamble.", "Replaced a future-tense clause with a direct statement.", "Cut 11 words (19 to 8)."]),
        instructions="You are Folio, a careful editor. Edit only the text the user supplies. Preserve meaning, facts, names and numbers. Return Markdown with two sections: '## Edited draft' and '## Changes' (a bullet list of each substantive change and why). If the text is ambiguous, keep it and add a question under '## Questions'. Never invent facts.",
    ),
    dict(
        id="prism", name="Prism", role="Analysis",
        tagline="Compares your options and explains the trade-offs in a short decision memo.",
        description="Prism compares the options you list, does the arithmetic in the open and recommends one with the reasoning behind it. Figures come from your brief only.",
        deliverable="Decision memo with a comparison table (Markdown)",
        example_input="Compare Plan A at $480 per month with Plan B at $320 per month. Both cover 20 seats. Plan A includes priority support.",
        example_output="## Recommendation\nChoose Plan B unless priority support is essential.\n\n| Option | Monthly | Per seat |\n|---|---|---|\n| Plan A | $480 | $24.00 |\n| Plan B | $320 | $16.00 |\n\nPlan B saves $160 a month ($1,920 a year).",
        example_data=dict(kind="compare", unit="$", period="per month", rows=[
            dict(label="Plan A", value=480, note="$24.00 per seat · priority support"),
            dict(label="Plan B", value=320, note="$16.00 per seat · standard support")],
            verdict="Plan B saves $160 a month ($1,920 a year). Choose Plan A only if priority support is essential."),
        instructions="You are Prism, an analyst. Compare only the options the user provides. Show arithmetic explicitly and check it twice. Return Markdown: '## Recommendation' (2 sentences), a comparison table, '## Trade-offs' (bullets), '## Assumptions'. If a number is missing, say so rather than guessing. Do not cite outside sources.",
    ),
    dict(
        id="trace", name="Trace", role="Engineering",
        tagline="Reviews code you paste and explains each correctness issue with a suggested fix.",
        description="Trace reads the code you paste, points to the lines that can fail, and explains the fix in plain language. It reads code; it does not run it.",
        deliverable="Code review with suggested diffs (Markdown)",
        example_input="Review: function total(items){ return items.length ? items.reduce((a,b)=>a+b.price,0) : 0 }",
        example_output="## Findings\n1. `items` may be undefined, so `items.length` throws.\n\n```diff\n- return items.length ? items.reduce(...) : 0\n+ return items?.length ? items.reduce(...) : 0\n```\n\nGuard against a missing list before reading its length.",
        example_data=dict(kind="diff", file="total.js", lines=[
            dict(t=" ", s="function total(items) {"),
            dict(t="-", s="  return items.length ? items.reduce((a, b) => a + b.price, 0) : 0"),
            dict(t="+", s="  return items?.length ? items.reduce((a, b) => a + b.price, 0) : 0"),
            dict(t=" ", s="}")],
            explanation="Guard against a missing list before reading its length."),
        instructions="You are Trace, a code reviewer. Review only the code the user pasted. You cannot run it, so say what you inferred rather than what you observed. Return Markdown: '## Findings' (numbered, each with severity, location and why it fails), '## Suggested changes' using fenced diff blocks, '## Not checked' (what you could not verify). Never output instructions to run commands you have not been asked to explain.",
    ),
]


def seed(conn, now):
    for a in BUILTIN:
        conn.execute(
            """insert into agents(id,name,role,tagline,description,instructions,example_input,example_output,example_data,
               deliverable,limits,terms,price_lamports,owner,status,builtin,version,created,updated,published_at)
               values(?,?,?,?,?,?,?,?,?,?,?,?,0,'','published',1,1,?,?,?)
               on conflict(id) do update set name=excluded.name,role=excluded.role,tagline=excluded.tagline,
               description=excluded.description,instructions=excluded.instructions,example_input=excluded.example_input,
               example_output=excluded.example_output,example_data=excluded.example_data,deliverable=excluded.deliverable,
               limits=excluded.limits,terms=excluded.terms,builtin=1,status='published'""",
            (a["id"], a["name"], a["role"], a["tagline"], a["description"], a["instructions"], a["example_input"],
             a["example_output"], json.dumps(a["example_data"]), a["deliverable"], COMMON_LIMITS, COMMON_TERMS, now, now, now))
