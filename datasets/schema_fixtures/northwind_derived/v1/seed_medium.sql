\i seed.sql
INSERT INTO audit_events SELECT generate_series(2, 100), 'medium';
INSERT INTO shipments
SELECT s.id, 1, NULL, 'BulkCarrier', 'NW-' || lpad(s.id::text, 4, '0')
FROM generate_series(3, 100) AS s(id);
