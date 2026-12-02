# CeS App — Roadmap

Tracks what is done, what still needs checking on the server, open decisions and
ideas for later. Tick items as they are finished.

## Done

- [x] App created from the UI customisations (DocTypes, fixtures, reports, print formats)
- [x] UI client/server scripts converted to app code; old scripts disabled on install
- [x] **CeS Configuracoes** settings page (billing tiers, items, taxes, fines, readings)
- [x] Group 1 — bulk billing moved to background jobs; reading/meter data fixes
- [x] Group 2 — roles (CeS Leitor, CeS Faturação, CeS Gestor), role profiles, permissions,
      CeS workspace and number cards
- [x] Role profiles created once (no longer fixtures — fixed the "document locked" migrate error)
- [x] Readers' mobile page **/leituras** (search, route, today's readings, keypad,
      estimates, repeat-reading check, installable on the phone)
- [x] **Leitor de Contador** — gestor chooses which reading units each reader sees
      (or "Pode ver todas as unidades"); enforced on the server
- [x] **Alertas de Consumo** — report + warning on the reading form + button on Processamento
      de Facturas (consumo alto, contador parado, estimativas seguidas, estado do contador);
      thresholds in CeS Configuracoes
- [x] **Histórico CeS** on the Customer form — debt, overdue, average consumption, chart,
      last readings, invoices, payments and fines
- [x] **Painel do Gestor** (`/app/painel-ces`) — month by month: to-do list, readings progress,
      billed vs collected, debts (aging, by unit, top debtors), alerts, readers, billing runs

## To check on the server

- [ ] `bench --site erpnext migrate` finishes without errors (after the role-profile fix)
- [ ] Background workers running: `bench doctor` and `bench --site erpnext show-pending-jobs`
      (needed for Criar/Submeter Facturas and the daily fine)
- [ ] `bench build --app ces_app` so the /leituras app icon and manifest are served
- [ ] Role tests:
  - [ ] CeS Leitor only → lands on `/leituras`, refused at `/app`
  - [ ] CeS Faturação → billing yes, settings page no
  - [ ] CeS Gestor → everything, including settings and Leitores
- [ ] /leituras on a real phone: search, route, save, estimate, "Próximo", back button,
      "Add to Home screen"
- [ ] Create a **Leitor de Contador** record for every reader before they start
      (readers without one see no customers)
- [ ] Customers without a reading unit — assign one (otherwise only "ver todas" readers see them)
- [ ] Open **Alertas de Consumo** for last month and check the alerts make sense; tune the
      thresholds in CeS Configuracoes → Alertas de Consumo
- [ ] Open a few customers and check the **Histórico CeS** panel (debt, invoices, payments, chart)
- [ ] Open the **Painel do Gestor** for the last few months and compare the totals with the
      existing reports (Valor Faturado, Dividas, Cobranças do mês)

## Open decisions

- [ ] ERPNext **"Customer"** (portal) role has broad rights on Sales Invoice and Customer on
      this site. Restrict it, or leave it if no portal customers log in?

## Decided (do not revisit)

- Fines (multa) are applied **only to draft invoices**, so everything goes on the same
  invoice. No debit notes.
- No photo of the meter on readings — the reader just types the value.

## Ideas for later

- [ ] **Offline mode for readers** — save readings without signal and send them when back online
- [ ] SMS to customers (invoice ready, due date, overdue reminder)
- [ ] Customer portal (see invoices and consumption)
- [ ] More reports / dashboards (consumption per unit, readers' productivity, debts by area)
- [ ] Automated tests (billing tiers, fines, reading validations)
