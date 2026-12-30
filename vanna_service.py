import os
import sqlite3
import pandas as pd
from pathlib import Path
import google.generativeai as genai
from dotenv import load_dotenv
from sql_security import validate_read_only_sql, SQLValidationError


load_dotenv()


class NL2SQLService:
    """
    Service responsible for converting
    natural language questions into SQL queries.
    """

    def __init__(self, db_path: str):

        self.db_path = db_path

        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise ValueError("GEMINI_API_KEY not found in environment variables")

        genai.configure(api_key=api_key)

        self.model = genai.GenerativeModel("models/gemini-2.5-flash")

    def _get_schema(self):
        """
        Extract database schema for prompting.
        """

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = cursor.fetchall()

        schema = ""

        for table in tables:

            table_name = table[0]

            cursor.execute(f"PRAGMA table_info({table_name});")
            columns = cursor.fetchall()

            schema += f"\nTable: {table_name}\n"

            for col in columns:
                schema += f"{col[1]} ({col[2]})\n"

        conn.close()

        return schema

    def _clean_sql(self, sql: str) -> str:
        """Remove Markdown formatting from LLM-generated SQL."""

        if not sql or not sql.strip():
            raise SQLValidationError("Generated SQL is empty.")

        sql = sql.strip()
        sql = sql.replace("```sql", "").replace("```", "")
        sql = sql.strip()

        return sql

    def _validate_sql(self, sql: str) -> str:
        """Validate SQL using the SQLGlot-based security validator."""

        return validate_read_only_sql(sql)

    def generate_sql(self, question: str):
        """Convert a natural language question into a validated SQL query."""

        if not question or not question.strip():
            raise ValueError("Question cannot be empty.")

        schema = self._get_schema()

        prompt = f"""
        You are a SQL expert.

        Convert the following natural language question into
        a valid SQLite SQL query.

        Rules:
        1. Generate only SELECT queries.
        2. Do not generate INSERT, UPDATE, DELETE, DROP,
           ALTER, CREATE, or other write operations.
        3. Generate only one SQL statement.
        4. Do not access SQLite internal tables.
        5. Return only the SQL query without explanations.

        Database Schema:
        {schema}

        Question:
        {question}
        """

        response = self.model.generate_content(prompt)

        if not response or not response.text:
            raise ValueError("Gemini did not return a SQL query.")

        sql_query = self._clean_sql(response.text)

        # Validate before returning generated SQL
        sql_query = self._validate_sql(sql_query)

        return sql_query

    def run_query(self, sql_query: str):
        """Execute a validated SQL query using a read-only connection."""

        validated_sql = self._validate_sql(sql_query)

        db_path = Path(self.db_path).resolve()

        if not db_path.is_file():
            raise FileNotFoundError(f"Database not found: {db_path}")

        db_uri = f"{db_path.as_uri()}?mode=ro"

        conn = sqlite3.connect(
            db_uri,
            uri=True,
            timeout=5
        )

        try:
            conn.execute("PRAGMA query_only = ON")

            df = pd.read_sql_query(validated_sql, conn)

            return df.to_dict(orient="records")

        finally:
            conn.close()
