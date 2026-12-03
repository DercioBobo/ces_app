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
- [x] Fined draft invoices **submitted automatically 30 days after the fine** (setting in
      CeS Configuracoes) + patch for the existing backlog
- [x] **Printing linked to the billing run** (improvement B): Criar Facturas creates the
      Impressão with its invoices and the período (month before the readings); listing on the
      server — no 1000 limit, drafts + submitted, delivery route order
- [x] **Processamento de Facturas step panel**: Leituras → Clientes sem leitura → Facturas →
      Impressão, proposes the next step, live status while invoices are created; "Submeter
      Facturas" removed (fined invoices are submitted automatically)
- [x] **Drafts count as billed and owed** in the Painel and the customer history (an unpaid
      draft is owed in full: customers pay only after the invoice is submitted)
- [x] **Every estimate uses the Consumo Mínimo** (5 m³) from CeS Configuracoes: Leitura em
      Massa, readers' app, reading form; the old "Valor Estimado" (6) setting is hidden
- [x] Painel do Gestor opens full width
- [x] **Extrato do Cliente** report: opening balance, every movement with running balance,
      closing balance; prints like a bank statement; "Extrato" button on the Customer form
- [x] **Central de Pagamentos** (page, based on siges): find invoices, pay one or several of a
      customer with one Payment Entry (drafts submitted first), submit drafts, remove fines
      (draft: line deleted; submitted: Journal Entry write-off), receipt opened after paying
- [x] **Duplicate customers**: warning on the Customer form while typing a new name; saving a
      new customer with the same name (or meter) as an existing one is refused until "É outra
      pessoa" is clicked
- [x] **Saúde dos Clientes** page: possible duplicates side by side (merge, refused while both
      have an invoice for the same month; "não são duplicados"), never paid (+45 days),
      no activity (+60 days); desactivar / apagar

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
- [ ] After migrate, check the backlog job ran: fined drafts older than 30 days are submitted
      (Error Log → "Submeter factura com multa" for any that failed)
- [ ] Next billing run: go through the step panel (processar → adicionar → confirmar e criar),
      check it refreshes by itself when the invoices are done
- [ ] Extrato do Cliente: compare a few customers' balance with the Painel and ERPNext's
      Accounts Receivable (+ drafts); print one to check the layout with the letterhead
- [ ] Central de Pagamentos: every Mode of Payment needs its account for the company (Modo de
      Pagamento > Contas); try one payment, one "Submeter e pagar", one fine removal on a draft
      and on a submitted invoice; check the receipt print format of Payment Entry
- [ ] Saúde dos Clientes: go through the "Alta" duplicates first; merge one test pair and check
      its invoices, payments, readings and Extrato on the kept customer
- [ ] Next billing run: check the Impressão is created automatically, with the right período
      and all invoices, and that the print still looks right
- [ ] Open the **Painel do Gestor** for the last few months and compare the totals with the
      existing reports (Valor Faturado, Dividas, Cobranças do mês)

## Open decisions

- [ ] ERPNext **"Customer"** (portal) role has broad rights on Sales Invoice and Customer on
      this site. Restrict it, or leave it if no portal customers log in?

## Decided (do not revisit)

- Fines (multa) are applied **only to draft invoices**, so everything goes on the same
  invoice. No debit notes.
- No photo of the meter on readings — the reader just types the value.

## Open questions

- [ ] "Limite de submissão" (5000) in CeS Configuracoes is no longer used (Submeter Facturas was
      removed) — remove the setting?

## Billing improvements (next)

- [ ] **C — PDF generated on the server in the background** (no browser freeze), attached to the
      Impressão; optionally one PDF per reading unit
- [ ] **A — Fecho do mês**: choose the month → readings + unread customers at the minimum in one
      click → Criar Facturas
- [ ] **D — Painel shows the month's stage**: read → billed → printed → submitted

## Ideas for later

- Duplicates: merge several customers at once; a weekly e-mail to the gestor with new duplicates

- [ ] **Offline mode for readers** — save readings without signal and send them when back online
- [ ] SMS to customers (invoice ready, due date, overdue reminder)
- [ ] Customer portal (see invoices and consumption)
- [ ] More reports / dashboards (consumption per unit, readers' productivity, debts by area)
- [ ] Automated tests (billing tiers, fines, reading validations)
