# HACS default store submission — submitted

Status: resubmitted 11 December 2026 — https://github.com/hacs/default/pull/16174 (PR #16174). Awaiting review in `hacs/default`; not merged.

First submission [PR #16127](https://github.com/hacs/default/pull/16127) (opened 10 December 2026) was closed by hacs-bot on 11 December 2026 because the PR description had only 1 of the 3 required repository links. The resubmission includes all three links.

## The change

In [hacs/default](https://github.com/hacs/default), the file `integration` is a JSON array of "owner/repo" strings. Add one entry, in alphabetical order:

```json
"jimdhope/britwatt",
```

## Suggested pull request

**Title:** Add BritWatt integration

**Body:**

> BritWatt is a Home Assistant custom integration for UK tariffs published through the RECCo Tariff Interoperability (TI) Phase 1a APIs. It exposes import/export unit-rate and standing-charge sensors (VAT-inclusive) for the Energy Dashboard, plus dynamic-tariff window entities for automations. One integration, any TI supplier — no account or API key.
>
> Repository: https://github.com/jimdhope/britwatt
>
> Readiness checklist:
> - [x] Public repository with a description and topics
> - [x] `hacs.json` at the repository root (`name`, `country`, minimum Home Assistant version)
> - [x] Brand assets: `brand/icon.png` (256x256) and `brand/logo.png` (256x256)
> - [x] README with installation (including custom-repository) instructions
> - [x] MIT licence
> - [x] GitHub releases published (v0.1.0)
> - [x] CI green: pytest with coverage, strict mypy, hassfest validation and the HACS validation action
> - [x] Home Assistant 2026.10.0 or newer (`integration_type: service`, `iot_class: cloud_polling`)
>
> Live TI supplier data starts 18 February 2027; until then the integration reads the RECCo production register, which currently returns the same dummy data as the test register, as documented in the README.

## Before submitting

1. Confirm the HACS validation job is green on the latest `main` commit of jimdhope/britwatt.
2. Fork `hacs/default`, add the entry above to `integration` in sorted order, and open the pull request with the title/body above.
