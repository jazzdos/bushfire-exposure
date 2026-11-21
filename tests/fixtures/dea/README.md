# DEA fixtures

Hand-written test data in the DEA Hotspots GeoJSON shape (a WFS
FeatureCollection with `datetime`, `satellite`, `product`, `sensor`,
`confidence`, `power` and `id` properties and Point geometry in lon, lat).
The values are invented for tests and are not recorded from the service.

- `wfs_page1.json`: first page, 2 features.
- `wfs_page2.json`: second page, 1 feature.
- `wfs_empty.json`: an empty FeatureCollection.
- `wfs_verify.json`: nine features for the weekly verification tests, window
  2026-11-09 to 2026-11-16. D1, D2, D4, D5 are NOAA 20 and inside the window;
  D3, D6, D7 are NOAA 21 and inside the window; D8 (2026-11-08T23:50Z) and D9
  (2026-11-16T00:10Z) are NOAA 21 and sit in the 30 minute padding outside it.
