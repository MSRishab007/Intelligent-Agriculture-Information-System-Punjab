-- Declared validation rules for extracted_records. eval/run_eval.py runs these for M14-M16.
-- Each query returns one row: (numerator, denominator).

-- M14 Mandatory field completeness: every mandatory field filled, or the row is coded missing.
-- name: m14
SELECT SUM(CASE WHEN TRIM(source) <> '' AND TRIM(source_type) <> '' AND TRIM(agent) <> ''
                 AND TRIM(run_id) <> '' AND TRIM(source_locator) <> '' AND TRIM(crop) <> ''
                 AND location_lgd IS NOT NULL AND TRIM(period) <> '' AND TRIM(unit) <> ''
                 AND (value IS NOT NULL OR is_missing = 1)
            THEN 1 ELSE 0 END), COUNT(*)
FROM extracted_records;

-- M15 Validation pass rate: allowed unit, valid LGD code, parsable period, plausible value.
-- name: m15
SELECT SUM(CASE WHEN r.unit IN ('kg/ha','ha','tonnes','INR/100kg','kg/acre','pH','g/kg','celsius','mm','percent','m','MISSING')
                 AND l.lgd_code IS NOT NULL
                 AND (r.period GLOB '[12][0-9][0-9][0-9]'
                      OR r.period GLOB '[12][0-9][0-9][0-9]-[0-9][0-9]'
                      OR r.period GLOB '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]')
                 AND (r.is_missing = 1 OR (r.value IS NOT NULL AND (
                         (r.unit = 'kg/ha'     AND r.value BETWEEN 0 AND 150000) OR
                         (r.unit = 'ha'        AND r.value BETWEEN 0 AND 5000000) OR
                         (r.unit = 'tonnes'    AND r.value BETWEEN 0 AND 30000000) OR
                         (r.unit = 'INR/100kg' AND r.value BETWEEN 1 AND 100000) OR
                         (r.unit = 'kg/acre'   AND r.value BETWEEN 0 AND 5000) OR
                         (r.unit = 'pH'        AND r.value BETWEEN 3 AND 11) OR
                         (r.unit = 'g/kg'      AND r.value BETWEEN 0 AND 100) OR
                         (r.unit = 'celsius'   AND r.value BETWEEN -10 AND 55) OR
                         (r.unit = 'mm'        AND r.value BETWEEN 0 AND 1000) OR
                         (r.unit = 'percent'   AND r.value BETWEEN 0 AND 100) OR
                         (r.unit = 'm'         AND r.value BETWEEN 0 AND 300))))
            THEN 1 ELSE 0 END), COUNT(*)
FROM extracted_records r LEFT JOIN lgd_locations l ON l.lgd_code = r.location_lgd;

-- M16 Duplicate rate: rows sharing the natural key (source, locator, crop, location, period, variable).
-- name: m16
SELECT COALESCE(SUM(n - 1), 0), (SELECT COUNT(*) FROM extracted_records)
FROM (SELECT COUNT(*) AS n FROM extracted_records
      GROUP BY source, source_locator, crop, location_lgd, period, variable HAVING COUNT(*) > 1);
