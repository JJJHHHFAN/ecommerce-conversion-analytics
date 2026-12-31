"""Aggregate-only operations analysis from the cleaned DuckDB relation."""
import json
from pathlib import Path


def analyze(db):
    def one(sql):
        return db.execute(sql).df().to_dict("records")[0]

    def many(sql):
        return db.execute(sql).df().to_dict("records")

    db.execute("""
        CREATE OR REPLACE TEMP VIEW buys AS
        SELECT visitorid,itemid,event_time AS paid FROM events_clean WHERE event='transaction';
        CREATE OR REPLACE TEMP TABLE paths AS
        WITH first_views AS (
            SELECT visitorid,itemid,min(event_time) AS viewed
            FROM events_clean WHERE event='view' GROUP BY 1,2
        ), carts AS (
            SELECT visitorid,itemid,min(event_time) AS added FROM events_clean
            JOIN first_views USING(visitorid,itemid)
            WHERE event='addtocart' AND event_time>viewed GROUP BY 1,2
        )
        SELECT visitorid,itemid,viewed,added,
               min(paid) FILTER(WHERE paid>viewed) AS purchased,
               min(paid) FILTER(WHERE paid>added) AS completed
        FROM first_views LEFT JOIN carts USING(visitorid,itemid)
        LEFT JOIN buys USING(visitorid,itemid) GROUP BY 1,2,3,4;

        CREATE OR REPLACE TEMP TABLE baskets AS
        WITH first_cart AS (
            SELECT visitorid,itemid,min(event_time) AS added FROM events_clean
            WHERE event='addtocart' GROUP BY 1,2
        )
        SELECT visitorid,itemid,added,min(paid) FILTER(WHERE paid>added) AS purchased,
               added + INTERVAL 7 DAY <= (SELECT max(event_time) FROM events_clean) AS mature
        FROM first_cart LEFT JOIN buys USING(visitorid,itemid) GROUP BY 1,2,3;
    """)
    funnel = one("""
        SELECT count(DISTINCT visitorid) AS viewers,
               count(DISTINCT visitorid) FILTER(WHERE added IS NOT NULL) AS carts,
               count(DISTINCT visitorid) FILTER(WHERE completed IS NOT NULL) AS buyers,
               count(DISTINCT visitorid) FILTER(WHERE purchased IS NOT NULL) AS direct_or_cart
        FROM paths
    """)
    timing = one("""
        WITH first_purchase AS (
            SELECT visitorid,epoch(purchased-viewed)/60 AS minutes FROM paths
            WHERE purchased IS NOT NULL
            QUALIFY row_number() OVER(PARTITION BY visitorid ORDER BY purchased,viewed,itemid)=1
        )
        SELECT median(minutes) AS median_minutes, count(*) AS buyers,
               count(*) FILTER(WHERE minutes<=60) AS hour,
               count(*) FILTER(WHERE minutes<=1440) AS day,
               count(*) FILTER(WHERE minutes<=10080) AS week
        FROM first_purchase
    """)
    if not timing["buyers"]:
        timing["median_minutes"] = None
    segments = many("""
        WITH visitors AS (
            SELECT visitorid,count(DISTINCT transactionid) FILTER(WHERE event='transaction') AS orders,
                   bool_or(event='transaction') AS bought,bool_or(event='addtocart') AS cart
            FROM events_clean GROUP BY 1
        )
        SELECT CASE WHEN orders>=2 THEN '多单购买'
                    WHEN bought AND orders=1 THEN '单笔购买'
                    WHEN bought THEN '交易单号缺失'
                    WHEN cart THEN '加购未购' ELSE '仅浏览' END AS segment,
               count(*) AS visitors FROM visitors GROUP BY 1 ORDER BY 2 DESC,1
    """)
    basket = one("""
        SELECT count(*) AS pairs,count(*) FILTER(WHERE NOT mature) AS excluded,
               count(*) FILTER(WHERE mature) AS eligible,
               count(*) FILTER(WHERE mature AND purchased<=added+INTERVAL 7 DAY) AS converted
        FROM baskets
    """)
    items = many("""
        SELECT itemid,count(*) AS carts,
               count(*) FILTER(WHERE purchased IS NULL OR purchased>added+INTERVAL 7 DAY) AS lost
        FROM baskets WHERE mature GROUP BY 1 HAVING count(*)>=10 ORDER BY lost DESC,itemid
    """)
    recall = one("""
        WITH first_per_user AS (
            SELECT * FROM baskets WHERE mature
            QUALIFY row_number() OVER(PARTITION BY visitorid ORDER BY added,itemid)=1
        )
        SELECT count(*) AS candidates,
               count(*) FILTER(WHERE purchased<=added+INTERVAL 7 DAY) AS returned
        FROM first_per_user WHERE purchased IS NULL OR purchased>added+INTERVAL 1 DAY
    """)
    return dict(funnel=funnel, timing=timing, segments=segments, basket=basket, items=items, recall=recall)


def export(db, directory):
    result = analyze(db)
    (Path(directory) / "conversion.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    import duckdb
    with duckdb.connect() as db:
        db.execute("SET TimeZone='UTC'")
        db.execute("SET threads=4")
        db.execute("CREATE VIEW events_clean AS FROM 'data/processed/events_clean.parquet'")
        export(db, "reports")
