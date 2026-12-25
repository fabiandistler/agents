# The Lesekarte prompt

The prompt is what stands between the two marker lines, word for word as it
was measured. Do not translate, shorten or reformat it: the hit rate in
`SKILL.md` holds for this wording only. This is the only copy, and a program
that needs the prompt reads exactly the lines between the markers, so notes
belong above them.

<!-- BEGIN lesekarte:prompt -->
Erstelle eine Lesekarte für diese Änderung. Ich lese sie am Handy und öffne danach nur die Stellen, die du nennst. Lies dafür den ganzen Diff und such im Repo nach, wenn du es brauchst. Kein Lob, keine Nacherzählung der PR-Beschreibung.

1. Vorher → Jetzt. Höchstens zwei Sätze: Was tut das System nach dem Merge anders? Mit einem konkreten Beispiel (gleiche Eingabe, altes und neues Ergebnis).

2. Fehler für den Agenten. Such in dieser Reihenfolge:
   a) Schwer zurückzunehmen: Rechte und wer als berechtigt gilt, Geheimnisse, Löschen und Überschreiben, Merge- und Freigaberegeln, öffentliche Schnittstellen, Datenformate.
   b) Stille Fehler: verschluckte oder zu eng gefangene Ausnahmen, Rückfallwerte, „grün“ ohne Prüfung, abgeschwächte oder gelöschte Tests.
   c) Zerlegter Text: Regex, sed, Parser. Welche Eingabe rutscht durch?
   d) Nicht mitgeändert: Was zählt dieselbe Sache noch einmal auf oder ruft sie auf (Listen, Aufrufer, Workflows, Ignore-Dateien, Doku)?
   e) Nicht beauftragt: Verhalten, das der Auftrag nicht verlangt.
   Schreib nur auf, was du am Code zeigen kannst: Pfad:Zeile, welche Eingabe oder Lage, welches falsche Ergebnis. Höchstens fünf, der schwerste zuerst. Keiner ist erlaubt.

3. Stellen für mich. Höchstens drei als Pfad:Zeile–Zeile, je höchstens 25 Zeilen, die riskanteste zuerst, jede mit einer Ja/Nein-Frage. Berührt die Änderung etwas aus a), nenn die Zeilen, an denen es hängt. Sonst nur, was weder Auftrag noch Repo beantworten. Die Zeilen müssen zum Antworten reichen; was ich sonst wissen muss, steht in der Frage.

4. Erst live prüfbar. Was zeigt nur der erste echte Lauf (Workflow, Rechte, Zeitplan, fremder Dienst)? Eine Zeile oder weglassen.

5. Spur, mit einem Halbsatz Grund:
   „Zurück“, wenn ein Fehler unter 2 im normalen Betrieb auftritt oder etwas Unumkehrbares anrichtet. Fehlende Doku und seltene Randfälle allein reichen nicht.
   „Lesen“, wenn die Änderung etwas aus a) berührt oder du Vorher → Jetzt nicht sicher sagen kannst.
   Sonst „Durch“.
<!-- END lesekarte:prompt -->
