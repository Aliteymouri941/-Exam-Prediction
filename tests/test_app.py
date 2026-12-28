import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "data"))


class DashboardTests(unittest.TestCase):
    def app(self):
        app = AppTest.from_file(str(ROOT / "data" / "Projekt.py"), default_timeout=30)
        app.secrets["database"] = {
            "server": "test", "name": "test", "username": "test", "password": "test",
        }
        return app

    def connection(self, rows):
        conn = MagicMock()
        cursor = conn.cursor.return_value
        cursor.description = [(name,) for name in (
            "UserId", "DifficultyName", "TotalQuestions", "Correct", "Wrong", "Unanswered", "Invalid"
        )]
        cursor.fetchall.return_value = rows
        return conn

    def test_sample_prediction_and_persisted_result(self):
        conn = self.connection([
            (10, "خیلی سخت", 10, 3, 5, 2, 0),
            (10, "سخت", 10, 6, 3, 1, 0),
            (10, "متوسط", 10, 5, 4, 1, 0),
            (10, "آسان", 10, 8, 1, 1, 0),
            (20, "آسان", 2, 1, 0, 1, 0),
        ])
        with patch("pyodbc.drivers", return_value=["ODBC Driver 18 for SQL Server"]), \
             patch("pyodbc.connect", return_value=conn) as connect:
            app = self.app().run()
            self.assertEqual(len(app.exception), 0)
            app.number_input[0].set_value(3)
            for widget, value in zip(app.number_input[1:], [1, 5, 2, 2]):
                widget.set_value(value)
            app.button[0].click().run()
            self.assertEqual(len(app.exception), 0)
            users = app.session_state["prediction_result"]["users"]
            self.assertAlmostEqual(users.iloc[0]["احتمال قبولی (%)"], 82.692672)
            self.assertEqual(users.iloc[1]["احتمال قبولی (%)"], 0)
            self.assertEqual(users.iloc[1]["سطح‌های موردنیاز بدون سابقه"], 3)
            self.assertEqual(len(app.warning), 2)
            self.assertEqual(connect.call_count, 1)
            app.run()
            self.assertEqual(connect.call_count, 1)
            self.assertEqual(len(app.exception), 0)
            conn.close.assert_called_once()

    def test_zero_questions_do_not_query_database(self):
        with patch("pyodbc.connect") as connect:
            app = self.app().run()
            for widget in app.number_input[1:]:
                widget.set_value(0)
            app.button[0].click().run()
            self.assertEqual(len(app.error), 1)
            self.assertEqual(len(app.exception), 0)
            connect.assert_not_called()

    def test_connection_failure_is_visible(self):
        with patch("pyodbc.drivers", return_value=["ODBC Driver 18 for SQL Server"]), \
             patch("pyodbc.connect", side_effect=RuntimeError("private connection detail")):
            app = self.app().run()
            app.button[0].click().run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(len(app.error), 1)
            self.assertNotIn("private connection detail", app.error[0].value)


if __name__ == "__main__":
    unittest.main()
