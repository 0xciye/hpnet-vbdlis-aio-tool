# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

The repository ships three surfaces: the public website and the admin panel (FastAPI + Jinja2, served from `server/`), and the Windows desktop launcher with its Python tools (PySide6, `src/launcher_ui` and `src/tools`). The HPNet automation tools in `src/nodes_tools` are PowerShell/Windows Forms.

## Users

- **Land-records officers at commune level (cán bộ địa chính xã)** and the people who prepare files for them. They work on Windows office PCs during the day, move between Excel source sheets, Word notices, signed PDFs, VBDLIS uploads and the HPNet e-office system, and are not IT specialists.
- **The seller/administrator** who issues license keys by hand, sets prices, publishes releases and answers support requests through the admin panel.

## Product Purpose

HPNet VBDLIS AIO Tool turns a commune's scattered Excel data into complete per-parcel dossiers: it normalises Excel, checks duplicates and missing data, generates TBXN/DDK Word documents in bulk, names and cleans signed PDFs, prepares VBDLIS uploads, and automates downloading, uploading and approving documents on HPNet. Success is a batch of correct files produced without manual copy-paste and without touching the source data.

## Positioning

One Windows launcher that covers the whole dossier workflow for this specific domain (VBDLIS and HPNet), with a preview or dry-run step before every action that creates, uploads, approves or deletes anything, and per-run logs.

## Operating Context

- Inputs: commune Excel sheets with one- or two-row headers, Word templates (Mẫu 22, Cẩm Giang), signed PDFs.
- Outputs: TBXN/DDK `.docx`, VBDLIS Excel, renamed PDFs, TXT/XLSX/CSV run logs.
- File naming: `CHUACOGIAY|CHUACAPGIAY_<mã ĐVHC>_<số tờ>_<số thửa>-<hậu tố>.<định dạng>`.
- HPNet login goes through VNeID in Microsoft Edge.

## Capabilities and Constraints

- Sales have no online checkout or customer accounts: `/pricing` lists active plans and the seller's contact channels; the admin creates keys by hand.
- Licenses are activation-deferred term, trial, exact-date or perpetual, locked to one device by default.
- The launcher consumes a signed update manifest; its fields and package URLs must not change during UI work.
- Form actions, field names, IDs, `data-*` hooks and CSRF fields in the server templates are business-critical.

## Brand Commitments

- Names stay "HPNet VBDLIS" (website), "HPNET Tools" / "HPNET & VBDLIS Tools" (launcher) and "HPNet" (admin).
- The letter "H" stays the logo; it may be redrawn.
- Existing website copy is kept; visual work does not rewrite factual copy.
- Chosen visual register (2026-10-08): a familiar, light SaaS interface at the craft level of Stripe and Notion.

## Evidence on Hand

- Real tool names, workflow steps and release history in the repository and on `/changelog`.
- No customer testimonials, usage statistics or performance benchmarks exist; none may be invented.
- Prices are dynamic from the database; no price may be hard-coded.

## Product Principles

1. Preview before anything irreversible; say exactly what will happen.
2. Never modify the user's source files; write results beside them.
3. Explain errors in plain Vietnamese with the cell, row or file and the fix.
4. One tool per job, all reachable from one launcher.

## Accessibility & Inclusion

Vietnamese UI throughout. Users range widely in computer literacy, so labels must be explicit, contrast must meet WCAG AA, and every control must be keyboard reachable with a visible focus state. Public pages must work from 360px phone widths even though the software runs on Windows.
