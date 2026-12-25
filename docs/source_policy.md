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
| netzpolitik.org | CC BY-NC-SA 4.0: Namensnennung, nicht kommerziell. Geprüft am 25.12.2026. |
| Europäische Kommission, auch digital-strategy.ec.europa.eu und european-union.europa.eu | CC BY 4.0, Quellenangabe nötig. Primärquelle. Zählt als eine Quelle. Geprüft am 25.12.2026. |
| Europäisches Parlament | Weiterverwendung laut Rechtshinweis mit Quellenangabe und Link grundsätzlich erlaubt (nur über eine Suchmaschine gelesen, die Seite sperrt automatische Abrufe). Deshalb meist nur Anreißer aus dem Feed. Geprüft am 25.12.2026. |
| The Hacker News, SecurityWeek | Keine KI-Sperre gefunden, Nutzungsbedingungen nicht auffindbar, „All rights reserved“. Auf Wunsch der Redaktion aufgenommen. Noch zu klären. |
| Destatis | Weiterverwendung mit Quellenangabe erlaubt, auch gewerblich. Primärquelle. Geprüft am 25.12.2026. |
| FTC | Werk der US-Regierung, gemeinfrei. Primärquelle. Geprüft am 25.12.2026. |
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
| heise, t3n, The Register, BleepingComputer, Rest of World, Semafor, The Hill, ORF, swissinfo, RNZ, ABC Australia, CBC, The Hindu, Sky News, UPI, CS Monitor, OCCRP, Moscow Times, Yonhap, Oilprice, Neowin, The Conversation | Sperren KI-Bots in der `robots.txt` (geprüft am 25.12.2026) |
| artificialintelligenceact.eu | Sperrt KI-Bots in der `robots.txt`, der Feed ist leer (geprüft am 25.12.2026) |
| Golem | Vorbehalt nach § 44b UrhG im Impressum |
| South China Morning Post | Untersagt automatischen Zugriff und Text- und Data-Mining |
| KFF Health News, CalMatters, Infosecurity Magazine, CNA, Fortune | Untersagen automatischen Zugriff |
| Japan Times, Euractiv, ReliefWeb | Nutzungsbedingungen nicht automatisch abrufbar |

## Offen

Technisch nutzbar und keine KI-Sperre gefunden, aber auch keine Erlaubnis. Nicht verwendet, bis
die Nutzung geklärt ist (geprüft am 25.12.2026).

| Quelle | Befund |
| --- | --- |
| The Decoder | Nachdruck nur mit Zustimmung, keine KI-Klausel gefunden |
| Security Affairs, Help Net Security | „All rights reserved“ oder Copyright-Hinweis, keine Nutzungsbedingungen gefunden |
| Meduza, MercoPress, Notes from Poland | Copyright-Hinweis, keine Nutzungsbedingungen gefunden |
| Ukrinform, Agência Brasil | Staatliche Agenturen, Bedingungen für die Weiterverwendung nicht gefunden |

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
