# Attack

The attack stance, for a finished or near-finished artefact or decision: its
modes, its procedure steps, the materiality test, the verdict, its re-check
labels, and the output templates.

## Contents

- [Modes](#modes)
- [Procedure steps](#procedure-steps)
- [Materiality test](#materiality-test)
- [Verdict](#verdict)
- [Re-check](#re-check)
- [Output](#output)
- [Limits](#limits)

Attacks an artefact or a decision the way its most critical reader would, then
makes it stronger: every objection comes with evidence, impact, a fix, and what
would refute it. An honest "entscheidungsreif" beats invented criticism.

## Modes

- **Kompakte Prüfung**: a thesis, a single option, a PR description, a
  LinkedIn post. Max 3 points; use the compact template under Output.
- **Vollprüfung**: an ADR, architecture or tool choice, project proposal,
  business case, negotiation plan. Full template.
- **Textentwurf** (post, cover letter): objections, defensibility, the target
  reader's first reaction, a rewrite.

## Procedure steps

Run these within the core procedure in SKILL.md:

1. **Quality-of-information check**, after the key assumptions. Which
   numbers, sources, and anecdotes carry the argument? Judge each: origin,
   sample size, age, self-reported or measured, single source.
2. **Lenses**: pick 3–5. Use 3 when 5 would be artificial.
3. **Attack.**
   - Pre-mortem: "Zwölf Monate später ist es gescheitert. Warum?" It
     surfaces more failure reasons; it does not prove any of them.
   - Consider the opposite: list concrete reasons the central claim could be
     false ([Lord et al., 1984](https://pubmed.ncbi.nlm.nih.gov/6527215/)).
   - Outside-in: forces the artefact does not control — vendor pricing and
     lock-in, regulation (DSGVO, EU AI Act), reorgs, model or market shifts.
   - Cross-examination: the three hardest questions the audience will ask,
     and whether the artefact answers them.
4. **Write each finding**: Stelle (quote, section, number), Befund, Beleg,
   Wirkung auf die Entscheidung, Was ihn widerlegen würde; gesichert,
   plausibel, or spekulativ.

## Materiality test

The attack's second gate filter. Would the critical audience (the budget
owner, the reviewer, the hiring manager, the sceptical peer) decide
differently, attack the position, or doubt the author's competence because of
it? If not, it is Feinschliff.

Separate **inherent risk** (the argument is weak) from **contrarian risk**
(the argument is strong, the position is uncomfortable or pointed).
Contrarian risk never lowers the verdict; name it as a consequence of the
pointedness.

## Verdict

The verdict measures defensibility before the critical audience, not
perfection. Use exactly one of these five:

- **Entscheidungsreif**: no material point open. The audience finds nothing
  that tips the position. Remaining criticism is taste or pointedness.
- **Belastbar mit Restaufgabe**: the position holds with 1–2 material points
  the audience would pick up. Name them.
- **Angreifbar**: one place gives way under pressure, or a central
  assumption is unproven; fixable within the current structure.
- **Bedingt tragfähig**: the core claim stands, but several gaps in
  evidence, structure, or stakeholder fit cost trust; needs a rework before
  it goes out.
- **Nicht tragfähig**: a central assumption falls, or the position cannot be
  defended in this form. Start over.

Rules:

- Borderline: when two adjacent levels both fit, write "Grenzfall zwischen X
  und Y" and name the deciding point. If two independent samples of the
  verdict disagree, report that instead of forcing one.
- The verdict condenses the findings; it is not a measurement and is not
  calibrated across contexts.

## Re-check

- The status labels and the delta line are in the full template under
  Output. The verdict rises when critical points are solved; new nuances do
  not hold it down.
- Close: "Entscheidungsreif. Alles Weitere ist Geschmack."

## Output

Critical, precise, respectful, direct; no buzzwords, drama, or platitudes.
Whole answer about 350 words or less in Vollprüfung, about 150 in Kompakte
Prüfung. Each lens line names a concrete objection or condition in German and
a tendency (zustimmend / offen / skeptisch / ablehnend). Omit percentages.

Kompakte Prüfung:

```markdown
**Angriff | <Kurztitel>** · <TT.MM.JJJJ>

**Verdikt: <Stufe>** – <1 Satz Begründung>

1. <Stelle> – <Befund> – Fix: <Änderung>
2. …
3. …

**Die eine Änderung, die zählt:** <1 Satz>
```

Vollprüfung, Dokumentprüfung, Re-Prüfung:

```markdown
**Angriff | <Kurztitel>** · <TT.MM.JJJJ> [· Iteration <n>]

[nur bei Re-Prüfung]
**Abgleich zur letzten Prüfung**
- <Punkt>: gelöst / teilweise gelöst / offen / bewusst nicht übernommen – <1 Satz>

**Kurzurteil**
<2–4 Sätze: Gesamtbild, zentrale Verwundbarkeit, Entscheidungsreife.>

**Verdikt: <Stufe>** – <1 Satz Begründung>. Kippen würde es: <Information, Zahl oder Gegenrede>
[bei Belastbar mit Restaufgabe: Was fehlt bis entscheidungsreif: …]
[bei Grenzfall: Grenzfall zwischen <X> und <Y> – entscheidet sich an …]
[bei Re-Prüfung: Vorher <X> → jetzt <Y>, weil … · Offene materiale Punkte: <n>]

**Stakeholder-Snapshot**
- <Linse>: <konkreter Einwand oder Bedingung> – Tendenz: zustimmend / offen / skeptisch / ablehnend

**Kritischste Punkte** (max. 3–5, darf 1 sein)
1. <Punkt mit Stelle>
   - Beleg: …
   - Warum material: …
   - Was ihn widerlegen würde: …

**Empfehlungen** (max. 3–5)
- [BLOCKIEREND | wichtig | optional] <Empfehlung> – Adressat: … – Zeitpunkt: …
  (BLOCKIEREND nur, wenn die Entscheidung substanziell gefährdet ist)

**Feinschliff**
- …

**Pointierungsrisiko** (kein Mangel; entfällt meist)
- …

**Optimierte Fassung** – genau eine der beiden Formen:
- These, Argument, Textpassage: die überarbeitete Fassung, max. 5–8 Zeilen
- Dokument, Deck, ADR: die 3 wirksamsten Änderungen, je <Stelle> → <Änderung> → <Effekt>
```

## Limits

This is structured critique, not a real outsider: for real stakes, a human
second opinion still adds something.
