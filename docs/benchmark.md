# Таблица 22. Измерения 17.12.2026 15:12

Локальная тестовая БД, 5000 помещений и договоров, 100 начислений и платежей. Апрель 2026 года. Время в мс по perf_counter, медиана десяти повторов после прогрева, включая получение строк. Для каждого варианта проверено равенство данных.

|Сценарий|До|После|
|---|---:|---:|
|Поиск договора до и после индекса lease_period, мс|1.387|0.49|
|Остатки начислений, число запросов по событиям SQLAlchemy|101|1|
|Сводный отчёт последовательно и в трёх потоках, мс|41.446|41.403|
|Выбор этажа до и после premise_floor|см. план 2|см. план 4|

Эти замеры относятся к одному стенду. Разница во времени включает накладные расходы клиента. Параллельное выполнение сохранено по заданию. Планы PostgreSQL приведены в порядке замеров.

~~~text
До индексов
SELECT id FROM lease_contracts WHERE premise_id=215 AND start_date<'2026-05-01' AND end_date>'2026-04-01'
Seq Scan on lease_contracts  (cost=0.00..154.50 rows=1 width=8) (actual time=0.092..1.310 rows=1 loops=1)
  Filter: ((start_date < '2026-05-01'::date) AND (end_date > '2026-04-01'::date) AND (premise_id = 215))
  Rows Removed by Filter: 4999
  Buffers: shared hit=67
Planning:
  Buffers: shared hit=77
Planning Time: 4.664 ms
Execution Time: 1.346 ms
SELECT number FROM premises WHERE floor=3 AND state='Доступно'
Seq Scan on premises  (cost=0.00..122.00 rows=200 width=4) (actual time=0.026..0.770 rows=200 loops=1)
  Filter: ((floor = 3) AND ((state)::text = 'Доступно'::text))
  Rows Removed by Filter: 4800
  Buffers: shared hit=47
Planning:
  Buffers: shared hit=53
Planning Time: 3.420 ms
Execution Time: 0.797 ms
После индексов
SELECT id FROM lease_contracts WHERE premise_id=215 AND start_date<'2026-05-01' AND end_date>'2026-04-01'
Index Scan using lease_period on lease_contracts  (cost=0.28..8.30 rows=1 width=8) (actual time=0.081..0.082 rows=1 loops=1)
  Index Cond: ((premise_id = 215) AND (start_date < '2026-05-01'::date) AND (end_date > '2026-04-01'::date))
  Buffers: shared hit=4 read=2
Planning:
  Buffers: shared hit=39 read=2
Planning Time: 2.636 ms
Execution Time: 0.103 ms
SELECT number FROM premises WHERE floor=3 AND state='Доступно'
Bitmap Heap Scan on premises  (cost=6.33..56.33 rows=200 width=4) (actual time=0.112..0.280 rows=200 loops=1)
  Recheck Cond: ((floor = 3) AND ((state)::text = 'Доступно'::text))
  Heap Blocks: exact=47
  Buffers: shared hit=47 read=2
  ->  Bitmap Index Scan on premise_floor  (cost=0.00..6.28 rows=200 width=0) (actual time=0.075..0.076 rows=200 loops=1)
        Index Cond: ((floor = 3) AND ((state)::text = 'Доступно'::text))
        Buffers: shared read=2
Planning:
  Buffers: shared hit=21 read=1
Planning Time: 1.847 ms
Execution Time: 0.328 ms
~~~
