"""Local Streamlit dashboard for verified pipeline outputs."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

st.set_page_config(page_title="电商转化分析", page_icon="🛒", layout="wide")
st.title("电商用户行为与转化预测")
st.caption("RetailRocket 公开匿名行为日志 · 时间序列验证 · 2015 年数据")

quality_file = REPORTS / "data_quality.json"
model_file = REPORTS / "model_metrics.json"
if not (quality_file.exists() and model_file.exists()):
    st.info("请先在项目目录运行 `python -m src.run_pipeline`，看板将读取实际分析结果。")
    st.stop()

quality = json.loads(quality_file.read_text(encoding="utf-8"))
model = json.loads(model_file.read_text(encoding="utf-8"))
funnel = quality["ordered_funnel"]

ops = json.loads((REPORTS / "conversion.json").read_text(encoding="utf-8"))
same, timing, basket, recall = (ops[k] for k in ("funnel", "timing", "basket", "recall"))
lost = basket["eligible"] - basket["converted"]
rate = lost / basket["eligible"] if basket["eligible"] else None
a, b, c, d = st.columns(4)
a.metric("同商品完整路径访客", f"{same['buyers']:,}")
b.metric("加购后 7 天未购率", f"{rate:.2%}" if rate is not None else "—")
c.metric("浏览至购买中位时长", f"{timing['median_minutes']:.1f} 分钟" if timing["buyers"] else "—")
d.metric("24 小时后可测试人数", f"{recall['candidates']:,}")
st.caption("完整路径要求同商品依次浏览、加购和购买。未购率按访客与商品组合计算。时长只统计已购访客。")

manage, cart, experiment, path, prediction, overview, caveats = st.tabs(
    ["经营概览", "加购流失", "召回测算", "转化路径", "购买预测", "数据检查", "研究边界"])
with manage:
    left, right = st.columns(2)
    with left:
        st.subheader("访客最终停在哪一步？")
        segments = pd.DataFrame(ops["segments"]).rename(columns={"segment": "分群", "visitors": "人数"})
        segments["占比"] = segments["人数"].map(lambda n: f"{n/quality['visitors']:.2%}")
        st.dataframe(segments, hide_index=True)
        st.caption("全期互斥分组。多单指至少两个不同交易单号。同一订单的多件商品只计一单。")
    with right:
        st.subheader("买家用了多久？")
        duration = pd.Series([timing["hour"], timing["day"]-timing["hour"],
                              timing["week"]-timing["day"], timing["buyers"]-timing["week"]],
                             index=["① 1小时内", "② 1小时至1天", "③ 1至7天", "④ 超过7天"], name="买家数")
        st.bar_chart(duration, height=205)
        st.caption("每人取首次有同商品浏览记录的购买，从该商品首次浏览计时。区间含右端，不要求加购。")
    if timing["buyers"]:
        st.write(f"在 {timing['buyers']:,} 名可追溯同商品浏览的买家中，"
                 f"{timing['hour']/timing['buyers']:.1%} 在一小时内购买。"
                 "可以先检查首小时内的结账阻力，再用随机对照测试次日提醒。")
with cart:
    st.subheader("哪些商品加购多，却迟迟没有成交？")
    st.write(f"每人每件商品只取首次加购。剔除观察不足 7 天的 {basket['excluded']:,} 组后，"
             f"剩余 {basket['eligible']:,} 组，其中 {lost:,} 组在随后 7 天内未购买同一商品。")
    threshold = st.slider("最低加购人数", 10, 250, 30, 5)
    sort = st.radio("优先查看", ["未购人数", "未购率"], horizontal=True)
    items = pd.DataFrame(ops["items"], columns=["itemid","carts","lost"])
    items.columns = ["商品编号", "加购人数", "未购人数"]
    items = items.loc[items["加购人数"] >= threshold].copy()
    if items.empty:
        st.info("没有达到该门槛的商品，请降低最低加购人数。")
    else:
        items["未购率"] = items["未购人数"] / items["加购人数"]
        items["成交人数"] = items["加购人数"] - items["未购人数"]
        items = items.sort_values([sort, "加购人数"], ascending=False)
        items["商品编号"] = items["商品编号"].astype(str)
        st.caption(f"共 {len(items)} 件商品。优先核查库存、运费和支付环节，日志无法识别具体原因。")
        st.bar_chart(items.head(10).set_index("商品编号")[["成交人数", "未购人数"]], height=245)
        items["未购率"] = items["未购率"].map("{:.2%}".format)
        st.dataframe(items, hide_index=True)
        st.download_button("导出筛选结果", items.to_csv(index=False).encode("utf-8-sig"), "items.csv", "text/csv")
with experiment:
    st.subheader("加购满一天再提醒，值得测试吗？")
    n = recall["candidates"]
    base = recall["returned"] / n if n else 0
    st.write(f"每人选最早加购的一件商品，同一时刻取编号最小者。观察满 7 天且前 24 小时未购的有 {n:,} 人。"
             f"其中 {recall['returned']:,} 人在第 2 至 7 天购买该商品，观察购买率 {base:.2%}。")
    x, y = st.columns(2)
    coverage = x.slider("假设触达比例 (%)", 0, 100, 50)
    lift = y.slider("假设购买率增量（百分点）", -0.5, 3., 0.3, 0.05)
    cost = x.number_input("单人触达成本（元）", 0., 100., .05, .01)
    margin = y.number_input("每名新增买家贡献毛利（元）", 1., 10000., 40.)
    reached = round(n * coverage / 100)
    added = reached * (min(1., max(0., base + lift / 100)) - base)
    a, b, c = st.columns(3)
    a.metric("预计新增买家", f"{added:,.1f}")
    b.metric("扣除触达成本后（元）", f"{added * margin - reached * cost:,.2f}")
    c.metric("盈亏平衡增量", f"{100 * cost / margin:.3f} 个百分点" if reached else "—")
    st.caption(f"本次假设触达 {reached:,} 人。增量和金额均为情景假设，日志未记录营销干预或利润。"
               "建议按访客随机分组，对照组不提醒，两组比较第 2 至 7 天同商品购买率。")
with overview:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("清洗后事件", f"{quality['clean_rows']:,}")
    c2.metric("独立访客", f"{quality['visitors']:,}")
    c3.metric("商品数", f"{quality['items']:,}")
    c4.metric("去除或无效行", f"{quality['removed_rows']:,}")
    st.write(f"时间范围（UTC）：{quality['first_utc']} 至 {quality['last_utc']}")
    counts = pd.Series(quality["clean_event_counts"], name="事件数")
    st.bar_chart(counts)
    daily = pd.read_csv(REPORTS / "daily_events.csv", parse_dates=["event_date"])
    kinds = st.multiselect("选择事件类型", sorted(daily.event.unique()), default=sorted(daily.event.unique()))
    subset = daily[daily.event.isin(kinds)].pivot(index="event_date", columns="event", values="events").fillna(0)
    if kinds:
        st.line_chart(subset)
with path:
    stages = pd.DataFrame({
        "阶段": ["至少一次浏览", "浏览后加购", "浏览→加购→购买"],
        "访客": [funnel["view"], funnel["view_to_cart"], funnel["view_cart_to_purchase"]],
    }).set_index("阶段")
    stages["同一商品"] = [same["viewers"], same["carts"], same["buyers"]]
    stages = stages.rename(columns={"访客": "不限商品"})
    stages["差额"] = stages["不限商品"] - stages["同一商品"]
    st.dataframe(stages)
    st.write(f"完整路径限定同一商品后，少了 {int(stages.iloc[-1]['差额']):,} 人。两种口径均跨会话、按访客去重。")
    st.caption("以下指标不限商品。")
    st.metric("浏览后购买（不限加购）", f"{funnel['view_to_purchase_any']:,}")
    st.write(f"浏览后加购访客占浏览访客：{funnel['view_to_cart'] / funnel['view']:.2%}")
    st.write(f"按序购买访客占浏览访客：{funnel['view_cart_to_purchase'] / funnel['view']:.2%}")
    st.caption(quality["funnel_definition"])
with prediction:
    st.write("14 天历史特征预测未来 7 天购买。根据验证集 PR-AUC 选择模型后，只对测试集评估一次。")
    st.dataframe(pd.DataFrame(model["validation"]).T)
    st.write(f"验证集选定模型：**{model['chosen_by_validation_pr_auc']}**")
    test = model["test"]
    a, b, c, d = st.columns(4)
    a.metric("测试集购买基准率", f"{test['base_rate']:.2%}")
    b.metric("测试集 PR-AUC", f"{test['pr_auc']:.4f}")
    c.metric("前 10% 购买率", f"{test['top_decile_precision']:.2%}")
    d.metric("前 10% 相对提升倍数", f"{test['top_decile_lift']:.2f}×" if test['top_decile_lift'] else "—")
    st.caption("前 10% 指模型分数最高的十分之一访客；这不是干预后的增量效果。")
with caveats:
    st.markdown("""
    - 两种漏斗均按访客跨会话统计，不能视作单次会话转化率。
    - 日志未包含广告曝光、渠道成本或真实成交金额，不能估计 CTR、ROAS 或广告归因。
    - 模型用于购买意愿排序，不证明触达用户会提高购买率；运营建议需用 A/B 测试检验。
    - 数据来自 2015 年的匿名电商站点，不能直接代表当前中国市场。
    """)
    st.code(f"原始 events.csv SHA-256: {quality['raw_sha256']}")
