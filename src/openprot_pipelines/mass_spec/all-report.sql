WITH detail AS (
    SELECT 
        t.cluster_name AS cluster,
        t.work_chunk,
        t.sn,         
        SUM(t.state = 'completed') AS completed,
        SUM(t.state LIKE 'failed%') AS failed,
        SUM(t.state <> 'completed' AND t.state NOT LIKE 'failed%') AS rem,
        count(*) as cnt
    FROM ms_tasks t 
    GROUP BY 1, 2, 3
)
SELECT cluster, work_chunk, sn, completed, failed, rem, round(cast(completed  as real) / cnt * 100, 2) as pct FROM detail
UNION ALL
SELECT 'TOTAL', '', '', SUM(completed), SUM(failed), SUM(rem), round(cast(sum(completed)  as real) / sum(cnt) * 100, 2) as pct FROM detail
;

select t.work_chunk FROM ms_tasks t where t.work_chunk like 'HS-s-BioPlex_1-%' GROUP by 1;

