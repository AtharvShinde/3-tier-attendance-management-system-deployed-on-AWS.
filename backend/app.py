import os
from datetime import date

import pymysql
from flask import Flask, jsonify, request

app = Flask(__name__)


def db():
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ.get("DB_NAME", "attendance"),
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/students")
def list_students():
    with db() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, roll_no, name FROM students ORDER BY roll_no")
        return jsonify(cur.fetchall())


@app.post("/api/students")
def add_student():
    data = request.get_json(force=True)
    roll_no, name = data.get("roll_no", "").strip(), data.get("name", "").strip()
    if not roll_no or not name:
        return {"error": "Roll number and name are required."}, 400
    try:
        with db() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO students (roll_no, name) VALUES (%s, %s)", (roll_no, name))
    except pymysql.err.IntegrityError:
        return {"error": "That roll number already exists."}, 409
    return {"message": "Student added."}, 201


@app.delete("/api/students/<int:student_id>")
def delete_student(student_id):
    with db() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM students WHERE id = %s", (student_id,))
    return {"message": "Student deleted."}


@app.get("/api/attendance")
def get_attendance():
    day = request.args.get("date", str(date.today()))
    with db() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT s.id, s.roll_no, s.name, a.status
               FROM students s
               LEFT JOIN attendance a ON a.student_id = s.id AND a.att_date = %s
               ORDER BY s.roll_no""",
            (day,),
        )
        return jsonify(cur.fetchall())


@app.post("/api/attendance")
def save_attendance():
    data = request.get_json(force=True)
    day = data.get("date", str(date.today()))
    records = data.get("records", [])
    with db() as conn, conn.cursor() as cur:
        for r in records:
            cur.execute(
                """INSERT INTO attendance (student_id, att_date, status)
                   VALUES (%s, %s, %s)
                   ON DUPLICATE KEY UPDATE status = VALUES(status)""",
                (r["student_id"], day, r["status"]),
            )
    return {"message": f"Attendance saved for {day}."}


@app.get("/api/report")
def report():
    with db() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT s.roll_no, s.name,
                      COALESCE(SUM(a.status = 'Present'), 0) AS present,
                      COUNT(a.id) AS total
               FROM students s
               LEFT JOIN attendance a ON a.student_id = s.id
               GROUP BY s.id ORDER BY s.roll_no"""
        )
        rows = cur.fetchall()
    for r in rows:
        r["present"], r["total"] = int(r["present"]), int(r["total"])
        r["percent"] = round(100 * r["present"] / r["total"], 1) if r["total"] else None
    return jsonify(rows)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
