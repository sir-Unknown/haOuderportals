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

- [ ] Jnator-capture op `app.kovnet.nl` waarin je een kind afmeldt en een
      extra dag aanvraagt; daarna de schrijfacties bouwen.

## Spond

- [ ] Aan- of afmelden (`async_respond`) zodra er weer een activiteit gepland
      staat.
