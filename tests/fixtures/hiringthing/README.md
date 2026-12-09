# HiringThing fixtures

Derived from the discovery capture
(`platform-api-discovery-2026-12-07/samples/hiringthing/listing_sample.xml`,
tenant `epd`, 2026-12-07): the RSS 2.0 + Yahoo Media envelope,
channel shape, and item 1 (`/job/421581/…`) field shape are the
captured live shape with the media body trimmed. The plain
`<description>` keeps the verified truncated-with-ellipsis form;
`<media:description>` carries the full body with a
`MERCHANT-ONBOARDING-FULL-BODY` marker so the contract test proves
the parser selects the media body, never the truncated one. Item 2
is built in the identical shape. `feed_empty.xml` is the
well-formed empty-channel shape.
