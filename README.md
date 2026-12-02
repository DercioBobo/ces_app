# ces_app
Correntes e Serviços App

ERPNext v15 app for CeS: meter readings, invoice processing and late-payment fines.

## Structure

| What | Where |
|---|---|
| DocTypes (Leitura De Contador, Processamento de Facturas, Impressao de Facturas, Leitura Em Massa, Unidade De Leitura, Atribuicao de Contador, Motivo De Estimativa, Leituras Table, Invoice List Table) | `ces_app/ces/doctype/` (JSON + Python controller + form JS) |
| Sales Invoice form extensions (consumption tiers, "Aplicar Multa" button) | `ces_app/public/js/sales_invoice.js` |
| Customer address builder | `ces_app/events/customer.py` (`doc_events`) |
| Late-payment fine: daily job + manual API | `ces_app/multa.py` |
| Settings page **CeS Configuracoes** (`/app/ces-configuracoes`): tier items/sizes, taxes, due days, submission limit, fine %, item and on/off, reading checks | `ces_app/ces/doctype/ces_configuracoes/` |
| Custom Fields, Property Setters, Print Formats, Reports, Role permissions | `ces_app/fixtures/` (module `CeS`) |

## Install

```bash
bench --site <site> backup --with-files
bench get-app https://github.com/DercioBobo/ces_app
bench --site <site> install-app ces_app
```

On the original site, install converts the UI-made DocTypes into app DocTypes
(data is kept) and **disables** the old Client Scripts / Server Scripts whose
logic now lives in the app. They are not deleted, so they can be re-enabled.

After install, open **CeS Configuracoes** and check the values. The defaults are the
values used before (items `Serv-01` … `Serv-05`, tax template `IVA (75% * 16%) - CeS`,
Motivo De Estimativa `Sem Leitura`), which must exist on the site as master data.

## Changing things

- **Logic / DocTypes**: edit the code here (DocTypes in developer mode), commit, then
  `bench update` / `bench --site <site> migrate` on the server.
- **Fields, print formats, reports** made in the UI: set "Module (for export)" = CeS, then
  `bench --site <site> export-fixtures --app ces_app` and commit the changed files.
