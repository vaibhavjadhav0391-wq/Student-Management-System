import os
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE_PATH = os.path.join(BASE_DIR, "database", "students.db")


class _CompatRow(dict):
    """Dict-like row supporting both string column keys and integer positional indexing."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class _PgCursorWrapper:
    """Wrap psycopg2 RealDictCursor to return _CompatRow objects."""

    def __init__(self, cursor):
        self._cursor = cursor

    def fetchone(self):
        row = self._cursor.fetchone()
        return _CompatRow(row) if row is not None else None

    def fetchall(self):
        return [_CompatRow(r) for r in self._cursor.fetchall()]

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class _PgConnectionWrapper:
    """Provide sqlite3-compatible execute/executemany/commit/rollback/close over psycopg2."""

    def __init__(self, pg_conn):
        self._conn = pg_conn
        self.is_postgres = True

    def _convert_sql(self, sql: str) -> str:
        return sql.replace("?", "%s")

    def execute(self, sql: str, params=()):
        from psycopg2.extras import RealDictCursor
        cur = self._conn.cursor(cursor_factory=RealDictCursor)
        converted = self._convert_sql(sql)
        if params:
            cur.execute(converted, params)
        else:
            cur.execute(converted)
        return _PgCursorWrapper(cur)

    def executemany(self, sql: str, seq_of_params):
        cur = self._conn.cursor()
        cur.executemany(self._convert_sql(sql), seq_of_params)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


def _get_database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def is_postgres_enabled() -> bool:
    url = _get_database_url()
    return url.startswith("postgresql://")


def get_db_connection():
    """Return a PostgreSQL connection if DATABASE_URL is set, otherwise local SQLite."""
    db_url = _get_database_url()
    if db_url.startswith("postgresql://"):
        import psycopg2
        pg_conn = psycopg2.connect(db_url)
        return _PgConnectionWrapper(pg_conn)

    os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Initialize database tables, run non-destructive migrations, and seed initial data if empty."""
    conn = get_db_connection()
    pg = getattr(conn, "is_postgres", False)
    pk_def = "SERIAL PRIMARY KEY" if pg else "INTEGER PRIMARY KEY AUTOINCREMENT"

    conn.execute(f"""
    CREATE TABLE IF NOT EXISTS students(
        id {pk_def},
        name TEXT NOT NULL,
        usn TEXT UNIQUE NOT NULL,
        gender TEXT NOT NULL,
        dob TEXT NOT NULL,
        blood_group TEXT NOT NULL,
        email TEXT NOT NULL,
        phone TEXT NOT NULL,
        address TEXT NOT NULL,
        city TEXT NOT NULL,
        state TEXT NOT NULL,
        pincode TEXT NOT NULL,
        department TEXT NOT NULL,
        semester INTEGER NOT NULL,
        section TEXT NOT NULL,
        batch TEXT NOT NULL,
        father_name TEXT NOT NULL,
        mother_name TEXT NOT NULL,
        parent_phone TEXT NOT NULL,
        github TEXT,
        linkedin TEXT,
        class_name TEXT DEFAULT '',
        branch TEXT DEFAULT '',
        admission_date TEXT DEFAULT '',
        academic_details TEXT DEFAULT '',
        guardian_name TEXT DEFAULT '',
        photo TEXT DEFAULT '',
        created_at TEXT DEFAULT ''
    )
    """)

    # Non-destructive column migrations for existing tables
    if pg:
        existing_cols = {
            row["column_name"]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'students'"
            ).fetchall()
        }
    else:
        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(students)").fetchall()
        }

    new_columns = {
        "class_name": "TEXT DEFAULT ''",
        "branch": "TEXT DEFAULT ''",
        "admission_date": "TEXT DEFAULT ''",
        "academic_details": "TEXT DEFAULT ''",
        "guardian_name": "TEXT DEFAULT ''",
        "photo": "TEXT DEFAULT ''",
        "created_at": "TEXT DEFAULT ''",
    }
    for col_name, col_def in new_columns.items():
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE students ADD COLUMN {col_name} {col_def}")

    conn.execute(f"""
    CREATE TABLE IF NOT EXISTS admins(
        id {pk_def},
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL DEFAULT 'Administrator',
        created_at TEXT NOT NULL
    )
    """)

    conn.execute(f"""
    CREATE TABLE IF NOT EXISTS profile_change_requests(
        id {pk_def},
        student_id INTEGER NOT NULL,
        student_usn TEXT NOT NULL,
        student_name TEXT NOT NULL,
        requested_changes TEXT NOT NULL,
        reason TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        admin_note TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        reviewed_at TEXT DEFAULT '',
        reviewed_by TEXT DEFAULT ''
    )
    """)

    admin_count = conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0]
    if admin_count == 0:
        conn.execute(
            "INSERT INTO admins (username, password_hash, full_name, created_at) VALUES (?, ?, ?, ?)",
            (
                "admin",
                generate_password_hash("admin123"),
                "System Administrator",
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )

    student_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    if student_count == 0:
        _seed_sample_students(conn)

    conn.commit()
    conn.close()


def _seed_sample_students(conn):
    """Populate 35 realistic student records across classes, branches, and departments."""
    sample_students = [
        ("Aarav Deshmukh", "1SV23AI001", "Male", "2005-03-14", "O+", "aarav.deshmukh@college.edu", "9823011001", "12 MG Road, Shivajinagar", "Pune", "Maharashtra", "411005", "AIML", 5, "A", "2023-2027", "Rajesh Deshmukh", "Sunita Deshmukh", "9823011901", "https://github.com/aaravd", "https://linkedin.com/in/aaravd", "TE-AIML", "Artificial Intelligence & ML", "2023-08-10", "CGPA: 8.9 | Active AI Club Member"),
        ("Rohan Patil", "1SV23AI002", "Male", "2005-07-22", "B+", "rohan.patil@college.edu", "9823011002", "45 Station Road", "Nashik", "Maharashtra", "422001", "AIML", 5, "A", "2023-2027", "Suresh Patil", "Kavita Patil", "9823011902", "https://github.com/rohanp", "https://linkedin.com/in/rohanp", "TE-AIML", "Artificial Intelligence & ML", "2023-08-11", "CGPA: 8.6 | Hackathon Finalist"),
        ("Sneha Kulkarni", "1SV23AI003", "Female", "2005-11-05", "A+", "sneha.kulkarni@college.edu", "9823011003", "88 Tilak Nagar", "Pune", "Maharashtra", "411030", "AIML", 5, "A", "2023-2027", "Prakash Kulkarni", "Meena Kulkarni", "9823011903", "https://github.com/snehak", "https://linkedin.com/in/snehak", "TE-AIML", "Artificial Intelligence & ML", "2023-08-11", "CGPA: 9.2 | Class Topper"),
        ("Priya Joshi", "1SV23CS004", "Female", "2005-01-19", "AB+", "priya.joshi@college.edu", "9823011004", "21 Saraswati Colony", "Nagpur", "Maharashtra", "440001", "CSE", 5, "B", "2023-2027", "Anil Joshi", "Rekha Joshi", "9823011904", "https://github.com/priyaj", "https://linkedin.com/in/priyaj", "TE-CSE", "Computer Science & Engg", "2023-08-12", "CGPA: 8.8 | Coding Lead"),
        ("Aditya Shinde", "1SV22CS005", "Male", "2004-06-12", "O+", "aditya.shinde@college.edu", "9823011005", "19FC Road", "Pune", "Maharashtra", "411004", "CSE", 7, "A", "2022-2026", "Mahesh Shinde", "Vandana Shinde", "9823011905", "https://github.com/adityas", "https://linkedin.com/in/adityas", "BE-CSE", "Computer Science & Engg", "2022-08-18", "CGPA: 8.5 | Placed at TCS"),
        ("Ananya Pawar", "1SV24AI006", "Female", "2006-04-28", "B-", "ananya.pawar@college.edu", "9823011006", "77 Market Yard", "Kolhapur", "Maharashtra", "416001", "AIML", 3, "A", "2024-2028", "Sanjay Pawar", "Pooja Pawar", "9823011906", "", "", "SE-AIML", "Artificial Intelligence & ML", "2024-08-05", "CGPA: 8.7 | Robotics Enthusiast"),
        ("Vikram Sawant", "1SV22IS007", "Male", "2004-09-03", "A-", "vikram.sawant@college.edu", "9823011007", "34 Dadar West", "Mumbai", "Maharashtra", "400028", "ISE", 7, "A", "2022-2026", "Deepak Sawant", "Seema Sawant", "9823011907", "https://github.com/vikrams", "", "BE-ISE", "Information Science", "2022-08-19", "CGPA: 8.3 | Cloud Intern"),
        ("Neha Gaikwad", "1SV23EC008", "Female", "2005-12-17", "O-", "neha.gaikwad@college.edu", "9823011008", "56 Camp Area", "Satara", "Maharashtra", "415001", "ECE", 5, "A", "2023-2027", "Ramesh Gaikwad", "Asha Gaikwad", "9823011908", "", "https://linkedin.com/in/nehag", "TE-ECE", "Electronics & Comm", "2023-08-14", "CGPA: 8.9 | VLSI Project"),
        ("Siddharth More", "1SV24CS009", "Male", "2006-02-11", "B+", "siddharth.more@college.edu", "9823011009", "9 Laxmi Nagar", "Thane", "Maharashtra", "400601", "CSE", 3, "B", "2024-2028", "Vinod More", "Nanda More", "9823011909", "https://github.com/sidmore", "", "SE-CSE", "Computer Science & Engg", "2024-08-06", "CGPA: 8.1 | Web Dev Team"),
        ("Pooja Bhosale", "1SV25AI010", "Female", "2007-05-25", "A+", "pooja.bhosale@college.edu", "9823011010", "101 Baner Road", "Pune", "Maharashtra", "411045", "AIML", 1, "A", "2025-2029", "Ashok Bhosale", "Lata Bhosale", "9823011910", "", "", "FE-AIML", "Artificial Intelligence & ML", "2025-08-02", "Fresher | Merit Scholarship"),
        ("Omkar Chavan", "1SV23ME011", "Male", "2005-08-09", "O+", "omkar.chavan@college.edu", "9823011011", "62 Industrial Estate", "Aurangabad", "Maharashtra", "431001", "ME", 5, "A", "2023-2027", "Nitin Chavan", "Shobha Chavan", "9823011911", "", "", "TE-ME", "Mechanical Engineering", "2023-08-15", "CGPA: 7.9 | BAJA SAE Team"),
        ("Tanvi Gokhale", "1SV22CS012", "Female", "2004-10-30", "AB-", "tanvi.gokhale@college.edu", "9823011012", "15 Kothrud", "Pune", "Maharashtra", "411038", "CSE", 7, "B", "2022-2026", "Milind Gokhale", "Swati Gokhale", "9823011912", "https://github.com/tanvig", "https://linkedin.com/in/tanvig", "BE-CSE", "Computer Science & Engg", "2022-08-20", "CGPA: 9.4 | Gold Medalist Track"),
        ("Karan Verma", "1SV23IS013", "Male", "2005-04-16", "B+", "karan.verma@college.edu", "9823011013", "29 Indiranagar", "Bengaluru", "Karnataka", "560038", "ISE", 5, "A", "2023-2027", "Rakesh Verma", "Anita Verma", "9823011913", "https://github.com/karanv", "", "TE-ISE", "Information Science", "2023-08-12", "CGPA: 8.4 | Open Source Contributor"),
        ("Ishita Nair", "1SV24AI014", "Female", "2006-07-08", "O+", "ishita.nair@college.edu", "9823011014", "40 Koramangala", "Bengaluru", "Karnataka", "560034", "AIML", 3, "B", "2024-2028", "Suresh Nair", "Geeta Nair", "9823011914", "https://github.com/ishitan", "https://linkedin.com/in/ishitan", "SE-AIML", "Artificial Intelligence & ML", "2024-08-07", "CGPA: 9.0 | ML Research Intern"),
        ("Pranav Kadam", "1SV22EE015", "Male", "2004-03-21", "A+", "pranav.kadam@college.edu", "9823011015", "82 Shivaji Park", "Mumbai", "Maharashtra", "400016", "EEE", 8, "A", "2022-2026", "Vijay Kadam", "Archana Kadam", "9823011915", "", "", "BE-EEE", "Electrical & Electronics", "2022-08-21", "CGPA: 8.2 | Power Systems Lab"),
        ("Meera Deshpande", "1SV23CS016", "Female", "2005-09-14", "B+", "meera.deshpande@college.edu", "9823011016", "14 Deccan Gymkhana", "Pune", "Maharashtra", "411004", "CSE", 5, "A", "2023-2027", "Shrikant Deshpande", "Madhuri Deshpande", "9823011916", "https://github.com/meerad", "https://linkedin.com/in/meerad", "TE-CSE", "Computer Science & Engg", "2023-08-10", "CGPA: 9.1 | IEEE Student Chair"),
        ("Nikhil Jadhav", "1SV24CV017", "Male", "2006-01-27", "O+", "nikhil.jadhav@college.edu", "9823011017", "55 Rajarampuri", "Kolhapur", "Maharashtra", "416008", "CV", 3, "A", "2024-2028", "Bhausaheb Jadhav", "Sushila Jadhav", "9823011917", "", "", "SE-CV", "Civil Engineering", "2024-08-08", "CGPA: 8.0 | Structural Design"),
        ("Divya Iyer", "1SV25CS018", "Female", "2007-06-19", "A+", "divya.iyer@college.edu", "9823011018", "7 Malleshwaram", "Bengaluru", "Karnataka", "560003", "CSE", 1, "A", "2025-2029", "Venkatesh Iyer", "Lakshmi Iyer", "9823011918", "", "", "FE-CSE", "Computer Science & Engg", "2025-08-03", "Fresher | Python Bootcamp"),
        ("Harshvardhan Rane", "1SV23AI019", "Male", "2005-10-02", "AB+", "harsh.rane@college.edu", "9823011019", "23 Viman Nagar", "Pune", "Maharashtra", "411014", "AIML", 5, "B", "2023-2027", "Pratap Rane", "Usha Rane", "9823011919", "https://github.com/harshr", "", "TE-AIML", "Artificial Intelligence & ML", "2023-08-13", "CGPA: 8.4 | Computer Vision"),
        ("Rutuja Salunkhe", "1SV22AI020", "Female", "2004-11-24", "O-", "rutuja.salunkhe@college.edu", "9823011020", "68 Sangli Miraj Rd", "Sangli", "Maharashtra", "416416", "AIML", 8, "A", "2022-2026", "Dattatray Salunkhe", "Mangal Salunkhe", "9823011920", "https://github.com/rutujas", "https://linkedin.com/in/rutujas", "BE-AIML", "Artificial Intelligence & ML", "2022-08-19", "CGPA: 9.3 | NLP Thesis"),
        ("Saurabh Tiwari", "1SV23EC021", "Male", "2005-02-06", "B+", "saurabh.tiwari@college.edu", "9823011021", "31 Civil Lines", "Nagpur", "Maharashtra", "440001", "ECE", 6, "A", "2023-2027", "Manoj Tiwari", "Suman Tiwari", "9823011921", "", "", "TE-ECE", "Electronics & Comm", "2023-08-14", "CGPA: 8.2 | Embedded IoT"),
        ("Komal Mane", "1SV24IS022", "Female", "2006-08-15", "A-", "komal.mane@college.edu", "9823011022", "90 Solapur Road", "Solapur", "Maharashtra", "413001", "ISE", 4, "A", "2024-2028", "Ganesh Mane", "Jyoti Mane", "9823011922", "", "", "SE-ISE", "Information Science", "2024-08-06", "CGPA: 8.6 | Database Lead"),
        ("Tejaswini Kale", "1SV25EC023", "Female", "2007-03-09", "O+", "tejaswini.kale@college.edu", "9823011023", "18 Wakad", "Pune", "Maharashtra", "411057", "ECE", 2, "A", "2025-2029", "Subhash Kale", "Nirmala Kale", "9823011923", "", "", "FE-ECE", "Electronics & Comm", "2025-08-04", "Fresher | Robotics Club"),
        ("Yashvantrao Naik", "1SV22ME024", "Male", "2004-05-11", "B-", "yash.naik@college.edu", "9823011024", "52 Panaji", "Panaji", "Goa", "403001", "ME", 8, "A", "2022-2026", "Prabhakar Naik", "Sulabha Naik", "9823011924", "", "", "BE-ME", "Mechanical Engineering", "2022-08-22", "CGPA: 8.1 | CAD/CAM Project"),
        ("Aishwarya Kamble", "1SV23CS025", "Female", "2005-07-31", "O+", "aishwarya.kamble@college.edu", "9823011025", "41 Ambedkar Chowk", "Latur", "Maharashtra", "413512", "CSE", 6, "B", "2023-2027", "Baban Kamble", "Ranjana Kamble", "9823011925", "https://github.com/aishwaryak", "", "TE-CSE", "Computer Science & Engg", "2023-08-11", "CGPA: 8.7 | Full Stack Dev"),
        ("Chinmay Kulkarni", "1SV24AI026", "Male", "2006-12-01", "A+", "chinmay.kulkarni@college.edu", "9823011026", "63 Erandwane", "Pune", "Maharashtra", "411004", "AIML", 4, "B", "2024-2028", "Vivek Kulkarni", "Rohini Kulkarni", "9823011926", "https://github.com/chinmayk", "https://linkedin.com/in/chinmayk", "SE-AIML", "Artificial Intelligence & ML", "2024-08-05", "CGPA: 8.8 | Kaggle Expert"),
        ("Shruti Sawant", "1SV25IS027", "Female", "2007-01-13", "AB+", "shruti.sawant@college.edu", "9823011027", "22 Andheri East", "Mumbai", "Maharashtra", "400069", "ISE", 2, "A", "2025-2029", "Kishor Sawant", "Pallavi Sawant", "9823011927", "", "", "FE-ISE", "Information Science", "2025-08-03", "Fresher | Debate Winner"),
        ("Akash Bansode", "1SV23EE028", "Male", "2005-06-29", "O+", "akash.bansode@college.edu", "9823011028", "74 Pimpri", "Pune", "Maharashtra", "411018", "EEE", 6, "A", "2023-2027", "Dnyaneshwar Bansode", "Savita Bansode", "9823011928", "", "", "TE-EEE", "Electrical & Electronics", "2023-08-16", "CGPA: 8.0 | Smart Grid"),
        ("Manasi Gokhale", "1SV22AI029", "Female", "2004-04-04", "B+", "manasi.gokhale@college.edu", "9823011029", "39 Karve Nagar", "Pune", "Maharashtra", "411052", "AIML", 7, "A", "2022-2026", "Arvind Gokhale", "Snehal Gokhale", "9823011929", "https://github.com/manasig", "https://linkedin.com/in/manasig", "BE-AIML", "Artificial Intelligence & ML", "2022-08-18", "CGPA: 9.1 | Deep Learning"),
        ("Ritesh Sharma", "1SV24CS030", "Male", "2006-09-22", "A+", "ritesh.sharma@college.edu", "9823011030", "11 HSR Layout", "Bengaluru", "Karnataka", "560102", "CSE", 4, "A", "2024-2028", "Pankaj Sharma", "Neelam Sharma", "9823011930", "https://github.com/riteshs", "", "SE-CSE", "Computer Science & Engg", "2024-08-07", "CGPA: 8.5 | Competitive Coder"),
        ("Gauri Phadke", "1SV23CV031", "Female", "2005-11-18", "O+", "gauri.phadke@college.edu", "9823011031", "85 Sadashiv Peth", "Pune", "Maharashtra", "411030", "CV", 6, "A", "2023-2027", "Mandar Phadke", "Medha Phadke", "9823011931", "", "", "TE-CV", "Civil Engineering", "2023-08-15", "CGPA: 8.6 | Green Building"),
        ("Varun Kulkarni", "1SV25CS032", "Male", "2007-04-07", "B+", "varun.kulkarni@college.edu", "9823011032", "27 Gangapur Road", "Nashik", "Maharashtra", "422005", "CSE", 2, "B", "2025-2029", "Hemant Kulkarni", "Manisha Kulkarni", "9823011932", "", "", "FE-CSE", "Computer Science & Engg", "2025-08-02", "Fresher | Tech Fest Volunteer"),
        ("Samiksha Thorat", "1SV24EC033", "Female", "2006-05-19", "A+", "samiksha.thorat@college.edu", "9823011033", "49 Ahmednagar Rd", "Ahmednagar", "Maharashtra", "414001", "ECE", 4, "A", "2024-2028", "Dilip Thorat", "Alka Thorat", "9823011933", "", "", "SE-ECE", "Electronics & Comm", "2024-08-09", "CGPA: 8.4 | Signal Processing"),
        ("Kunal Suryawanshi", "1SV22IS034", "Male", "2004-08-25", "O-", "kunal.suryawanshi@college.edu", "9823011034", "66 Jalgaon Road", "Jalgaon", "Maharashtra", "425001", "ISE", 8, "A", "2022-2026", "Prashant Suryawanshi", "Kiran Suryawanshi", "9823011934", "https://github.com/kunals", "", "BE-ISE", "Information Science", "2022-08-20", "CGPA: 8.7 | Cybersecurity"),
        ("Anjali Deshmukh", "1SV23AI035", "Female", "2005-12-10", "AB+", "anjali.deshmukh@college.edu", "9823011035", "30 Amravati Camp", "Amravati", "Maharashtra", "444602", "AIML", 6, "A", "2023-2027", "Ravindra Deshmukh", "Smita Deshmukh", "9823011935", "https://github.com/anjalid", "https://linkedin.com/in/anjalid", "TE-AIML", "Artificial Intelligence & ML", "2023-08-12", "CGPA: 9.0 | Generative AI"),
    ]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.executemany(
        """
        INSERT INTO students (
            name, usn, gender, dob, blood_group,
            email, phone, address, city, state, pincode,
            department, semester, section, batch,
            father_name, mother_name, parent_phone,
            github, linkedin,
            class_name, branch, admission_date, academic_details, photo, created_at
        ) VALUES (
            ?,?,?,?,?,
            ?,?,?,?,?,?,
            ?,?,?,?,
            ?,?,?,
            ?,?,
            ?,?,?,?,?,?
        )
        """,
        [row + ("", now_str) for row in sample_students],
    )
