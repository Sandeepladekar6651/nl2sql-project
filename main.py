import sqlite3
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from vanna_service import NL2SQLService
from sql_security import SQLValidationError


app = FastAPI(
    title="NL2SQL API",
    description="Convert natural language questions into SQL queries",
    version="1.0"
)


class QuestionRequest(BaseModel):
    question: str


service = None

def get_service():
    global service

    if service is None:
        service = NL2SQLService("clinic.db")

    return service


@app.get("/")
def root():
    return {"message": "NL2SQL API is running"}


@app.get("/health")
def health():

    try:
        db_uri = "file:clinic.db?mode=ro"

        with sqlite3.connect(db_uri, uri=True) as conn:
            conn.execute("SELECT 1").fetchone()

        return {
            "status": "healthy",
            "database": "connected"
        }

    except sqlite3.Error:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "unhealthy",
                "database": "disconnected"
            }
        )


@app.post("/chat")
def chat(request: QuestionRequest):

    try:
        question = request.question

        nl2sql_service = get_service()
        sql_query = nl2sql_service.generate_sql(question)
        result = nl2sql_service.run_query(sql_query)

        return {
            "question": question,
            "sql": sql_query,
            "result": result
        }

    except SQLValidationError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An internal server error occurred."
        )
