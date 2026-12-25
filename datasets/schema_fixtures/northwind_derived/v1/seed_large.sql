\i seed.sql
INSERT INTO audit_events SELECT generate_series(2, 1000), 'large';
INSERT INTO shipments
SELECT s.id, 1, NULL, 'BulkCarrier', 'NW-' || lpad(s.id::text, 4, '0')
FROM generate_series(3, 1000) AS s(id);
