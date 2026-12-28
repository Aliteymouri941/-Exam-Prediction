import altair as alt
import pandas as pd
import streamlit as st
from html import escape
from base64 import b64encode
from pathlib import Path

from prediction import LEVELS, predict_user

st.set_page_config(page_title="پیش‌بینی قبولی آزمون", page_icon="📊", layout="wide")
font_path = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "Vazirmatn.woff2"
font_data = b64encode(font_path.read_bytes()).decode("ascii")
st.markdown("""
<style>
@font-face {
    font-family: "Vazirmatn";
    src: url("data:font/woff2;base64,__FONT_DATA__") format("woff2");
    font-weight: 100 900;
    font-style: normal;
    font-display: swap;
}
.stApp :is(p, h1, h2, h3, h4, h5, h6, button, input, textarea, select, label, li, th, td),
[data-testid="stMetricValue"], [data-testid="stMetricLabel"] {
    font-family: "Vazirmatn", "B Nazanin", Tahoma, sans-serif !important;
}
.stApp, [data-testid="stSidebar"] {
    direction: rtl;
    text-align: right;
    font-family: "Vazirmatn", "B Nazanin", Tahoma, sans-serif;
}
[data-testid="stMarkdownContainer"], [data-testid="stHeading"] {
    direction: rtl;
    text-align: right;
    width: 100%;
}
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3 {
    text-align: right;
    font-family: "Vazirmatn", "B Nazanin", Tahoma, sans-serif;
}
[data-testid="stVegaLiteChart"] {
    direction: ltr;
    unicode-bidi: isolate;
}
.chart-legend {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-start;
    gap: 0.6rem 1.2rem;
    direction: rtl;
    font: 0.85rem/1.9 "Vazirmatn", "B Nazanin", Tahoma, sans-serif;
    margin-bottom: 0.75rem;
}
.chart-legend-item {
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
}
.chart-legend-dot {
    width: 0.75rem;
    height: 0.75rem;
    flex-shrink: 0;
    border-radius: 50%;
}
</style>
""".replace("__FONT_DATA__", font_data), unsafe_allow_html=True)
st.title("پیش‌بینی قبولی آزمون بر اساس سابقه کاربران")
st.write("انتخاب تصادفی کاربران واقعی و محاسبه احتمال قبولی از سابقه هر فرد در چهار سطح سختی")


def connect_database():
    import pyodbc
    config = st.secrets["database"]
    driver = next((name for name in (
        "ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"
    ) if name in pyodbc.drivers()), None)
    if driver is None:
        raise RuntimeError("ODBC Driver 17 یا 18 نصب نیست.")

    def quoted(value):
        return "{" + str(value).replace("}", "}}") + "}"

    return pyodbc.connect(
        f"DRIVER={quoted(driver)};SERVER={quoted(config['server'])};"
        f"DATABASE={quoted(config['name'])};UID={quoted(config['username'])};"
        f"PWD={quoted(config['password'])};Encrypt=yes;TrustServerCertificate=yes;",
        timeout=15,
    )


def fetch_sample(sample_size):
    # Sample unique users first; never join answer options, which could multiply rows.
    query = """
    WITH SampledUsers AS (
        SELECT TOP (?) userID
        FROM dbo.ExamQuestionHistory
        WHERE userID IS NOT NULL
        GROUP BY userID
        ORDER BY NEWID()
    )
    SELECT s.userID AS UserId, d.Difficultytext AS DifficultyName,
           COUNT_BIG(h.ExamQuestionHistoryId) AS TotalQuestions,
           SUM(CAST(CASE WHEN h.UserAnswer = 1 THEN 1 ELSE 0 END AS bigint)) AS Correct,
           SUM(CAST(CASE WHEN h.UserAnswer = 0 THEN 1 ELSE 0 END AS bigint)) AS Wrong,
           SUM(CAST(CASE WHEN h.UserAnswer IS NULL THEN 1 ELSE 0 END AS bigint)) AS Unanswered,
           SUM(CAST(CASE WHEN h.UserAnswer IS NOT NULL AND h.UserAnswer NOT IN (0, 1)
                        THEN 1 ELSE 0 END AS bigint)) AS Invalid
    FROM SampledUsers AS s
    INNER JOIN dbo.ExamQuestionHistory AS h ON h.userID = s.userID
    LEFT JOIN dbo.MultipleQuestions AS q ON q.ID = h.QuestionId
    LEFT JOIN dbo.Difficulty AS d ON d.DifficultyId = q.DifficultyId
    GROUP BY s.userID, d.Difficultytext
    ORDER BY s.userID
    """
    conn = connect_database()
    try:
        conn.timeout = 60
        cursor = conn.cursor()
        cursor.execute(query, int(sample_size))
        return pd.DataFrame.from_records(
            [tuple(row) for row in cursor.fetchall()],
            columns=[column[0] for column in cursor.description],
        )
    finally:
        conn.close()


def normalize_level(value):
    if value is None:
        return None
    return " ".join(str(value).replace("ي", "ی").replace("ك", "ک")
                    .replace("\u200c", " ").split())


def donut_chart(labels, values, center, color, unit):
    data = pd.DataFrame({"بخش": labels, "مقدار": values, "واحد": [unit, unit]})
    ring = alt.Chart(data).mark_arc(innerRadius=70, outerRadius=100).encode(
        theta=alt.Theta("مقدار:Q", stack=True),
        color=alt.Color(
            "بخش:N", scale=alt.Scale(domain=labels, range=[color, "#cbd5e1"]),
            legend=None,
        ),
        order=alt.Order("بخش:N", sort="ascending"),
        tooltip=[alt.Tooltip("بخش:N"), alt.Tooltip("مقدار:Q", format=".2f"),
                 alt.Tooltip("واحد:N")],
    )
    text = alt.Chart(pd.DataFrame({"label": [center]})).mark_text(
        fontSize=24, fontWeight="bold", font="Vazirmatn", dir="ltr", color=color,
    ).encode(text="label:N")
    return (ring + text).properties(height=260).configure(font="Vazirmatn").configure_view(stroke=None)


def chart_legend(labels, color):
    # Native HTML preserves Persian shaping and bidi layout outside Vega's canvas.
    items = "".join(
        f'<span class="chart-legend-item"><span class="chart-legend-dot" '
        f'style="background:{escape(shade)}"></span><span>{escape(label)}</span></span>'
        for label, shade in zip(labels, (color, "#cbd5e1"))
    )
    st.markdown(f'<div class="chart-legend" dir="rtl">{items}</div>', unsafe_allow_html=True)


def calculate_results(history, counts, threshold):
    history = history.copy()
    history["DifficultyName"] = history["DifficultyName"].map(normalize_level)
    excluded = int(history.loc[~history["DifficultyName"].isin(LEVELS), "TotalQuestions"].sum())
    rows, details = [], []
    distribution = None
    groups = history.groupby("UserId", sort=True)
    progress = st.progress(0, text="محاسبه احتمال قبولی...")
    try:
        for index, (user_id, records) in enumerate(groups):
            rates = []
            row = {"شناسه کاربر": int(user_id)}
            for level in LEVELS:
                level_rows = records[records["DifficultyName"] == level]
                total = int(level_rows["TotalQuestions"].sum())
                correct = int(level_rows["Correct"].sum())
                rate = correct / total if total else 0.0
                rates.append(rate)
                row[f"سابقه {level}"] = total
                row[f"موفقیت {level} (%)"] = rate * 100
                details.append({
                    "شناسه کاربر": int(user_id), "سطح": level, "کل": total,
                    "صحیح": correct, "غلط": int(level_rows["Wrong"].sum()),
                    "نزده": int(level_rows["Unanswered"].sum()), "موفقیت (%)": rate * 100,
                })
            prediction = predict_user(rates, counts, threshold)
            row["نمره مورد انتظار (%)"] = prediction["expected_score"]
            row["احتمال قبولی (%)"] = prediction["pass_probability"] * 100
            row["سطح‌های موردنیاز بدون سابقه"] = sum(
                count > 0 and row[f"سابقه {level}"] == 0
                for level, count in zip(LEVELS, counts)
            )
            rows.append(row)
            if distribution is None:
                distribution = prediction["distribution"].copy()
            else:
                distribution += prediction["distribution"]
            if index % 50 == 0:
                progress.progress((index + 1) / len(groups))
    finally:
        progress.empty()
    return {
        "users": pd.DataFrame(rows), "history": pd.DataFrame(details),
        "distribution": distribution, "counts": counts, "threshold": threshold,
        "excluded": excluded, "minimum_correct": prediction["minimum_correct"],
    }


st.sidebar.header("تنظیمات آزمون")
with st.sidebar.form("prediction_settings"):
    sample_size = st.number_input("تعداد کاربران نمونه", 1, 100000, 500, step=1)
    counts = [int(st.number_input(f"تعداد سؤال {level}", 0, 100, default))
              for level, default in zip(LEVELS, (10, 15, 15, 10))]
    threshold = st.slider("حدنصاب قبولی (درصد)", 0, 100, 50)
    submitted = st.form_submit_button("انتخاب نمونه جدید و پیش‌بینی")

st.caption("بارم برابر؛ بدون نمره منفی. غلط و نزده در مخرج هستند؛ سطح بدون سابقه احتمال صفر دارد.")
if submitted:
    st.session_state.pop("prediction_result", None)
    if not sum(counts):
        st.error("حداقل یک سؤال انتخاب کنید.")
    else:
        try:
            with st.spinner("در حال انتخاب کاربران و خواندن سابقه از SQL Server..."):
                history = fetch_sample(sample_size)
        except Exception:
            st.error("خواندن سابقه ناموفق بود. اتصال شبکه، تنظیمات .streamlit/secrets.toml، نصب ODBC و دسترسی خواندن جدول‌ها را بررسی کنید.")
        else:
            if history.empty:
                st.warning("هیچ کاربری دارای سابقه پیدا نشد.")
            elif history["Invalid"].sum():
                st.error("UserAnswer در سابقه منتخب مقداری غیر از ۰، ۱ یا NULL دارد؛ ابتدا داده‌ها را بررسی کنید.")
            else:
                result = calculate_results(history, counts, threshold)
                result["requested"] = sample_size
                st.session_state["prediction_result"] = result

result = st.session_state.get("prediction_result")
if result is None:
    st.info("تنظیمات را وارد کنید و دکمه پیش‌بینی را بزنید.")
else:
    users = result["users"]
    n = len(users)
    if n < result["requested"]:
        st.warning(f"فقط {n:,} کاربر دارای سابقه وجود داشت؛ همه انتخاب شدند.")
    if result["excluded"]:
        st.warning(f"{result['excluded']:,} رکورد با سؤال نامشخص یا سطح ناشناخته از محاسبه سابقه کنار گذاشته شد.")
    missing = int((users["سطح‌های موردنیاز بدون سابقه"] > 0).sum())
    if missing:
        st.warning(f"{missing:,} کاربر در حداقل یک سطح موردنیاز سابقه ندارند؛ احتمال آن سطح صفر لحاظ شد.")
    expected_passed = users["احتمال قبولی (%)"].sum() / 100
    cols = st.columns(4)
    cols[0].metric("کاربران منتخب", f"{n:,}")
    cols[1].metric("میانگین نمره مورد انتظار", f"{users['نمره مورد انتظار (%)'].mean():.2f}%")
    cols[2].metric("نرخ قبولی مورد انتظار", f"{expected_passed / n * 100:.2f}%")
    cols[3].metric("تعداد مورد انتظار قبول‌شده‌ها", f"{expected_passed:,.2f} نفر")
    composition = "، ".join(f"{count} {level}" for level, count in zip(LEVELS, result["counts"]))
    st.write(f"آزمون: {composition}؛ حدنصاب {result['threshold']}٪؛ حداقل {result['minimum_correct']} پاسخ صحیح.")
    st.caption("نتایج مربوط به آخرین اجرا هستند. هر بار زدن دکمه پیش‌بینی، نمونه تصادفی تازه‌ای انتخاب می‌کند.")
    st.subheader("خلاصه تصویری پیش‌بینی")
    mean_score = float(users["نمره مورد انتظار (%)"].mean())
    pass_rate = expected_passed / n * 100
    chart_columns = st.columns(3)
    with chart_columns[0]:
        st.markdown("**میانگین نمره مورد انتظار**")
        st.altair_chart(donut_chart(
            ["میانگین نمره", "فاصله تا نمره ۱۰۰"], [mean_score, 100 - mean_score],
            f"{mean_score:.2f}%", "#2563eb", "درصد",
        ), width="stretch")
        chart_legend(["میانگین نمره", "فاصله تا نمره ۱۰۰"], "#2563eb")
        st.caption("میانگین نمره کاربران از ۱۰۰؛ بیانگر نرخ قبولی نیست.")
    with chart_columns[1]:
        st.markdown("**نرخ قبولی مورد انتظار**")
        st.altair_chart(donut_chart(
            ["قبولی مورد انتظار", "مردودی مورد انتظار"], [pass_rate, 100 - pass_rate],
            f"{pass_rate:.2f}%", "#059669", "درصد",
        ), width="stretch")
        chart_legend(["قبولی مورد انتظار", "مردودی مورد انتظار"], "#059669")
        st.caption("سهم مورد انتظار قبولی و مردودی از کل کاربران منتخب.")
    with chart_columns[2]:
        st.markdown("**تعداد مورد انتظار قبول‌شده‌ها**")
        st.altair_chart(donut_chart(
            ["قبول‌شده‌ها", "مردودشده‌ها"], [expected_passed, n - expected_passed],
            f"{expected_passed:,.2f}", "#7c3aed", "نفر",
        ), width="stretch")
        chart_legend(["قبول‌شده‌ها", "مردودشده‌ها"], "#7c3aed")
        st.caption(f"{expected_passed:,.2f} نفر از {n:,} نفر؛ تعداد مورد انتظار و غیرقطعی.")
    st.subheader("پیش‌بینی هر کاربر")
    st.dataframe(users.round(2), hide_index=True, width="stretch")
    st.download_button("دانلود نتایج CSV", users.to_csv(index=False).encode("utf-8-sig"),
                       "exam_predictions.csv", "text/csv")
    with st.expander("جزئیات صحیح، غلط و نزده"):
        st.dataframe(result["history"].round(2), hide_index=True, width="stretch")
    st.subheader("توزیع پیش‌بینی‌شده نمرات")
    total = sum(result["counts"])
    chart = pd.DataFrame({
        "نمره از ۱۰۰": [100 * k / total for k in range(total + 1)],
        "تعداد مورد انتظار کاربران": result["distribution"],
    })
    st.bar_chart(chart, x="نمره از ۱۰۰", y="تعداد مورد انتظار کاربران")
    st.caption("فرض مدل: استقلال پاسخ سؤال‌ها و معتبر بودن عملکرد گذشته برای آزمون جدید. تعداد مورد انتظار قبول‌شده‌ها، تعداد قطعی نیست.")
