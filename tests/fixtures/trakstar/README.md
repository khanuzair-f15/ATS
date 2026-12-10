# Trakstar fixtures

Sanitized derivatives of the live unauthenticated captures of
`GET https://jsapi.recruiterbox.com/v1/openings?client_name=demoaccount`
(`meta.total` 365) and `GET /v1/openings/fk0xngn/?client_name=demoaccount`
read on 2026-12-07 (samples under
`integration/evidence/platform-api-discovery-2026-12-07/samples/trakstar/`,
listing truncated at 4 KB there). Structural fields (opening ids,
`client_name`, `hosted_url` shapes, `position_type`, the `meta` envelope)
follow the captures; description text is synthetic.

`page1.json`–`page3.json` form one synthetic multi-page board
(`meta.total` 5, echoed `limit` 2): offsets 0, 2, 4 with a partial final
page, covering all three `location` shapes (all-null dict, populated dict,
plain string, null), `allows_remote` true/false, `description` null and
inline HTML, and a `close_date` kept in `raw` only. `detail.json` is the
`fk0xngn` detail object (same shape as a listing object). `empty.json` is
synthetic: `total` 0. `malformed.json` is synthetic: an object missing
`hosted_url`. The unknown-`client_name` response shape was not captured on
2026-12-07 and is not represented here.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status.
