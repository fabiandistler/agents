# Handling change

How to change requirements that already exist: the baseline, finding the
entries a change affects, the change request on the Pflichtenheft track, the
direct edit on the story track, and code that changed before its
requirements. The Change mode opens this page; the change request's shape is
in [../assets/changes.md](../assets/changes.md).

## Contents

- [The baseline](#the-baseline)
- [Affected requirements](#affected-requirements)
- [Change requests](#change-requests)
- [The Nachtrag](#the-nachtrag)
- [Story track: direct edits](#story-track-direct-edits)
- [Code that changed first](#code-that-changed-first)
- [Source](#source)

## The baseline

**Problem:** once the client has agreed to the Pflichtenheft, an edit nobody
marks as a change reads like part of the agreement, and the Abnahme is then
checked against text the client never confirmed.

- The client's confirmation of the whole Pflichtenheft sets the **baseline**;
  [validation.md](validation.md) says how a confirmation is recorded. Record
  in the README's Baseline section who confirmed, the date, and the commit
  that holds the confirmed `pflichtenheft.md`. A diff of the Pflichtenheft
  against that commit then shows every change since:
  `git diff <commit> -- docs/requirements/pflichtenheft.md`.
- From then on, every change to an entry or to an assumption in chapter 5.1
  goes through a change request. Only a correction that changes no meaning,
  such as a typo, goes without one; when in doubt, it is a change.
- Before the baseline there is nothing to change against: edit the entries
  as in the Write mode, and an edited confirmed entry goes back to proposed.
- When the client confirms the whole Pflichtenheft again, for a new stage of
  the contract, record the new baseline the same way. Change request IDs run
  on.

## Affected requirements

**Problem:** a change to one entry quietly breaks the entries that rest on
it, and an estimate that misses them prices the change too low.

`Hängt ab von` / `Depends on` points from an entry to the entries and
assumptions it rests on. Start from the IDs the change touches and follow the
links both ways, on both tracks:

1. What the changed entry rests on: check each ID in its own `Hängt ab von`
   line against the new wording. One that no longer fits is affected.
2. What rests on the changed entry: search the requirements file for the ID
   and keep the entries whose `Hängt ab von` line names it. Each is affected
   until checked.
3. For each entry from step 2 that the change alters too, repeat step 2. An
   entry that stays as it is ends its chain.
4. An assumption is followed the same way: when it breaks, every entry that
   names it is affected. It lives in the README on the story track and in
   chapter 5.1 on the Pflichtenheft track.
5. List every affected ID with what happens to it: changed, new, dropped, or
   checked and unchanged. The unchanged ones stay in the list: they show
   that the change was traced, and their re-test belongs in the effort.

Links find only what someone linked. Ask the team which entries share an
interface, a data field or a screen with the changed one, and add the missing
`Hängt ab von` lines you find.

## Change requests

**Problem:** on a fixed-price contract, a change agreed in passing gets built
for free, and one nobody agreed to gets disputed at the Abnahme.

This applies on the Pflichtenheft track after the baseline. On an agile fixed
price, a story changes without a change request as long as it stays within
its epic's acceptance criteria;
[pflichtenheft.md](pflichtenheft.md#agile-fixed-price-epics-and-stories)
says when it does not.

1. Create `docs/requirements/changes.md` from
   [../assets/changes.md](../assets/changes.md) with the first change
   request; add each later one at the end, with the next free `CR-nnn`.
2. Cause and source: why the change is needed (a client request, a new
   regulation, a defect in the Pflichtenheft, an emergency code change), and
   who or what asked for it, as for a requirement's source.
3. Affected IDs: follow the links as in the previous section, and list each
   ID with what happens to it.
4. Draft the change in the entries. Edit each changed entry; give a new one
   the next free `REQ-nnn`. Set every entry the change request touches to
   proposed, a dropped one included, and put the change request first in its
   source, the old source after `vorher` / `previously`:
   `Quelle: CR-001; vorher Lastenheft Rechnungsportal, Version 1.0, Abschnitt 3.2`.
5. Effort or cost: estimate with the team and name the estimator; include
   the re-test of the affected entries. A change without extra effort still
   needs a decision, because it changes what is owed.
6. Decision: the client decides, through the person the contract or the
   README names; larger projects may use a change control board of client
   and contractor representatives. Until the user reports the decision with
   name and date, it stays `offen` / `open`, with an open question in the
   README naming who decides. Never record a decision on the agent's
   judgement; silence is no decision.
7. Apply the decision to the entries, then run the checker:
   - Accepted: changed and new entries become `bestätigt (<Name>, <Datum>)`
     with the decider's name and date; a dropped entry becomes `verworfen`.
   - Rejected: restore each changed entry to its wording and status before
     the change request (the git history holds them); entries it added
     become `verworfen` and keep their IDs.

A change request in German, after the template:

```markdown
### CR-001 Freigabegrenze 2 500 €

- Ursache: Die neue Zeichnungsrichtlinie des Kunden senkt die Freigabegrenze für Rechnungen.
- Quelle: Petra Lang (Kreditorenbuchhaltung), E-Mail vom 2027-01-12
- Änderung: Die Freigabegrenze in REQ-021 sinkt von 5 000,00 € auf 2 500,00 € brutto.
- Betroffen:
  - REQ-021: geändert
  - REQ-022: hängt ab von REQ-021; mehr Rechnungen lösen die Erinnerung aus, Wortlaut bleibt
  - A-002: REQ-021 hängt davon ab; gilt weiter
- Aufwand: 1 Personentag (Anpassung, Re-Test von REQ-021 und REQ-022), 950 €, geschätzt von Jonas Berg
- Entscheidung: offen
```

Until the decision, REQ-021 carries the new limit, its status is
`vorgeschlagen`, and its source starts with `CR-001`.

## The Nachtrag

**Problem:** a change request that is accepted but never reaches the contract
leaves the contractor building more than the fixed price pays for.

This is orientation, not legal advice; say so when you explain it, and
suggest someone qualified in contract law when a decision depends on it.

- Under a Werkvertrag (§ 631 BGB) the contractor owes the promised result
  and the client the agreed payment. The Pflichtenheft at its baseline says
  what that result is, so a change request that changes the result changes
  what both sides owe.
- Such a change is usually recorded as a Nachtrag, an amendment to the
  contract that states the change and its price. The change request, with
  its cause, affected IDs and effort, is what the Nachtrag is priced from;
  the skill writes no contract text.
- Many contracts set their own change procedure (form, deadlines, who
  signs). Whether work on an accepted change may start before the Nachtrag
  is signed depends on the contract: ask the user.
- The Abnahme (§ 640 BGB) checks the result against the agreed entries.
  Settle every open change request before it, so that each entry it checks
  is confirmed.

## Story track: direct edits

**Problem:** a formal change process slows every sprint, while an edit
nobody confirmed lets the requirements file drift from what the product owner
wants.

There is no baseline and no changes file on this track, whatever the size of
the change: the requirements file shows the current state, and git keeps its
history. The change reaches the sprint through the backlog, which the product
owner orders.

- Find the affected entries as described above.
- Edit each entry the change alters in `docs/requirements/requirements.md`.
  Put who asked for the change first in its source, the old source after
  `vorher` / `previously`, and add new entries with the next free `REQ-nnn`.
- Every edited entry is proposed until the product owner confirms it:
  `bestätigt (<Name>, <Datum>)` with the product owner's name and the day
  they agreed. When the user is the product owner, their agreement in the
  chat counts.
- Run the checker on the file.

## Code that changed first

**Problem:** a hotfix made under pressure changes what the system does, and
when nobody updates the requirements, the next reader trusts a document the
system no longer matches.

Never hold up the fix itself; the requirements follow in the same session.

- When the user mentions a hotfix, an incident fix or another emergency
  change, or the session shows code whose behaviour the requirements do not
  describe, remind the user to update the requirements now, while the
  change is fresh, and do it with them.
- Find the entries whose statement or acceptance the new behaviour
  contradicts or extends, then follow their links as described above.
- Story track: edit them as in the previous section; they stay proposed
  until the product owner confirms them.
- Pflichtenheft track after the baseline: record a change request after the
  fact, with the emergency as its cause and the commit or incident as its
  source. The decision stays open until the client decides; the fix changed
  the system, not the contract. If the client rejects it, the system now
  deviates from the Pflichtenheft: add an open question on how to bring the
  two together.
- If the session ends before this is done, make it the README's next step.

## Source

- IREB, *CPRE Foundation Level Syllabus* 3.3.0, sections 6.4 (baselines),
  6.6 (traceability) and 6.7 (handling change: a change control board in
  linear approaches, the product backlog and its owner in iterative ones),
  and its glossary entry on change requests; paraphrased.
  https://hub.ireb.org/media/pages/resources/cpre-foundation-level-syllabus/9c084b1cfd-1787039954/cpre_foundationlevel_syllabus_en_v.3.3.0.pdf
- Ian Sommerville, *Software Engineering*, chapter 4 (German edition): the
  change process (analyse the problem, analyse and cost the change,
  implement it) and the drift that follows when the system is changed before
  its requirements.
- § 631 and § 640 BGB, consolidated text of the Federal Ministry of Justice,
  for orientation only:
  https://www.gesetze-im-internet.de/bgb/__631.html,
  https://www.gesetze-im-internet.de/bgb/__640.html

As of 2026-12-10, the vocabulary follows the CPRE Foundation Level syllabus
3.3.0, and both BGB paragraphs were read in their consolidated version.
