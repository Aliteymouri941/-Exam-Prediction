import pandas as pd
import streamlit as st

from prediction import LEVELS, predict_user

st.set_page_config(page_title="پیش‌بینی قبولی آزمون", page_icon="📊", layout="wide")
st.markdown("<style>.stApp, [data-testid='stSidebar'] {direction:rtl;text-align:right;}</style>",
            unsafe_allow_html=True)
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
    st.subheader("پیش‌بینی هر کاربر")
    st.dataframe(users.round(2), hide_index=True, width="stretch")
    st.download_button("دانلود نتایج CSV", users.to_csv(index=False).encode("utf-8-sig"),
                       "exam_predictions.csv", "text/csv")
    with st.expander("جزئیات صحیح، غلط و نزده"):
        st.dataframe(result["history"].round(2), hide_index=True, width="stretch")
    st.subheader("توزیع پیش‌بینی‌شده نمرات")
    total = sum(result["counts"])
    chart = pd.DataFrame({
        "نمره (%)": [100 * k / total for k in range(total + 1)],
        "تعداد مورد انتظار کاربران": result["distribution"],
    })
    st.bar_chart(chart, x="نمره (%)", y="تعداد مورد انتظار کاربران")
    st.caption("فرض مدل: استقلال پاسخ سؤال‌ها و معتبر بودن عملکرد گذشته برای آزمون جدید. تعداد مورد انتظار قبول‌شده‌ها، تعداد قطعی نیست.")
