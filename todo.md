# Todo

## Schrijfacties bevestigen

Eén keer zelf uitvoeren met een echt account, het liefst iets dat je direct
weer terugdraait.

- [ ] **WeScore**: een kind afmelden voor een les (`async_report_absence`) en
      weer aanmelden (`async_reassign_lesson`).
- [ ] **Ouderportaal**: een extra dag eerst alleen laten controleren
      (`uv run python -m scripts.live_check ouderportaal --validate`, boekt
      niets), daarna één afwezigheid melden (`async_report_absence`).
- [ ] **Social Schools**: een afwezigheid melden voor een dag in de toekomst
      (`async_report_absence`) en die weer verwijderen (`async_delete_absence`).

## KOVnet

- [ ] Een kind één keer afmelden voor een dag in de toekomst
      (`report_absence`), gebouwd naar de Android-app; controleer in de app of
      het goed staat.
- [ ] **Extra opvang (controle):** draai de alleen-lezen controle
      `uv run python -m scripts.live_check kovnet` en deel het uitvoerbestand om
      de beschikbare tijdblokken (`meta.timeblocks`) te bevestigen.
- [ ] **Extra opvang (KOVnet):** bouw `get_booking_options` en `book` zodra de
      tijdblokken bevestigd zijn. Bevestig daarna één echte aanvraag in de app.

## Spond

- [ ] Aan- of afmelden (`async_respond`) zodra er weer een activiteit gepland
      staat.
- [ ] Sessie hervatten met het bewaarde refresh-token na meer dan een dag
      (`auth2/login/refresh`), en, als je 2FA aanzet, inloggen met de code.
- [ ] Groepsberichten (`GET posts`) zien zodra er een bericht in een groep
      staat; het testscript telt ze en hun media.

## Integratie

Via de acties in Home Assistant, na de bevestigingen hierboven:

- [ ] **WeScore**: een inhaalles boeken (`get_booking_options` en `book`).
- [ ] **Ouderportaal**: een extra dag aanvragen (`book`; het portaal
      controleert eerst).
- [ ] **Social Schools**: een tijdslot van een oudergesprek boeken en weer
      annuleren (`respond` met `accepted: false`).
