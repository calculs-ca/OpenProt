

-- main dashboard

with cs as (
select
    cs.chunk,
    SUM(cs.state = 'completed') AS c,
    SUM(cs.has_result = 0) AS nr,
    SUM(cs.state LIKE 'failed%') AS f,
    SUM(cs.has_result) AS r,
    SUM(cs.error_code like 'F_%') AS fa
    from task_status cs
    where cs.ptype = 'ms'
    group by 1
),
cs_f as (
select
    cs.chunk,
    SUM(cs.state = 'completed') AS c,
    SUM(cs.state <> 'completed') AS nc,
    SUM(cs.state LIKE 'failed%') AS f
    from task_status cs
    where cs.ptype = 'ms-filter'
    group by 1
),
dmo as (
select
    cs.chunk,
    SUM(cs.state = 'completed') AS c,
    SUM(cs.has_result = 0) AS nr,
    SUM(cs.state LIKE 'failed%') AS f,
    SUM(cs.has_result) AS r,
    SUM(cs.error_code like 'F_%') AS fa
    from task_status cs
    where cs.ptype = 'msdmo'
    group by 1
),
dmo_f as (
select
    cs.chunk,
    SUM(cs.state = 'completed') AS c,
    SUM(cs.state <> 'completed') AS nc,
    SUM(cs.state LIKE 'failed%') AS f
    from task_status cs
    where cs.ptype = 'msdmo-filter'
    group by 1
)
select
    c.chunk,
    c.expected_cs,         d1.c, d1.r, d1.f, d1.nr, d1.fa,  round(100.0* d1.r / c.expected_cs, 2),
    c.expected_cs_filter,  d2.c, d2.f, d2.nc,               round(100.0* d2.c / c.expected_cs_filter, 2),
    c.expected_dmo,        d3.c, d3.r, d3.f, d3.nr, d3.fa,  round(100.0* d3.r / c.expected_dmo, 2),
    c.expected_dmo_filter, d4.c, d4.f, d4.nc,               round(100.0* d4.c / c.expected_dmo_filter, 2)
from chunks c
left outer join cs d1 on c.chunk = d1.chunk
left outer join cs_f d2 on c.chunk = d2.chunk
left outer join dmo d3 on c.chunk = d3.chunk
left outer join dmo_f d4 on c.chunk = d4.chunk
order by 1
;

-- fail count  by studies 

with q0 as (SELECT t.study,
                   t.chunk,
                   t.ptype,
                   sum(t.has_result = 0) nr,
                   count(*)              x,
                   round((100.0 * sum(t.has_result = 0)) / count(*), 2) nrp
            from task_status t
            where t.ptype not like '%-filter'
            group by 1, 2, 3
)
select * from q0 q where q.nrp > 3 --and q.nrp < 100
order by q.nrp desc
;


-- cs,cmo chunks with  suspiciously low results

with cs as (
    select
        s.chunk,
        s.ptype,
        SUM(s.has_result = 1) AS r
    from task_status s
    where s.ptype not like '%-filter'
    group by 1, 2
)
,q0 as (
    select t.chunk,
       t.ptype,
       t.r,
       case
           when t.ptype = 'ms' then c.expected_cs
           when t.ptype = 'msdmo' then c.expected_dmo
           else -1
           end expected
    from cs t
    join chunks c on c.chunk = t.chunk
), q1 as (select q.chunk,
                 q.ptype,
                 round(100.0 * q.r / q.expected, 2) pct
          from q0 q
          where q.r < q.expected
)
select * from q1 q where q.pct < 97
order by 3
;


-- categorisation des erreurs :

select t.error_code, t.ptype, count(*) 
from task_status t 
where 
    t.has_result = 0 and 
    t.state not in ('completed', 'waiting') and 
    t.ptype not like '%-filter' 
group by 1, 2 order by 3 desc
;


-- per chunk count for specific error code
select t.chunk, t.ptype,  count(*)
from task_status t
where t.error_code = 'R_PEPSHAKER_OOM'
group by 1, 2
order by 3 desc
;
