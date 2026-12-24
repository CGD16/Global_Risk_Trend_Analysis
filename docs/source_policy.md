# Quellenauswahl

Stand der Prüfung: 2026-12-23. Geprüft wurden `robots.txt`, `/.well-known/tdmrep.json`
und, soweit auffindbar, die Nutzungsbedingungen. Das ist eine technische Prüfung und
keine Rechtsberatung. Bedingungen ändern sich, deshalb regelmäßig neu prüfen.

**Regel:** Eine Quelle wird nicht verwendet, wenn sie KI-Nutzung oder Text- und
Data-Mining untersagt oder in der `robots.txt` KI-Bots wie ClaudeBot sperrt.

## Verwendet

| Quelle | Befund |
| --- | --- |
| ZDF, Deutschlandfunk, The Independent, UN News | Keine KI-Sperre gefunden. Nutzung nur privat und nicht kommerziell. |
| RFE/RL | Weiterverwendung mit Quellenangabe erlaubt, KI-Training verboten. Vom US-Staat finanziert. |
| Global Voices | Creative Commons, Namensnennung und Link nötig. |
| Mongabay | CC BY-ND 4.0: keine bearbeiteten Fassungen der Texte. |
| CISA, Federal Reserve, ECB, Bank of England, WTO, BIS | Amtliche Primärquellen. |
| Grist | Keine KI-Klausel gefunden. RSS nur für private, nicht kommerzielle Nutzung. |
| Inside Climate News | CC BY-NC-ND. Keine automatische Übernahme ganzer Texte, nur eigene Zusammenfassungen mit Link. |
| The Record | Keine KI-Sperre gefunden, Nutzungsbedingungen nicht auffindbar. Noch zu klären. |
| Kyiv Independent, Africanews | Keine KI-Sperre gefunden, Nutzungsbedingungen nicht auffindbar. Noch zu klären. |

## Ausgeschlossen

| Quelle | Grund |
| --- | --- |
| BBC | Untersagt KI-Nutzung, RAG und Text-Mining, sperrt Tavily |
| Financial Times, Al Jazeera, The Guardian | Untersagen KI-Nutzung |
| Deutsche Welle | Untersagt automatisiertes Auslesen |
| Tagesschau | Vorbehalt nach § 44b Abs. 3 UrhG |
| France 24 | Maschinenlesbarer Vorbehalt (`tdm-reservation: 1`) |
| AP, Bloomberg, NPR | Sperren KI-Bots |
| Straits Times | Untersagt Scraping |
| ProPublica | Untersagt automatische Übernahme |
| Reuters | Kein öffentlicher Zugang |
| Nature | Über die Suche nur Fachaufsätze |
| CNBC, TechCrunch, Nikkei Asia, Politico Europe | Sperren KI-Bots |
| Politico (USA) | `robots.txt` nicht abrufbar (403) |
| ScienceDaily | Untersagt den Aufbau von Datenbanken aus den Inhalten |
| Japan Times, Euractiv, ReliefWeb | Nutzungsbedingungen nicht automatisch abrufbar |

## Auswertung mit Gemini

Beim Lauf auf GitHub Actions gehen Titel, Anreißer und Artikeltexte (höchstens 4000 Zeichen
je Quelle) an Google. Lokal bleiben sie auf dem eigenen Rechner.

- Laut den [Bedingungen der Gemini API](https://aistudio.google.com/docs/terms) (Stand
  23.03.2026) gelten für Personen im Europäischen Wirtschaftsraum auch im kostenlosen Tarif die
  Datenregeln des bezahlten Tarifs: keine Nutzung zur Verbesserung der Produkte.
- Wer Nutzern im Europäischen Wirtschaftsraum einen „API Client“ bereitstellt, darf nur den
  bezahlten Tarif verwenden. Die Leser bekommen hier nur fertige Texte und bedienen Gemini
  nicht. Ob das genügt, ist rechtlich nicht geprüft.
- Für die Quellen wurde nicht einzeln geklärt, ob die Weitergabe an einen KI-Dienst erlaubt
  ist. Offen ist das vor allem bei „nur privat“ und bei unauffindbaren Bedingungen.

## Versand

Der Newsletter enthält eigene Zusammenfassungen mit Links, keine Artikeltexte oder Bilder.
Mehrere Quellen erlauben nur die private, nicht kommerzielle Nutzung. Vor einem Versand an
Dritte sind Genehmigungen einzuholen oder diese Quellen zu entfernen.
