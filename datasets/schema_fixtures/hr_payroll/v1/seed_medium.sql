\i seed.sql
INSERT INTO audit_events SELECT generate_series(2, 100), 'medium';
INSERT INTO leave_requests
SELECT s.id, 2, '2024-05-01', '2024-05-02', 'pending'
FROM generate_series(3, 100) AS s(id);
