-- Active, valid reservations only.
CREATE VIEW v_res AS
SELECT id, room, date(check_in) AS ci, date(check_out) AS co
FROM reservations
WHERE lower(trim(status)) IN ('confirmed', 'checked_in', 'checked_out')
  AND date(check_in) IS NOT NULL
  AND date(check_out) > date(check_in);

CREATE VIEW double_bookings AS
SELECT a.room AS room, a.id AS res_a, b.id AS res_b
FROM v_res a JOIN v_res b
  ON a.room = b.room AND a.id < b.id AND a.ci <= b.co AND b.ci <= a.co;

CREATE VIEW v_nights AS
WITH RECURSIVE n(room, d, co) AS (
  SELECT room, ci, co FROM v_res
  UNION ALL
  SELECT room, date(d, '+1 day'), co FROM n WHERE date(d, '+1 day') < co
)
SELECT DISTINCT room, d FROM n;

CREATE VIEW room_nights AS
SELECT room, substr(d, 1, 7) AS month, COUNT(*) AS nights
FROM v_nights
GROUP BY room, substr(d, 1, 7);

CREATE VIEW v_runs AS
SELECT room, ci,
       max(co) OVER (PARTITION BY room ORDER BY ci, id
                     ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prev_end
FROM v_res;

CREATE VIEW vacancy_gaps AS
SELECT room, prev_end AS gap_start, ci AS gap_end,
       CAST(julianday(ci) - julianday(prev_end) AS INTEGER) AS nights
FROM v_runs
WHERE prev_end IS NOT NULL AND ci > prev_end;
