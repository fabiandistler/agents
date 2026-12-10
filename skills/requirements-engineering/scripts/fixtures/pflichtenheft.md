# Pflichtenheft: Kundenportal

Auftraggeber: Muster GmbH. Auftragnehmer: Beispiel AG. Vertrag: Werkvertrag vom 2026-11-30.

## 1 Einleitung

### 1.1 Zweck

Dieses Pflichtenheft beschreibt, wie die Beispiel AG das Kundenportal aus dem Lastenheft umsetzt.

### 1.2 Umfang

Das Kundenportal beantwortet Rückfragen zu Kunden; die Rechnungsstellung bleibt im ERP.

## 2 Referenzen

- Lastenheft Kundenportal, Version 1.2, 2026-11-20

## 3 Anforderungen

### 3.2 Funktionen

#### REQ-001 Kunden über die Kundennummer finden

- Art: funktional
- Anforderung: Wenn ein Sachbearbeiter eine Kundennummer eingibt, muss das Kundenportal den Kunden mit dieser Nummer anzeigen.
- Akzeptanz: Gegeben sei der Kunde 4711 im ERP, wenn der Sachbearbeiter 4711 eingibt, dann zeigt das Kundenportal genau diesen Kunden.
- Begründung: Der Innendienst beantwortet Rückfragen am Telefon.
- Quelle: Lastenheft Kundenportal, Version 1.2, Abschnitt 4.1
- Status: bestätigt (Kim Weber, 2026-12-09)
- Priorität: Must
- Hängt ab von: A-002

#### REQ-002 Trefferliste exportieren

- Art: funktional
- Anforderung: Wenn ein Sachbearbeiter den Export wählt, muss das Kundenportal die Trefferliste als CSV-Datei speichern.
- Begründung: Der Vertrieb wertet die Treffer in einer Tabellenkalkulation aus.
- Quelle: Lastenheft Kundenportal, Version 1.2, Abschnitt 4.3
- Status: vorgeschlagen
- Priorität: Should

### 3.6 Entwurfsrandbedingungen

#### REQ-003 Kundendaten aus dem ERP lesen

- Art: Randbedingung
- Anforderung: Das Kundenportal muss die Kundendaten über die REST-Schnittstelle des ERP lesen.
- Akzeptanz: Gegeben sei die Schnittstellenbeschreibung des ERP, wenn der Prüfer den Quellcode durchsieht, dann liest das Kundenportal Kundendaten nur über diese Schnittstelle.
- Begründung: Die IT der Muster GmbH lässt keinen direkten Datenbankzugriff zu.
- Quelle: Lastenheft Kundenportal, Version 1.2, Abschnitt 6.1
- Status: vorgeschlagen
- Priorität: Must

## 4 Verifikation

Die Abnahme prüft jede Anforderung gegen ihre Akzeptanzkriterien in der Testumgebung der Muster GmbH.

## 5 Anhang

### 5.1 Annahmen und Abhängigkeiten

- A-002 Das ERP beantwortet bis zu 10 Anfragen pro Sekunde. (Quelle: Lastenheft Kundenportal, Version 1.2, Abschnitt 6.2)
