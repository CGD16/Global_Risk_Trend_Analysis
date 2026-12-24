"""The privacy policy (Datenschutzerklärung); like the legal notice it needs no password.

It describes what the project really does. Update it together with the code, for example
if another mail provider, host or external service is used.
"""

from html import escape

FILE_NAME = "datenschutz.html"
UPDATED = "24. Dezember 2026"


def privacy_content(details: dict[str, str]) -> str:
    """Return the text; the person named in the legal notice is responsible."""
    name, street, city, email = (
        escape(details[f"IMPRINT_{key}"]) for key in ("NAME", "STREET", "CITY", "EMAIL")
    )
    mail = f'<a href="mailto:{email}">{email}</a>'
    return f"""<h1>Datenschutzerklärung</h1>
<h2>Verantwortlich</h2><p>{name}<br>{street}<br>{city}<br>E-Mail: {mail}</p>
<h2>Besuch der Website</h2>
<p>Die Website liegt bei GitHub Pages, einem Dienst der GitHub, Inc., 88 Colin P. Kelly Jr. Street, San Francisco, CA 94107, USA. Beim Aufruf verarbeitet GitHub technisch notwendige Daten, insbesondere Ihre IP-Adresse, den Zeitpunkt, die aufgerufene Seite und Angaben zum Browser, um die Seiten auszuliefern und den Dienst zu schützen. Ich selbst erhalte diese Zugriffsdaten nicht. Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO; das berechtigte Interesse ist der sichere und zuverlässige Betrieb der Website. Die Speicherdauer legt GitHub fest, siehe <a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement" rel="noopener noreferrer">Datenschutzerklärung von GitHub</a>.</p>
<h2>Speicher in Ihrem Browser</h2>
<p>Die Website setzt keine Cookies und nutzt keine Analyse- oder Werbedienste. In Ihrem Browser werden nur gespeichert: die Wahl zwischen hellem und dunklem Design sowie das Passwort der Website, und zwar bis zum Schließen des Tabs oder, wenn Sie „Remember on this device“ wählen, dauerhaft. Beides wird nicht an mich übertragen und lässt sich in den Browsereinstellungen löschen. Diese Speicherung ist für die von Ihnen gewünschten Funktionen erforderlich (§ 25 Abs. 2 Nr. 2 TDDDG).</p>
<h2>Newsletter</h2>
<p>Für den täglichen Newsletter verarbeite ich Ihre E-Mail-Adresse und, falls Sie ihn mir genannt haben, Ihren Namen. Wenn Sie sich über das Feld auf der Website anmelden, wird die Adresse direkt an Brevo übertragen. Sie erhalten danach eine E-Mail mit einem Bestätigungslink; erst nach der Bestätigung beginnt der Versand. Zum Nachweis der Anmeldung speichert Brevo auch deren Zeitpunkt und gegebenenfalls Ihre IP-Adresse.</p>
<p>Rechtsgrundlage ist Ihre Einwilligung (Art. 6 Abs. 1 lit. a DSGVO), für den Nachweis der Einwilligung Art. 6 Abs. 1 lit. f DSGVO. Die Angabe der Adresse ist freiwillig, ohne sie ist der Versand aber nicht möglich.</p>
<p><b>Abmeldung:</b> Sie können die Einwilligung jederzeit für die Zukunft widerrufen. Dafür genügt eine Antwort auf den Newsletter oder eine E-Mail an {mail}.</p>
<p><b>Versand und Zustellung:</b> Liste und Versand laufen über Brevo (Sendinblue SAS, 17 rue Salneuve, 75017 Paris, Frankreich). Brevo protokolliert die Zustellung und kann erfassen, ob eine E-Mail geöffnet und welcher Link angeklickt wurde. Ich werte dieses Verhalten nicht aus. Mehr dazu in der <a href="https://www.brevo.com/de/legal/privacypolicy/" rel="noopener noreferrer">Datenschutzerklärung von Brevo</a>.</p>
<p><b>Technische Verarbeitung:</b> Der tägliche Versand kann auf Servern von GitHub (GitHub Actions) laufen. Dort werden die Empfängerliste und ein Versandprotokoll mit den E-Mail-Adressen verarbeitet und verschlüsselt gespeichert. Das Protokoll verhindert, dass jemand eine Ausgabe doppelt erhält.</p>
<p><b>Speicherdauer:</b> Ihre Adresse bleibt gespeichert, bis Sie sich abmelden. Danach kann sie in einer Sperrliste und in den Versandprotokollen verbleiben, damit Sie keine weiteren E-Mails erhalten. Auf Wunsch lösche ich sie auch dort, soweit keine gesetzlichen Gründe entgegenstehen.</p>
<h2>Kontakt per E-Mail</h2>
<p>Wenn Sie mir schreiben, verarbeite ich Ihre Angaben, um Ihr Anliegen zu beantworten (Art. 6 Abs. 1 lit. f DSGVO), und lösche sie, sobald sie dafür nicht mehr gebraucht werden.</p>
<h2>Personen in den Nachrichten</h2>
<p>Die Zusammenfassungen entstehen automatisch aus öffentlich zugänglichen Nachrichten und können Namen von Personen enthalten, über die dort berichtet wird. Dafür werden Nachrichtentexte mit KI-Diensten verarbeitet, unter anderem mit Google Gemini; für die Suche wird Tavily genutzt. Rechtsgrundlage ist das berechtigte Interesse an der Information über globale Risiken (Art. 6 Abs. 1 lit. f DSGVO). Daten der Leserinnen und Leser werden nicht an diese Dienste gesendet.</p>
<h2>Übermittlung in die USA</h2>
<p>Bei GitHub und den genannten KI- und Suchdiensten können Daten in den USA verarbeitet werden. Grundlage dafür sind, je nach Anbieter, der Angemessenheitsbeschluss zum EU-US Data Privacy Framework (Art. 45 DSGVO) oder Standardvertragsklauseln (Art. 46 DSGVO).</p>
<h2>Ihre Rechte</h2>
<p>Sie haben das Recht auf Auskunft (Art. 15 DSGVO), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18) und Datenübertragbarkeit (Art. 20). Eine Einwilligung können Sie jederzeit widerrufen (Art. 7 Abs. 3); die Verarbeitung bis dahin bleibt rechtmäßig. Eine E-Mail an {mail} genügt. Außerdem können Sie sich bei einer Datenschutz-Aufsichtsbehörde beschweren (Art. 77), zum Beispiel an Ihrem Wohnort.</p>
<p><b>Widerspruchsrecht (Art. 21 DSGVO): Soweit die Verarbeitung auf Art. 6 Abs. 1 lit. f DSGVO beruht, können Sie ihr aus Gründen, die sich aus Ihrer besonderen Situation ergeben, jederzeit widersprechen.</b></p>
<p>Eine automatisierte Entscheidungsfindung einschließlich Profiling findet nicht statt.</p>
<p>Stand: {UPDATED}</p>"""
