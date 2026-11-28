# Boundary data used by make_figures.py

- `punjab_districts.geojson` - 22 district polygons of Punjab (Census 2011 district layer with Fazilka and
  Pathankot), from udit-001/india-maps-data on GitHub (`geojson/states/punjab.geojson`), coordinates rounded to 4 decimals.
- `india_states_lowres.geojson` - all-India district polygons from the same repository (`geojson/india.geojson`),
  thinned and rounded to 2 decimals, used only for the small locator inset (drawn without internal lines).

These layers are community-maintained and are **not** an authenticated Survey of India product. Before printing a map
for publication, replace them with boundaries from the Survey of India (https://onlinemaps.surveyofindia.gov.in) and
check the external boundary of India against the official depiction. Malerkotla district (created 2021) is not
separate in this layer; its area is inside Sangrur.
