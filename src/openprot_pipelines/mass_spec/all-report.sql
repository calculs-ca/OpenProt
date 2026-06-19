
SELECT 
    t.cluster_name as cluster,
    t.work_chunk,
    t.sn,     
    t.study, 
    SUM(IIF(t.state = 'completed', 1, 0)) AS completed,
    SUM(IIF(t.state like 'failed%', 1, 0)) AS failed,
    SUM(IIF(t.state <> 'completed' and not t.state like 'failed%', 1, 0)) AS rem
FROM ms_tasks t 
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3, 4;




SELECT t.state, t.step, count(*)
from ms_tasks t 
WHERE t.study = 'Chorus1043'
GROUP by 1, 2
;

SELECT t.state, t.step, count(*)
from ms_tasks t 
WHERE t.study = 'TCGA_OVCA'
GROUP by 1, 2
;

SELECT count(*)
from ms_tasks t 
WHERE t.state = 'completed';