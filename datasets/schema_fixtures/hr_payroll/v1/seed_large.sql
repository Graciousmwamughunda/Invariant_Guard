\i seed.sql
INSERT INTO audit_events SELECT generate_series(2, 1000), 'large';
INSERT INTO leave_requests
SELECT s.id, 2, '2024-05-01', '2024-05-02', 'pending'
FROM generate_series(3, 1000) AS s(id);
