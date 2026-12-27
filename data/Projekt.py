import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import pyodbc

# تنظیمات صفحه
st.set_page_config(
    page_title="شبیه‌ساز آزمون",
    page_icon="📊",
    layout="wide"
)


# اعمال استایل راست‌به‌چپ (RTL)
st.markdown(
    """
    <style>
    body, .stApp {
        direction: rtl;
        text-align: right;
    }
    .stSelectbox, .stNumberInput, .stMarkdown, p, h1, h2, h3, h4 {
        direction: rtl;
        text-align: right;
    }
    </style>
    """,
    unsafe_allow_html=True
)

st.title("🎯 شبیه‌ساز هوشمند پیش‌بینی نمرات آزمون (متصل به پایگاه داده)")
st.write("در این بخش داده‌ها به صورت مستقیم از دیتابیس خوانده شده و شبیه‌سازی انجام می‌شود.")

# --- تابع اتصال به دیتابیس SQL Server ---
@st.cache_data
def get_difficulty_data_from_db():
    try:
        # تنظیمات کانکشن استرینگ (نام سرور و دیتابیس خودت رو اینجا وارد کن)
        # اگر از Windows Authentication استفاده می‌کنی:
        connection_string = (
            "DRIVER={ODBC Driver 17 for SQL Server};"
            "SERVER=localhost\\SQLEXPRESS;"  # نام سرور یا لوکال هاست شما
            "DATABASE=YourDatabaseName;"     # نام دیتابیس شما
            "Trusted_connection=yes;"
        )
        
        conn = pyodbc.connect(connection_string)
        query = "SELECT DifficultyId, DifficultyName, CorrectPercent FROM YourTableName" # کوئری جدول شما
        df_db = pd.read_sql(query, conn)
        conn.close()
        return df_db
    except Exception as e:
        # حالت فال‌بک (اگر ارتباط برقرار نشد یا در حال تست بودی، از مقادیر پیش‌فرض استفاده می‌کنه)
        data_fallback = {
            'DifficultyId': [1, 2, 3, 4],
            'DifficultyName': ['خیلی سخت', 'سخت', 'متوسط', 'آسان'],
            'CorrectPercent': [57.08, 62.24, 62.28, 60.87]
        }
        return pd.DataFrame(data_fallback)

# بارگذاری داده‌های سختی
df_difficulties = get_difficulty_data_from_db()

# --- سایدبار برای تنظیمات ورودی کاربر ---
st.sidebar.header("⚙️ تنظیمات شبیه‌سازی")

# ۱. اینپوت تعداد کل کاربران
total_users = st.sidebar.number_input("تعداد کل کاربران (UserIDs):", min_value=100, max_value=100000, value=5000, step=500)

st.sidebar.subheader("تعداد سوالات بر اساس سطح سختی:")
# ۲. اینپوت تعداد سوال برای هر سطح
q_very_hard = st.sidebar.number_input("سوالات 'خیلی سخت':", min_value=0, max_value=100, value=10)
q_hard = st.sidebar.number_input("سوالات 'سخت':", min_value=0, max_value=100, value=15)
q_medium = st.sidebar.number_input("سوالات 'متوسط':", min_value=0, max_value=100, value=15)
q_easy = st.sidebar.number_input("سوالات 'آسان':", min_value=0, max_value=100, value=10)

total_questions = q_very_hard + q_hard + q_medium + q_easy
passing_score = st.sidebar.slider("نمره حد نصاب قبولی (از ۱۰۰):", min_value=0, max_value=100, value=50)

# دکمه اجرای شبیه‌سازی
if st.sidebar.button("🚀 اجرای شبیه‌سازی و پیش‌بینی"):
    if total_questions == 0:
        st.error("لطفاً حداقل تعداد سوالات را بیشتر از صفر وارد کنید!")
    else:
        with st.spinner("در حال خواندن آمار از دیتابیس و شبیه‌سازی..."):
            
            # استخراج درصد موفقیت از داده‌های دیتابیس
            success_rates = {}
            for index, row in df_difficulties.iterrows():
                success_rates[row['DifficultyName']] = row['CorrectPercent'] / 100.0
            
            # مقادیر پیش‌فرض امن اگر نام سطح متفاوت بود
            vh_rate = success_rates.get('خیلی سخت', 0.57)
            h_rate = success_rates.get('سخت', 0.62)
            m_rate = success_rates.get('متوسط', 0.62)
            e_rate = success_rates.get('آسان', 0.60)

            # شبیه‌سازی کاربران
            user_ids = [f"User_{i+1}" for i in range(total_users)]
            
            np.random.seed(42)
            user_abilities = np.random.normal(loc=1.0, scale=0.2, size=total_users)
            user_abilities = np.clip(user_abilities, 0.5, 1.5)
            
            scores = []
            for ability in user_abilities:
                correct_vh = np.random.binomial(q_very_hard, min(1.0, vh_rate * ability))
                correct_h = np.random.binomial(q_hard, min(1.0, h_rate * ability))
                correct_m = np.random.binomial(q_medium, min(1.0, m_rate * ability))
                correct_e = np.random.binomial(q_easy, min(1.0, e_rate * ability))
                
                total_correct = correct_vh + correct_h + correct_m + correct_e
                score_percentage = (total_correct / total_questions) * 100
                scores.append(score_percentage)
            
            df_results = pd.DataFrame({
                'UserId': user_ids,
                'Score': scores
            })
            
            passed_count = sum(1 for s in scores if s >= passing_score)
            pass_percentage = (passed_count / total_users) * 100
            
            # --- نمایش نتایج ---
            st.success("شبیه‌سازی با موفقیت انجام شد! 🎉")
            
            col1, col2, col3 = st.columns(3)
            col1.metric("تعداد کل شرکت‌کنندگان", f"{total_users:,}")
            col2.metric("میانگین نمره کل", f"{np.mean(scores):.2f}%")
            col3.metric("درصد قبولی نهایی", f"{pass_percentage:.2f}%", f"{passed_count} نفر قبول")
            
            st.subheader("📋 نمونه نتایج پیش‌بینی‌شده برای کاربران:")
            st.dataframe(df_results.head(10))
            
            # --- رسم نمودار توزیع نمرات ---
            st.subheader("📈 نمودار توزیع نمرات کاربران")
            fig, ax = plt.subplots(figsize=(10, 5))
            n, bins, patches = ax.hist(scores, bins=20, color='#4CAF50', edgecolor='black', alpha=0.8)
            
            for i in range(len(patches)):
                if bins[i] >= passing_score:
                    patches[i].set_facecolor('#2196F3')
            
            ax.axvline(passing_score, color='red', linestyle='--', linewidth=2, label=f'مرز قبولی ({passing_score}%)')
            ax.set_title("توزیع فراوانی نمرات پیش‌بینی‌شده کاربران")
            ax.set_xlabel("نمره (درصد)")
            ax.set_ylabel("تعداد کاربران")
            ax.legend()
            ax.grid(True, linestyle=':', alpha=0.6)
            
            st.pyplot(fig)

else:
    st.info("👈 لطفاً از منوی سمت راست پارامترها را تنظیم کرده و روی دکمه‌ی **«اجرای شبیه‌سازی و پیش‌بینی»** کلیک کنید.")
