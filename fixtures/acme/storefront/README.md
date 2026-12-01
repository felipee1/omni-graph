# storefront

The Acme web shop. TypeScript, built with `tsc`, tested with `vitest`.

## Talking to the orders API

All calls to the order service go through `ordersClient` in `src/api/ordersClient.ts`. The base URL
comes from `API_BASE`. Order totals arrive as integer cents and are shown with `formatMoney`.

## Page copy

Static texts for the order pages come from the CMS (`CMS_BASE`), not from the orders API.
